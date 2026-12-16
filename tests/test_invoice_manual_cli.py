"""
Tests for `pytm invoice manual` in a terminal: it asks for the tasks, shows
the invoice, and lets everything on it be changed before creating it.
"""

import re

import pytest
from click.testing import CliRunner
from rich.prompt import Confirm, Prompt

from PyTM import settings
from PyTM.cli import cli
from PyTM.commands.invoice import INVOICE_FIELDS
from PyTM.core import data_handler

REVIEW = "\nCreate this invoice? (y)es, (e)dit, (n)o"
EDIT = "Number to change, or Enter to go back"
MORE = "Add another task?"
NAME, ABOUT, HOURS = "Task name", "Task description", "Hours worked, like 2.5 or 1h30m"
CLIENT = [("Project title", "Site"), ("Client name", "Acme")]
FIRST_TASK = len(INVOICE_FIELDS) + 1


def run(*args, exit_code=0):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == exit_code, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result.output


def invoice_config():
    state = data_handler.load_data(settings.state_filepath)
    return state.get("config", {}).get("invoice", {})


def rows(pytm_home):
    """The (task, description, hours, fee) rows of the only saved invoice."""
    (file,) = (pytm_home / "invoices").iterdir()
    cells = re.findall(r'<td class="p-2[^>]*>(.*?)</td>', file.read_text())
    return [
        (*cells[i : i + 3], cells[i + 4]) for i in range(0, len(cells), 5)
    ]  # without the rate


@pytest.fixture()
def manual(pytm_home, monkeypatch):
    """
    Runs `invoice manual` with the given `(question, answer)` pairs, which
    have to be exactly what is asked. None accepts the default.
    """
    run("config", "user", "--name", "Ada", "--hourly-rate", "50")
    monkeypatch.setattr(
        "PyTM.commands.invoice.webbrowser.open", lambda *args, **kwargs: None
    )

    def manual(*conversation, options=(), exit_code=0):
        script = list(conversation)

        def ask(message, default=None, **kwargs):
            assert script, f"unexpected question: {message}"
            question, answer = script.pop(0)
            assert message == question
            return default if answer is None else answer

        monkeypatch.setattr(Prompt, "ask", ask)
        monkeypatch.setattr(Confirm, "ask", ask)
        output = run("invoice", "manual", *options, exit_code=exit_code)
        assert script == []
        return output

    return manual


def test_tasks_are_entered_then_reviewed(manual, pytm_home):
    output = manual(
        *CLIENT,
        (NAME, "SEO audit"), (ABOUT, "Home page"), (HOURS, "1h30m"), (MORE, True),
        (NAME, None), (ABOUT, None), (HOURS, "2"), (MORE, None),
        (REVIEW, "y"),
    )  # fmt: skip
    assert "175.00" in output
    assert "Home page" in output
    assert rows(pytm_home) == [
        ("SEO audit", "Home page", "1.50", "75.00"),
        ("Task 2", "-", "2.00", "100.00"),
    ]


def test_tasks_given_as_options_go_straight_to_the_review(manual, pytm_home):
    manual((REVIEW, "y"), options=[
        "--task=Design:2", "--client-name=Acme", "--project-title=Site",
    ])  # fmt: skip
    assert rows(pytm_home) == [("Design", "-", "2.00", "100.00")]


def test_a_task_can_be_on_an_invoice_twice(pytm_home):
    run(
        "invoice", "manual", "--non-interactive", "--hourly-rate=50",
        "--task=Design:2:Draft", "--task=Design:3:Final",
    )  # fmt: skip
    assert rows(pytm_home) == [
        ("Design", "Draft", "2.00", "100.00"),
        ("Design", "Final", "3.00", "150.00"),
    ]


def test_tasks_can_be_changed_added_and_removed_in_the_review(manual, pytm_home):
    manual(
        *CLIENT,
        (REVIEW, "e"),
        (EDIT, str(FIRST_TASK)), (NAME, None), (ABOUT, "New"), (HOURS, "4"),
        (EDIT, str(FIRST_TASK + 1)), (NAME, "-"),
        (EDIT, str(FIRST_TASK + 1)), (NAME, "Docs"), (ABOUT, None), (HOURS, "1"),
        (EDIT, None),
        (REVIEW, "y"),
        options=["--task=Design:2", "--task=Build:3"],
    )  # fmt: skip
    assert rows(pytm_home) == [
        ("Design", "New", "4.00", "200.00"),
        ("Docs", "-", "1.00", "50.00"),
    ]


def test_hours_that_are_not_changed_stay_exact(manual, pytm_home):
    manual(
        *CLIENT,
        (REVIEW, "e"),
        (EDIT, str(FIRST_TASK)), (NAME, None), (ABOUT, None), (HOURS, None),
        (EDIT, None),
        (REVIEW, "y"),
        options=["--task=Design:12345.675"],
    )  # fmt: skip
    assert rows(pytm_home)[0][2] == "12,345.68"


def test_details_can_be_changed_in_the_review(manual, pytm_home):
    discount = str(list(INVOICE_FIELDS).index("discount") + 1)
    output = manual(
        *CLIENT,
        (REVIEW, "e"), (EDIT, discount), ("Discount in USD", "10"), (EDIT, None),
        (REVIEW, "y"),
        options=["--task=Design:2"],
    )  # fmt: skip
    assert "90.00" in output
    assert "pytm task edit" not in output  # nothing here is tracked


def test_a_wrong_answer_is_asked_again(manual, pytm_home):
    output = manual(
        *CLIENT,
        (NAME, "Design"), (ABOUT, None), (HOURS, "two"), (HOURS, "2"), (MORE, None),
        (REVIEW, "e"), (EDIT, str(FIRST_TASK + 2)), (EDIT, None),
        (REVIEW, "y"),
    )  # fmt: skip
    assert "got 'two'" in output
    assert f"Type a number from 1 to {FIRST_TASK + 1}." in output
    assert rows(pytm_home) == [("Design", "-", "2.00", "100.00")]


def test_cancelling_creates_nothing(manual, pytm_home):
    before = invoice_config()
    output = manual(*CLIENT, (REVIEW, "n"), options=["--task=Design:2"], exit_code=1)
    assert "No invoice was created." in output
    assert not (pytm_home / "invoices").exists()
    assert invoice_config() == before


def test_missing_details_are_asked_once(manual, pytm_home):
    run("config", "user", "--name", "", "--hourly-rate", "")
    given = [*CLIENT, (REVIEW, "y")]
    options = ["--task=Design:2"]
    asked = [("Your name", "Ada"), ("Your hourly rate in USD", "60")]
    output = manual(given[0], *asked, *given[1:], options=options)
    assert "Saved for your next invoices: your name, your hourly rate" in output
    manual(*given, options=options)


def test_tracked_time_is_not_touched(manual, pytm_home):
    run("start", "design", "-p", "site")
    run("stop")
    before = data_handler.load_data()
    manual(*CLIENT, (REVIEW, "y"), options=["--task=design:2"])
    assert data_handler.load_data() == before
