"""
Tests that `pytm summary`, `today` and `week` show every project, task and
total in full, whatever the size of the terminal.
"""

import pytest
from click.testing import CliRunner

from PyTM.cli import cli
from PyTM.core import data_handler


def summary():
    result = CliRunner().invoke(cli, ["summary"])
    assert result.exit_code == 0, result.output
    return result.output


def save(projects):
    """`projects` maps a project name to its tasks' durations in seconds."""
    data_handler.save_data(
        {
            project: {
                "status": "paused",
                "tasks": {
                    task: {"status": "paused", "duration": seconds, "since": ""}
                    for task, seconds in tasks.items()
                },
            }
            for project, tasks in projects.items()
        }
    )


@pytest.mark.parametrize(
    "projects",
    [
        {},
        {"busy": {"a": 60}},
        {"empty": {}},
        {"busy": {"a": 60}, "empty": {}},
    ],
    ids=["no-projects", "only-with-tasks", "only-without-tasks", "both"],
)
def test_summary_has_no_layout_placeholders(pytm_home, projects):
    save(projects)
    output = summary()
    assert "Layout(" not in output
    assert all(name in output for name in projects)


def test_summary_says_when_there_are_no_projects(pytm_home):
    save({})
    assert "No projects yet" in summary()


def test_summary_shows_every_project(pytm_home):
    save({f"project-{n:02d}": {"a": 60} for n in range(40)})
    output = summary()
    assert [n for n in range(40) if f"project-{n:02d}" not in output] == []


def test_summary_shows_every_task(pytm_home):
    save({"demo": {f"task-{n:03d}": 60 for n in range(100)}})
    output = summary()
    assert [n for n in range(100) if f"task-{n:03d}" not in output] == []
    assert "1 hours 40 mins 00 secs" in output


def test_summary_total_is_not_cut_off_by_short_names(pytm_home):
    # The total is longer than any line of the task list.
    save({"p": {str(n): 50 for n in range(100)}})
    assert "Total time: 1 hours 23 mins 20 secs" in summary()


def test_summary_marks_a_project_without_tasks(pytm_home):
    save({"empty": {}})
    assert "No tasks yet" in summary()


@pytest.mark.parametrize("command", ["today", "week"])
def test_digest_subtotal_is_not_cut_off_by_short_names(pytm_home, command):
    runner = CliRunner()
    runner.invoke(cli, ["project", "start", "p"])
    for n in range(4):
        runner.invoke(cli, ["task", "start", str(n)])
        runner.invoke(cli, ["task", "edit", str(n), "--duration", "0.95"])
    result = runner.invoke(cli, [command])
    assert result.exit_code == 0, result.output
    assert "Subtotal: 3 hours 48 mins 00 secs" in result.output
