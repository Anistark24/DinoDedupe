"""Tests of the command line itself: help texts (more in build step 7)."""

import typer
from typer.testing import CliRunner

from dinodedupe import cli


def all_commands(command=None, path=()):
    """(["config", "set"], command) for every command and sub-command."""
    command = command or typer.main.get_command(cli.app)
    found = [(list(path), command)]
    for name, sub in getattr(command, "commands", {}).items():
        found += all_commands(sub, (*path, name))
    return found


def help_text(*args):
    result = CliRunner().invoke(cli.app, [*args, "--help"], env={"COLUMNS": "80"})
    assert result.exit_code == 0
    return result.output


def test_every_argument_and_option_is_explained():
    missing = [f"{' '.join(path)} {param.name}" for path, command in all_commands()
               for param in command.params if not getattr(param, "help", None)]
    assert missing == []


def test_help_is_complete_and_readable():
    for path, command in all_commands():
        text = help_text(*path)
        assert "<bool>" not in text, path                 # on/off options don't look like they take a value
        for param in command.params:
            assert param.opts[0] in text or param.name in text, (path, param.name)
    commands = help_text().split("Commands:")[1]
    assert "..." not in commands                          # descriptions fit in an 80-column terminal


def test_config_set_lists_every_setting():
    text = help_text("config", "set")
    for name in ["model", "threshold", "image_size", "resize_mode", "device", "batch_size", "extensions"]:
        assert f"  {name} " in text
