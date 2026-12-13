"""
End-to-end tests for what a client ends up being billed: which tasks
accrue time, and what the generated invoice says.
"""

import datetime

import pytest
from click.testing import CliRunner

from PyTM import settings
from PyTM.cli import cli
from PyTM.core import data_handler


def run(*args, exit_code=0):
    result = CliRunner().invoke(cli, list(args), input="")
    assert result.exit_code == exit_code, result.output
    # A ClickException surfaces as SystemExit; anything else is a traceback.
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result


def tasks_of(project_name):
    return data_handler.load_data()[project_name]["tasks"]


def state():
    return data_handler.load_data(settings.state_filepath)


def rewind(project_name, task_name, hours):
    """Makes a running task look like it was started `hours` ago."""
    since = f"{datetime.datetime.now() - datetime.timedelta(hours=hours)}"

    def change(data):
        task = data[project_name]["tasks"][task_name]
        task["since"] = since
        task["sessions"][-1]["start"] = since
        return data

    data_handler.update(change)


def invoice(*args, exit_code=0):
    return run("invoice", "auto", *args, "--non-interactive", exit_code=exit_code)


def invoices(pytm_home):
    folder = pytm_home / "invoices"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_task_start_pauses_the_running_task(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "a")
    result = run("task", "start", "b")
    assert tasks_of("demo")["a"]["status"] == settings.PAUSED
    assert tasks_of("demo")["b"]["status"] == settings.STARTED
    assert "Paused task: a" in result.output


def test_task_start_on_the_running_task_leaves_it_alone(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "a")
    before = tasks_of("demo")["a"]
    result = run("task", "start", "a")
    assert tasks_of("demo")["a"] == before
    assert "Paused" not in result.output


def test_project_start_pauses_the_task_of_the_previous_project(pytm_home):
    run("project", "start", "one")
    run("task", "start", "a")
    result = run("project", "start", "two")
    assert tasks_of("one")["a"]["status"] == settings.PAUSED
    assert "Paused task: a (one)" in result.output


def test_project_start_on_the_active_project_keeps_its_task(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "a")
    run("project", "start", "demo")
    assert tasks_of("demo")["a"]["status"] == settings.STARTED
    assert state()[settings.CURRENT_TASK] == "a"


def test_forgotten_task_is_reported_with_a_way_to_correct_it(pytm_home):
    run("project", "start", "one")
    run("task", "start", "a")
    rewind("one", "a", hours=30)
    result = run("project", "start", "two")
    assert "long session" in result.output
    assert "pytm task edit" in result.output


@pytest.mark.parametrize(
    "command, status",
    [
        ("finish", settings.FINISHED),
        ("pause", settings.PAUSED),
        ("abort", settings.ABORTED),
    ],
)
def test_stopping_a_project_stops_every_task_in_it(pytm_home, command, status):
    run("project", "start", "demo")
    run("task", "start", "a")

    # Stores written by 0.0.18 and earlier can have a second running task.
    def add_leftover(data):
        data["demo"]["tasks"]["leftover"] = dict(data["demo"]["tasks"]["a"])
        return data

    data_handler.update(add_leftover)
    run("project", command)
    assert data_handler.load_data()["demo"]["status"] == status
    assert tasks_of("demo")["a"]["status"] == status
    assert tasks_of("demo")["leftover"]["status"] == settings.PAUSED
    assert state()[settings.CURRENT_PROJECT] == ""
    assert state()[settings.CURRENT_TASK] == ""


def test_project_remove_clears_the_active_task(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "a")
    run("project", "remove", "demo")
    assert state()[settings.CURRENT_TASK] == ""


def test_task_remove_in_another_project_keeps_the_active_task(pytm_home):
    run("project", "start", "other")
    run("task", "start", "a")
    run("project", "start", "demo")
    run("task", "start", "a")
    run("task", "remove", "other", "a")
    assert state()[settings.CURRENT_TASK] == "a"
    run("task", "remove", "demo", "a")
    assert state()[settings.CURRENT_TASK] == ""


def test_edit_on_a_running_task_sets_the_total_as_of_now(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "a")
    rewind("demo", "a", hours=3)
    run("task", "edit", "a", "--duration", "1")
    run("task", "finish")
    task = tasks_of("demo")["a"]
    assert task["duration"] == pytest.approx(3600, abs=5)
    logged = sum(
        (
            s["delta"]
            if "delta" in s
            else (
                datetime.datetime.fromisoformat(s["end"])
                - datetime.datetime.fromisoformat(s["start"])
            ).total_seconds()
        )
        for s in task["sessions"]
    )
    assert logged == pytest.approx(task["duration"])


@pytest.mark.parametrize("hours", ["-3", "nan", "inf"])
def test_edit_rejects_an_impossible_duration(pytm_home, hours):
    run("project", "start", "demo")
    run("task", "start", "a")
    before = tasks_of("demo")["a"]
    run("task", "edit", "a", f"--duration={hours}", exit_code=2)
    assert tasks_of("demo")["a"] == before


def test_resuming_a_legacy_task_keeps_its_earlier_time_in_today(pytm_home):
    run("project", "start", "demo")
    now = f"{datetime.datetime.now()}"

    # As written by 0.0.17 and earlier: no `sessions`.
    def add_legacy(data):
        data["demo"]["tasks"]["old"] = {
            "created_at": now,
            "status": settings.FINISHED,
            "duration": 7200,
            "since": "",
            "finished_at": now,
        }
        return data

    data_handler.update(add_legacy)
    run("task", "start", "old")
    run("task", "finish")
    assert "Total: 2 hours 00 mins" in run("today").output


def test_not_billable_project_is_only_invoiced_with_force(pytm_home):
    run("project", "start", "demo")
    run("config", "project", "demo", "--not-billable", "--non-interactive")
    result = invoice("demo", "--hourly-rate", "1", exit_code=1)
    assert "not billable" in result.output
    assert invoices(pytm_home) == []
    invoice("demo", "--hourly-rate", "1", "--force")
    assert invoices(pytm_home) == ["Invoice.html"]


def test_running_task_is_counted_in_summaries_and_invoice(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "a")
    rewind("demo", "a", hours=2)
    assert "2 hours 00 mins" in run("project", "summary", "demo").output
    assert "2 hours 00 mins" in run("summary").output
    result = invoice("demo", "--title", "Inv", "--hourly-rate", "100")
    assert "still running" in result.output
    assert "200." in (pytm_home / "invoices" / "Inv.html").read_text()
    # Reporting on a task must not stop it.
    assert tasks_of("demo")["a"]["status"] == settings.STARTED


def test_invoice_leaves_out_aborted_tasks(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "good")
    run("task", "finish")
    run("task", "edit", "good", "--duration", "1")
    run("task", "start", "scrapped")
    run("task", "abort")
    run("task", "edit", "scrapped", "--duration", "5")
    invoice("demo", "--title", "Inv", "--hourly-rate", "100")
    html = (pytm_home / "invoices" / "Inv.html").read_text()
    assert "Good" in html
    assert "Scrapped" not in html
    assert "500.00" not in html


def test_invoices_never_overwrite_each_other(pytm_home):
    run("project", "start", "demo")
    for _ in range(3):
        invoice("demo", "--title", "Inv", "--hourly-rate", "1", "--invoice-number", "7")
    assert invoices(pytm_home) == ["Inv-7-2.html", "Inv-7.html", "Inv.html"]


@pytest.mark.parametrize(
    "title, filename",
    [("Inv 1/2", "Inv 1-2.html"), ("../../x", "-..-x.html"), ("", "Invoice.html")],
)
def test_invoice_title_is_made_safe_for_a_filename(pytm_home, title, filename):
    run("project", "start", "demo")
    invoice("demo", "--title", title, "--hourly-rate", "1")
    assert invoices(pytm_home) == [filename]


@pytest.mark.parametrize(
    "flags, message",
    [
        ([], "No hourly rate set"),
        (["--hourly-rate", "$100"], "Hourly rate must be"),
        (["--hourly-rate", "nan"], "Hourly rate must be"),
        (["--hourly-rate", "1", "--discount", "ten"], "Discount must be"),
        (["--hourly-rate", "1", "--project-date", "soon"], "Project date must"),
    ],
)
def test_bad_invoice_input_is_reported_without_using_a_number(
    pytm_home, flags, message
):
    run("config", "invoice", "--non-interactive", "--invoice-number", "20")
    run("project", "start", "demo")
    result = invoice("demo", *flags, exit_code=1)
    assert message in result.output
    assert invoices(pytm_home) == []
    assert state()["config"]["invoice"]["invoice_number"] == "20"


def test_invoice_advances_only_the_number_in_the_saved_config(pytm_home):
    run("config", "user", "--non-interactive", "--name", "Me", "--hourly-rate", "50")
    run("config", "invoice", "--non-interactive", "--invoice-number", "20")
    run("project", "start", "demo")
    invoice("demo", "--title", "One-off", "--hourly-rate", "99", "--user-name", "Z")
    config = state()["config"]
    assert config["invoice"]["invoice_number"] == "21"
    assert config["invoice"]["title"] == "Invoice"
    assert config["user"]["hourly_rate"] == "50"
    assert config["user"]["name"] == "Me"


def test_invoice_number_advances_without_any_invoice_config(pytm_home):
    run("project", "start", "demo")
    for _ in range(2):
        invoice("demo", "--title", "Inv", "--hourly-rate", "1")
    assert invoices(pytm_home) == ["Inv-14.html", "Inv.html"]
    folder = pytm_home / "invoices"
    assert "Invoice 13<" in (folder / "Inv.html").read_text()
    assert "Invoice 14<" in (folder / "Inv-14.html").read_text()


def test_manual_invoice_rejects_bad_hours(pytm_home):
    result = run(
        "invoice", "manual", "--non-interactive", "--hourly-rate", "1",
        "--task", "Design:two", exit_code=1,
    )  # fmt: skip
    assert "Hours for task 'Design' must be" in result.output


def test_invoice_text_is_escaped(pytm_home):
    run("project", "start", "demo")
    run("task", "start", "<i>r&d</i>")
    run("task", "finish")
    invoice(
        "demo", "--title", "Inv", "--hourly-rate", "1", "--client-name", "A <b>& Co"
    )
    html = (pytm_home / "invoices" / "Inv.html").read_text()
    assert "A &lt;b&gt;&amp; Co" in html
    assert "&lt;I&gt;R&amp;D&lt;/I&gt;" in html


@pytest.mark.parametrize(
    "hours, rate, fee",
    [
        (1 / 3, "100", "33.00"),  # 0.33 h, not the exact 33.33
        (2 / 3, "100", "67.00"),  # 0.67 h
        (0.25, "84.50", "21.13"),  # 21.125: halves round up
        (1.005, "100", "101.00"),  # 1.005 h shows as 1.01
    ],
)
def test_fee_is_the_displayed_hours_times_the_rate(pytm_home, hours, rate, fee):
    run(
        "invoice", "manual", "--non-interactive", "--title", "Inv",
        "--hourly-rate", rate, "--task", f"Design:{hours}",
    )  # fmt: skip
    html = (pytm_home / "invoices" / "Inv.html").read_text()
    assert f">{fee}</td>" in html
    assert f">{fee}$</td>" in html  # subtotal


def test_invoice_lines_add_up_to_the_subtotal(pytm_home):
    # Each is 0.333.. of a unit: unrounded they'd total 1.00, not 0.99.
    tasks = [x for n in "abc" for x in ("--task", f"{n}:{1 / 3}")]
    run(
        "invoice", "manual", "--non-interactive", "--title", "Inv",
        "--hourly-rate", "1", *tasks,
    )  # fmt: skip
    html = (pytm_home / "invoices" / "Inv.html").read_text()
    assert html.count(">0.33</td>") == 6  # hours and fee, three times
    assert "0.99$" in html
