from importlib import import_module
from pkgutil import walk_packages
from types import ModuleType

from bot.base.imports import app_commands, commands, logger
from bot.extensions.lore.commands.user_commands.add import add_lore_from_message

COMMANDS_PACKAGE = "bot.extensions.lore.commands"
registered_commands: list[str] = []
registered_context_menu: app_commands.ContextMenu | None = None


def _command_modules() -> list[ModuleType]:
    package = import_module(COMMANDS_PACKAGE)
    module_names = sorted(
        module_info.name
        for module_info in walk_packages(
            package.__path__,
            prefix=f"{package.__name__}.",
        )
        if not module_info.ispkg
    )
    return [import_module(module_name) for module_name in module_names]


def _sort_subcommands(command: commands.Command) -> None:
    if not isinstance(command, commands.Group):
        return

    ordered_commands = sorted(
        command.all_commands.items(),
        key=lambda item: (item[1].name, item[0] != item[1].name, item[0]),
    )
    command.all_commands.clear()
    command.all_commands.update(ordered_commands)

    app_command = getattr(command, "app_command", None)
    if isinstance(app_command, app_commands.Group):
        app_command._children = dict(sorted(app_command._children.items()))

    for subcommand in command.commands:
        _sort_subcommands(subcommand)


async def setup(bot: commands.Bot) -> None:
    global registered_context_menu
    for module in _command_modules():
        module_commands = sorted(
            (
                command
                for command in vars(module).values()
                if isinstance(command, commands.Command)
                and command.callback.__module__ == module.__name__
                and command.parent is None
            ),
            key=lambda command: command.name,
        )
        for command in module_commands:
            _sort_subcommands(command)
            bot.add_command(command)
            registered_commands.append(command.name)
            logger.info(f"Loaded command {command.name} from {module.__name__}")

    registered_context_menu = app_commands.ContextMenu(
        name="Add to Lore",
        callback=add_lore_from_message,
        allowed_contexts=app_commands.AppCommandContext(
            guild=True,
            dm_channel=True,
            private_channel=True,
        ),
        allowed_installs=app_commands.AppInstallationType(guild=True, user=True),
    )
    bot.tree.add_command(registered_context_menu)
    logger.info("Loaded Lore message context menu")


async def teardown(bot: commands.Bot) -> None:
    global registered_context_menu
    for command_name in registered_commands:
        bot.remove_command(command_name)
    registered_commands.clear()
    if registered_context_menu is not None:
        bot.tree.remove_command(
            registered_context_menu.name,
            type=registered_context_menu.type,
        )
        registered_context_menu = None
