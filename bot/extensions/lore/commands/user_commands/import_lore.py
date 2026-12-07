import asyncio

import asyncpg
from discord import app_commands

from bot.base.imports import commands, discord, logger
from bot.errors.handlers.owner_only import application_owner_check
from bot.extensions.lore.commands.user_commands._common import database_pool
from bot.extensions.lore.commands.user_commands.lore import lore
from bot.extensions.lore.importer import (
    LoreBackupError,
    LoreImportConflictError,
    LoreImportInProgressError,
    LoreImportSchemaError,
    import_lore_backup,
)

MAX_BACKUP_BYTES = 5 * 1024 * 1024
IMPORT_LOCK = asyncio.Lock()


@lore.command(
    name="import",
    description="Import a legacy Lore SQL backup (bot owner only).",
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.describe(backup="The .sql Lore backup to import.")
@app_commands.check(application_owner_check)
@commands.is_owner()
async def import_lore(
    ctx: commands.Context,
    backup: discord.Attachment | None = None,
) -> None:
    if IMPORT_LOCK.locked():
        await ctx.send(
            "Another Lore import is already in progress. Try again when it finishes."
        )
        return

    async with IMPORT_LOCK:
        if backup is None:
            attachments = getattr(ctx.message, "attachments", ())
            if len(attachments) != 1:
                await ctx.send("Attach exactly one `.sql` Lore backup.")
                return
            backup = attachments[0]

        if not backup.filename.casefold().endswith(".sql"):
            await ctx.send("Unsupported file type. Upload a `.sql` backup.")
            return
        if backup.size > MAX_BACKUP_BYTES:
            await ctx.send("The SQL backup exceeds the 5 MiB size limit.")
            return

        await ctx.defer(ephemeral=True)
        try:
            source_bytes = await backup.read()
        except (discord.HTTPException, OSError, TimeoutError):
            await ctx.send("Could not read the uploaded backup. Please try again.")
            return
        if len(source_bytes) > MAX_BACKUP_BYTES:
            await ctx.send("The uploaded backup exceeds the 5 MiB size limit.")
            return
        try:
            source = source_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            await ctx.send("The SQL backup must be valid UTF-8 text.")
            return

        try:
            summary = await import_lore_backup(database_pool(ctx.bot), source)
        except LoreBackupError as error:
            await ctx.send(
                f"Could not parse the Lore backup: {error}",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        except (LoreImportConflictError, LoreImportInProgressError) as error:
            await ctx.send(
                str(error),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        except LoreImportSchemaError as error:
            await ctx.send(
                str(error),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError) as error:
            logger.error(
                "Lore import failed and the transaction was rolled back (%s, SQLSTATE %s).",
                type(error).__name__,
                getattr(error, "sqlstate", None),
            )
            await ctx.send(
                "The database import failed. The transaction was rolled back; "
                "no records were partially imported.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        await ctx.send(
            "## Lore Import Completed\n"
            f"- Records detected: {summary.records_detected:,}\n"
            f"- Successfully imported: {summary.imported:,}\n"
            f"- Skipped duplicates: {summary.skipped_duplicates:,}\n"
            f"- Records requiring defaults: "
            f"{summary.records_requiring_defaults:,}\n"
            f"- Untranslatable records ({summary.server_encoding}): "
            f"{summary.untranslatable_records:,}\n"
            f"- Failed records: {summary.failed_records:,}",
            allowed_mentions=discord.AllowedMentions.none(),
        )
