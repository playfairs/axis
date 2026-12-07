from discord import app_commands

from bot.base.imports import commands, discord
from bot.extensions.lore.commands.user_commands._common import (
    database_pool,
    get_lore,
    is_opted_in,
)
from bot.extensions.lore.views import LoreLayoutView, OptInPromptView


@commands.hybrid_group(
    name="lore",
    invoke_without_command=True,
    description="View a user's lorebook.",
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.describe(user="The user whose lorebook to view.")
async def lore(
    ctx: commands.Context,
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
        if user.id == ctx.author.id:
            await ctx.send(
                "You don't have any lore yet. Reply to a message with "
                "`lore add` or use the Add to Lore message action."
            )
        else:
            await ctx.send(
                f"{user.mention} doesn't have any lore yet.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
        return

    view = LoreLayoutView(entries, user, ctx, pool)
    await view.prepare_current_entry()
    await ctx.send(
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )


@lore.command(
    name="view",
    description="View a user's lorebook, or your own if omitted.",
)
@app_commands.describe(user="The user whose lorebook to view.")
async def view_lore(
    ctx: commands.Context,
    user: discord.User | None = None,
) -> None:
    await ctx.invoke(lore, user=user or ctx.author)
