from typing import ClassVar


class DISCORD:
    PREFIX = ","
    PREFIXES = (PREFIX, "!", ";")
    PRODUCTION_BOT_ID = 1554957010691428422
    DEV_BOT_ID = 1556469179274625124
    COMMAND_BOT_ID = 974297735559806986
    LORE_DELETION_REVIEWER_ID = 1426711359059394662
    PREFIX_OVERRIDES: ClassVar[dict[int, tuple[str, ...]]] = {DEV_BOT_ID: ("-",)}
    OWNER_IDS = frozenset({LORE_DELETION_REVIEWER_ID, 816725924959354890})


class COGS:
    EXTENSIONS = (
        "bot.extensions.information",
        "bot.extensions.social",
        "bot.extensions.administration",
        "bot.extensions.moderation",
        "bot.extensions.owner",
        "bot.extensions.customs",
        "bot.extensions.utils",
        "bot.extensions.lore",
    )
    SKIP = frozenset()
