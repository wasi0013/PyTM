"""
Tests for how the commands behave towards the person typing them: mistakes
are reported as such, names are optional where one is active, and messages
say what happened.
"""

import inspect

import pytest
from click.testing import CliRunner
from rich.prompt import Confirm, Prompt

from PyTM import settings
from PyTM.cli import cli
from PyTM.commands import common
from PyTM.core import data_handler

# Click 8.1 only keeps stderr apart when asked to; 8.2+ always does.
SEPARATE_STDERR = (
    {"mix_stderr": False}
    if "mix_stderr" in inspect.signature(CliRunner).parameters
    else {}
)


def run(*args, exit_code=0, **kwargs):
    result = CliRunner(**SEPARATE_STDERR).invoke(cli, list(args), **kwargs)
    assert result.exit_code == exit_code, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result


def tasks(project="site"):
    return data_handler.load_data()[project]["tasks"]


def active():
    state = data_handler.load_data(settings.state_filepath)
    return state[settings.CURRENT_PROJECT], state[settings.CURRENT_TASK]


@pytest.fixture()
def site(pytm_home):
    run("project", "start", "site")
    run("task", "start", "design")
    return pytm_home


# Mistakes


@pytest.mark.parametrize(
    "args",
    [
        ("project", "status", "nope"),
        ("project", "summary", "nope"),
        ("project", "json", "nope"),
        ("project", "remove", "nope"),
        ("project", "rename", "nope", "x"),
        ("project", "finish", "nope"),
        ("task", "status", "nope"),
        ("task", "finish", "nope"),
        ("task", "remove", "nope"),
        ("task", "remove", "site", "nope"),
        ("task", "remove", "nope", "design"),
        ("task", "rename", "nope", "x"),
        ("task", "edit", "design", "--duration", "1", "--project", "nope"),
        ("invoice", "auto", "nope"),
        ("config", "project", "nope"),
    ],
)
def test_unknown_names_fail_and_change_nothing(site, args):
    before = data_handler.load_data()
    result = run(*args, exit_code=1)
    assert "'nope' doesn't exist" in result.stderr
    assert result.stdout == ""
    assert data_handler.load_data() == before
    assert active() == ("site", "design")


@pytest.mark.parametrize(
    "args",
    [
        ("task", "start", "a"),
        ("task", "pause"),
        ("task", "status"),
        ("project", "pause"),
        ("project", "finish"),
        ("project", "summary"),
        ("start", "a"),
    ],
)
def test_no_active_project_says_what_to_do(pytm_home, args):
    result = run(*args, exit_code=1)
    assert "No active project." in result.stderr
    assert "pytm project start" in result.stderr


def test_misspelled_names_get_a_suggestion(site):
    result = run("task", "finish", "desgin", exit_code=1)
    assert "Did you mean 'design'?" in result.stderr


def test_renaming_to_an_existing_name_fails(site):
    run("task", "start", "build")
    run("task", "rename", "build", "design", exit_code=1)
    run("project", "start", "other")
    run("project", "rename", "other", "site", exit_code=1)
    assert set(tasks()) == {"design", "build"}


# Starting


def test_starting_tells_new_resumed_and_running_tasks_apart(site):
    assert "Started new task: build" in run("task", "start", "build").output
    assert "Resumed task: design" in run("task", "start", "design").output
    assert "already running: design" in run("task", "start", "design").output
    run("task", "finish")
    assert "it was finished" in run("task", "start", "design").output


def test_starting_a_probable_typo_mentions_the_existing_task(site):
    assert "named 'design'" in run("task", "start", "desgin").output
    run("task", "start", "task-1")
    assert "also a task" not in run("task", "start", "task-2").output


def test_start_creates_the_project_and_task_in_one_go(pytm_home):
    output = run("start", "design", "--project", "site").output
    assert "Created project: site" in output
    assert "Started new task: design" in output
    assert active() == ("site", "design")


def test_start_in_another_project_moves_there(site):
    output = run("start", "api", "-p", "other").output
    assert "Paused task: design (site)" in output
    assert active() == ("other", "api")
    assert tasks()["design"]["status"] == "paused"
    data = data_handler.load_data()
    assert [data[name]["status"] for name in ("site", "other")] == ["paused", "running"]


def test_starting_a_project_says_that_no_timer_runs_yet(pytm_home):
    assert "No task is running yet" in run("project", "start", "site").output


def test_only_one_project_is_active(site):
    run("project", "start", "other")
    rows = run("project", "list").output.splitlines()
    assert [("active" in r, "paused" in r) for r in rows if "site" in r] == [
        (False, True)
    ]
    assert [("active" in r, "paused" in r) for r in rows if "other" in r] == [
        (True, False)
    ]


# Stopping


def test_stop_pauses_and_start_resumes(site):
    assert "Paused task: design (site)" in run("stop").output
    assert active() == ("site", "")
    assert "No task is running" in run("stop", exit_code=1).stderr
    assert "Resumed task" in run("start", "design").output


def test_stop_also_stops_a_task_that_is_not_the_active_one(site):
    common.set_active("", "")  # e.g. a store left behind by an older version
    run("stop")
    assert tasks()["design"]["status"] == "paused"


@pytest.mark.parametrize("action", ["finish", "abort"])
def test_a_paused_task_can_be_ended_by_name(site, action):
    run("task", "pause")
    result = run("task", action, exit_code=1)
    assert f"pytm task {action} TASK_NAME" in result.stderr
    run("task", action, "design")
    assert tasks()["design"]["status"] == f"{action}ed"


def test_ending_another_task_keeps_the_active_one_running(site):
    run("task", "start", "build")
    run("task", "finish", "design")
    assert active() == ("site", "build")
    assert tasks()["build"]["status"] == "running"


def test_a_task_that_already_ended_is_not_ended_again(site):
    run("task", "abort")
    result = run("task", "finish", "design", exit_code=1)
    assert "it's aborted" in result.stderr


def test_a_paused_project_can_be_finished_by_name(site):
    run("project", "pause")
    run("project", "start", "other")
    run("task", "start", "api")
    run("project", "finish", "site")
    assert data_handler.load_data()["site"]["status"] == "finished"
    assert active() == ("other", "api")
    assert tasks("other")["api"]["status"] == "running"


# Status


def test_status(pytm_home):
    assert "No task is running" in run("status").output
    run("start", "design", "-p", "site")
    run("task", "edit", "design", "--duration", "2")
    output = run("status").output
    assert "Running: design (site)" in output
    assert "Task total: 2h 00m 00s" in output
    assert "Today: 2h 00m 00s" in output


def test_project_commands_default_to_the_active_project(site):
    assert "site: active" in run("project", "status").output
    assert "design" in run("project", "summary").output
    assert '"design"' in run("project", "json").output


# Correcting and removing


def test_edit_accepts_units_and_shows_the_change(site):
    run("task", "pause")
    run("task", "edit", "design", "--duration", "1h30m")
    output = run("task", "edit", "design", "--duration", "45m").output
    assert "from 1h 30m 00s to 45m 00s" in output
    assert tasks()["design"]["duration"] == 45 * 60
    run("task", "edit", "design", exit_code=2)
    run("task", "edit", "design", "--duration", "soon", exit_code=2)


@pytest.mark.parametrize(
    "args, remaining",
    [
        (("task", "remove", "design"), {"site": []}),
        (("task", "remove", "site", "design"), {"site": []}),
        (("project", "remove", "site"), {}),
    ],
)
def test_removing_asks_first_in_a_terminal(site, monkeypatch, args, remaining):
    def stored():
        return {name: list(p["tasks"]) for name, p in data_handler.load_data().items()}

    monkeypatch.setattr(common, "_in_terminal", lambda: True)
    output = run(*args, input="n\n", exit_code=1).output
    assert "of tracked time?" in output
    assert stored() == {"site": ["design"]}
    run(*args, input="y\n")
    assert stored() == remaining


def test_removing_does_not_ask_with_yes_or_in_a_script(site, monkeypatch):
    run("task", "remove", "design")
    assert tasks() == {}
    monkeypatch.setattr(common, "_in_terminal", lambda: True)
    run("project", "remove", "site", "--yes")
    assert data_handler.load_data() == {}


def test_renamed_and_removed_projects_keep_links_in_step(site, tmp_path):
    def links():
        state = data_handler.load_data(settings.state_filepath)
        return state["hooks"]["links"]

    run("hook", "link", "site", "--path", str(tmp_path))
    run("project", "rename", "site", "website")
    assert list(links().values()) == ["website"]
    assert "Unlinked 1 directory" in run("project", "remove", "website").output
    assert links() == {}


# Settings and invoices


@pytest.fixture()
def no_prompts(monkeypatch):
    def ask(*args, **kwargs):
        raise AssertionError("prompted")

    monkeypatch.setattr(Prompt, "ask", ask)
    monkeypatch.setattr(Confirm, "ask", ask)


def test_config_changes_only_the_options_passed(site, no_prompts):
    run("config", "user", "--name", "Ada", "--hourly-rate", "50")
    run("config", "user", "--week-start", "monday")
    run("config", "invoice", "--title", "Bill")
    run("config", "project", "site", "--not-billable")
    output = run("config", "show").output
    for text in ("Name: Ada", "USD: 50", "week: monday", "Title: Bill"):
        assert text in output


def test_config_rejects_an_unusable_hourly_rate(pytm_home):
    result = run("config", "user", "--hourly-rate", "abc", exit_code=1)
    assert "Hourly rate must be" in result.stderr


def test_config_rejects_a_missing_logo(pytm_home):
    result = run("config", "invoice", "--logo", "/nope.png", exit_code=1)
    assert "doesn't exist" in result.stderr


def test_invoice_has_no_made_up_client_details(site):
    run("config", "user", "--hourly-rate", "50")
    output = run("invoice", "auto", "site", "--non-interactive").output
    assert "doesn't have your name or a client name" in output
    html = next((site / "invoices").iterdir()).read_text()
    assert "Project: site" in html
    assert "earth" not in html.lower()
    assert "Anonymous" not in html
    assert "<p></p>" not in html
    assert '<h1 class="text-2xl font-semibold"></h1>' not in html


# Help


def walk(command, path=()):
    yield path, command
    for name, child in getattr(command, "commands", {}).items():
        yield from walk(child, path + (name,))


@pytest.mark.parametrize("path, command", list(walk(cli)), ids=lambda v: str(v)[:40])
def test_every_command_has_help(pytm_home, path, command):
    output = run(*path, "-h").output
    assert output.startswith("Usage:")
    summary = command.get_short_help_str(100)
    assert summary[0].isupper()
    assert not summary.startswith("-")


def test_every_visible_command_is_listed_in_the_main_help(pytm_home):
    output = run().output
    for name, command in cli.commands.items():
        listed = any(line.startswith(f"  {name} ") for line in output.splitlines())
        assert listed != command.hidden, name


def test_old_commands_still_work(site):
    assert "site" in run("show").output
    assert "Started new task: build" in run("task", "switch", "build").output
    run("--v")


def test_names_are_completed(site):
    complete = common.complete_task
    ctx = common.click.Context(cli.commands["start"])
    assert complete(ctx, None, "de") == ["design"]
    assert common.complete_project(ctx, None, "s") == ["site"]
    assert complete(ctx, None, "x") == []
    # `task remove` takes a task, or a project and then its task.
    assert common.complete_removal(ctx, None, "") == ["design", "site"]
    ctx.params["names"] = ("site",)
    assert common.complete_removal(ctx, None, "") == ["design"]
