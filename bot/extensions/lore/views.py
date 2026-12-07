from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, cast

import asyncpg

from bot.base.imports import (
    DEFAULT_CONTAINER_COLOR,
    commands,
    discord,
    logger,
)
from bot.config import DISCORD
from bot.extensions.lore.commands.user_commands._common import opt_in_user
from data.icons import get_icons

LoreEntry = Mapping[str, Any] | asyncpg.Record


def _status_view(text: str) -> discord.ui.LayoutView:
    return LoreStatusView(text)


def _reply_context(entry: LoreEntry) -> str | None:
    if entry.get("reply_to_message_id") is None:
        return None

    reply_content = entry.get("reply_to_content")
    reply_content = (
        reply_content[:1500]
        if reply_content
        else "This entry replied to another message."
    )
    reply_lines = reply_content.splitlines() or [
        "This entry replied to another message."
    ]
    lore_lines = (str(entry["content"]) or "No content").splitlines() or ["No content"]
    return "\n".join(
        [
            f"> -# (replied to) {reply_lines[0]}",
            *(f"> {line}" for line in reply_lines[1:]),
            *(f"> {line}" for line in lore_lines),
        ]
    )


def _entry_text(entry: LoreEntry, message_url: str | None = None) -> str:
    content = str(entry["content"]) or "No content"
    sent_at = entry.get("message_created_at")
    sent_text = None
    if sent_at is not None:
        timestamp = int(sent_at.timestamp())
        sent_text = f"**Sent:** <t:{timestamp}:F> (<t:{timestamp}:R>)"

    has_reply_context = entry.get("reply_to_message_id") is not None
    parts = []
    if not has_reply_context:
        parts.append(content)
    if sent_text is not None:
        parts.append(sent_text)

    if message_url is not None:
        parts.append(f"**Source message:** [`{entry['id']}`]({message_url})")
    return "\n\n".join(parts)


async def _message_permalink(
    bot: commands.Bot,
    pool: asyncpg.Pool,
    guild: discord.Guild | None,
    entry: LoreEntry,
) -> str | None:
    if guild is None or entry.get("guild_id") != guild.id:
        return None

    show_message_ids = await pool.fetchval(
        "SELECT show_message_ids FROM lore_guild_settings WHERE guild_id = $1",
        guild.id,
    )
    if not show_message_ids:
        return None

    channel_id = entry.get("channel_id")
    if channel_id is None:
        return None
    channel = guild.get_channel_or_thread(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except discord.NotFound:
            return None
        except discord.Forbidden:
            logger.info(
                "Could not check lore message %s in channel %s.",
                entry["id"],
                channel_id,
            )
            return None
        except discord.HTTPException as error:
            logger.warning(
                "Could not fetch lore source channel %s (HTTP %s).",
                channel_id,
                error.status,
            )
            return None

    channel_guild = getattr(channel, "guild", None)
    if channel_guild is None or channel_guild.id != guild.id:
        return None

    fetch_message = getattr(channel, "fetch_message", None)
    if fetch_message is None:
        return None
    try:
        await fetch_message(entry["id"])
    except discord.NotFound:
        return None
    except discord.Forbidden:
        logger.info(
            "Could not check lore message %s in channel %s.",
            entry["id"],
            channel_id,
        )
        return None
    except discord.HTTPException as error:
        logger.warning(
            "Could not check lore message %s (HTTP %s).",
            entry["id"],
            error.status,
        )
        return None
    return f"https://discord.com/channels/{guild.id}/{channel_id}/{entry['id']}"


class LoreSearchModal(discord.ui.Modal, title="Search Lore"):
    query = discord.ui.TextInput(
        label="Search query",
        placeholder="Enter text to find in this lorebook",
        min_length=1,
        max_length=100,
    )

    def __init__(self, view: LoreLayoutView) -> None:
        super().__init__()
        self.lore_view = view

    async def on_submit(self, interaction: discord.Interaction) -> None:
        query = self.query.value.strip()
        matches = [
            entry
            for entry in self.lore_view.lorebook
            if query.casefold() in entry["content"].casefold()
        ]
        if not matches:
            await interaction.response.send_message(
                f"No lore entries found matching '{query}'.",
                ephemeral=True,
            )
            return
        self.lore_view.search_query = query
        self.lore_view.filtered_entries = matches
        self.lore_view.current_page = 0
        await self.lore_view.prepare_current_entry()
        await interaction.response.edit_message(view=self.lore_view)


class LorePageJumpModal(discord.ui.Modal, title="Jump to Lore Entry"):
    page_number = discord.ui.TextInput(
        label="Entry number",
        placeholder="Enter the entry number to show",
        min_length=1,
        max_length=5,
    )

    def __init__(self, view: LoreLayoutView, total_entries: int) -> None:
        super().__init__()
        self.lore_view = view
        self.total_entries = total_entries

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            page_number = int(self.page_number.value)
        except ValueError:
            await interaction.response.send_message(
                "Enter a valid entry number.",
                ephemeral=True,
            )
            return
        if not 1 <= page_number <= self.total_entries:
            await interaction.response.send_message(
                f"Choose an entry number between 1 and {self.total_entries}.",
                ephemeral=True,
            )
            return

        self.lore_view.current_page = page_number - 1
        await self.lore_view.prepare_current_entry()
        await interaction.response.edit_message(view=self.lore_view)


class LoreLayoutView(discord.ui.LayoutView):
    def __init__(
        self,
        lorebook: Sequence[LoreEntry],
        user: discord.User,
        ctx: commands.Context,
        pool: asyncpg.Pool,
    ) -> None:
        super().__init__(timeout=900)
        self.lorebook = list(lorebook)
        self.user = user
        self.ctx = ctx
        self.pool = pool
        self.icons = get_icons(ctx.bot.user.id)
        self.current_page = 0
        self.search_query: str | None = None
        self.filtered_entries: list[LoreEntry] | None = None
        self.message_url: str | None = None
        self.refresh()

    def current_entries(self) -> list[LoreEntry]:
        if self.filtered_entries is not None:
            return self.filtered_entries
        return self.lorebook

    async def prepare_current_entry(self) -> None:
        entries = self.current_entries()
        if not entries:
            self.message_url = None
            self.refresh()
            return
        self.message_url = await _message_permalink(
            self.ctx.bot,
            self.pool,
            self.ctx.guild,
            entries[self.current_page],
        )
        self.refresh()

    def refresh(self) -> None:
        entries = self.current_entries()
        if entries:
            self.current_page = min(self.current_page, len(entries) - 1)
        else:
            self.current_page = 0

        reply_context = None
        if entries:
            entry = entries[self.current_page]
            reply_context = _reply_context(entry)
            content = _entry_text(entry, self.message_url)
            if len(content) > 3900:
                content = f"{content[:3897].rstrip()}..."
            if reply_context is not None and len(reply_context) > 3900:
                reply_context = f"{reply_context[:3897].rstrip()}..."
        else:
            content = "No matching entries found."

        heading = f"## {discord.utils.escape_markdown(self.user.display_name)}'s Lore"
        if self.search_query:
            heading += (
                f"\n*Showing results for: "
                f"{discord.utils.escape_markdown(self.search_query)}*"
            )
        total_entries = len(entries)
        navigation = discord.ui.ActionRow(
            self._button(
                None,
                "start",
                disabled=self.current_page == 0,
                emoji=self.icons.double_chevron_left,
            ),
            self._button(
                None,
                "previous",
                disabled=self.current_page == 0,
                emoji=self.icons.chevron_left,
            ),
            self._button(
                f"Entry {self.current_page + 1}/{max(1, total_entries)}",
                "jump",
                style=discord.ButtonStyle.secondary,
                disabled=not entries,
            ),
            self._button(
                None,
                "next",
                disabled=not entries or self.current_page >= total_entries - 1,
                emoji=self.icons.chevron_right,
            ),
            self._button(
                None,
                "end",
                disabled=not entries or self.current_page >= total_entries - 1,
                emoji=self.icons.double_chevron_right,
            ),
        )
        actions = [
            self._button(
                None,
                "search",
                style=discord.ButtonStyle.primary,
                disabled=not self.lorebook,
                emoji=self.icons.magnifier,
            ),
        ]
        if self.search_query is not None:
            actions.append(
                self._button("Clear search", "clear", style=discord.ButtonStyle.success)
            )
        actions.append(
            self._button(
                None,
                "delete",
                style=discord.ButtonStyle.danger,
                disabled=not entries,
                emoji=self.icons.trashbin,
            )
        )

        self.clear_items()
        content_items: list[discord.ui.Item] = [
            discord.ui.TextDisplay(heading),
            discord.ui.Separator(),
        ]
        if reply_context is not None:
            content_items.append(discord.ui.TextDisplay(reply_context))
            if content:
                content_items.extend(
                    (
                        discord.ui.Separator(),
                        discord.ui.TextDisplay(content),
                    )
                )
        else:
            content_items.append(discord.ui.TextDisplay(f"> {content}"))
        content_items.extend(
            (
                discord.ui.Separator(),
                navigation,
                discord.ui.ActionRow(*actions),
            )
        )
        self.add_item(
            discord.ui.Container(*content_items, accent_color=DEFAULT_CONTAINER_COLOR)
        )

    def _button(
        self,
        label: str | None,
        action: str,
        *,
        style: discord.ButtonStyle = discord.ButtonStyle.success,
        disabled: bool = False,
        emoji: str | None = None,
    ) -> discord.ui.Button:
        button = discord.ui.Button(
            label=label,
            emoji=emoji,
            style=style,
            disabled=disabled,
        )

        async def callback(interaction: discord.Interaction) -> None:
            await self._handle_action(interaction, action)

        button.callback = callback
        return button

    async def _handle_action(
        self,
        interaction: discord.Interaction,
        action: str,
    ) -> None:
        if action == "delete":
            await self._request_deletion(interaction)
            return
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(
                "You cannot use these buttons.",
                ephemeral=True,
            )
            return
        if not self.current_entries():
            await interaction.response.send_message(
                "No lore entries are available to navigate.",
                ephemeral=True,
            )
            return
        if action == "previous":
            self.current_page = max(0, self.current_page - 1)
        elif action == "start":
            self.current_page = 0
        elif action == "next":
            self.current_page = min(
                len(self.current_entries()) - 1,
                self.current_page + 1,
            )
        elif action == "end":
            self.current_page = len(self.current_entries()) - 1
        elif action == "jump":
            entries = self.current_entries()
            if not entries:
                await interaction.response.send_message(
                    "No entries are available to navigate.",
                    ephemeral=True,
                )
                return
            await interaction.response.send_modal(LorePageJumpModal(self, len(entries)))
            return
        elif action == "search":
            await interaction.response.send_modal(LoreSearchModal(self))
            return
        elif action == "clear":
            self.search_query = None
            self.filtered_entries = None
            self.current_page = 0
        else:
            raise ValueError(f"Unknown lore view action: {action}")

        await self.prepare_current_entry()
        await interaction.response.edit_message(view=self)

    async def _request_deletion(self, interaction: discord.Interaction) -> None:
        entries = self.current_entries()
        if not entries:
            await interaction.response.send_message(
                "No lore entry is selected.",
                ephemeral=True,
            )
            return
        entry = entries[self.current_page]
        if interaction.user.id != entry["user_id"]:
            await interaction.response.send_message(
                "Only the user associated with this lore entry can request deletion.",
                ephemeral=True,
            )
            return

        reviewer_id = DISCORD.LORE_DELETION_REVIEWER_ID
        reviewer = self.ctx.bot.get_user(reviewer_id)
        if reviewer is None:
            try:
                reviewer = await self.ctx.bot.fetch_user(reviewer_id)
            except discord.NotFound:
                reviewer = None
            except discord.HTTPException as error:
                logger.warning(
                    "Could not fetch Lore deletion reviewer %s (HTTP %s).",
                    reviewer_id,
                    error.status,
                )
                reviewer = None

        if reviewer is None:
            await interaction.response.send_message(
                "Could not contact the configured Lore deletion reviewer.",
                ephemeral=True,
            )
            return

        request_view = LoreDeletionApprovalView(
            entry_id=entry["id"],
            entry_owner_id=entry["user_id"],
            content=str(entry["content"]),
            requester=interaction.user,
        )
        try:
            request_view.message = await reviewer.send(view=request_view)
        except discord.Forbidden:
            await interaction.response.send_message(
                "The configured Lore deletion reviewer cannot receive direct "
                "messages; the request was not sent.",
                ephemeral=True,
            )
            return
        except discord.HTTPException as error:
            logger.warning(
                "Could not deliver a lore deletion request (HTTP %s).",
                error.status,
            )
            await interaction.response.send_message(
                "Could not send the deletion request. Please try again later.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "Your request to delete this lore entry was sent to the configured reviewer.",
            ephemeral=True,
        )


class LoreDeletionApprovalView(discord.ui.LayoutView):
    def __init__(
        self,
        *,
        entry_id: int,
        entry_owner_id: int,
        content: str,
        requester: discord.User,
    ) -> None:
        super().__init__(timeout=86400)
        self.entry_id = entry_id
        self.entry_owner_id = entry_owner_id
        self.message: discord.Message | None = None
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(
                    "## Lore deletion request\n"
                    f"**Requested by:** {requester} (`{requester.id}`)\n"
                    f"**Entry ID:** `{entry_id}`\n"
                    f"**Subject:** <@{entry_owner_id}>\n\n"
                    f"{content[:1800]}\n\n"
                    "Approve or deny this request."
                ),
                discord.ui.Separator(),
                discord.ui.ActionRow(
                    self._button("Approve", approve=True),
                    self._button("Deny", approve=False),
                ),
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )

    def _button(
        self,
        label: str,
        *,
        approve: bool,
    ) -> discord.ui.Button:
        button = discord.ui.Button(
            label=label,
            style=(
                discord.ButtonStyle.success if approve else discord.ButtonStyle.danger
            ),
        )
        button.callback = self._approve if approve else self._deny
        return button

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == DISCORD.LORE_DELETION_REVIEWER_ID:
            return True
        await interaction.response.send_message(
            "Only the configured Lore deletion reviewer can review this request.",
            ephemeral=True,
        )
        return False

    async def on_timeout(self) -> None:
        if self.message is None:
            logger.warning(
                "Could not expire Lore deletion request for entry %s: no message was saved.",
                self.entry_id,
            )
            return
        try:
            await self.message.edit(
                view=_status_view(
                    "## Lore deletion request\n"
                    "This request expired after 24 hours without a decision."
                ),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.NotFound:
            logger.info(
                "Lore deletion request message for entry %s was removed before timeout.",
                self.entry_id,
            )
        except discord.Forbidden:
            logger.warning(
                "Could not update expired Lore deletion request for entry %s.",
                self.entry_id,
            )
        except discord.HTTPException as error:
            logger.warning(
                "Could not expire Lore deletion request for entry %s (HTTP %s).",
                self.entry_id,
                error.status,
            )

    async def _approve(self, interaction: discord.Interaction) -> None:
        pool = getattr(interaction.client, "database_pool", None)
        if pool is None:
            raise RuntimeError("Lore requires the bot's database pool.")
        pool = cast(asyncpg.Pool, pool)
        deleted_user_id = await pool.fetchval(
            "DELETE FROM lore WHERE id = $1 RETURNING user_id",
            self.entry_id,
        )
        self.stop()
        if deleted_user_id is None:
            await interaction.response.edit_message(
                view=_status_view(
                    f"## Lore deletion request\n"
                    f"Entry `{self.entry_id}` no longer exists."
                )
            )
            return
        await interaction.response.edit_message(
            view=_status_view(
                f"## Lore deletion request\nEntry `{self.entry_id}` was deleted."
            )
        )
        try:
            subject = await interaction.client.fetch_user(deleted_user_id)
            await subject.send(
                f"A bot owner approved the deletion request for lore entry "
                f"`{self.entry_id}`."
            )
        except discord.Forbidden:
            logger.info(
                "Could not notify user %s that lore entry %s was deleted.",
                deleted_user_id,
                self.entry_id,
            )
        except discord.HTTPException as error:
            logger.warning(
                "Could not notify user %s about lore deletion (HTTP %s).",
                deleted_user_id,
                error.status,
            )

    async def _deny(self, interaction: discord.Interaction) -> None:
        self.stop()
        await interaction.response.edit_message(
            view=_status_view(
                f"## Lore deletion request\n"
                f"Request for entry `{self.entry_id}` was denied."
            )
        )


class LoreSearchResultsView(discord.ui.LayoutView):
    def __init__(
        self,
        ctx: commands.Context,
        matches: Sequence[tuple[int, LoreEntry]],
        user: discord.User,
        query: str,
    ) -> None:
        super().__init__(timeout=300)
        self.ctx = ctx
        self.matches = list(matches)
        self.user = user
        self.query = query
        self.icons = get_icons(ctx.bot.user.id)
        self.current_page = 0
        self.refresh()

    def refresh(self) -> None:
        entry_number, entry = self.matches[self.current_page]
        content = str(entry["content"]) or "No content"
        if len(content) > 3900:
            content = f"{content[:3897].rstrip()}..."
        self.clear_items()
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(
                    f"## Search Results for {discord.utils.escape_markdown(self.user.display_name)}\n"
                    f"*Searching for: {discord.utils.escape_markdown(self.query)}*\n"
                    f"*Result {self.current_page + 1}/{len(self.matches)}*"
                ),
                discord.ui.Separator(),
                discord.ui.TextDisplay(
                    f"### Entry {entry_number}\n> {content or 'No content'}"
                ),
                discord.ui.Separator(),
                discord.ui.ActionRow(
                    self._button(None, "start", emoji=self.icons.double_chevron_left),
                    self._button(None, "previous", emoji=self.icons.chevron_left),
                    self._button(None, "next", emoji=self.icons.chevron_right),
                    self._button(None, "end", emoji=self.icons.double_chevron_right),
                ),
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )

    def _button(
        self,
        label: str | None,
        action: str,
        *,
        emoji: str | None = None,
    ) -> discord.ui.Button:
        button = discord.ui.Button(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.success,
            disabled=(
                self.current_page == 0
                if action in {"start", "previous"}
                else self.current_page >= len(self.matches) - 1
            ),
        )

        async def callback(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.ctx.author.id:
                await interaction.response.send_message(
                    "You cannot use these buttons.",
                    ephemeral=True,
                )
                return
            if action == "start":
                self.current_page = 0
            elif action == "previous":
                self.current_page = max(0, self.current_page - 1)
            elif action == "next":
                self.current_page = min(
                    self.current_page + 1,
                    len(self.matches) - 1,
                )
            elif action == "end":
                self.current_page = len(self.matches) - 1
            self.current_page = max(
                0,
                min(self.current_page, len(self.matches) - 1),
            )
            self.refresh()
            await interaction.response.edit_message(view=self)

        button.callback = callback
        return button


class LoreLeaderboardView(discord.ui.LayoutView):
    users_per_page = 10

    def __init__(
        self,
        ctx: commands.Context,
        lore_counts: Sequence[Mapping[str, int]],
    ) -> None:
        super().__init__(timeout=300)
        self.ctx = ctx
        self.lore_counts = list(lore_counts)
        self.icons = get_icons(ctx.bot.user.id)
        self.current_page = 0
        self.refresh()

    @property
    def total_pages(self) -> int:
        return max(
            1,
            (len(self.lore_counts) + self.users_per_page - 1) // self.users_per_page,
        )

    def refresh(self) -> None:
        start = self.current_page * self.users_per_page
        entries = self.lore_counts[start : start + self.users_per_page]
        lines = [
            f"**#{start + offset}** <@{entry['user_id']}> — "
            f"{entry['lore_count']} entries"
            for offset, entry in enumerate(entries, start=1)
        ]
        self.clear_items()
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("## Lore Leaderboard"),
                discord.ui.Separator(),
                discord.ui.TextDisplay("\n".join(lines) or "No entries yet."),
                discord.ui.Separator(),
                discord.ui.ActionRow(
                    self._button(
                        None,
                        "start",
                        emoji=self.icons.double_chevron_left,
                    ),
                    self._button(None, "previous", emoji=self.icons.chevron_left),
                    self._page_button(),
                    self._button(None, "next", emoji=self.icons.chevron_right),
                    self._button(None, "end", emoji=self.icons.double_chevron_right),
                ),
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )

    def _page_button(self) -> discord.ui.Button:
        return discord.ui.Button(
            label=f"Page {self.current_page + 1}/{self.total_pages}",
            style=discord.ButtonStyle.secondary,
            disabled=True,
        )

    def _button(
        self,
        label: str | None,
        action: str,
        *,
        emoji: str | None = None,
    ) -> discord.ui.Button:
        button = discord.ui.Button(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.success,
            disabled=(
                self.current_page == 0
                if action in {"start", "previous"}
                else self.current_page >= self.total_pages - 1
            ),
        )

        async def callback(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.ctx.author.id:
                await interaction.response.send_message(
                    "You cannot use these buttons.",
                    ephemeral=True,
                )
                return
            if action == "start":
                self.current_page = 0
            elif action == "previous":
                self.current_page = max(0, self.current_page - 1)
            elif action == "next":
                self.current_page = min(
                    self.current_page + 1,
                    self.total_pages - 1,
                )
            elif action == "end":
                self.current_page = self.total_pages - 1
            self.current_page = max(
                0,
                min(self.current_page, self.total_pages - 1),
            )
            self.refresh()
            await interaction.response.edit_message(view=self)

        button.callback = callback
        return button


class LoreEntryView(discord.ui.LayoutView):
    def __init__(
        self,
        entry: LoreEntry,
        user: discord.User,
        entry_number: int,
    ) -> None:
        super().__init__()
        self.entry = entry
        self.user = user
        self.entry_number = entry_number
        self.message_url: str | None = None
        self.refresh()

    async def prepare(
        self,
        bot: commands.Bot,
        pool: asyncpg.Pool,
        guild: discord.Guild | None,
    ) -> None:
        self.message_url = await _message_permalink(bot, pool, guild, self.entry)
        self.refresh()

    def refresh(self) -> None:
        content = _entry_text(self.entry, self.message_url)
        if len(content) > 3900:
            content = f"{content[:3897].rstrip()}..."
        self.clear_items()
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(
                    f"## {discord.utils.escape_markdown(self.user.display_name)}'s "
                    f"Lore — Entry {self.entry_number}"
                ),
                discord.ui.Separator(),
                discord.ui.TextDisplay(f"> {content}"),
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )


class OptInPromptView(discord.ui.LayoutView):
    def __init__(
        self,
        user_id: int,
        pool: asyncpg.Pool,
        message: str | None = None,
    ) -> None:
        super().__init__(timeout=300)
        self.user_id = user_id
        self.pool = pool
        items = []
        if message is not None:
            items.extend(
                (
                    discord.ui.TextDisplay(message),
                    discord.ui.Separator(),
                )
            )
        items.extend(
            (
                discord.ui.TextDisplay(
                    "## Opt in to Lore\n"
                    "Opt in to allow your messages to be added to Lore. "
                    "Your existing messages will not be added automatically."
                ),
                discord.ui.Separator(),
                discord.ui.ActionRow(self._button()),
            )
        )
        self.add_item(
            discord.ui.Container(
                *items,
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )

    def _button(self) -> discord.ui.Button:
        button = discord.ui.Button(
            label="Opt in",
            style=discord.ButtonStyle.success,
        )

        async def callback(interaction: discord.Interaction) -> None:
            await opt_in_user(self.pool, self.user_id)
            self.stop()
            await interaction.response.edit_message(
                view=_status_view(
                    "## Opt in to Lore\n"
                    "You are opted in. Your messages may now be added to Lore."
                )
            )

        button.callback = callback
        return button

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.user_id:
            return True
        await interaction.response.send_message(
            "This opt-in prompt is not for you.",
            ephemeral=True,
        )
        return False


class OptOutConfirmationView(discord.ui.LayoutView):
    def __init__(self, user_id: int) -> None:
        super().__init__(timeout=60)
        self.user_id = user_id
        self.value: bool | None = None
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(
                    "## Opt out of Lore\n"
                    "You can opt in again at any time using `/lore opt-in`.\n\n"
                    "Opting out deletes all your existing entries and prevents new "
                    "entries from being added about you. You will also be unable to "
                    "add lore about other users.\n\n"
                    "Do you want to continue?"
                ),
                discord.ui.Separator(),
                discord.ui.ActionRow(
                    self._button("Confirm", True),
                    self._button("Cancel", False),
                ),
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )

    def _button(self, label: str, value: bool) -> discord.ui.Button:
        button = discord.ui.Button(
            label=label,
            style=(
                discord.ButtonStyle.danger if value else discord.ButtonStyle.success
            ),
        )

        async def callback(interaction: discord.Interaction) -> None:
            self.value = value
            self.stop()
            await interaction.response.edit_message(
                view=_status_view(
                    "## Opt out of Lore\n"
                    + (
                        "Processing your request..."
                        if value
                        else "Operation cancelled."
                    )
                )
            )

        button.callback = callback
        return button

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.user_id:
            return True
        await interaction.response.send_message(
            "This confirmation dialog is not for you.",
            ephemeral=True,
        )
        return False


class LoreStatusView(discord.ui.LayoutView):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(text),
                accent_color=DEFAULT_CONTAINER_COLOR,
            )
        )
