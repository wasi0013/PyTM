"""
Tests for the `config` commands saving only what they were asked to
change, and for names that look like Rich markup.
"""

import pytest
from click.testing import CliRunner
from rich.prompt import Confirm, Prompt

from PyTM import settings
from PyTM.cli import cli
from PyTM.core import data_handler


def run(*args, exit_code=0):
    result = CliRunner().invoke(cli, list(args), input="")
    assert result.exit_code == exit_code, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result


def state():
    return data_handler.load_data(settings.state_filepath)


@pytest.fixture()
def during_prompts(monkeypatch):
    """Runs a callback once, while the first prompt is waiting for input."""

    def install(callback, answers=None):
        pending = [callback]

        def ask(message, default=None, **kwargs):
            if pending:
                pending.pop()()
            return (answers or {}).get(message, default)

        monkeypatch.setattr(Prompt, "ask", ask)
        monkeypatch.setattr(Confirm, "ask", ask)

    return install


def test_config_project_keeps_time_tracked_while_prompting(pytm_home, during_prompts):
    run("project", "start", "demo")
    run("task", "start", "a")

    def elsewhere():
        run("task", "edit", "a", "--duration", "4")
        run("task", "finish")

    during_prompts(elsewhere, {"Client name": "Acme"})
    run("config", "project", "demo")
    project = data_handler.load_data()["demo"]
    assert project["tasks"]["a"]["status"] == settings.FINISHED
    assert project["tasks"]["a"]["duration"] == pytest.approx(4 * 3600, abs=5)
    assert project["meta"]["client_name"] == "Acme"


def test_config_project_does_not_bring_back_a_removed_project(
    pytm_home, during_prompts
):
    run("project", "start", "demo")
    during_prompts(lambda: run("project", "remove", "demo"))
    result = run("config", "project", "demo", exit_code=1)
    assert "no longer exists" in result.output
    assert "demo" not in data_handler.load_data()


def test_config_project_unknown_project_fails(pytm_home):
    result = run("config", "project", "nope", "--non-interactive", exit_code=1)
    assert "doesn't exist" in result.output
    assert "Saved" not in result.output


@pytest.mark.parametrize("section", ["user", "invoice"])
def test_config_keeps_state_changed_while_prompting(pytm_home, during_prompts, section):
    run("project", "start", "demo")
    run("task", "start", "a")

    def elsewhere():
        run("task", "switch", "b")
        run("hook", "link", "demo", "--path", str(pytm_home))

    during_prompts(elsewhere)
    run("config", section)
    assert state()[settings.CURRENT_TASK] == "b"
    assert state()["hooks"]["links"]
    assert section in state()["config"]


def test_config_invoice_keeps_the_current_invoice_number(pytm_home, during_prompts):
    run("config", "invoice", "--non-interactive", "--invoice-number", "20")
    run("config", "invoice", "--non-interactive", "--title", "New title")
    assert state()["config"]["invoice"]["invoice_number"] == "20"

    # An unchanged answer must not undo a number used in the meantime.
    run("project", "start", "demo")
    during_prompts(
        lambda: run("invoice", "auto", "demo", "--hourly-rate=1", "--non-interactive")
    )
    run("config", "invoice")
    assert state()["config"]["invoice"]["invoice_number"] == "21"


def test_config_invoice_can_keep_the_saved_logo(pytm_home, tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG\r\n\x1a\n")
    run("config", "invoice", "--non-interactive", "--logo", str(logo))
    result = run("config", "invoice", "--non-interactive", "--title", "New")
    assert "Error" not in result.output
    saved = state()["config"]["invoice"]["logo"]
    assert saved == str(pytm_home / "invoice-logo.png")


@pytest.mark.parametrize("name", ["api [v2]", "x[/b]", "[red]"])
def test_names_with_square_brackets_are_shown_in_full(
    pytm_home, tmp_path, monkeypatch, name
):
    monkeypatch.setenv("COLUMNS", "200")
    task, other = f"t {name}", f"u {name}"
    for args in (
        ["project", "start", name],
        ["project", "status", name],
        ["task", "start", task],
        ["task", "status"],
        ["show"],
        ["summary"],
        ["today"],
        ["project", "summary", name],
        ["hook", "link", name, "--path", str(tmp_path)],
        ["hook", "list"],
        ["hook", "resolve", "--path", str(tmp_path)],
        ["invoice", "auto", name, "--hourly-rate", "1", "--non-interactive"],
        ["task", "switch", other],
        ["task", "rename", task, f"{task}2"],
        ["task", "edit", other, "--duration", "1"],
        ["task", "pause"],
        ["task", "start", other],
        ["task", "finish"],
        ["task", "remove", name, other],
        ["project", "rename", name, f"{name}2"],
        ["project", "finish"],
        ["project", "remove", f"{name}2"],
    ):
        assert name in run(*args).output, args
