"""
Tests for `pytm invoice auto` in a terminal: it only asks what it doesn't
know, shows the invoice, and creates it once that's approved.
"""

import pytest
from click.testing import CliRunner
from rich.prompt import Prompt

from PyTM import settings
from PyTM.cli import cli
from PyTM.commands.invoice import INVOICE_FIELDS
from PyTM.core import data_handler

REVIEW = "\nCreate this invoice? (y)es, (e)dit, (n)o"
EDIT = "Number to change, or Enter to go back"
MISSING = ["Your name", "Your hourly rate in USD", "Client name"]


def run(*args, exit_code=0):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == exit_code, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result.output


def config(section):
    state = data_handler.load_data(settings.state_filepath)
    return state.get("config", {}).get(section, {})


@pytest.fixture()
def review(pytm_home, monkeypatch):
    """
    Runs `invoice auto site` with the given `(question, answer)` pairs, which
    have to be exactly what is asked.
    """
    run("start", "design", "-p", "site")
    run("task", "edit", "design", "--duration", "2")
    run("task", "pause")
    monkeypatch.setattr(
        "PyTM.commands.invoice.webbrowser.open", lambda *args, **kwargs: None
    )

    def review(*conversation, options=(), exit_code=0):
        script = list(conversation)

        def ask(message, default=None, **kwargs):
            assert script, f"unexpected question: {message}"
            question, answer = script.pop(0)
            assert message == question
            return default if answer is None else answer

        monkeypatch.setattr(Prompt, "ask", ask)
        output = run("invoice", "auto", "site", *options, exit_code=exit_code)
        assert script == []
        return output

    return review


@pytest.fixture()
def known(review):
    run("config", "user", "--name", "Ada", "--hourly-rate", "50")
    run("config", "project", "site", "--client-name", "Acme")
    return review


def invoices(pytm_home):
    folder = pytm_home / "invoices"
    return [path.read_text() for path in folder.iterdir()] if folder.exists() else []


def test_only_missing_details_are_asked_and_only_once(review, pytm_home):
    output = review(*zip(MISSING, ["Ada", "50", "Acme"]), (REVIEW, "y"))
    assert "your name, your hourly rate in USD, client name." in output
    run("start", "build")
    run("task", "edit", "build", "--duration", "1")
    output = review((REVIEW, None))
    assert "Saved for your next" not in output
    assert len(invoices(pytm_home)) == 2
    assert all("Ada" in html and "Acme" in html for html in invoices(pytm_home))


def test_options_are_not_asked_and_not_saved(review, pytm_home):
    options = ["--user-name=Ada", "--hourly-rate=50", "--client-name=Acme"]
    review((REVIEW, "y"), options=options)
    assert "name" not in config("user")
    assert len(invoices(pytm_home)) == 1


def test_review_shows_the_figures_of_the_invoice(known, pytm_home):
    run("start", "api_docs")
    run("task", "edit", "api_docs", "--duration", "0.333")
    run("stop")
    run("start", "old")
    run("task", "abort")
    output = known((REVIEW, "YES"), options=["--discount", "10"])
    html = invoices(pytm_home)[0]
    for figure in ("2.00", "100.00", "0.33", "16.50", "116.50", "10.00", "106.50"):
        assert figure in output
        assert figure in html
    for text in ("Ada", "Acme", "Api Docs"):
        assert text in output
        assert text in html
    assert "because aborted: old" in output


def test_cancelling_changes_nothing(review, pytm_home):
    output = review(*zip(MISSING, ["Ada", "50", "Acme"]), (REVIEW, "n"), exit_code=1)
    assert "No invoice was created" in output
    assert invoices(pytm_home) == []
    assert config("user") == config("invoice") == {}
    assert "meta" not in data_handler.load_data()["site"]


def test_editing_changes_this_invoice_only(known, pytm_home):
    output = known(
        (REVIEW, "e"),
        (EDIT, "99"),
        (EDIT, "12"),
        ("Your hourly rate in USD", "sixty"),
        ("Your hourly rate in USD", "60"),
        (EDIT, "13"),
        ("Client name", "-"),
        (EDIT, ""),
        (REVIEW, "maybe"),
        (REVIEW, "y"),
    )
    # Every field, and the one line of tracked time, which can be renamed.
    assert f"Type a number from 1 to {len(INVOICE_FIELDS) + 1}." in output
    assert "Hourly rate must be" in output
    assert "Type y, e or n." in output
    assert "100.00" in output and "120.00" in output  # before and after
    assert "Bill to: no name" in output
    html = invoices(pytm_home)[0]
    assert "120.00" in html and "100.00" not in html
    assert "Acme" not in html
    assert config("user")["hourly_rate"] == "50"
    assert data_handler.load_data()["site"]["meta"]["client_name"] == "Acme"


def test_the_hourly_rate_can_not_be_cleared(known):
    output = known(
        (REVIEW, "e"),
        (EDIT, "12"),
        ("Your hourly rate in USD", "-"),
        ("Your hourly rate in USD", None),
        (EDIT, ""),
        (REVIEW, "y"),
    )
    assert "can't be empty" in output


def test_a_running_task_is_billed_as_reviewed(known, pytm_home, monkeypatch):
    run("start", "design")

    def running_for(hours):
        monkeypatch.setattr(
            "PyTM.core.task_handler.live_seconds",
            lambda task: hours * 3600 if task["status"] == "running" else 0,
        )

    running_for(hours=1)
    asked = []

    def time_passes(message, default=None, **kwargs):
        asked.append(message)
        running_for(hours=5)  # while the review is open
        return "y"

    monkeypatch.setattr(Prompt, "ask", time_passes)
    output = run("invoice", "auto", "site")
    assert asked == [REVIEW]
    assert "still running" in output
    assert "150.00" in output  # (2 + 1) hours at 50
    assert "150.00" in invoices(pytm_home)[0]
    task = data_handler.load_data()["site"]["tasks"]["design"]
    assert task["status"] == "running"
    assert task["duration"] == pytest.approx(2 * 3600, abs=5)


def test_an_unusable_saved_rate_is_asked_again(known):
    def break_rate(state):
        state["config"]["user"]["hourly_rate"] = "abc"
        return state

    data_handler.update(break_rate, settings.state_filepath)
    known(("Your hourly rate in USD", "50"), (REVIEW, "y"))
    assert config("user")["hourly_rate"] == "50"


def test_review_points_out_likely_mistakes(known):
    run("start", "leftover")
    run("stop")
    output = known((REVIEW, "n"), exit_code=1)
    assert "Some tasks have no billable time" in output
    output = known((REVIEW, "n"), options=["--discount", "500"], exit_code=1)
    assert "discount is more than the subtotal" in output
    run("task", "remove", "design")
    assert "nothing to bill" in known((REVIEW, "y"))
