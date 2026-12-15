"""
A data file saved by a newer PyTM must be refused, and left as it is, by
every command: an older version would otherwise misread it, or save over it.
"""

import json

import pytest
from click.testing import CliRunner

from PyTM import settings
from PyTM.cli import cli
from PyTM.commands import common
from PyTM.core import data_handler

NEWER_DATA = {
    "version": 2,
    "next_entry": 1,
    "projects": {"website": {"status": "running", "tasks": {}}},
    "invoices": {},
}

COMMANDS = [
    ["start", "design", "-p", "website"],
    ["stop"],
    ["status"],
    ["today"],
    ["week"],
    ["summary"],
    ["show"],
    ["project", "list"],
    ["project", "start", "website"],
    ["project", "remove", "website", "--yes"],
    ["task", "start", "design"],
    ["task", "edit", "design", "1", "--yes"],
    ["invoice", "auto", "website", "--non-interactive", "--hourly-rate", "10"],
    ["invoice", "mark", "website", "--yes"],
    ["invoice", "undo", "website", "--yes"],
    ["config", "user", "--name", "Me", "--non-interactive"],
    ["config", "show"],
    ["hook", "link", "website", "--path", "."],
    ["hook", "unlink", "--path", "."],
    ["hook", "list"],
    ["hook", "resolve", "--apply", "--path", "."],
    ["backup", "enable"],
    ["backup", "status"],
]


@pytest.fixture()
def newer_store(pytm_home):
    pytm_home.mkdir()
    data_path = pytm_home / "data.json"
    state_path = pytm_home / "state.json"
    data_path.write_text(json.dumps(NEWER_DATA))
    state_path.write_text(
        json.dumps({settings.CURRENT_PROJECT: "website", settings.CURRENT_TASK: ""})
    )
    return data_path, state_path


@pytest.mark.parametrize("args", COMMANDS, ids=" ".join)
def test_every_command_refuses_newer_data_and_changes_nothing(newer_store, args):
    data_path, state_path = newer_store
    before = data_path.read_bytes(), state_path.read_bytes()

    result = CliRunner().invoke(cli, args)

    assert result.exit_code == 1, result.output
    assert "newer version of PyTM (data format 2)" in result.output
    assert "uv tool upgrade python-pytm" in result.output
    assert "Traceback" not in result.output
    assert (data_path.read_bytes(), state_path.read_bytes()) == before
    assert not (newer_store[0].parent / ".git").exists()


def test_version_and_help_still_work_with_newer_data(newer_store):
    runner = CliRunner()
    assert runner.invoke(cli, ["--version"]).exit_code == 0
    assert runner.invoke(cli, ["--help"]).exit_code == 0


def test_completion_offers_nothing_for_newer_data(newer_store):
    assert common.complete_project(None, None, "") == []


def test_update_refuses_newer_data_without_writing(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps(NEWER_DATA))
    before = path.read_bytes()

    with pytest.raises(data_handler.NewerDataError) as error:
        data_handler.update(lambda data: {}, path)

    assert error.value.version == 2
    assert error.value.path == str(path)
    assert path.read_bytes() == before


def test_a_project_named_version_is_still_read(tmp_path):
    path = tmp_path / "data.json"
    data = {"version": {"tasks": {}, "created_at": "2023-11-05", "status": "paused"}}
    path.write_text(json.dumps(data))
    assert data_handler.load_data(path) == data


@pytest.mark.parametrize("value", [1, True, "2", 2.0, None])
def test_only_a_newer_whole_number_counts_as_a_version(tmp_path, value):
    path = tmp_path / "data.json"
    path.write_text(json.dumps({"version": value}))
    assert data_handler.load_data(path) == {"version": value}


def test_a_corrupt_file_is_still_left_to_the_commands(pytm_home):
    """The version check doesn't make commands that never read data fail."""
    pytm_home.mkdir()
    (pytm_home / "data.json").write_text("{not json")
    result = CliRunner().invoke(cli, ["hook", "init", "zsh"])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize("args", [["status"], ["hook", "list"]], ids=" ".join)
def test_no_file_is_created_next_to_newer_data(pytm_home, args):
    pytm_home.mkdir()
    (pytm_home / "data.json").write_text(json.dumps(NEWER_DATA))

    result = CliRunner().invoke(cli, args)

    assert result.exit_code == 1, result.output
    assert sorted(path.name for path in pytm_home.iterdir()) == ["data.json"]
