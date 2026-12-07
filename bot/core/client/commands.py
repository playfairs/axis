from __future__ import annotations

import asyncio
from collections.abc import Iterator

from bot.base.imports import (
    DEFAULT_CONTAINER_COLOR,
    app_commands,
    commands,
    discord,
)
from bot.core.client import _metadata
from data.icons import get_icons

MAX_CONTAINER_TEXT = 3800
PAGE_LABEL_RESERVE = 20


def _command_pages(command_names: list[str], header: str) -> list[str]:
    entries = [f"`{name}`" for name in command_names] or ["No commands found."]
    full_listing = ", ".join(entries)
    if len(header) + len(full_listing) <= MAX_CONTAINER_TEXT:
        return [full_listing]

    page_limit = MAX_CONTAINER_TEXT - len(header) - PAGE_LABEL_RESERVE
    if page_limit < 1:
        raise ValueError("Command listing header exceeds the container text limit.")

    pages: list[str] = []
    current_entries: list[str] = []
    current_length = 0
    for entry in entries:
        entry_length = len(entry) + (2 if current_entries else 0)
        if current_entries and current_length + entry_length > page_limit:
            pages.append(", ".join(current_entries))
            current_entries = []
            current_length = 0
            entry_length = len(entry)
        if entry_length > page_limit:
            raise ValueError("A command name exceeds the container text limit.")
        current_entries.append(entry)
        current_length += entry_length

    if current_entries:
        pages.append(", ".join(current_entries))
    return pages


class _CommandsPageButton(discord.ui.Button["CommandsView"]):
    def __init__(
        self,
        direction: int,
        emoji: str,
        *,
        disabled: bool,
    ) -> None:
        self.direction = direction
        super().__init__(
            emoji=emoji,
            style=discord.ButtonStyle.success,
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, CommandsView):
            raise RuntimeError("Command page control is not attached to its view.")

        async with view.page_lock:
            page = max(0, min(view.page + self.direction, len(view.pages) - 1))
            if page == view.page:
                await interaction.response.defer()
                return

            previous_page = view.page
            view.page = page
            view._update_page()
            try:
                await interaction.response.edit_message(
                    view=view,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException:
                view.page = previous_page
                view._update_page()
                raise


class CommandsView(discord.ui.LayoutView):
    def __init__(
        self,
        title: str,
        command_names: list[str],
        *,
        command_count: int,
        group_count: int,
        subcommand_count: int,
        bot_user_id: int | None = None,
    ) -> None:
        super().__init__(timeout=900)
        header = (
            f"## {title}\n"
            f"**Total commands:** {command_count:,}\n"
            f"**Command groups:** {group_count:,}\n"
            f"**Subcommands:** {subcommand_count:,}"
        )
        self.pages = _command_pages(command_names, header)
        self.page = 0
        self.page_lock = asyncio.Lock()
        self.header = discord.ui.TextDisplay(header)
        self.listing = discord.ui.TextDisplay(self.pages[0])
        content: list[discord.ui.Item] = [
            self.header,
            discord.ui.Separator(),
            self.listing,
        ]

        self.previous_button: _CommandsPageButton | None = None
        self.page_indicator: discord.ui.Button | None = None
        self.next_button: _CommandsPageButton | None = None
        if len(self.pages) > 1:
            if bot_user_id is None:
                raise RuntimeError("A bot user ID is required for command pagination.")
            icons = get_icons(bot_user_id)
            self.previous_button = _CommandsPageButton(
                -1,
                icons.chevron_left,
                disabled=True,
            )
            self.page_indicator = discord.ui.Button(
                label=f"Page 1/{len(self.pages)}",
                style=discord.ButtonStyle.secondary,
                disabled=True,
            )
            self.next_button = _CommandsPageButton(
                1,
                icons.chevron_right,
                disabled=len(self.pages) == 1,
            )
            content.extend(
                (
                    discord.ui.Separator(),
                    discord.ui.ActionRow(
                        self.previous_button,
                        self.page_indicator,
                        self.next_button,
                    ),
                )
            )

        self.add_item(
            discord.ui.Container(*content, accent_color=DEFAULT_CONTAINER_COLOR)
        )

    def _update_page(self) -> None:
        self.listing.content = self.pages[self.page]
        if self.page_indicator is not None:
            self.page_indicator.label = f"Page {self.page + 1}/{len(self.pages)}"
        if self.previous_button is not None:
            self.previous_button.disabled = self.page == 0
        if self.next_button is not None:
            self.next_button.disabled = self.page == len(self.pages) - 1


def _is_visible(
    command: commands.Command,
    *,
    include_owner_commands: bool,
) -> bool:
    return (
        not command.hidden
        and command.cog_name != "Jishaku"
        and (include_owner_commands or not _metadata._is_owner_command(command))
    )


def _walk_visible(
    command: commands.Command,
    *,
    include_owner_commands: bool,
) -> Iterator[commands.Command]:
    if not _is_visible(command, include_owner_commands=include_owner_commands):
        return

    yield command
    if isinstance(command, commands.Group):
        for child in sorted(command.commands, key=lambda item: item.name.casefold()):
            yield from _walk_visible(
                child,
                include_owner_commands=include_owner_commands,
            )


def _all_visible_commands(
    bot: commands.Bot,
    *,
    include_owner_commands: bool,
) -> list[commands.Command]:
    return [
        command
        for root in sorted(bot.commands, key=lambda item: item.name.casefold())
        for command in _walk_visible(
            root,
            include_owner_commands=include_owner_commands,
        )
    ]


def _resolve_command(
    bot: commands.Bot,
    query: str,
    *,
    include_owner_commands: bool,
) -> commands.Command | None:
    parts = query.strip().split()
    if not parts:
        return None

    command = bot.get_command(parts[0])
    if command is None or not _is_visible(
        command,
        include_owner_commands=include_owner_commands,
    ):
        return None

    for part in parts[1:]:
        if not isinstance(command, commands.Group):
            return None
        command = command.get_command(part)
        if command is None or not _is_visible(
            command,
            include_owner_commands=include_owner_commands,
        ):
            return None

    return command


def _resolve_group(
    bot: commands.Bot,
    query: str,
    *,
    include_owner_commands: bool,
) -> commands.Group | None:
    command = _resolve_command(
        bot,
        query,
        include_owner_commands=include_owner_commands,
    )
    return command if isinstance(command, commands.Group) else None


def _owner_can_see_commands(bot: commands.Bot, author: discord.User) -> bool:
    owner_ids = bot.owner_ids or set()
    return author.id in owner_ids or author.id == bot.owner_id


@commands.hybrid_command(
    name="commands",
    description="List all commands or the commands in a group.",
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.describe(group_name="A command group, such as `lore`.")
async def commands_command(
    ctx: commands.Context,
    *,
    group_name: str | None = None,
) -> None:
    include_owner_commands = _owner_can_see_commands(ctx.bot, ctx.author)

    if group_name is None:
        listed_commands = _all_visible_commands(
            ctx.bot,
            include_owner_commands=include_owner_commands,
        )
        title = "All Commands"
    else:
        command = _resolve_command(
            ctx.bot,
            group_name,
            include_owner_commands=include_owner_commands,
        )
        if command is None:
            await ctx.send(
                f"No visible command group matches `{group_name.strip()}`.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        if not isinstance(command, commands.Group):
            await ctx.send(
                f"{command.qualified_name} is a standalone command, "
                "and doesn't have subcommands",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        listed_commands = [
            command
            for child in sorted(command.commands, key=lambda item: item.name.casefold())
            for command in _walk_visible(
                child,
                include_owner_commands=include_owner_commands,
            )
        ]
        title = f"Commands in {command.qualified_name}"

    command_names = sorted(
        (command.qualified_name for command in listed_commands),
        key=str.casefold,
    )
    view = CommandsView(
        title,
        command_names,
        command_count=len(listed_commands),
        group_count=sum(
            isinstance(command, commands.Group) for command in listed_commands
        ),
        subcommand_count=sum(command.parent is not None for command in listed_commands),
        bot_user_id=ctx.bot.user.id if ctx.bot.user is not None else None,
    )
    await ctx.send(
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
