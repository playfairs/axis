from discord import app_commands

from bot.base.imports import commands, discord
from bot.extensions.lore.commands.user_commands._common import (
    database_pool,
    get_lore,
    is_opted_in,
)
from bot.extensions.lore.commands.user_commands.lore import lore
from bot.extensions.lore.views import (
    LoreLeaderboardView,
    LoreSearchResultsView,
    OptInPromptView,
)


@lore.command(
    name="leaderboard",
    aliases=["lb", "top"],
    description="Show users with the most lore entries.",
)
async def lore_leaderboard(ctx: commands.Context) -> None:
    rows = await database_pool(ctx.bot).fetch(
        """
        SELECT l.user_id, COUNT(*) AS lore_count
        FROM lore AS l
        JOIN lore_opt_in AS opted_in ON opted_in.user_id = l.user_id
        GROUP BY l.user_id
        ORDER BY lore_count DESC, l.user_id
        """
    )
    if not rows:
        await ctx.send("No lore entries found.")
        return
    await ctx.send(
        view=LoreLeaderboardView(ctx, [dict(row) for row in rows]),
        allowed_mentions=discord.AllowedMentions.none(),
    )


@lore.command(name="search", description="Search a user's lore entries.")
@app_commands.describe(
    query="The text to search for.",
    user="The user whose lorebook to search.",
)
async def search_lore(
    ctx: commands.Context,
    *,
    query: str | None = None,
    user: discord.User | None = None,
) -> None:
    if not query or not query.strip():
        await ctx.send("Provide text to search for.")
        return
    user = user or ctx.author
    query = query.strip()
    pool = database_pool(ctx.bot)
    if not await is_opted_in(pool, user.id):
        await ctx.send(
            view=OptInPromptView(
                user.id,
                pool,
                f"{user.mention} needs to opt in before their lorebook can be searched.",
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    entries = await get_lore(pool, user.id)
    matches = [
        (number, entry)
        for number, entry in enumerate(entries, start=1)
        if query.casefold() in entry["content"].casefold()
    ]
    if not matches:
        await ctx.send(
            f"No lore entries found containing '{query}' for {user.display_name}."
        )
        return
    view = LoreSearchResultsView(ctx, matches, user, query)
    await ctx.send(
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
