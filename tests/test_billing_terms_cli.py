"""
Rates per project, currencies, tax, due dates and `invoice auto --until`.
The figures in these tests were worked out by hand.
"""

import datetime

import pytest
from click.testing import CliRunner
from rich.prompt import Confirm, Prompt

from PyTM import settings
from PyTM.cli import cli
from PyTM.core import data_handler, invoice_handler

NOW = datetime.datetime(2026, 12, 3, 10, 30)


class FrozenDate(datetime.date):
    @classmethod
    def today(cls):
        return NOW.date()


class FrozenDateTime(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


class FrozenModule:
    """Stands in for the `datetime` module, with today frozen at NOW."""

    timedelta = datetime.timedelta
    date = FrozenDate
    datetime = FrozenDateTime


def run(*args, exit_code=0):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == exit_code, result.output
    return result.output


def session(start, end):
    return {"start": start, "end": end}


def task(*sessions, status="paused"):
    seconds = sum(
        (
            datetime.datetime.fromisoformat(end)
            - datetime.datetime.fromisoformat(start)
        ).total_seconds()
        for start, end in sessions
    )
    return {
        "created_at": sessions[0][0],
        "status": status,
        "duration": seconds,
        "since": "",
        "sessions": [session(start, end) for start, end in sessions],
    }


@pytest.fixture()
def frozen(pytm_home, monkeypatch):
    monkeypatch.setattr(invoice_handler, "datetime", FrozenModule)
    monkeypatch.setattr("PyTM.commands.invoice.datetime", FrozenModule)
    monkeypatch.setattr(
        "PyTM.commands.invoice.webbrowser.open", lambda *args, **kwargs: None
    )
    run("status")
    return pytm_home


@pytest.fixture()
def api(frozen):
    """
    November: 3h, 1.5h, and 1h of a session that ends at 01:00 on 1
    December. December: the other hour of that session, 2h, and 1h of docs.
    """
    data_handler.save_data(
        {
            "api": {
                "created_at": "2026-11-10 09:00:00",
                "status": "paused",
                "tasks": {
                    "endpoints": task(
                        ("2026-11-10 09:00:00", "2026-11-10 12:00:00"),
                        ("2026-11-28 14:00:00", "2026-11-28 15:30:00"),
                        ("2026-11-30 23:00:00", "2026-12-01 01:00:00"),
                        ("2026-12-02 10:00:00", "2026-12-02 12:00:00"),
                    ),
                    "docs": task(("2026-12-02 13:00:00", "2026-12-02 14:00:00")),
                },
            }
        }
    )
    run(
        "config", "user", "--name", "Ada", "--currency", "eur", "--hourly-rate", "60",
        "--tax-label", "VAT", "--tax-percent", "19", "--payment-days", "14",
    )  # fmt: skip
    run("config", "project", "api", "--client-name", "Acme GmbH")
    return frozen


def invoice_file(home, name="Invoice.html"):
    html = (home / "invoices" / name).read_text()
    return " ".join(html.split())  # one line, so cells can be matched


def cell(label, value):
    return f'<td class="py-1">{label}</td> <td class="text-right py-1">{value}</td>'


def test_november_in_eur_with_vat_billed_on_3_december(api):
    run("invoice", "auto", "api", "--until", "2026-11-30", "--discount", "30",
        "--non-interactive")  # fmt: skip

    html = invoice_file(api)
    # 3h + 1.5h + 1h before midnight = 5.50h at 60 EUR = 330.00
    assert ">Endpoints</td>" in html and ">5.50</td>" in html
    assert ">Docs</td>" not in html
    assert ">60.00 EUR</td>" in html
    assert cell("Subtotal:", "330.00 EUR") in html
    assert cell("Discount:", "30.00 EUR") in html
    # 19% of 300.00
    assert cell("VAT (19%):", "57.00 EUR") in html
    assert cell("<strong>Total:</strong>", "357.00 EUR") in html
    assert 'Date: 2026-12-03</p> <p class="text-sm">Due: 2026-12-17</p>' in html
    assert "$" not in html.split("<style>")[0] + html.split("</style>")[1]

    # The next invoice has December's time only: 1h + 2h of endpoints, 1h of
    # docs = 4.00h, 240.00 EUR, and 45.60 VAT.
    run("invoice", "auto", "api", "--non-interactive")
    html = invoice_file(api, "Invoice-14.html")
    assert ">3.00</td>" in html and ">1.00</td>" in html
    assert cell("Subtotal:", "240.00 EUR") in html
    assert cell("VAT (19%):", "45.60 EUR") in html
    assert cell("<strong>Total:</strong>", "285.60 EUR") in html

    run("invoice", "auto", "api", "--non-interactive", exit_code=1)


def test_until_with_no_time_up_to_that_day(api):
    output = run("invoice", "auto", "api", "--until", "2026-11-01",
                 "--non-interactive", exit_code=1)  # fmt: skip
    assert "no time to invoice up to 2026-11-01" in output
    assert not (api / "invoices").exists()


def test_until_and_invoice_mark_agree(api):
    run("invoice", "mark", "api", "--until", "2026-11-30")
    invoiced = data_handler.load_data()["api"]["tasks"]["endpoints"]["invoiced"]
    assert invoiced[0]["seconds"] == 5.5 * 3600


def test_a_running_timer_isnt_billed_past_until(api):
    data = data_handler.load_data()
    data["api"]["tasks"]["docs"].update(status="running", since="2026-12-03 10:00:00")
    data["api"]["tasks"]["docs"]["sessions"].append(
        session("2026-12-03 10:00:00", None)
    )
    data_handler.save_data(data)

    output = run("invoice", "auto", "api", "--until", "2026-11-30", "--non-interactive")

    assert "still running" not in output
    assert ">Docs</td>" not in invoice_file(api)


def test_tax_is_left_out_without_a_percent(frozen):
    data_handler.save_data(
        {"site": {"created_at": "2026-12-01 09:00:00", "status": "paused",
                  "tasks": {"a": task(("2026-12-01 09:00:00", "2026-12-01 11:00:00"))}}}
    )  # fmt: skip
    run("config", "user", "--name", "Ada", "--hourly-rate", "50", "--tax-label", "VAT")
    run("invoice", "auto", "site", "--non-interactive")
    html = invoice_file(frozen)
    assert "VAT" not in html and "Due:" not in html
    assert cell("<strong>Total:</strong>", "100.00$") in html


def test_a_project_can_have_no_tax(api):
    run("config", "project", "api", "--tax-percent", "none")
    run("invoice", "auto", "api", "--non-interactive")
    html = invoice_file(api)
    assert "VAT" not in html
    assert cell("<strong>Total:</strong>", "570.00 EUR") in html


def test_no_tax_on_a_discount_bigger_than_the_subtotal(api):
    run("invoice", "auto", "api", "--until", "2026-11-30", "--discount", "400",
        "--non-interactive")  # fmt: skip
    html = invoice_file(api)
    assert cell("VAT (19%):", "0.00 EUR") in html
    assert cell("<strong>Total:</strong>", "-70.00 EUR") in html


def test_yen_have_no_decimals(frozen):
    data_handler.save_data(
        {"site": {"created_at": "2026-12-01 09:00:00", "status": "paused",
                  "tasks": {"a": task(("2026-12-01 09:00:00", "2026-12-01 10:20:00"))}}}
    )  # fmt: skip
    run("config", "user", "--currency", "JPY", "--hourly-rate", "4999")
    run("invoice", "auto", "site", "--non-interactive")
    html = invoice_file(frozen)
    # 1.33h x 4999 = 6648.67, rounded to whole yen
    assert ">1.33</td>" in html and ">6,649</td>" in html
    assert cell("<strong>Total:</strong>", "6,649 JPY") in html


# A rate always goes with its currency


def test_a_project_in_another_currency_needs_its_own_rate(api):
    output = run("config", "project", "api", "--currency", "GBP", exit_code=1)
    assert "billed in GBP needs its own hourly rate" in output
    assert "currency" not in data_handler.load_data()["api"].get("meta", {})


def test_changing_a_project_currency_needs_a_new_rate(api):
    run("config", "project", "api", "--hourly-rate", "70")
    before = data_handler.load_data()["api"]["meta"]

    output = run("config", "project", "api", "--currency", "JPY", exit_code=1)
    assert "--hourly-rate too, in JPY" in output
    assert data_handler.load_data()["api"]["meta"] == before

    run("config", "project", "api", "--currency", "JPY", "--hourly-rate", "9000")
    run("invoice", "auto", "api", "--non-interactive")
    assert cell("Subtotal:", "85,500 JPY") in invoice_file(api)


def test_changing_currency_does_not_suggest_the_old_project_rate(api, monkeypatch):
    run("config", "project", "api", "--hourly-rate", "70")

    def ask(message, default=None, **kwargs):
        if message.startswith("Currency,"):
            return "JPY"
        if message == "Hourly rate in JPY":
            assert default == ""
            return "9000"
        return default

    monkeypatch.setattr(Prompt, "ask", ask)
    monkeypatch.setattr(Confirm, "ask", ask)
    run("config", "project", "api")
    meta = data_handler.load_data()["api"]["meta"]
    assert (meta["hourly_rate"], meta["currency"]) == ("9000", "JPY")


def test_a_project_rate_in_its_own_currency(api):
    run("config", "project", "api", "--currency", "gbp", "--hourly-rate", "40")
    run("invoice", "auto", "api", "--until", "2026-11-30", "--non-interactive")
    html = invoice_file(api)
    assert ">40.00 GBP</td>" in html
    assert cell("Subtotal:", "220.00 GBP") in html


def test_a_project_rate_keeps_its_currency_when_yours_changes(api):
    run("config", "project", "api", "--hourly-rate", "70")
    run("config", "user", "--currency", "USD", "--hourly-rate", "80")

    run("invoice", "auto", "api", "--non-interactive")

    html = invoice_file(api)
    assert ">70.00 EUR</td>" in html
    meta = data_handler.load_data()["api"]["meta"]
    assert (meta["hourly_rate"], meta["currency"]) == ("70", "EUR")


def test_another_currency_on_one_invoice_needs_a_rate_too(api):
    output = run("invoice", "auto", "api", "--currency", "USD", "--non-interactive",
                 exit_code=1)  # fmt: skip
    assert "The hourly rate 60 is in EUR" in output
    assert "--hourly-rate too, in USD" in output

    run("invoice", "auto", "api", "--currency", "USD", "--hourly-rate", "65",
        "--non-interactive")  # fmt: skip
    assert ">65.00$</td>" in invoice_file(api)


def test_a_rate_asked_for_another_currency_is_kept_with_the_project(api, monkeypatch):
    data = data_handler.load_data()
    data["api"]["meta"]["currency"] = "GBP"  # as left by an older setting
    data_handler.save_data(data)
    answers = {
        "Your hourly rate in GBP": "45",
        "\nCreate this invoice? (y)es, (e)dit, (n)o": "y",
    }
    asked = []

    def ask(message, default=None, **kwargs):
        asked.append(message)
        return answers.get(message, default)

    monkeypatch.setattr(Prompt, "ask", ask)

    run("invoice", "auto", "api")

    assert "Your hourly rate in GBP" in asked
    meta = data_handler.load_data()["api"]["meta"]
    assert (meta["hourly_rate"], meta["currency"]) == ("45", "GBP")
    user = data_handler.load_data(settings.state_filepath)["config"]["user"]
    assert user["hourly_rate"] == "60"


def test_changing_a_rate_says_what_it_applies_to(api):
    output = run("config", "project", "api", "--hourly-rate", "70")
    # 8.5h of endpoints and 1h of docs aren't invoiced yet
    assert "9h 30m 00s not invoiced yet will be billed at 70 EUR an hour" in output
    output = run("config", "user", "--hourly-rate", "65")
    assert "not invoiced yet" not in output  # the project has its own rate


@pytest.mark.parametrize(
    "args, message",
    [
        (["--currency", "EUE"], "'EUE' isn't a currency code"),
        (["--tax-percent", "120"], "from 0 to 100"),
        (["--tax-percent", "none"], "from 0 to 100"),
        (["--payment-days", "two weeks"], "whole number"),
    ],
)
def test_config_user_refuses_what_it_cant_use(frozen, args, message):
    output = run("config", "user", *args, exit_code=1)
    assert message in output


def test_config_show_has_the_billing_settings(api):
    output = run("config", "show")
    for text in (
        "Currency: EUR",
        "Hourly rate in EUR: 60",
        "Tax name: VAT",
        "Tax percent: 19",
        "Days to pay: 14",
    ):
        assert text in output


# Renaming lines in the review


def test_lines_can_be_renamed_for_the_invoice_only(api, monkeypatch):
    script = [
        ("\nCreate this invoice? (y)es, (e)dit, (n)o", "e"),
        ("Number to change, or Enter to go back", None),
        ("Name on the invoice", "API endpoints"),
        ("Description", "Orders and refunds"),
        ("Number to change, or Enter to go back", ""),
        ("\nCreate this invoice? (y)es, (e)dit, (n)o", "y"),
    ]
    from PyTM.commands.invoice import INVOICE_FIELDS

    line = str(len(INVOICE_FIELDS) + 1)  # the first line: endpoints
    script[1] = (script[1][0], line)

    def ask(message, default=None, **kwargs):
        question, answer = script.pop(0)
        assert message == question
        return default if answer is None else answer

    monkeypatch.setattr(Prompt, "ask", ask)

    output = run("invoice", "auto", "api", "--until", "2026-12-31")

    assert script == []
    assert "Line: Endpoints" in output
    html = invoice_file(api)
    assert ">API endpoints</td>" in html and ">Orders and refunds</td>" in html
    assert ">Docs</td>" in html and ">Endpoints</td>" not in html
    assert html.index(">API endpoints</td>") < html.index(">8.50</td>")
    data = data_handler.load_data()["api"]["tasks"]
    assert "endpoints" in data and data["endpoints"]["invoiced"]
    assert "name" not in data["endpoints"]


# A correction can't be placed on a day


@pytest.fixture()
def corrected(frozen):
    """
    A timer forgotten on 28 November ran 14h for 4h of work, and was
    corrected on 1 December. Then 3h were worked on 2 December.
    """
    endpoints = task(
        ("2026-11-28 09:00:00", "2026-11-28 23:00:00"),
        ("2026-12-02 09:00:00", "2026-12-02 12:00:00"),
    )
    endpoints["sessions"].insert(
        1,
        {"start": "2026-12-01 10:00:00", "end": "2026-12-01 10:00:00", "delta": -36000},
    )
    endpoints["duration"] -= 36000
    data_handler.save_data(
        {"api": {"created_at": "2026-11-28 09:00:00", "status": "paused",
                 "tasks": {"endpoints": endpoints}}}
    )  # fmt: skip
    run("config", "user", "--name", "Ada", "--hourly-rate", "50")
    return frozen


def test_until_refuses_a_correction_made_after_that_day(corrected):
    output = run("invoice", "auto", "api", "--until", "2026-11-30",
                 "--non-interactive", exit_code=1)  # fmt: skip
    assert "endpoints was corrected by -10h 00m 00s on 2026-12-01" in output
    assert "--force" in output
    assert not (corrected / "invoices").exists()

    output = run("invoice", "auto", "api", "--until", "2026-11-30",
                 "--non-interactive", "--force")  # fmt: skip
    assert "corrected by -10h 00m 00s on 2026-12-01" in output


def test_until_review_points_out_a_correction_made_after_that_day(
    corrected, monkeypatch
):
    monkeypatch.setattr(Prompt, "ask", lambda *args, default=None, **kwargs: "y")
    output = run("invoice", "auto", "api", "--until", "2026-11-30")
    assert "corrected by -10h 00m 00s on 2026-12-01" in output


def test_mark_until_points_out_a_correction_made_after_that_day(corrected):
    output = run("invoice", "mark", "api", "--until", "2026-11-30")
    assert "corrected by -10h 00m 00s on 2026-12-01" in output


def test_until_says_what_is_left_for_later(api):
    output = run("invoice", "auto", "api", "--until", "2026-11-30", "--non-interactive")
    assert "Left for a later invoice: 4h 00m 00s tracked after 2026-11-30." in output


# A rate is only remembered in the currency it's for


def test_a_rate_typed_for_another_currency_on_one_invoice_isnt_saved(
    frozen, monkeypatch
):
    answers = {
        "Your name": "Ada",
        "Your hourly rate in GBP": "45",
        "Client name": "Acme",
        "Project title": "Site",
        "Task name": "Design",
        "Hours worked, like 2.5 or 1h30m": "2",
        "\nCreate this invoice? (y)es, (e)dit, (n)o": "y",
    }
    monkeypatch.setattr(
        Prompt,
        "ask",
        lambda message, default=None, **kwargs: answers.get(message, default),
    )
    monkeypatch.setattr("PyTM.commands.invoice.Confirm.ask", lambda *a, **k: False)

    output = run("invoice", "manual", "--currency", "GBP")

    user = data_handler.load_data(settings.state_filepath)["config"]["user"]
    assert "hourly_rate" not in user
    assert user["name"] == "Ada"
    assert "isn't saved" in output
    assert ">45.00 GBP</td>" in invoice_file(frozen)


def test_changing_your_currency_needs_your_rate_too(frozen):
    run("config", "user", "--hourly-rate", "60")

    output = run("config", "user", "--currency", "EUR", exit_code=1)

    assert "Your hourly rate 60 is in USD" in output
    assert "--hourly-rate too, in EUR" in output
    run("config", "user", "--currency", "EUR", "--hourly-rate", "55")
    user = data_handler.load_data(settings.state_filepath)["config"]["user"]
    assert (user["currency"], user["hourly_rate"]) == ("EUR", "55")
