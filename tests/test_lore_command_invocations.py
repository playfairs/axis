import unittest

from bot.extensions.lore.commands.user_commands.add import (
    add_group,
    add_group_lore,
    addlore,
    al,
)


class LoreAddInvocationTests(unittest.TestCase):
    def test_shortcuts_are_separate_commands_not_metadata_aliases(self) -> None:
        self.assertEqual(addlore.name, "addlore")
        self.assertEqual(addlore.aliases, [])
        self.assertEqual(al.name, "al")
        self.assertEqual(al.aliases, [])

    def test_add_lore_is_a_subcommand_invocation(self) -> None:
        self.assertEqual(add_group.name, "add")
        self.assertEqual(add_group_lore.name, "lore")
        self.assertIs(add_group.all_commands["lore"], add_group_lore)


if __name__ == "__main__":
    unittest.main()
