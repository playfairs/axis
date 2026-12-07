import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from bot.base.imports import discord
from bot.config import DISCORD
from bot.extensions.lore.views import (
    LoreLayoutView,
    LoreLeaderboardView,
    LoreSearchResultsView,
    OptInPromptView,
    _entry_text,
    _reply_context,
)
from data.icons import (
    DEV_ICONS,
    ICONS,
    PRODUCTION_BOT_ID,
    get_icons,
)


class LoreViewTests(unittest.TestCase):
    def test_opt_in_prompt_includes_context_in_component_layout(self) -> None:
        message = "<@123> needs to opt in before their lorebook can be viewed."
        view = OptInPromptView(123, None, message)

        components = view.to_components()
        text_displays = [
            item["content"]
            for item in components[0]["components"]
            if item["type"] == 10
        ]

        self.assertIn(message, text_displays)
        self.assertTrue(any("Opt in to Lore" in text for text in text_displays))

    def test_leaderboard_page_count_is_a_centered_button(self) -> None:
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=123),
            bot=SimpleNamespace(user=SimpleNamespace(id=DISCORD.DEV_BOT_ID)),
        )
        entries = [
            {"user_id": user_id, "lore_count": user_id} for user_id in range(1, 12)
        ]
        view = LoreLeaderboardView(ctx, entries)

        container = view.to_components()[0]
        action_row = next(item for item in container["components"] if item["type"] == 1)
        buttons = action_row["components"]

        self.assertEqual(
            [button.get("emoji", {}).get("name") for button in buttons],
            [
                "double_chevron_left",
                "chevron_left",
                None,
                "chevron_right",
                "double_chevron_right",
            ],
        )
        self.assertEqual(buttons[2]["label"], "Page 1/2")
        self.assertTrue(buttons[2]["disabled"])
        self.assertEqual(
            [button["style"] for button in buttons],
            [
                discord.ButtonStyle.success.value,
                discord.ButtonStyle.success.value,
                discord.ButtonStyle.secondary.value,
                discord.ButtonStyle.success.value,
                discord.ButtonStyle.success.value,
            ],
        )
        self.assertNotIn(
            "Page 1/2",
            container["components"][0]["content"],
        )

    def test_lorebook_search_and_trash_actions_use_custom_emojis(self) -> None:
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=123),
            bot=SimpleNamespace(user=SimpleNamespace(id=DISCORD.DEV_BOT_ID)),
            guild=None,
        )
        user = SimpleNamespace(display_name="Member")
        entry = {
            "id": 456,
            "content": "Lore entry",
            "message_created_at": None,
            "reply_to_message_id": None,
        }
        view = LoreLayoutView([entry], user, ctx, None)

        rows = [
            item for item in view.to_components()[0]["components"] if item["type"] == 1
        ]
        self.assertEqual(
            [button.get("emoji", {}).get("name") for button in rows[0]["components"]],
            [
                "double_chevron_left",
                "chevron_left",
                None,
                "chevron_right",
                "double_chevron_right",
            ],
        )
        self.assertEqual(
            [button.get("emoji", {}).get("name") for button in rows[1]["components"]],
            ["magnifier", "trashbin"],
        )
        self.assertEqual(
            [button["style"] for button in rows[0]["components"]],
            [
                discord.ButtonStyle.success.value,
                discord.ButtonStyle.success.value,
                discord.ButtonStyle.secondary.value,
                discord.ButtonStyle.success.value,
                discord.ButtonStyle.success.value,
            ],
        )
        self.assertEqual(
            [button["style"] for button in rows[1]["components"]],
            [
                discord.ButtonStyle.primary.value,
                discord.ButtonStyle.danger.value,
            ],
        )
        results_view = LoreSearchResultsView(
            ctx,
            [(1, entry)],
            user,
            "entry",
        )
        results_row = next(
            item
            for item in results_view.to_components()[0]["components"]
            if item["type"] == 1
        )
        self.assertEqual(
            [
                button.get("emoji", {}).get("name")
                for button in results_row["components"]
            ],
            [
                "double_chevron_left",
                "chevron_left",
                "chevron_right",
                "double_chevron_right",
            ],
        )
        self.assertTrue(
            all(
                button["style"] == discord.ButtonStyle.success.value
                for button in results_row["components"]
            )
        )

    def test_reply_context_precedes_sent_time_and_lore_content(self) -> None:
        entry = {
            "id": 456,
            "content": "Lore entry",
            "message_created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "reply_to_message_id": 123,
            "reply_to_content": "Replied message",
        }

        expected_context = "> -# (replied to) Replied message\n> Lore entry"
        expected_body = "**Sent:** <t:1767225600:F> (<t:1767225600:R>)"
        self.assertEqual(_reply_context(entry), expected_context)
        self.assertEqual(_entry_text(entry), expected_body)

        ctx = SimpleNamespace(
            author=SimpleNamespace(id=123),
            bot=SimpleNamespace(user=SimpleNamespace(id=DISCORD.DEV_BOT_ID)),
            guild=None,
        )
        view = LoreLayoutView(
            [entry],
            SimpleNamespace(display_name="Member"),
            ctx,
            None,
        )
        container = view.children[0]
        reply_index = next(
            index
            for index, item in enumerate(container.children)
            if isinstance(item, discord.ui.TextDisplay)
            and "Replied message" in item.content
        )
        self.assertEqual(container.children[reply_index].content, expected_context)
        self.assertIsInstance(
            container.children[reply_index + 1],
            discord.ui.Separator,
        )
        self.assertEqual(
            container.children[reply_index + 2].content,
            expected_body,
        )

    def test_search_result_shows_lore_content_without_timestamp(self) -> None:
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=123),
            bot=SimpleNamespace(user=SimpleNamespace(id=DISCORD.DEV_BOT_ID)),
            guild=None,
        )
        entry = {
            "id": 789,
            "content": "The actual lore entry",
            "message_created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "reply_to_message_id": 456,
            "reply_to_content": "The message it replied to",
        }
        view = LoreSearchResultsView(
            ctx,
            [(42, entry)],
            SimpleNamespace(display_name="Member"),
            "actual",
        )

        entry_display = next(
            component["content"]
            for component in view.to_components()[0]["components"]
            if component["type"] == 10 and component["content"].startswith("### Entry")
        )

        self.assertEqual(entry_display, "### Entry 42\n> The actual lore entry")
        self.assertNotIn("<t:", entry_display)

    def test_production_context_uses_production_icons(self) -> None:
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=123),
            bot=SimpleNamespace(user=SimpleNamespace(id=PRODUCTION_BOT_ID)),
        )
        view = LoreLeaderboardView(
            ctx,
            [{"user_id": 123, "lore_count": 1}],
        )

        action_row = next(
            item for item in view.to_components()[0]["components"] if item["type"] == 1
        )
        self.assertEqual(
            [button.get("emoji", {}).get("id") for button in action_row["components"]],
            [
                1579511636538949682,
                1579511633297014944,
                None,
                1579511634764763248,
                1579511639018049656,
            ],
        )

    def test_icon_selector_returns_each_bots_configured_class(self) -> None:
        self.assertIs(get_icons(DISCORD.DEV_BOT_ID), DEV_ICONS)
        self.assertIs(get_icons(PRODUCTION_BOT_ID), ICONS)
        with self.assertRaises(ValueError):
            get_icons(1)


if __name__ == "__main__":
    unittest.main()
