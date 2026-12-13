"""
Tests that the same time is never invoiced twice, unless that's asked for.
"""

import datetime

import pytest
from click.testing import CliRunner
from rich.prompt import Prompt

from PyTM import settings
from PyTM.cli import cli
from PyTM.core import data_handler, invoice_handler


def run(*args, exit_code=0):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == exit_code, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result.output


def track(task, hours, project="site"):
    """Sets a task's total time."""
    run("start", task, "-p", project)
    run("task", "edit", task, "--duration", str(hours))
    run("stop")


def invoice(*options, project="site", exit_code=0):
    return run(
        "invoice", "auto", project, "--non-interactive", *options, exit_code=exit_code
    )


def billed(pytm_home, name):
    """The task names and hours on a saved invoice."""
    html = (pytm_home / "invoices" / name).read_text()
    cells = [
        line.split(">", 1)[1].split("<")[0]
        for line in html.splitlines()
        if line.strip().startswith('<td class="p-2')
    ]
    return {cells[i]: float(cells[i + 2]) for i in range(0, len(cells), 5)}


@pytest.fixture()
def site(pytm_home):
    run("config", "user", "--name", "Ada", "--hourly-rate", "50")
    track("design", 2)
    run("config", "project", "site", "--client-name", "Acme")
    return pytm_home


def test_the_next_invoice_only_has_new_time(site):
    track("build", 1)
    invoice()
    track("design", 3.5)
    track("docs", 4)
    output = invoice()
    assert "Left out 3h 00m 00s" in output
    assert "invoice 13" in output
    assert billed(site, "Invoice.html") == {"Design": 2, "Build": 1}
    assert billed(site, "Invoice-14.html") == {"Design": 1.5, "Docs": 4}


def test_nothing_new_means_no_invoice(site):
    run("start", "leftover")  # a task without time isn't a reason either
    run("stop")
    run("start", "idea")
    run("task", "abort")
    invoice()
    output = invoice(exit_code=1)
    assert "no new time since invoice 13" in output
    assert "pytm invoice undo site" in output
    assert len(list((site / "invoices").iterdir())) == 1
    state = data_handler.load_data(settings.state_filepath)
    assert state["config"]["invoice"]["invoice_number"] == "14"


def test_a_running_task_is_billed_for_the_rest_later(site, monkeypatch):
    live = {"hours": 1}
    monkeypatch.setattr(
        "PyTM.core.task_handler.live_seconds",
        lambda task: live["hours"] * 3600 if task["status"] == "running" else 0,
    )
    run("start", "design")
    invoice()
    live["hours"] = 4
    invoice()
    assert billed(site, "Invoice.html") == {"Design": 3}
    assert billed(site, "Invoice-14.html") == {"Design": 3}


def test_time_too_short_to_bill_is_not_lost(site):
    invoice()
    track("design", 2 + 15 / 3600)  # 0.01 hours is 36 seconds
    invoice(exit_code=1)
    track("design", 2 + 30 / 3600)
    invoice()
    assert billed(site, "Invoice-14.html") == {"Design": 0.01}


def test_a_correction_below_the_invoiced_time_is_settled_later(site):
    invoice()
    track("design", 1.5)
    track("build", 1)
    assert "30m 00s less than what was invoiced" in invoice()
    assert billed(site, "Invoice-14.html") == {"Build": 1}
    track("design", 4)
    invoice()
    assert billed(site, "Invoice-15.html") == {"Design": 2}


def test_records_follow_renames_but_not_a_new_task_with_an_old_name(site):
    invoice()
    run("task", "rename", "design", "look")
    run("project", "rename", "site", "shop")
    track("design", 1, project="shop")
    invoice(project="shop")
    assert billed(site, "Invoice-14.html") == {"Design": 1}


def test_undo_makes_only_the_last_invoice_billable_again(site):
    invoice()
    track("design", 5)
    invoice()
    output = run("invoice", "undo", "site")
    assert "3h 00m 00s of invoice 14" in output
    assert "--invoice-number 14" in output
    invoice()
    assert billed(site, "Invoice-15.html") == {"Design": 3}
    run("invoice", "undo", "site")
    run("invoice", "undo", "site")
    assert "no recorded invoices" in run("invoice", "undo", "site", exit_code=1)
    assert "invoiced" not in data_handler.load_data()["site"]["tasks"]["design"]


def test_mark_until_a_day(site):
    def backdate(data):
        for session in data["site"]["tasks"]["design"]["sessions"]:
            for key in ("start", "end"):
                session[key] = "2026-01-31 23:00:00"
        return data

    data_handler.update(backdate)
    track("design", 5)
    assert "no uninvoiced time" in run(
        "invoice", "mark", "site", "--until", "2026-01-30", exit_code=1
    )
    output = run("invoice", "mark", "site", "--until", "2026-01-31")
    assert "Marked 2h 00m 00s" in output
    run("invoice", "mark", "site", "--until", "2026-01-31", exit_code=1)
    invoice()
    assert billed(site, "Invoice.html") == {"Design": 3}


def test_mark_everything_and_undo_it(site):
    run("invoice", "mark", "site")
    assert "time marked as invoiced" in invoice(exit_code=1)
    run("invoice", "undo", "site")
    invoice()
    assert billed(site, "Invoice.html") == {"Design": 2}


def test_an_invoice_from_before_this_was_recorded_gets_a_warning(site):
    track("api", 1, project="other")
    assert "may already be an invoice" not in invoice()

    def as_before(data):
        del data["site"]["tasks"]["design"]["invoiced"]
        return data

    data_handler.update(as_before)
    output = invoice()
    assert "may already be an invoice for this project (Invoice.html)" in output
    assert "pytm invoice mark 'site'" in output
    assert "may already be" not in invoice(project="other")


def test_a_change_during_the_review_stops_the_invoice(site, monkeypatch):
    def ask(message, default=None, **kwargs):
        invoice()  # in another terminal
        return "y"

    monkeypatch.setattr(Prompt, "ask", ask)
    output = run("invoice", "auto", "site", exit_code=1)
    assert "changed in the meantime" in output
    assert len(list((site / "invoices").iterdir())) == 1


def test_cancelling_the_review_records_nothing(site, monkeypatch):
    monkeypatch.setattr(Prompt, "ask", lambda *args, **kwargs: "n")
    run("invoice", "auto", "site", exit_code=1)
    assert invoice_handler.last_invoice(data_handler.load_data()["site"]) is None


def test_summary_shows_what_still_has_to_be_invoiced(site):
    assert "Not invoiced yet" not in run("project", "summary")
    invoice()
    track("design", 2.5)
    output = run("project", "summary")
    assert "Total time: 2h 30m 00s" in output
    assert "Not invoiced yet: 30m 00s" in output
    assert f"{datetime.date.today()}" in output


def test_an_untitled_old_invoice_only_warns_for_the_project_it_is_about(site):
    """Before 0.0.20, an invoice had no project title unless one was set."""
    invoice()
    path = site / "invoices" / "Invoice.html"
    path.write_text(path.read_text().replace("Project: site<", "Project: <"))
    run("invoice", "undo", "site")
    track("api_docs", 1, project="other")
    assert "may already be" not in invoice(project="other")
    assert "may already be an invoice for this project" in invoice()
