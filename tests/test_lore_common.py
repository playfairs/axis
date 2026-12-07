import unittest
from datetime import UTC, datetime
from types import SimpleNamespace

from bot.extensions.lore.commands.user_commands._common import save_lore


class _AsyncContext:
    def __init__(self, value: object) -> None:
        self.value = value

    async def __aenter__(self) -> object:
        return self.value

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        return None


class _Connection:
    def __init__(self) -> None:
        self.insert_arguments: tuple[object, ...] | None = None

    def transaction(self) -> _AsyncContext:
        return _AsyncContext(None)

    async def fetch(self, query: str, *args: object) -> list[dict[str, int]]:
        return [{"user_id": 123}]

    async def fetchval(self, query: str, *args: object) -> int | str | None:
        if query == "SHOW server_encoding":
            return "LATIN1"
        self.insert_arguments = args
        return 456


class _Pool:
    def __init__(self, connection: _Connection) -> None:
        self.connection = connection

    def acquire(self) -> _AsyncContext:
        return _AsyncContext(self.connection)


class LoreSaveTests(unittest.IsolatedAsyncioTestCase):
    async def test_unrepresentable_message_text_is_replaced_before_insert(self) -> None:
        connection = _Connection()
        message = SimpleNamespace(
            id=456,
            author=SimpleNamespace(id=123),
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            guild=None,
            channel=SimpleNamespace(id=789),
            reference=None,
        )

        result = await save_lore(_Pool(connection), message, "I cried 😭")

        self.assertTrue(result.saved)
        self.assertTrue(result.replaced_unrepresentable_characters)
        self.assertIsNotNone(connection.insert_arguments)
        self.assertEqual(connection.insert_arguments[2], "I cried ?")


if __name__ == "__main__":
    unittest.main()
