from bot.base.imports import commands as discord_commands
from bot.extensions.lore import load


async def setup(bot: discord_commands.Bot) -> None:
    await load.setup(bot)


async def teardown(bot: discord_commands.Bot) -> None:
    await load.teardown(bot)
