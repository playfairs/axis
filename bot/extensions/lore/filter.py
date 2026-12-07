import re
from typing import ClassVar


class FILTERED:
    Blacklisted_Words: ClassVar[list[str]] = [
        "rape",
        "nig",
        "nigerians",
        "nigga",
        "niggga",
        "nigggaa",
        "niggard",
        "niggarded",
        "niggarding",
        "niggardise",
        "niggardised",
        "niggardising",
        "niggardize",
        "niggardized",
        "niggardizing",
        "niggardly",
        "niggardliness",
        "niggardling",
        "niggardness",
        "niggards",
        "nigged",
        "nigger",
        "niggerdom",
        "niggered",
        "niggerfish",
        "niggerfishes",
        "niggergoose",
        "niggerhead",
        "niggery",
        "niggerish",
        "niggerism",
        "niggerling",
        "niggers",
        "niggertoe",
        "niggerweed",
        "nigget",
        "nigging",
        "niggle",
        "niggled",
        "niggler",
        "nigglers",
        "niggles",
        "niggly",
        "niggling",
        "nigglingly",
        "nigglings",
        "niggot",
        "niggra",
        "niggun",
        "nigh",
        "nighed",
        "nigher",
        "nighers",
        "nighing",
        "fagged",
        "fagger",
        "faggery",
        "faggy",
        "fagging",
        "faggingly",
        "faggot",
        "faggoted",
        "faggoty",
        "faggoting",
        "faggotry",
        "faggots",
        "fagin",
        "fagine",
        "fagins",
        "fagopyrism",
        "fagopyrismus",
        "fagopyrum",
        "fagot",
        "fagoted",
        "fagoter",
        "fagoters",
        "fagoty",
        "fagoting",
        "fagotings",
        "fagots",
        "fagott",
        "fagotte",
        "fagottino",
        "fagottist",
        "fagotto",
        "fags",
        "fagoted",
        "fagoter",
        "fagoters",
        "fagoty",
        "fagoting",
        "fagotings",
        "fagottone",
        "fagus",
        "@everyone",
        "@here",
        "bad word",
        "badword",
    ]

    Whitelisted_Words: ClassVar[list[str]] = [
        "night",
        "knight",
    ]

    MENTION_REGEX = re.compile(
        r"<@!?(\d+)>|<@&(\d+)>|@everyone|@here",
        re.IGNORECASE,
    )

    @classmethod
    def contains_blacklisted_word(cls, text: str) -> bool:
        normalized = text.casefold()
        whitelist = {word.casefold() for word in cls.Whitelisted_Words}
        return any(
            word.casefold() not in whitelist
            and re.search(
                rf"(?<!\w){re.escape(word.casefold())}(?!\w)",
                normalized,
            )
            is not None
            for word in cls.Blacklisted_Words
        )

    @classmethod
    def sanitize_mentions(cls, text: str) -> str:
        return cls.MENTION_REGEX.sub("[mention]", text)
