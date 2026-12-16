"""Asking for values, and checking what was typed or passed."""

import datetime
import math

import click
from rich.markup import escape
from rich.prompt import Confirm, Prompt

from PyTM.console import console
from PyTM.core import invoice_handler, money
from PyTM.core.durations import parse_hours

LOGO_TYPES = "PNG, JPEG, SVG, GIF or WebP"


def prompt_value(value, message, default="", non_interactive=False, check=None):
    """
    Returns `value` when it was already supplied (e.g. via a CLI flag).
    Otherwise, in non-interactive mode it falls back to `default` instead
    of blocking on stdin; in interactive mode it prompts.

    `check` raises a `ClickException` for an invalid answer. A prompted one
    is then asked again, so one typo doesn't throw away all the others.
    """
    prompting = value is None and not non_interactive
    while True:
        if prompting:
            answer = Prompt.ask(message, default=default, show_default=bool(default))
        else:
            answer = default if value is None else value
        try:
            if check:
                check(answer)
            return answer
        except click.ClickException as error:
            if not prompting:
                raise
            console.print(f"[red]{escape(error.message)}[/red]")


def confirm_value(value, message, default=True, non_interactive=False):
    """
    Confirm.ask counterpart to `prompt_value`.
    """
    if value is not None:
        return value
    if non_interactive:
        return default
    return Confirm.ask(message, default=default)


def parse_amount(value, label):
    """
    Validates a number that ends up on an invoice, so a typo is reported
    instead of crashing (or billing `nan`).
    """
    try:
        amount = float(value)
    except ValueError:
        amount = math.nan
    if not math.isfinite(amount) or amount < 0:
        raise click.ClickException(
            f"{label} must be a number, 0 or higher; got '{value}'."
        )
    return amount


def parse_hourly_rate(value):
    if not str(value).strip():
        raise click.ClickException(
            "No hourly rate set. Pass --hourly-rate, or save one with "
            "`pytm config user` or `pytm config project PROJECT_NAME`."
        )
    return parse_amount(value, "Hourly rate")


def parse_currency(value):
    """The currency code, in capitals."""
    try:
        return money.currency(value)
    except ValueError as error:
        raise click.ClickException(str(error))


def parse_tax_percent(value):
    """A percentage from 0 to 100, or nothing for no tax."""
    if not str(value).strip():
        return ""
    try:
        percent = money.amount(value)
    except ValueError:
        percent = None
    if percent is None or not 0 <= percent <= 100:
        raise click.ClickException(
            f"Tax percent must be a number from 0 to 100; got '{value}'."
        )
    return money.percent(percent)


def parse_project_tax_percent(value):
    """Like `parse_tax_percent`, and `none` for a project without tax."""
    if str(value).strip().lower() == "none":
        return "none"
    return parse_tax_percent(value)


def parse_payment_days(value):
    """Days a client has to pay, or nothing for no due date."""
    text = str(value).strip()
    if not text:
        return ""
    if not text.isdigit():
        raise click.ClickException(
            f"Days to pay must be a whole number, 0 or higher; got '{value}'."
        )
    return str(int(text))


def parse_due_date(value):
    if not str(value).strip():
        return ""
    try:
        return datetime.date.fromisoformat(str(value).strip()).isoformat()
    except ValueError:
        raise click.ClickException(
            f"Due date must look like YYYY-MM-DD, got '{value}'."
        )


def check_default_hourly_rate(value):
    """A default rate is optional, but must be usable if there is one."""
    if str(value).strip():
        parse_amount(value, "Hourly rate")


def check_logo(value):
    try:
        invoice_handler.logo_source(value)
    except ValueError as error:
        raise click.ClickException(str(error))


def check_logo_file(value):
    if invoice_handler.is_url(value):
        raise click.ClickException("The logo must be a file on this computer.")
    check_logo(value)


def parse_task_hours(value):
    try:
        return parse_hours(value)
    except ValueError:
        raise click.ClickException(
            f"Hours must look like 2.5, 1h30m or 1:30; got '{value}'."
        )


def parse_discount(value):
    return parse_amount(value, "Discount") if str(value).strip() else 0


def parse_project_date(value):
    try:
        datetime.datetime.fromisoformat(value)
    except ValueError:
        raise click.ClickException(
            f"Project date must look like YYYY-MM-DD, got '{value}'."
        )
    return value
