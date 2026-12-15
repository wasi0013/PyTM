"""
Commands that change `state.json` must not undo a change another terminal,
or a shell hook, saved while they were running.
"""

import threading
import time

import pytest
from click.testing import CliRunner

from PyTM import settings
from PyTM.cli import cli
from PyTM.core import backup_handler, data_handler

# Long enough for the command to read the state before the other terminal
# saves. If it is ever too short, the test passes without proving anything;
# it can't fail because of it.
COMMAND_HEAD_START = 0.5


def run_while_another_terminal_saves(args):
    """
    Runs `pytm ARGS` while holding the state lock, saves a change the way
    another terminal would, then lets the command finish. Returns the
    command's result.
    """
    runner = CliRunner()
    results = []
    with data_handler.locked(settings.state_filepath):
        command = threading.Thread(
            target=lambda: results.append(runner.invoke(cli, args))
        )
        command.start()
        time.sleep(COMMAND_HEAD_START)
        state = data_handler.load_data(settings.state_filepath)
        state[settings.CURRENT_TASK] = "saved-by-another-terminal"
        data_handler.write_unlocked(state, settings.state_filepath)
    command.join(timeout=30)
    assert not command.is_alive()
    return results[0]


def other_terminals_change_kept():
    state = data_handler.load_data(settings.state_filepath)
    return state.get(settings.CURRENT_TASK) == "saved-by-another-terminal"


@pytest.fixture()
def linked(pytm_home, tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    result = CliRunner().invoke(cli, ["hook", "link", "website", "--path", str(folder)])
    assert result.exit_code == 0, result.output
    return folder


@pytest.fixture()
def backed_up(pytm_home, tmp_path):
    result = CliRunner().invoke(cli, ["backup", "enable"])
    assert result.exit_code == 0, result.output
    return pytm_home


def test_hook_link_keeps_another_terminals_change(linked, tmp_path):
    other = tmp_path / "other"
    other.mkdir()

    result = run_while_another_terminal_saves(
        ["hook", "link", "website", "--path", str(other)]
    )

    assert result.exit_code == 0, result.output
    assert other_terminals_change_kept()
    links = data_handler.load_data(settings.state_filepath)["hooks"]["links"]
    assert set(links) == {str(linked.resolve()), str(other.resolve())}


def test_hook_unlink_keeps_another_terminals_change(linked):
    result = run_while_another_terminal_saves(["hook", "unlink", "--path", str(linked)])

    assert result.exit_code == 0, result.output
    assert other_terminals_change_kept()
    assert data_handler.load_data(settings.state_filepath)["hooks"]["links"] == {}


def test_backup_enable_keeps_another_terminals_change(pytm_home):
    CliRunner().invoke(cli, ["status"])  # creates the store

    result = run_while_another_terminal_saves(["backup", "enable"])

    assert result.exit_code == 0, result.output
    assert other_terminals_change_kept()
    assert backup_handler.is_repo(str(pytm_home))


def test_backup_disable_keeps_another_terminals_change(backed_up):
    result = run_while_another_terminal_saves(["backup", "disable"])

    assert result.exit_code == 0, result.output
    assert other_terminals_change_kept()
    state = data_handler.load_data(settings.state_filepath)
    assert state["config"]["backup"]["enabled"] is False


def test_backup_remote_set_and_remove_keep_another_terminals_change(
    backed_up, tmp_path
):
    url = str(tmp_path / "remote.git")

    result = run_while_another_terminal_saves(["backup", "remote", "set", url])
    assert result.exit_code == 0, result.output
    assert other_terminals_change_kept()

    data_handler.update(
        lambda state: {**state, settings.CURRENT_TASK: ""}, settings.state_filepath
    )
    result = run_while_another_terminal_saves(["backup", "remote", "remove"])
    assert result.exit_code == 0, result.output
    assert other_terminals_change_kept()
    state = data_handler.load_data(settings.state_filepath)
    assert state["config"]["backup"]["remote_name"] is None


def test_hook_link_does_not_pause_a_project_started_meanwhile(pytm_home, tmp_path):
    """
    `hook link` pauses a project it creates. If another terminal started the
    project first, linking must leave it running.
    """
    folder = tmp_path / "repo"
    folder.mkdir()
    runner = CliRunner()
    assert runner.invoke(cli, ["status"]).exit_code == 0
    results = []
    with data_handler.locked(settings.data_filepath):
        command = threading.Thread(
            target=lambda: results.append(
                runner.invoke(cli, ["hook", "link", "website", "--path", str(folder)])
            )
        )
        command.start()
        time.sleep(COMMAND_HEAD_START)
        data = data_handler.load_data()
        data["website"] = {"tasks": {}, "created_at": "2026-12-15", "status": "running"}
        data_handler.write_unlocked(data)
    command.join(timeout=30)

    assert results[0].exit_code == 0, results[0].output
    assert "Created project" not in results[0].output
    assert data_handler.load_data()["website"]["status"] == "running"
