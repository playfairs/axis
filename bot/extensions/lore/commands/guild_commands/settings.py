import re

from discord import app_commands

from bot.base.imports import commands, discord
from bot.extensions.lore.commands.user_commands._common import database_pool
from bot.extensions.lore.commands.user_commands.lore import lore

CHANNEL_INPUT = re.compile(r"(?:<#(?P<mention>\d+)>|(?P<id>\d+))")


def _parse_channel_id(channel_input: str) -> tuple[int | None, str | None]:
    match = CHANNEL_INPUT.fullmatch(channel_input.strip())
    if match is None:
        return None, "Provide a channel mention or channel ID."
    return int(match.group("mention") or match.group("id")), None


async def _resolve_message_channel(
    ctx: commands.Context,
    channel_input: str,
) -> tuple[discord.abc.GuildChannel | discord.Thread | None, str | None]:
    guild = ctx.guild
    if guild is None:
        return None, "This setting can only be changed in a server."

    channel_id, error = _parse_channel_id(channel_input)
    if error is not None or channel_id is None:
        return None, error
    channel = guild.get_channel_or_thread(channel_id)
    if channel is None:
        try:
            channel = await ctx.bot.fetch_channel(channel_id)
        except discord.NotFound:
            return None, "That channel could not be found in this server."
        except discord.Forbidden:
            return None, "I cannot access that channel."
        except discord.HTTPException as error:
            raise RuntimeError(
                f"Could not fetch lore settings channel {channel_id} "
                f"(HTTP {error.status})."
            ) from error

    channel_guild = getattr(channel, "guild", None)
    if channel_guild is None or channel_guild.id != guild.id:
        return None, "Choose a channel from this server."
    if not callable(getattr(channel, "fetch_message", None)) and not isinstance(
        channel,
        discord.ForumChannel,
    ):
        return None, "Choose a text channel, forum, or thread."
    return channel, None


@lore.group(
    name="settings",
    invoke_without_command=True,
    description="Manage Lore settings for this server.",
)
@app_commands.allowed_contexts(guilds=True, dms=False, private_channels=False)
@app_commands.allowed_installs(guilds=True, users=False)
@commands.guild_only()
@commands.has_guild_permissions(manage_guild=True)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def lore_settings(ctx: commands.Context) -> None:
    await ctx.send_help(ctx.command)


@lore_settings.command(name="enable", description="Enable Lore in this server.")
async def enable_lore(ctx: commands.Context) -> None:
    if ctx.guild is None:
        await ctx.send("This setting can only be changed in a server.")
        return
    await database_pool(ctx.bot).execute(
        """
        INSERT INTO lore_guild_settings (guild_id, enabled)
        VALUES ($1, TRUE)
        ON CONFLICT (guild_id)
        DO UPDATE SET enabled = TRUE, updated_at = NOW()
        """,
        ctx.guild.id,
    )
    await ctx.send("Lore is enabled for this server.")


@lore_settings.command(name="disable", description="Disable Lore in this server.")
async def disable_lore(ctx: commands.Context) -> None:
    if ctx.guild is None:
        await ctx.send("This setting can only be changed in a server.")
        return
    await database_pool(ctx.bot).execute(
        """
        INSERT INTO lore_guild_settings (guild_id, enabled)
        VALUES ($1, FALSE)
        ON CONFLICT (guild_id)
        DO UPDATE SET enabled = FALSE, updated_at = NOW()
        """,
        ctx.guild.id,
    )
    await ctx.send("Lore is disabled for this server.")


@lore_settings.command(
    name="channel-add",
    description="Disable Lore in a channel or thread.",
)
@app_commands.describe(channel_input="The channel mention or channel ID.")
async def add_exempt_channel(
    ctx: commands.Context,
    channel_input: str,
) -> None:
    channel, error = await _resolve_message_channel(ctx, channel_input)
    if error is not None:
        await ctx.send(error)
        return
    if ctx.guild is None or channel is None:
        return
    await database_pool(ctx.bot).execute(
        """
        INSERT INTO lore_guild_settings (guild_id, exempt_channel_ids)
        VALUES ($1, ARRAY[$2]::BIGINT[])
        ON CONFLICT (guild_id)
        DO UPDATE SET
            exempt_channel_ids = CASE
                WHEN $2 = ANY(lore_guild_settings.exempt_channel_ids)
                    THEN lore_guild_settings.exempt_channel_ids
                ELSE array_append(lore_guild_settings.exempt_channel_ids, $2)
            END,
            updated_at = NOW()
        """,
        ctx.guild.id,
        channel.id,
    )
    await ctx.send(
        f"Lore is disabled in <#{channel.id}>.",
        allowed_mentions=discord.AllowedMentions.none(),
    )


@lore_settings.command(
    name="channel-remove",
    description="Allow Lore in a previously exempt channel or thread.",
)
@app_commands.describe(channel_input="The channel mention or channel ID.")
async def remove_exempt_channel(
    ctx: commands.Context,
    channel_input: str,
) -> None:
    channel_id, error = _parse_channel_id(channel_input)
    if error is not None:
        await ctx.send(error)
        return
    if ctx.guild is None or channel_id is None:
        return
    channel = ctx.guild.get_channel_or_thread(channel_id)
    if channel is not None and channel.guild.id != ctx.guild.id:
        await ctx.send("Choose a channel from this server.")
        return
    removed = await database_pool(ctx.bot).fetchval(
        """
        UPDATE lore_guild_settings
        SET exempt_channel_ids = array_remove(exempt_channel_ids, $2),
            updated_at = NOW()
        WHERE guild_id = $1
        RETURNING guild_id
        """,
        ctx.guild.id,
        channel_id,
    )
    if removed is None:
        await ctx.send("That channel was not exempt from Lore.")
        return
    await ctx.send(
        f"Lore is allowed in <#{channel_id}>.",
        allowed_mentions=discord.AllowedMentions.none(),
    )


@lore_settings.command(
    name="channel-list",
    description="List channels where Lore is disabled.",
)
async def list_exempt_channels(ctx: commands.Context) -> None:
    if ctx.guild is None:
        await ctx.send("This setting can only be viewed in a server.")
        return
    channel_ids = await database_pool(ctx.bot).fetchval(
        """
        SELECT exempt_channel_ids
        FROM lore_guild_settings
        WHERE guild_id = $1
        """,
        ctx.guild.id,
    )
    if not channel_ids:
        await ctx.send("No channels are exempt from Lore.")
        return
    await ctx.send(
        "Lore is disabled in: " + ", ".join(f"<#{item}>" for item in channel_ids),
        allowed_mentions=discord.AllowedMentions.none(),
    )


@lore_settings.command(
    name="message-ids-enable",
    description="Show source message IDs when entries are viewed here.",
)
async def enable_message_ids(ctx: commands.Context) -> None:
    if ctx.guild is None:
        await ctx.send("This setting can only be changed in a server.")
        return
    await database_pool(ctx.bot).execute(
        """
        INSERT INTO lore_guild_settings (guild_id, show_message_ids)
        VALUES ($1, TRUE)
        ON CONFLICT (guild_id)
        DO UPDATE SET show_message_ids = TRUE, updated_at = NOW()
        """,
        ctx.guild.id,
    )
    await ctx.send("Source message IDs are enabled for this server.")


@lore_settings.command(
    name="message-ids-disable",
    description="Hide source message IDs when entries are viewed.",
)
async def disable_message_ids(ctx: commands.Context) -> None:
    if ctx.guild is None:
        await ctx.send("This setting can only be changed in a server.")
        return
    await database_pool(ctx.bot).execute(
        """
        INSERT INTO lore_guild_settings (guild_id, show_message_ids)
        VALUES ($1, FALSE)
        ON CONFLICT (guild_id)
        DO UPDATE SET show_message_ids = FALSE, updated_at = NOW()
        """,
        ctx.guild.id,
    )
    await ctx.send("Source message IDs are disabled for this server.")
