import unittest
from types import SimpleNamespace

from bot.base.imports import discord
from bot.config import DISCORD
from bot.extensions.lore.views import LoreDeletionApprovalView, LoreLayoutView


class FakeMessage:
    def __init__(self) -> None:
        self.edited_view = None
        self.allowed_mentions = None

    async def edit(self, *, view, allowed_mentions) -> None:
        self.edited_view = view
        self.allowed_mentions = allowed_mentions


class FakeReviewer:
    def __init__(self) -> None:
        self.message = FakeMessage()
        self.sent_view = None

    async def send(self, *, view):
        self.sent_view = view
        return self.message


class FakeResponse:
    def __init__(self) -> None:
        self.sent_message = None

    async def send_message(self, content=None, **kwargs) -> None:
        self.sent_message = (content, kwargs)


class LoreDeletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_request_targets_reviewer_and_expires_after_24_hours(self) -> None:
        reviewer = FakeReviewer()
        looked_up_ids = []
        bot = SimpleNamespace(
            user=SimpleNamespace(id=DISCORD.PRODUCTION_BOT_ID),
            get_user=lambda user_id: looked_up_ids.append(user_id) or reviewer,
        )
        ctx = SimpleNamespace(
            bot=bot,
            author=SimpleNamespace(id=123),
            guild=None,
        )
        entry = {
            "id": 456,
            "user_id": 123,
            "content": "Lore entry",
            "message_created_at": None,
            "reply_to_message_id": None,
        }
        lore_view = LoreLayoutView(
            [entry], SimpleNamespace(display_name="Member"), ctx, None
        )
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=123),
            response=FakeResponse(),
        )

        await lore_view._request_deletion(interaction)

        self.assertEqual(looked_up_ids, [DISCORD.LORE_DELETION_REVIEWER_ID])
        request_view = reviewer.sent_view
        self.assertIsInstance(request_view, LoreDeletionApprovalView)
        self.assertEqual(request_view.timeout, 86400)
        self.assertIs(request_view.message, reviewer.message)

        await request_view.on_timeout()

        self.assertTrue(
            any(
                "expired after 24 hours" in item["content"]
                for item in reviewer.message.edited_view.to_components()[0][
                    "components"
                ]
                if item["type"] == 10
            )
        )
        self.assertFalse(
            any(
                item["type"] == 1
                for item in reviewer.message.edited_view.to_components()[0][
                    "components"
                ]
            )
        )

    async def test_only_configured_reviewer_can_review_request(self) -> None:
        view = LoreDeletionApprovalView(
            entry_id=456,
            entry_owner_id=123,
            content="Lore entry",
            requester=SimpleNamespace(id=123),
        )
        buttons = next(
            item for item in view.to_components()[0]["components"] if item["type"] == 1
        )["components"]
        self.assertEqual(
            [button["style"] for button in buttons],
            [
                discord.ButtonStyle.success.value,
                discord.ButtonStyle.danger.value,
            ],
        )

        response = FakeResponse()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=1),
            response=response,
        )

        self.assertFalse(await view.interaction_check(interaction))
        self.assertIn("configured Lore deletion reviewer", response.sent_message[0])


if __name__ == "__main__":
    unittest.main()
