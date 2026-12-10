import unittest
from unittest.mock import AsyncMock, patch

from bot.base.database import initialize_database


class _AsyncContext:
    def __init__(self, value: object) -> None:
        self.value = value

    async def __aenter__(self) -> object:
        return self.value

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        return None


class _Connection:
    def __init__(self, server_encoding: str) -> None:
        self.server_encoding = server_encoding
        self.execute = AsyncMock()

    async def fetchval(self, query: str) -> str:
        return self.server_encoding


class _Pool:
    def __init__(self, connection: _Connection) -> None:
        self.connection = connection
        self.close = AsyncMock()

    def acquire(self) -> _AsyncContext:
        return _AsyncContext(self.connection)


class DatabaseInitializationTests(unittest.IsolatedAsyncioTestCase):
    async def test_initialization_requires_utf8_and_sets_client_encoding(self) -> None:
        connection = _Connection("UTF8")
        pool = _Pool(connection)
        with (
            patch("bot.base.database.SCHEMA_PATH") as schema_path,
            patch(
                "bot.base.database.asyncpg.create_pool",
                new_callable=AsyncMock,
            ) as create_pool,
        ):
            schema_path.read_text.return_value = "CREATE TABLE test (id BIGINT);"
            create_pool.return_value = pool

            initialized_pool = await initialize_database("postgresql://test")

        self.assertIs(initialized_pool, pool)
        create_pool.assert_awaited_once_with(
            "postgresql://test",
            min_size=1,
            max_size=5,
            server_settings={"client_encoding": "UTF8"},
        )
        connection.execute.assert_awaited_once_with(
            "CREATE TABLE test (id BIGINT);"
        )
        pool.close.assert_not_awaited()

    async def test_initialization_rejects_non_utf8_database(self) -> None:
        connection = _Connection("LATIN1")
        pool = _Pool(connection)
        with (
            patch("bot.base.database.SCHEMA_PATH") as schema_path,
            patch(
                "bot.base.database.asyncpg.create_pool",
                new_callable=AsyncMock,
            ) as create_pool,
        ):
            schema_path.read_text.return_value = ""
            create_pool.return_value = pool

            with self.assertRaisesRegex(RuntimeError, "requires a UTF-8"):
                await initialize_database("postgresql://test")

        connection.execute.assert_not_awaited()
        pool.close.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
