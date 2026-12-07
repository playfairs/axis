from discord import app_commands

from bot.base.imports import commands, discord
from bot.extensions.lore.commands.user_commands._common import (
    database_pool,
    is_opted_in,
    is_opted_out,
    opt_in_user,
)
from bot.extensions.lore.commands.user_commands.lore import lore
from bot.extensions.lore.views import (
    LoreStatusView,
    OptOutConfirmationView,
)


@lore.command(
    name="opt-out",
    aliases=["optout"],
    description="Delete your entries and opt out of lore.",
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def opt_out(ctx: commands.Context) -> None:
    user = ctx.author
    pool = database_pool(ctx.bot)
    if await is_opted_out(pool, user.id):
        await ctx.send("You're already opted out of lore.")
        return

    has_lore = await pool.fetchval(
        "SELECT 1 FROM lore WHERE user_id = $1 LIMIT 1",
        user.id,
    )
    confirmation: discord.Message | None = None
    if has_lore:
        view = OptOutConfirmationView(user.id)
        confirmation = await ctx.send(
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        await view.wait()
        if view.value is None:
            await confirmation.edit(
                view=LoreStatusView(
                    "## Opt out of Lore\nTimed out. Operation cancelled."
                )
            )
            return
        if not view.value:
            await confirmation.edit(
                view=LoreStatusView("## Opt out of Lore\nOperation cancelled.")
            )
            return

    async with pool.acquire() as connection, connection.transaction():
        await connection.execute(
            "DELETE FROM lore_opt_in WHERE user_id = $1",
            user.id,
        )
        await connection.execute(
            "DELETE FROM lore WHERE user_id = $1",
            user.id,
        )
        await connection.execute(
            """
            UPDATE lore
            SET reply_to_user_id = NULL, reply_to_content = NULL
            WHERE reply_to_user_id = $1
            """,
            user.id,
        )
        await connection.execute(
            """
            INSERT INTO lore_opt_out (user_id)
            VALUES ($1)
            ON CONFLICT (user_id) DO NOTHING
            """,
            user.id,
        )

    if confirmation is not None:
        await confirmation.edit(
            view=LoreStatusView(
                "## Opt out of Lore\nYou opted out. Your existing entries were removed."
            )
        )
    else:
        await ctx.send("You have opted out of lore.")


@lore.command(
    name="opt-in",
    aliases=["optin"],
    description="Opt in to Lore so your messages can be added.",
)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
@app_commands.allowed_installs(guilds=True, users=True)
async def opt_in_command(ctx: commands.Context) -> None:
    user = ctx.author
    pool = database_pool(ctx.bot)
    if await is_opted_in(pool, user.id) and not await is_opted_out(
        pool,
        user.id,
    ):
        await ctx.send("You are already opted in to Lore.")
        return
    await opt_in_user(pool, user.id)
    await ctx.send("You are now opted in to Lore.")
