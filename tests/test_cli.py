"""Tests of the command line itself: help texts, error messages for wrong input,
and the commands that need no photos (config, model)."""

import sys
from pathlib import Path

import pytest
import typer
from helpers import use_fake_embedder, write_photo
from typer.testing import CliRunner

from dinodedupe import __version__, cli, config, library, models, workflow


def run(*args, input=None):
    result = CliRunner().invoke(cli.app, [str(a) for a in args], input=input)
    return result.exit_code, result.output


@pytest.fixture
def photos(tmp_path, monkeypatch):
    """An unprocessed photo folder: a1+a2 and b1+b2 are duplicates, c is not."""
    use_fake_embedder(monkeypatch)
    root = tmp_path / "Photos"
    root.mkdir()
    for name, vector in {"a1.jpg": [1, 0, 0], "a2.jpg": [0.99, 0.1, 0], "b1.jpg": [0, 1, 0],
                         "b2.jpg": [0.05, 0.99, 0], "c.jpg": [0, 0, 1]}.items():
        write_photo(root, name, vector)
    return root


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


def test_help_has_space_between_options_and_headings():
    text = help_text("process")
    assert "\n\n\nOptions:\n\n\n  -t, --threshold" in text
    assert "[0.0<=x<=1.0]\n\n  --model" in text       # one blank line between options, still aligned
    assert "\n\n  --image-size <int range>       Side length" in text


def test_cli_guide_covers_every_command_option_and_setting():
    guide = (Path(__file__).parents[1] / "CLI_GUIDE.md").read_text(encoding="utf-8")
    for path, command in all_commands():
        if not path or hasattr(command, "commands"):
            continue                                      # the program itself and the config/model groups
        assert f"### {' '.join(path)}" in guide, path      # each command has its own section
        for param in command.params:
            if param.name != "help":
                name = param.opts[0] if param.opts[0].startswith("-") else f"<{param.name}>"
                assert f"`{name}`" in guide, (path, name)
    for name in config.SETTING_NAMES:
        assert f"| `{name}` |" in guide                     # the settings table


def test_config_set_lists_every_setting():
    text = help_text("config", "set")
    for name in ["model", "threshold", "image_size", "resize_mode", "device", "batch_size", "extensions"]:
        assert f"  {name} " in text


# --------------------------------------------------------------------------- basics

def test_output_has_an_empty_line_before_and_after(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["dinodedupe", "--version"])
    with pytest.raises(SystemExit):
        cli.start()
    assert capsys.readouterr().out == f"\ndinodedupe {__version__}\n\n"

    monkeypatch.setattr(sys, "argv", ["dinodedupe", "process", "no_such_folder_xyz"])
    with pytest.raises(SystemExit):
        cli.start()                                       # also after an error
    assert capsys.readouterr().out == "\n\n"            # the error itself goes to stderr


def test_version_and_no_arguments():
    assert run("--version") == (0, f"dinodedupe {__version__}\n")
    code, out = run()
    assert "Usage: dinodedupe" in out and "process" in out       # no command: shows the help


def test_process_prints_summary_and_next_step(photos):
    code, out = run("process", photos)
    assert code == 0
    assert "Found 5 photos (5 new" in out
    assert "2 groups with 4 photos" in out and "1 photos not duplicates" in out
    assert f'Next: dinodedupe review "{photos}"' in out


# --------------------------------------------------------------------------- wrong input

def test_folder_errors(photos, tmp_path):
    code, out = run("process", tmp_path / "missing")
    assert code == 2 and "does not exist" in out
    for command in ["review", "status", "regroup", "apply"]:
        code, out = run(command, photos)                        # exists, but never processed
        assert code == 1 and "has not been processed yet. Run: dinodedupe process" in out, command
    for command in ["review", "apply"]:
        code, out = run(command)                                # no folder given, none processed
        assert code == 1 and "No folders have been processed yet" in out, command


def test_review_of_folder_without_groups(tmp_path, monkeypatch):
    use_fake_embedder(monkeypatch)
    root = tmp_path / "Single"
    root.mkdir()
    write_photo(root, "only.jpg", [1, 0, 0])
    code, out = run("process", root)
    assert "Need at least two embedded photos" in out
    code, out = run("review", root)
    assert code == 1 and "has not been grouped yet" in out


@pytest.mark.parametrize("args, code, message", [
    (["--threshold", "1.5"], 2, "Invalid value for '--threshold'"),
    (["--threshold", "0"], 1, "threshold must be greater than 0"),
    (["--image-size", "300"], 1, "image_size must be a multiple of 14"),
    (["--image-size", "10"], 2, "Invalid value for '--image-size'"),
    (["--model", "huge"], 2, "'huge' is not one of 'small', 'base', 'large'"),
    (["--resize-mode", "stretch"], 2, "Invalid value for '--resize-mode'"),
    (["--device", "gpu"], 2, "Invalid value for '--device'"),
    (["--batch-size", "0"], 2, "Invalid value for '--batch-size'"),
])
def test_bad_option_values(photos, args, code, message):
    assert run("process", photos, *args)[0] == code
    assert message in run("process", photos, *args)[1]
    assert library.find(photos) is None                          # nothing was processed


# --------------------------------------------------------------------------- config and model

def test_config_show_and_set():
    code, out = run("config", "set", "threshold", "0.7")
    assert code == 0 and "threshold = 0.7" in out
    out = run("config", "show")[1]
    assert any(line.split()[:3] == ["threshold", "0.7", "saved"] for line in out.splitlines())
    assert "model" in out and "default" in out
    assert "embedded again" in run("config", "set", "model", "small")[1]
    assert run("config", "set", "threshold", "default")[1].strip() == "threshold = 0.65"

    code, out = run("config", "set", "image_size", "300")
    assert code == 2 and "multiple of 14" in out
    code, out = run("config", "set", "colour", "red")
    assert code == 2 and "Unknown setting 'colour'" in out


def test_saved_setting_is_used_by_process(photos):
    run("config", "set", "threshold", "0.999")                  # stricter than any pair here
    out = run("process", photos)[1]
    assert "Threshold 0.999: 0 groups" in out


def test_model_list_and_remove():
    out = run("model", "list")[1]
    for name in ["small", "base", "large"]:
        assert f"facebook/dinov2-{name}" in out
    assert out.count("not downloaded") == 3                     # a fresh data folder has no models
    assert "<- current setting" in out.splitlines()[2]          # base is the default (line 0: "Models:")
    assert f"Models folder: {models.models_dir()}" in out
    code, out = run("model", "remove", "large")
    assert (code, out.strip()) == (0, "The large model is not downloaded.")


# --------------------------------------------------------------------------- review folder list

def test_review_lists_folders_and_opens_the_chosen_one(photos, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(workflow, "open_review", opened.append)
    run("process", photos)
    code, out = run("review")                                   # only one folder: opened directly
    assert opened == [photos] and "Processed folders" not in out

    other = tmp_path / "Other"
    other.mkdir()
    for name in ["x.jpg", "y.jpg"]:
        write_photo(other, name, [0, 0, 1])
    run("process", other)
    code, out = run("review", input="\n5\n2\n")              # empty and 5 (not on the list): asked again
    assert code == 0
    assert f"1. {photos}  (2 of 2 groups pending)" in out
    assert f"2. {other}  (1 of 1 groups pending)" in out
    assert "Please type a number from 1 to 2" in out
    assert opened == [photos, other]


def test_apply_with_several_folders_asks_which(photos, tmp_path, monkeypatch):
    run("process", photos)
    other = tmp_path / "Other"
    other.mkdir()
    for name in ["x.jpg", "y.jpg"]:
        write_photo(other, name, [0, 0, 1])
    run("process", other)
    code, out = run("apply", input="2\n")
    assert code == 0 and "Which folder" in out and "No photos are marked Remove" in out
