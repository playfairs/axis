import random

from discord import app_commands

from bot.base.imports import commands, discord
from bot.extensions.lore.commands.user_commands._common import (
    database_pool,
    get_lore,
    is_opted_in,
)
from bot.extensions.lore.commands.user_commands.lore import lore
from bot.extensions.lore.views import LoreEntryView, OptInPromptView


@lore.command(
    name="remove",
    description="Remove a lore entry by its position in a user's lorebook.",
)
@commands.is_owner()
@app_commands.describe(
    entry_number="The entry number to remove.",
    user="The user whose lore entry to remove.",
)
async def remove_lore(
    ctx: commands.Context,
    entry_number: int,
    user: discord.User | None = None,
) -> None:
    user = user or ctx.author
    entries = await get_lore(database_pool(ctx.bot), user.id)
    if entry_number < 1 or entry_number > len(entries):
        await ctx.send(f"Choose an entry number between 1 and {len(entries)}.")
        return
    await database_pool(ctx.bot).execute(
        "DELETE FROM lore WHERE id = $1",
        entries[entry_number - 1]["id"],
    )
    await ctx.send(f"Removed entry {entry_number} from {user.mention}'s lorebook.")


@lore.command(name="reset", description="Remove all entries from a user's lorebook.")
@commands.is_owner()
async def reset_lore(
    ctx: commands.Context,
    user: discord.User | None = None,
) -> None:
    user = user or ctx.author
    await database_pool(ctx.bot).execute(
        "DELETE FROM lore WHERE user_id = $1",
        user.id,
    )
    await ctx.send(f"Reset {user.mention}'s lorebook.")


@lore.command(name="show", description="Show a specific lore entry.")
@app_commands.describe(
    entry_number="The entry number to show.",
    user="The user whose lorebook to search.",
)
async def show_lore(
    ctx: commands.Context,
    entry_number: int,
    user: discord.User | None = None,
) -> None:
    user = user or ctx.author
    pool = database_pool(ctx.bot)
    if not await is_opted_in(pool, user.id):
        await ctx.send(
            view=OptInPromptView(
                user.id,
                pool,
                f"{user.mention} needs to opt in before their lorebook can be viewed.",
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    entries = await get_lore(pool, user.id)
    if not entries:
        await ctx.send(f"{user.mention} doesn't have any lore entries yet.")
        return
    if entry_number < 1 or entry_number > len(entries):
        entry_number = random.randint(1, len(entries))
        await ctx.send("Invalid entry number; showing a random entry instead.")

    view = LoreEntryView(entries[entry_number - 1], user, entry_number)
    await view.prepare(ctx.bot, pool, ctx.guild)
    await ctx.send(
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
