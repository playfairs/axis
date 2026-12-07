import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.base.imports import commands, discord
from bot.core.client.commands import (
    CommandsView,
    _all_visible_commands,
    _resolve_group,
    _walk_visible,
    commands_command,
)
from data.icons import PRODUCTION_BOT_ID


def _make_bot() -> commands.Bot:
    bot = commands.Bot(
        command_prefix=",",
        intents=discord.Intents.none(),
        help_command=None,
        owner_ids={1},
    )

    @commands.group(name="lore", aliases=["l"])
    async def lore(ctx: commands.Context) -> None:
        pass

    @lore.command()
    async def add(ctx: commands.Context) -> None:
        pass

    @lore.group(name="settings")
    async def settings(ctx: commands.Context) -> None:
        pass

    @settings.command(name="channel")
    async def settings_channel(ctx: commands.Context) -> None:
        pass

    @lore.command(hidden=True)
    async def hidden(ctx: commands.Context) -> None:
        pass

    @commands.command()
    async def ping(ctx: commands.Context) -> None:
        pass

    bot.add_command(lore)
    bot.add_command(ping)
    return bot


class CoreCommandsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bot = _make_bot()

    def test_all_commands_include_groups_and_subcommands(self) -> None:
        listed = _all_visible_commands(
            self.bot,
            include_owner_commands=False,
        )

        self.assertEqual(
            [command.qualified_name for command in listed],
            [
                "lore",
                "lore add",
                "lore settings",
                "lore settings channel",
                "ping",
            ],
        )
        self.assertEqual(
            sum(isinstance(command, commands.Group) for command in listed),
            2,
        )
        self.assertEqual(sum(command.parent is not None for command in listed), 3)

    def test_group_lookup_accepts_alias_and_nested_path(self) -> None:
        group = _resolve_group(
            self.bot,
            "l settings",
            include_owner_commands=False,
        )

        self.assertIsNotNone(group)
        assert group is not None
        self.assertEqual(group.qualified_name, "lore settings")
        listed = list(_walk_visible(group, include_owner_commands=False))
        self.assertEqual(
            [command.qualified_name for command in listed],
            ["lore settings", "lore settings channel"],
        )

    def test_commands_view_renders_counts_and_single_line_listing(self) -> None:
        view = CommandsView(
            "All Commands",
            ["lore", "lore add"],
            command_count=2,
            group_count=1,
            subcommand_count=1,
        )
        container = view.children[0]
        self.assertIsInstance(container, discord.ui.Container)
        title_and_counts, _, listing = container.children

        self.assertIn("## All Commands", title_and_counts.content)
        self.assertIn("**Total commands:** 2", title_and_counts.content)
        self.assertEqual(listing.content, "`lore`, `lore add`")

    def test_long_listing_paginates_within_container_text_limit(self) -> None:
        command_names = [f"command-{index}-{'x' * 70}" for index in range(100)]
        view = CommandsView(
            "All Commands",
            command_names,
            command_count=len(command_names),
            group_count=0,
            subcommand_count=0,
            bot_user_id=PRODUCTION_BOT_ID,
        )
        container = view.children[0]
        title_and_counts, _, listing, _, controls = container.children
        previous, indicator, next_button = controls.children

        self.assertGreater(len(view.pages), 1)
        self.assertLessEqual(
            len(title_and_counts.content) + len(listing.content) + len(indicator.label),
            3800,
        )
        self.assertEqual(indicator.style, discord.ButtonStyle.secondary)
        self.assertEqual(str(next_button.emoji), "<:chevron_right:1579511634764763248>")
        self.assertEqual(
            ", ".join(view.pages),
            ", ".join(f"`{name}`" for name in command_names),
        )


class CoreCommandsInvocationTests(unittest.IsolatedAsyncioTestCase):
    async def test_standalone_command_reports_that_it_has_no_subcommands(self) -> None:
        ctx = SimpleNamespace(
            bot=_make_bot(),
            author=SimpleNamespace(id=2),
            send=AsyncMock(),
        )

        await commands_command.callback(ctx, group_name="ping")

        self.assertEqual(
            ctx.send.await_args.args[0],
            "ping is a standalone command, and doesn't have subcommands",
        )

    async def test_group_invocation_sends_its_commands_in_a_container(self) -> None:
        bot = _make_bot()
        ctx = SimpleNamespace(
            bot=bot,
            author=SimpleNamespace(id=2),
            send=AsyncMock(),
        )

        await commands_command.callback(ctx, group_name="lore")

        view = ctx.send.await_args.kwargs["view"]
        container = view.children[0]
        title_and_counts, _, listing = container.children
        self.assertIn("## Commands in lore", title_and_counts.content)
        self.assertIn("**Total commands:** 3", title_and_counts.content)
        self.assertIn("**Command groups:** 1", title_and_counts.content)
        self.assertIn("**Subcommands:** 3", title_and_counts.content)
        self.assertEqual(
            listing.content,
            "`lore add`, `lore settings`, `lore settings channel`",
        )

    async def test_pagination_button_changes_the_listed_page(self) -> None:
        view = CommandsView(
            "All Commands",
            [f"command-{index}-{'x' * 70}" for index in range(100)],
            command_count=100,
            group_count=0,
            subcommand_count=0,
            bot_user_id=PRODUCTION_BOT_ID,
        )
        interaction = SimpleNamespace(
            response=SimpleNamespace(
                edit_message=AsyncMock(),
                defer=AsyncMock(),
            )
        )

        await view.next_button.callback(interaction)

        self.assertEqual(view.page, 1)
        self.assertEqual(view.page_indicator.label, f"Page 2/{len(view.pages)}")
        self.assertFalse(view.previous_button.disabled)
        self.assertEqual(
            view.listing.content,
            view.pages[1],
        )
        interaction.response.edit_message.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
