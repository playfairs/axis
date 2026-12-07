from dataclasses import dataclass
from typing import cast

import asyncpg

from bot.base.imports import commands, discord, logger
from bot.extensions.lore.filter import FILTERED
from bot.extensions.lore.importer import make_text_representable


@dataclass(frozen=True)
class LoreSaveResult:
    saved: bool | None
    replaced_unrepresentable_characters: bool = False


def database_pool(bot: commands.Bot) -> asyncpg.Pool:
    pool = getattr(bot, "database_pool", None)
    if pool is None:
        raise RuntimeError("Lore requires the bot's database pool.")
    return cast(asyncpg.Pool, pool)


async def is_opted_in(pool: asyncpg.Pool, user_id: int) -> bool:
    return bool(
        await pool.fetchval(
            "SELECT 1 FROM lore_opt_in WHERE user_id = $1",
            user_id,
        )
    )


async def is_opted_out(pool: asyncpg.Pool, user_id: int) -> bool:
    return bool(
        await pool.fetchval(
            "SELECT 1 FROM lore_opt_out WHERE user_id = $1",
            user_id,
        )
    )


async def opt_in_user(pool: asyncpg.Pool, user_id: int) -> bool:
    async with pool.acquire() as connection, connection.transaction():
        inserted_id = await connection.fetchval(
            """
            INSERT INTO lore_opt_in (user_id)
            VALUES ($1)
            ON CONFLICT (user_id) DO NOTHING
            RETURNING user_id
            """,
            user_id,
        )
        await connection.execute(
            "DELETE FROM lore_opt_out WHERE user_id = $1",
            user_id,
        )
    return inserted_id is not None


async def get_lore(
    pool: asyncpg.Pool,
    user_id: int,
) -> list[asyncpg.Record]:
    return await pool.fetch(
        """
        SELECT
            id,
            content,
            user_id,
            message_created_at,
            guild_id,
            channel_id,
            reply_to_message_id,
            reply_to_user_id,
            reply_to_content
        FROM lore
        WHERE user_id = $1
        ORDER BY id DESC
        """,
        user_id,
    )


async def save_lore(
    pool: asyncpg.Pool,
    message: discord.Message,
    content: str,
) -> LoreSaveResult:
    reply_to_message_id: int | None = None
    reply_to_user_id: int | None = None
    reply_to_content: str | None = None
    reference = message.reference
    if reference is not None and reference.message_id is not None:
        reply_to_message_id = reference.message_id
        replied_message = reference.resolved
        if not isinstance(replied_message, discord.Message):
            try:
                replied_message = await message.channel.fetch_message(
                    reference.message_id
                )
            except discord.NotFound:
                replied_message = None
            except discord.Forbidden:
                logger.info(
                    "Could not read replied-to lore context for message %s.",
                    message.id,
                )
                replied_message = None
            except discord.HTTPException as error:
                logger.warning(
                    "Could not fetch replied-to lore context for message %s (HTTP %s).",
                    message.id,
                    error.status,
                )
                replied_message = None

        if replied_message is not None and await is_opted_in(
            pool, replied_message.author.id
        ):
            reply_to_user_id = replied_message.author.id
            if is_allowed_content(replied_message.content):
                reply_to_content = replied_message.content or None

    guild_id = message.guild.id if message.guild is not None else None
    async with pool.acquire() as connection, connection.transaction():
        consent_ids = [message.author.id]
        if reply_to_user_id is not None:
            consent_ids.append(reply_to_user_id)
        consent_rows = await connection.fetch(
            """
            SELECT user_id
            FROM lore_opt_in
            WHERE user_id = ANY($1::BIGINT[])
            ORDER BY user_id
            FOR KEY SHARE
            """,
            consent_ids,
        )
        consented_user_ids = {row["user_id"] for row in consent_rows}
        if message.author.id not in consented_user_ids:
            return LoreSaveResult(None)
        if reply_to_user_id is not None and reply_to_user_id not in consented_user_ids:
            reply_to_user_id = None
            reply_to_content = None

        server_encoding = await connection.fetchval("SHOW server_encoding")
        if not isinstance(server_encoding, str):
            raise TypeError("Could not determine the database server encoding.")
        original_content = content
        content = make_text_representable(content, server_encoding)
        replaced_unrepresentable_characters = content != original_content
        if reply_to_content is not None:
            original_reply_to_content = reply_to_content
            reply_to_content = make_text_representable(
                reply_to_content,
                server_encoding,
            )
            replaced_unrepresentable_characters |= (
                reply_to_content != original_reply_to_content
            )

        inserted_id = await connection.fetchval(
            """
            INSERT INTO lore (
                id,
                user_id,
                content,
                message_created_at,
                guild_id,
                channel_id,
                reply_to_message_id,
                reply_to_user_id,
                reply_to_content
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            ON CONFLICT (id) DO NOTHING
            RETURNING id
            """,
            message.id,
            message.author.id,
            content,
            message.created_at,
            guild_id,
            message.channel.id,
            reply_to_message_id,
            reply_to_user_id,
            reply_to_content,
        )
        if inserted_id is not None and replaced_unrepresentable_characters:
            logger.warning(
                "Lore message %s contains characters not representable in "
                "database encoding %s; they were replaced with '?'.",
                message.id,
                server_encoding,
            )
    return LoreSaveResult(
        inserted_id is not None,
        replaced_unrepresentable_characters,
    )


async def guild_block_reason(
    pool: asyncpg.Pool,
    message: discord.Message,
) -> str | None:
    if message.guild is None:
        return None

    settings = await pool.fetchrow(
        """
        SELECT enabled, exempt_channel_ids
        FROM lore_guild_settings
        WHERE guild_id = $1
        """,
        message.guild.id,
    )
    if settings is None:
        return None
    if not settings["enabled"]:
        return "Lore is disabled for this server."
    exempt_channel_ids = set(settings["exempt_channel_ids"])
    parent = getattr(message.channel, "parent", None)
    if message.channel.id in exempt_channel_ids or (
        parent is not None and parent.id in exempt_channel_ids
    ):
        return "Lore is disabled in this channel."
    return None


def is_allowed_content(content: str) -> bool:
    return not FILTERED.contains_blacklisted_word(content)
