import json
import os
import subprocess

import pytest
from click.testing import CliRunner

from PyTM import settings
from PyTM.cli import cli
from PyTM.core import backup_handler, data_handler

BACKUP_TIME = "2026-12-10T14:00:00+01:00"


def pytm(*args):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == 0, result.output
    return result.output


def use_home(monkeypatch, folder):
    """Points PyTM at another `~/.pytm`, as if on another computer."""
    monkeypatch.setattr(settings, "data_folder", str(folder))
    monkeypatch.setattr(settings, "data_filepath", str(folder / "data.json"))
    monkeypatch.setattr(settings, "state_filepath", str(folder / "state.json"))


def project(*task_seconds, status="paused"):
    return {
        "created_at": "2026-12-01 09:00:00",
        "status": status,
        "tasks": {
            f"task-{number}": {
                "created_at": "2026-12-01 09:00:00",
                "status": "paused",
                "duration": seconds,
                "since": "",
                "sessions": [],
            }
            for number, seconds in enumerate(task_seconds, 1)
        },
    }


def save(data):
    data_handler.save_data(data)


def head(repo):
    return backup_handler.last_commit_info(str(repo))["hash"][:8]


def make_bare_remote(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    return str(remote)


@pytest.fixture()
def backed_up(pytm_home):
    pytm("backup", "enable")
    return pytm_home


def test_list_needs_a_backup_repo(pytm_home):
    result = CliRunner().invoke(cli, ["backup", "list"])
    assert result.exit_code == 1
    assert "pytm backup enable" in result.output


def test_list_shows_each_backup_of_the_time_data(backed_up):
    save({"website": project(3600)})
    save({"website": project(3600, 1800), "shop": project(600)})

    output = pytm("backup", "list")

    assert "1h 00m 00s" in output
    assert "1h 40m 00s" in output
    assert head(backed_up) in output
    assert "pytm backup restore BACKUP" in output


def test_restore_brings_back_the_time_data_and_can_be_undone(backed_up):
    save({"website": project(3600)})
    old = head(backed_up)
    save({"website": project(3600, 1800), "shop": project(600)})
    newer = data_handler.load_data()

    output = pytm("backup", "restore", old, "--yes")

    assert data_handler.load_data() == {"website": project(3600)}
    assert f"Restored your time data from backup {old}" in output
    assert backup_handler.has_uncommitted_changes(str(backed_up)) is False
    undo = output.split("Undo with `pytm backup restore ")[1].split("`")[0]

    pytm("backup", "restore", undo, "--yes")

    assert data_handler.load_data() == newer


def test_restore_keeps_changes_that_were_never_committed(backed_up):
    save({"website": project(3600)})
    old = head(backed_up)
    pytm("backup", "disable")
    save({"website": project(7200)})  # not committed: backups are off

    output = pytm("backup", "restore", old, "--yes")

    undo = output.split("Undo with `pytm backup restore ")[1].split("`")[0]
    pytm("backup", "restore", undo, "--yes")
    assert data_handler.load_data() == {"website": project(7200)}


def test_restore_leaves_settings_alone(backed_up):
    save({"website": project(3600)})
    old = head(backed_up)
    pytm("config", "user", "--name", "Ada")

    pytm("backup", "restore", old, "--yes")

    state = data_handler.load_data(settings.state_filepath)
    assert state["config"]["user"]["name"] == "Ada"


def test_restore_stops_a_timer_at_the_time_of_the_backup(backed_up, monkeypatch):
    running = project(600)
    running["tasks"]["task-1"].update(
        status="running",
        since="2026-12-10 12:00:00",
        sessions=[{"start": "2026-12-10 12:00:00", "end": None}],
    )
    monkeypatch.setenv("GIT_COMMITTER_DATE", BACKUP_TIME)
    save({"website": running})
    old = head(backed_up)
    monkeypatch.delenv("GIT_COMMITTER_DATE")
    save({})

    output = pytm("backup", "restore", old, "--yes")

    task = data_handler.load_data()["website"]["tasks"]["task-1"]
    assert task["status"] == "paused"
    assert task["duration"] == 600 + 2 * 3600
    assert task["sessions"][-1]["end"] == "2026-12-10 14:00:00"
    assert "stopped at 2026-12-10 14:00" in output


def test_restore_says_when_nothing_would_change(backed_up):
    save({"website": project(3600)})

    output = pytm("backup", "restore", head(backed_up), "--yes")

    assert "already matches" in output


@pytest.mark.parametrize(
    "args, message",
    [
        (["nope"], "No backup called 'nope'"),
        (["--", "-p"], "No backup called '-p'"),
        ([], "Give either a backup"),
        (["HEAD", "--from", "somewhere"], "Give either a backup"),
    ],
)
def test_restore_refuses_what_it_cant_do(backed_up, args, message):
    save({"website": project(3600)})
    before = data_handler.load_data()

    result = CliRunner().invoke(cli, ["backup", "restore", "--yes", *args])

    assert result.exit_code != 0
    assert message in result.output
    assert data_handler.load_data() == before


def test_restore_refuses_a_backup_from_a_newer_version(backed_up):
    data_handler.save_data({"version": 2, "projects": {}})
    newer = head(backed_up)
    with open(settings.data_filepath, "w") as f:
        json.dump({"website": project(3600)}, f)
    backup_handler.commit_all(str(backed_up), "back to format 1")

    result = CliRunner().invoke(cli, ["backup", "restore", newer, "--yes"])

    assert result.exit_code == 1
    assert "newer version of PyTM" in result.output
    assert data_handler.load_data() == {"website": project(3600)}


def test_a_new_computer_gets_the_same_summary(pytm_home, tmp_path, monkeypatch):
    remote = make_bare_remote(tmp_path)
    linked = tmp_path / "gone"
    linked.mkdir()
    pytm("backup", "enable")
    save({"website": project(3600, 1800), "shop": project(600)})
    pytm("hook", "link", "website", "--path", str(linked))
    pytm("config", "user", "--name", "Ada")
    pytm("backup", "remote", "set", remote)
    pytm("backup", "push")
    summary = pytm("summary")
    linked.rmdir()

    new_home = tmp_path / "new-computer" / ".pytm"
    use_home(monkeypatch, new_home)
    pytm("status")  # a first run creates empty files
    output = pytm("backup", "restore", "--from", remote, "--yes")

    assert pytm("summary") == summary
    state = data_handler.load_data(settings.state_filepath)
    assert state["config"]["user"]["name"] == "Ada"
    assert "These linked folders don't exist on this computer" in output
    assert str(linked.resolve()) in output
    assert "Automatic backups are on" in output
    assert "moved" not in output
    assert sorted(os.listdir(new_home.parent)) == [".pytm"]
    assert backup_handler.get_remote_url(str(new_home), "origin") == remote


def test_restoring_over_existing_data_moves_it_aside(pytm_home, tmp_path, monkeypatch):
    remote = make_bare_remote(tmp_path)
    pytm("backup", "enable")
    save({"website": project(3600)})
    pytm("backup", "remote", "set", remote)
    pytm("backup", "push")

    other = tmp_path / "other" / ".pytm"
    use_home(monkeypatch, other)
    save({"local": project(60)})
    output = pytm("backup", "restore", "--from", remote, "--yes")

    assert data_handler.load_data() == {"website": project(3600)}
    asides = [name for name in os.listdir(other.parent) if name != ".pytm"]
    assert len(asides) == 1 and asides[0].startswith(".pytm-before-restore-")
    with open(other.parent / asides[0] / "data.json") as f:
        assert json.load(f) == {"local": project(60)}
    assert asides[0] in output


def test_restore_from_stops_a_timer_at_the_time_of_the_backup(
    pytm_home, tmp_path, monkeypatch
):
    remote = make_bare_remote(tmp_path)
    pytm("backup", "enable")
    pytm("backup", "remote", "set", remote)
    running = project(0, status="running")
    running["tasks"]["task-1"].update(
        status="running",
        since="2026-12-10 13:30:00",
        sessions=[{"start": "2026-12-10 13:30:00", "end": None}],
    )
    monkeypatch.setenv("GIT_COMMITTER_DATE", BACKUP_TIME)
    save({"website": running})
    monkeypatch.delenv("GIT_COMMITTER_DATE")
    pytm("backup", "push")

    use_home(monkeypatch, tmp_path / "new" / ".pytm")
    pytm("backup", "restore", "--from", remote, "--yes")

    task = data_handler.load_data()["website"]["tasks"]["task-1"]
    assert (task["status"], task["duration"]) == ("paused", 1800)
    assert backup_handler.has_uncommitted_changes(settings.data_folder) is False


def test_restore_from_something_that_isnt_a_backup(pytm_home, tmp_path):
    not_a_backup = tmp_path / "project"
    not_a_backup.mkdir()
    subprocess.run(["git", "init", "-q", str(not_a_backup)], check=True)
    (not_a_backup / "README").write_text("hi")
    subprocess.run(["git", "-C", str(not_a_backup), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(not_a_backup),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-qm",
            "x",
        ],
        check=True,
    )
    save({"local": project(60)})

    result = CliRunner().invoke(
        cli, ["backup", "restore", "--from", str(not_a_backup), "--yes"]
    )

    assert result.exit_code == 1
    assert "isn't a PyTM backup" in result.output
    assert data_handler.load_data() == {"local": project(60)}
    assert not [name for name in os.listdir(pytm_home.parent) if "restore" in name]


def test_restore_from_a_url_that_doesnt_work(pytm_home, tmp_path):
    result = CliRunner().invoke(
        cli, ["backup", "restore", "--from", str(tmp_path / "missing.git"), "--yes"]
    )
    assert result.exit_code == 1
    assert "Couldn't download the backup" in result.output
    assert not [name for name in os.listdir(pytm_home.parent) if "restore" in name]


def test_restore_warns_when_an_invoice_is_not_in_the_backup(backed_up):
    save({"website": project(3600)})
    before_invoice = head(backed_up)
    pytm("invoice", "auto", "website", "--non-interactive", "--hourly-rate", "10")
    number = data_handler.load_data()["website"]["tasks"]["task-1"]["invoiced"][0][
        "number"
    ]

    output = pytm("backup", "restore", before_invoice, "--yes")

    assert f"Invoice {number} (website) isn't in backup {before_invoice}" in output
    assert "billable again" in output
    assert "pytm invoice mark website --until" in output


def test_restore_says_when_an_undone_invoice_comes_back(backed_up):
    save({"website": project(3600)})
    pytm("invoice", "auto", "website", "--non-interactive", "--hourly-rate", "10")
    with_invoice = head(backed_up)
    pytm("invoice", "undo", "website", "--yes")

    output = pytm("backup", "restore", with_invoice, "--yes")

    assert "was undone since" in output


def test_the_shell_hook_tracks_again_after_a_restore(backed_up, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "feature", str(repo)], check=True)
    pytm("hook", "link", "website", "--path", str(repo))
    old = head(backed_up)
    pytm("hook", "resolve", "--apply", "--path", str(repo))
    running = data_handler.load_data()["website"]["tasks"]["feature"]
    assert running["status"] == "running"

    output = pytm("backup", "restore", old, "--yes")
    pytm("hook", "resolve", "--apply", "--path", str(repo))

    task = data_handler.load_data()["website"]["tasks"]["feature"]
    assert task["status"] == "running"
    assert "feature (website) was running" in output


def test_a_restored_timer_is_not_left_active_for_the_hook(
    pytm_home, tmp_path, monkeypatch
):
    remote = make_bare_remote(tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "feature", str(repo)], check=True)
    pytm("backup", "enable")
    pytm("backup", "remote", "set", remote)
    pytm("hook", "link", "website", "--path", str(repo))
    pytm("hook", "resolve", "--apply", "--path", str(repo))
    pytm("backup", "push")

    use_home(monkeypatch, tmp_path / "new" / ".pytm")
    pytm("backup", "restore", "--from", remote, "--yes")
    pytm("hook", "resolve", "--apply", "--path", str(repo))

    task = data_handler.load_data()["website"]["tasks"]["feature"]
    assert task["status"] == "running"
