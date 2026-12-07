from bot.config import DISCORD

PRODUCTION_BOT_ID = 1554957010691428422


class ICONS:
    upright = "<:upright:1579511645946912890>"
    trashbin = "<:trashbin:1579511643598229574>"
    maximize = "<:maximize:1579511642033754163>"
    magnifier = "<:magnifier:1579511640603361462>"
    double_chevron_right = "<:double_chevron_right:1579511639018049656>"
    double_chevron_left = "<:double_chevron_left:1579511636538949682>"
    chevron_right = "<:chevron_right:1579511634764763248>"
    chevron_left = "<:chevron_left:1579511633297014944>"


class DEV_ICONS:
    upright = "<:upright:1579510118230528130>"
    trashbin = "<:trashbin:1579510116254883985>"
    maximize = "<:maximize:1579510110655348927>"
    magnifier = "<:magnifier:1579510107883049091>"
    double_chevron_right = "<:double_chevron_right:1579510106318708827>"
    double_chevron_left = "<:double_chevron_left:1579510104649109514>"
    chevron_right = "<:chevron_right:1579510102870724618>"
    chevron_left = "<:chevron_left:1579510101398519982>"


def get_icons(bot_user_id: int) -> type[ICONS] | type[DEV_ICONS]:
    if bot_user_id == DISCORD.DEV_BOT_ID:
        return DEV_ICONS
    if bot_user_id == PRODUCTION_BOT_ID:
        return ICONS
    raise ValueError(f"No icon set is configured for bot user ID {bot_user_id}.")
