# This file is part of Axis.
#
# Copyright (c) 2026 playfairs
#
# This work is released into the public domain under the Unlicense.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
# EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
# MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
# IN NO EVENT SHALL THE AUTHORS BE LIABLE FOR ANY CLAIM, DAMAGES OR
# OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE,
# ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
# OTHER DEALINGS IN THE SOFTWARE.
#
# See the UNLICENSE file for details.

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import asyncpg
import jishaku

from bot.base.database import initialize_database
from bot.base.imports import (
    DEFAULT_CONTAINER_COLOR,
    DEFAULT_CONTAINER_COLOR_DEV,
    app_commands,
    commands,
    discord,
    logger,
)
from bot.config import DISCORD
from bot.config.bot import BotConfig
from bot.core.client.commands import commands_command
from bot.core.client.help import help_command, where_command
from bot.core.commands.usage import usage_command
from bot.events.listeners.invite import (
    on_guild_join as notify_guild_join,
    on_guild_remove as notify_guild_remove,
)
from bot.events.listeners.message_counts import count_message
from bot.events.listeners.nickknock import on_message as handle_nickknock_message
from bot.events.listeners.usage import on_command_completion as track_command_usage
from bot.errors.handlers.owner_only import (
    handle_owner_only_app_command_error,
    handle_owner_only_command_error,
)
from bot.errors.handlers.missing_permissions import (
    handle_missing_permissions_app_command_error,
    handle_missing_permissions_command_error,
)
from bot.errors.handlers.roles import handle_role_error
from bot.extensions.moderation.timeouts import timeout_renewal_loop
from bot.extensions.utils.water import water_reminder_loop
from bot.logging.setup import Logger


class Axis(commands.Bot):
    def __init__(self, config: BotConfig, database_url: str) -> None:
        def get_prefix(bot: commands.Bot, message: discord.Message) -> list[str]:
            bot_id = bot.user.id if bot.user is not None else None
            prefixes = config.prefixes_for(bot_id)
            return commands.when_mentioned_or(*prefixes)(bot, message)

        super().__init__(
            command_prefix=get_prefix,
            case_insensitive=True,
            intents=discord.Intents.all(),
            owner_ids=config.owner_ids,
            help_command=None,
        )
        self._default_app_command_error_handler = self.tree.on_error
        self.tree.on_error = self._handle_app_command_error
        self.config = config
        self.database_url = database_url
        self.database_pool: asyncpg.Pool | None = None
        self._command_responses: dict[int, _CommandResponse] = {}
        self.add_command(help_command)
        self.add_command(where_command)
        self.add_command(commands_command)
        self.add_command(usage_command)
        self.add_listener(self._on_guild_join, "on_guild_join")
        self.add_listener(self._on_guild_remove, "on_guild_remove")
        self.add_listener(track_command_usage, "on_command_completion")
        self._presence_task: asyncio.Task[None] | None = None
        self._timeout_renewal_task: asyncio.Task[None] | None = None
        self._water_reminder_task: asyncio.Task[None] | None = None
        self.add_check(self._jishaku_owner_check)

    async def setup_hook(self) -> None:
        logger.info("Initializing database schema")
        self.database_pool = await initialize_database(self.database_url)
        logger.info("Database schema initialized")

        jishaku.Flags.HIDE = True
        jishaku.Flags.ALWAYS_DM_TRACEBACK = True
        logger.info("Loading Jishaku")
        await self.load_extension("jishaku")
        logger.info("Jishaku loaded")
        for extension in self.config.extensions:
            extension_name = extension.rsplit(".", 1)[-1]
            if extension_name in self.config.skipped_extensions:
                logger.info(f"Skipping configured extension {extension}")
                continue

            logger.info(f"Loading extension {extension}")
            await self.load_extension(extension)
            logger.info(f"Loaded extension {extension}")

        self._timeout_renewal_task = asyncio.create_task(timeout_renewal_loop(self))
        self._water_reminder_task = asyncio.create_task(water_reminder_loop(self))
        self._presence_task = asyncio.create_task(self._update_presence_loop())

    async def close(self) -> None:
        response_tasks: set[asyncio.Task[None]] = set()
        for response in self._command_responses.values():
            for task in (response.expiry_task, response.delete_task):
                if task is not None:
                    task.cancel()
                    response_tasks.add(task)
        self._command_responses.clear()
        if response_tasks:
            await asyncio.gather(*response_tasks, return_exceptions=True)
        for task in (
            self._timeout_renewal_task,
            self._water_reminder_task,
            self._presence_task,
        ):
            if task is None:
                continue
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._timeout_renewal_task = None
        self._water_reminder_task = None
        self._presence_task = None
        if self.database_pool is not None:
            await self.database_pool.close()
            self.database_pool = None
        await super().close()

    async def _update_presence_loop(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            guild_count = len(self.guilds)
            guild_label = "guild" if guild_count == 1 else "guilds"
            user_count = sum(guild.member_count for guild in self.guilds)
            user_label = "user" if user_count == 1 else "users"
            custom_status = (
                f",help — {user_count} {user_label} — {guild_count} {guild_label}"
            )
            try:
                await self.change_presence(
                    activity=discord.CustomActivity(name=custom_status),
                    status=discord.Status.online,
                )
            except discord.HTTPException:
                logger.warning("Failed to update Discord presence.")
            await asyncio.sleep(60)

    async def on_message(self, message: discord.Message) -> None:
        from bot.extensions.utils.commands.user_commands.afk import (
            on_message as handle_afk_message,
        )

        await count_message(message, database_pool=self.database_pool)
        await handle_afk_message(message, bot=self)
        await handle_nickknock_message(message, database_pool=self.database_pool)
        await self.process_commands(message)

    async def on_message_edit(
        self,
        before: discord.Message,
        after: discord.Message,
    ) -> None:
        if (
            before.author.bot
            or before.content == after.content
            or after.id not in self._command_responses
        ):
            return
        await self.process_commands(after)

    async def process_commands(self, message: discord.Message) -> None:
        if message.author.bot:
            if message.author.id != DISCORD.COMMAND_BOT_ID:
                return
            ctx = await self.get_context(message)
            await self.invoke(ctx)
            return

        ctx = await self.get_context(message, cls=AxisContext)
        if ctx.invoked_with is None:
            return
        ctx._command_response = self._track_command_response(message)
        await self.invoke(ctx)
        if ctx._command_response is not None and not ctx._response_updated:
            await self._clear_command_response(ctx._command_response)

    def _track_command_response(
        self,
        message: discord.Message,
    ) -> _CommandResponse:
        response = self._command_responses.get(message.id)
        if response is not None:
            return response

        response = _CommandResponse()
        self._command_responses[message.id] = response
        delay = max(
            0.0,
            20.0 - (discord.utils.utcnow() - message.created_at).total_seconds(),
        )
        response.expiry_task = asyncio.create_task(
            self._expire_command_response(message.id, response, delay)
        )
        return response

    async def _send_command_response(
        self,
        ctx: AxisContext,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> discord.Message:
        if ctx._response_updated:
            return await ctx._send_original(*args, **kwargs)

        send_kwargs = dict(kwargs)
        delete_after = send_kwargs.pop("delete_after", None)
        response = ctx._command_response
        if response is not None and response.message is not None:
            if await self._edit_command_response(
                response,
                args,
                send_kwargs,
                delete_after,
            ):
                ctx._response_updated = True
                return response.message

        message = await ctx._send_original(*args, **send_kwargs)
        if response is None:
            response = self._track_command_response(ctx.message)
            ctx._command_response = response
        response.message = message
        self._schedule_response_deletion(response, message, delete_after)
        ctx._response_updated = True
        return message

    async def _edit_command_response(
        self,
        response: _CommandResponse,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        delete_after: float | None,
    ) -> bool:
        message = response.message
        if message is None:
            return False

        edit_kwargs, can_edit = _message_edit_kwargs(args, kwargs)
        if response.delete_task is not None:
            response.delete_task.cancel()
            response.delete_task = None

        if not can_edit:
            await self._delete_response_message(response)
            return False

        try:
            response.message = await message.edit(**edit_kwargs)
        except discord.NotFound:
            response.message = None
            return False

        self._schedule_response_deletion(response, response.message, delete_after)
        return True

    def _schedule_response_deletion(
        self,
        response: _CommandResponse,
        message: discord.Message,
        delay: float | None,
    ) -> None:
        if response.delete_task is not None:
            response.delete_task.cancel()
            response.delete_task = None
        if delay is not None:
            response.delete_task = asyncio.create_task(
                self._delete_response_after(message, delay)
            )

    async def _delete_response_after(
        self,
        message: discord.Message,
        delay: float,
    ) -> None:
        try:
            await asyncio.sleep(delay)
            await message.delete()
        except asyncio.CancelledError:
            raise
        except discord.NotFound:
            pass
        except discord.HTTPException as error:
            logger.warning(
                "Could not delete command response in channel %s (HTTP %s).",
                message.channel.id,
                error.status,
            )

    async def _delete_response_message(self, response: _CommandResponse) -> None:
        if response.delete_task is not None:
            response.delete_task.cancel()
            response.delete_task = None
        if response.message is not None:
            try:
                await response.message.delete()
            except discord.NotFound:
                pass
            response.message = None

    async def _clear_command_response(self, response: _CommandResponse) -> None:
        await self._delete_response_message(response)

    async def _expire_command_response(
        self,
        message_id: int,
        response: _CommandResponse,
        delay: float,
    ) -> None:
        await asyncio.sleep(delay)
        if self._command_responses.get(message_id) is response:
            del self._command_responses[message_id]

    async def _on_guild_join(self, guild: discord.Guild) -> None:
        await notify_guild_join(self, guild)

    async def _on_guild_remove(self, guild: discord.Guild) -> None:
        await notify_guild_remove(self, guild)

    def dispatch(self, event: str, /, *args: Any, **kwargs: Any) -> None:
        if self.is_closed():
            return
        super().dispatch(event, *args, **kwargs)

    async def _jishaku_owner_check(self, ctx: commands.Context) -> bool:
        if ctx.command is not None and ctx.command.cog_name == "Jishaku":
            return await self.is_owner(ctx.author)
        return True

    async def on_command_completion(self, ctx: commands.Context) -> None:
        timestamp = ctx.message.created_at.astimezone().strftime("%H:%M:%S")
        box = Logger.create_box(
            f"✓ SUCCESS [{timestamp}]",
            [
                f"User: {ctx.author} ({ctx.author.id})",
                f"Guild: {ctx.guild.id if ctx.guild else 'N/A'}",
                f"Channel: {ctx.channel.id}",
                f"Command: {ctx.command}",
            ],
            "green",
        )
        logger.info(box)

    async def on_command_error(
        self,
        ctx: commands.Context,
        error: commands.CommandError,
    ) -> None:
        if await handle_missing_permissions_command_error(ctx, error):
            return

        if await handle_role_error(ctx, error):
            return

        if await handle_owner_only_command_error(ctx, error):
            return

        command = ctx.command or ctx.invoked_with
        timestamp = ctx.message.created_at.astimezone().strftime("%H:%M:%S")
        lines = [
            f"User: {ctx.author} ({ctx.author.id})",
            f"Guild: {ctx.guild.id if ctx.guild else 'N/A'}",
            f"Channel: {ctx.channel.id}",
            f"Command: {command}",
        ]

        if isinstance(error, commands.NotOwner):
            title, color, level = f"✗ OWNER_ONLY [{timestamp}]", "red", "info"
        elif isinstance(error, commands.CheckFailure):
            title, color, level = f"⚠ CHECK_FAILED [{timestamp}]", "yellow", "info"
        elif isinstance(error, commands.BotMissingPermissions):
            missing = ", ".join(error.missing_permissions)
            lines.append(f"Error: Missing permissions: {missing}")
            title, color, level = (
                f"✗ PERMISSION_ERROR [{timestamp}]",
                "red",
                "warning",
            )
        elif isinstance(error, commands.CommandNotFound):
            embed = discord.Embed(
                description=f"> {ctx.author.mention}: {ctx.invoked_with} does not exist.",
                color=discord.Colour.yellow(),
            )
            await ctx.send(embed=embed, delete_after=3)
            try:
                await ctx.message.add_reaction("❓")
            except discord.HTTPException as reaction_error:
                logger.warning(
                    "Could not react to an unknown command in channel %s (HTTP %s).",
                    ctx.channel.id,
                    reaction_error.status,
                )
            title, color, level = f"? NOT_FOUND [{timestamp}]", "yellow", "info"
        elif isinstance(error, commands.CommandOnCooldown):
            lines.append(f"Error: On cooldown: {error.retry_after:.2f}s")
            title, color, level = f"⏱ COOLDOWN [{timestamp}]", "yellow", "info"
        elif isinstance(error, commands.MissingRequiredArgument):
            lines.append(f"Error: Missing argument: {error.param.name}")
            title, color, level = f"✗ MISSING_ARG [{timestamp}]", "red", "warning"
        elif isinstance(error, commands.MissingPermissions):
            missing = ", ".join(error.missing_permissions)
            lines.append(f"Error: Missing permissions: {missing}")
            title, color, level = (
                f"✗ USER_PERM_ERROR [{timestamp}]",
                "red",
                "warning",
            )
        else:
            underlying_error = (
                error.original
                if isinstance(error, commands.CommandInvokeError)
                else error
            )
            lines.append(f"Error: {underlying_error}")
            title, color, level = f"✗ UNKNOWN_ERROR [{timestamp}]", "red", "error"

        box = Logger.create_box(title, lines, color)
        if isinstance(error, commands.CommandInvokeError):
            logger.log(
                getattr(logging, level.upper()),
                box,
                exc_info=(
                    type(error.original),
                    error.original,
                    error.original.__traceback__,
                ),
            )
        else:
            logger.log(getattr(logging, level.upper()), box)

    async def _handle_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        if await handle_owner_only_app_command_error(interaction, error):
            return
        if await handle_missing_permissions_app_command_error(interaction, error):
            return

        await self._default_app_command_error_handler(interaction, error)

    async def on_ready(self) -> None:
        if self.user is not None:
            color = (
                DEFAULT_CONTAINER_COLOR_DEV
                if self.user.id == DISCORD.DEV_BOT_ID
                else discord.Color(0xC5AA72)
            )
            DEFAULT_CONTAINER_COLOR.value = color.value
        logger.info(f"Connected to Discord as {self.user}")

    async def on_error(self, event: str, *args: object, **kwargs: object) -> None:
        logger.exception(f"Unhandled error in Discord event {event}")


@dataclass(slots=True)
class _CommandResponse:
    message: discord.Message | None = None
    expiry_task: asyncio.Task[None] | None = None
    delete_task: asyncio.Task[None] | None = None


class AxisContext(commands.Context):
    _command_response: _CommandResponse | None = None
    _response_updated = False

    async def send(self, *args: Any, **kwargs: Any) -> discord.Message:
        if not isinstance(self.bot, Axis):
            return await self._send_original(*args, **kwargs)
        return await self.bot._send_command_response(self, args, kwargs)

    async def _send_original(
        self,
        *args: Any,
        **kwargs: Any,
    ) -> discord.Message:
        return await super().send(*args, **kwargs)


def _message_edit_kwargs(
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    if len(args) > 1:
        return {}, False

    values = dict(kwargs)
    content = args[0] if args else values.pop("content", None)
    unsupported_defaults = {
        "tts": False,
        "file": None,
        "files": None,
        "stickers": None,
        "nonce": None,
        "reference": None,
        "mention_author": None,
        "ephemeral": False,
        "silent": False,
        "poll": None,
    }
    for key, default in unsupported_defaults.items():
        if values.pop(key, default) != default:
            return {}, False

    edit_kwargs: dict[str, Any] = {
        "content": content,
        "attachments": [],
        "view": values.pop("view", None),
        "allowed_mentions": values.pop("allowed_mentions", None),
        "suppress": values.pop("suppress_embeds", False),
    }
    if "embed" in values:
        edit_kwargs["embed"] = values.pop("embed")
    else:
        edit_kwargs["embeds"] = values.pop("embeds", [])
    if values:
        return {}, False
    return edit_kwargs, True
