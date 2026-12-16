"""
An invoice in USD, with no tax or due date, must look exactly as it did
before currencies and tax existed. The expected files were made with 0.0.21.
"""

import datetime
import pathlib

import pytest
from click.testing import CliRunner
from rich.prompt import Prompt

from PyTM.cli import cli
from PyTM.core import data_handler, invoice_handler

EXPECTED = pathlib.Path(__file__).parent / "expected"
NOW = datetime.datetime(2026, 12, 3, 10, 30)


class FrozenDateTime(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


class FrozenModule:
    """Stands in for the `datetime` module, with `now()` frozen."""

    date = datetime.date
    timedelta = datetime.timedelta
    datetime = FrozenDateTime


def task(seconds, status="paused"):
    return {
        "created_at": "2026-11-02 09:00:00",
        "status": status,
        "duration": seconds,
        "since": "",
        "sessions": [
            {"start": "2026-11-02 09:00:00", "end": "2026-11-02 09:00:00", "delta": 0}
        ],
    }


@pytest.fixture()
def usd_invoice(pytm_home, monkeypatch):
    monkeypatch.setattr(invoice_handler, "datetime", FrozenModule)
    monkeypatch.setattr(
        "PyTM.commands.invoice.webbrowser.open", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(Prompt, "ask", lambda *args, default=None, **kwargs: "y")
    runner = CliRunner()
    runner.invoke(cli, ["status"])
    data_handler.save_data(
        {
            "website": {
                "created_at": "2026-11-02 09:00:00",
                "status": "paused",
                "tasks": {
                    "login-page": task(9000),
                    "Feature/Search": task(5432.1),
                    "dropped": task(1800, status="aborted"),
                },
            }
        }
    )
    for args in (
        ["config", "user", "--name", "Ada", "--email", "ada@example.com"],
        ["config", "user", "--hourly-rate", "62.5"],
        ["config", "project", "website", "--client-name", "Acme", "--title", "Site"],
        ["config", "invoice", "--foot-note", "Thanks!"],
    ):
        assert runner.invoke(cli, args).exit_code == 0
    result = runner.invoke(
        cli, ["invoice", "auto", "website", "--discount", "12.5"], terminal_width=100
    )
    assert result.exit_code == 0, result.output
    html = (pytm_home / "invoices" / "Invoice.html").read_text()
    return html, result.output.replace(str(pytm_home), "~/.pytm")


def check(name, actual):
    path = EXPECTED / name
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual)
        pytest.fail(f"Wrote {path}; check it and run the tests again.")
    assert actual == path.read_text()


def test_the_usd_invoice_file_is_unchanged(usd_invoice):
    check("usd-invoice.html", usd_invoice[0])


def test_the_usd_review_is_unchanged(usd_invoice):
    check("usd-review.txt", usd_invoice[1])
