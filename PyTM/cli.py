#!/usr/bin/python
# -*- coding: utf-8 -*-
import datetime
import math
import os
import pathlib
import shutil
import webbrowser

import click
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.tree import Tree

from PyTM import __version__, settings
from PyTM.commands.backup import backup
from PyTM.commands.common import (
    Group,
    confirm,
    find_project,
    load,
    project_argument,
    project_option,
    task_argument,
    yes_option,
)
from PyTM.commands.hook import hook
from PyTM.commands.project import (
    print_long_session_hint,
    print_projects,
    print_summary,
    project,
)
from PyTM.commands.task import start_task, stop_tasks, task
from PyTM.console import console, fail, hint, say
from PyTM.core import data_handler, digest_handler, invoice_handler, task_handler
from PyTM.core.durations import format_duration, parse_hours

DEFAULT_INVOICE_TITLE = "Invoice"
DEFAULT_INVOICE_NUMBER = "13"
LOGO_TYPES = "PNG, JPEG, SVG, GIF or WebP"


def init_data_store():
    """
    Creates the data folder and files that don't exist yet.
    """
    os.makedirs(settings.data_folder, exist_ok=True)
    if not os.path.exists(settings.data_filepath):
        data_handler.init_data(settings.data_filepath)
    if not os.path.exists(settings.state_filepath):
        data_handler.init_data(
            settings.state_filepath,
            {settings.CURRENT_PROJECT: "", settings.CURRENT_TASK: ""},
        )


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
            "No hourly rate set. Pass --hourly-rate, or save a default with "
            "`pytm config user`."
        )
    return parse_amount(value, "Hourly rate")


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


def invoices_folder():
    return os.path.join(settings.data_folder, "invoices")


def save_invoice(html, title, invoice_number):
    """
    Saves a generated invoice and returns its path. Then moves the default invoice number on if
    this invoice used it (also when `config invoice` was never run, or every
    invoice would be number 13). In that order, so a failed invoice doesn't
    use up a number.
    """
    html_file = invoice_handler.save(html, invoices_folder(), title, invoice_number)

    def advance_number(state):
        texts = state.setdefault("config", {}).setdefault("invoice", {})
        if texts.get("invoice_number", DEFAULT_INVOICE_NUMBER) == invoice_number:
            try:
                texts["invoice_number"] = f"{int(invoice_number) + 1}"
            except ValueError:
                pass  # a custom, non-numeric scheme: nothing to increment
        return state

    data_handler.update(advance_number, settings.state_filepath)
    say(f"Saved invoice {escape(str(invoice_number))}: {escape(html_file)}")
    return html_file


def open_invoice(html_file):
    webbrowser.open(pathlib.Path(html_file).absolute().as_uri(), autoraise=True)


def print_version(ctx, param, value):
    if not value or ctx.resilient_parsing:
        return
    click.echo(f"pytm {__version__}")
    ctx.exit()


class MainGroup(Group):
    sections = {
        "Track time": ["start", "stop", "status"],
        "Reports": ["today", "week", "summary"],
        "Projects and tasks": ["project", "task"],
        "Billing": ["invoice", "config"],
        "Extras": ["hook", "backup"],
    }

    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except data_handler.NewerDataError as error:
            raise click.ClickException(
                f"{error}\nUpgrade PyTM to use this data, for example with "
                "`uv tool upgrade python-pytm`."
            ) from error


@click.group(
    cls=MainGroup,
    context_settings={"help_option_names": ["-h", "--help"]},
    epilog="Run `pytm COMMAND --help` for more about a command. "
    "Documentation: https://pytm.readthedocs.io",
)
@click.option(
    "--version",
    "-v",
    is_flag=True,
    callback=print_version,
    expose_value=False,
    is_eager=True,
    help="Show the version and exit.",
)
@click.option(
    "--v",
    is_flag=True,
    callback=print_version,
    expose_value=False,
    is_eager=True,
    hidden=True,
)
def cli():
    """
    Track time on your projects and turn it into invoices.

    \b
    To get started:
      pytm start design --project website
      pytm status
      pytm stop
    """
    # Refuse a newer data format before any command runs, including the
    # ones that only read settings: none of them should half-work. Checked
    # before a missing file is created next to it. Any other problem with a
    # file is left to the commands, as before: some don't need the file,
    # and the shell hook must stay silent.
    for path in (settings.data_filepath, settings.state_filepath):
        try:
            data_handler.load_data(path)
        except data_handler.NewerDataError:
            raise
        except Exception:
            pass
    init_data_store()


@click.command(hidden=True)
def init():
    """Show where PyTM keeps its data."""
    say(f"PyTM keeps its data in: {escape(settings.data_folder)}")
    say(f"Data file: {escape(settings.data_filepath)}")
    say(f"State file: {escape(settings.state_filepath)}")
    hint("Save your own details for invoices with `pytm config user`.")


@click.command()
@task_argument()
@project_option("Project to work in. Becomes active, and is created if needed.")
def start(task_name, project_name):
    """
    Start a timer on a new or existing task.

    Uses the active project unless you pass --project. Only one task runs at
    a time: whatever was running is paused.
    """
    start_task(task_name, project_name)


@click.command()
def stop():
    """
    Stop the timer.

    The task is paused, and `pytm start` resumes it. Use `pytm task finish`
    when it's done.
    """
    stop_tasks()


@click.command()
def status():
    """Show what is being tracked right now."""
    data, state = load()
    running = task_handler.running_tasks(data)
    for project_name, task_name, seconds in running:
        total = task_handler.total_duration(data[project_name]["tasks"][task_name])
        say(
            f"Running: [green]{escape(task_name)}[/green] ([blue]{escape(project_name)}[/blue])"
        )
        say(f"This session: {format_duration(seconds)}")
        say(f"Task total: {format_duration(total)}")
        print_long_session_hint(project_name, task_name, seconds)
    if not running:
        say("No task is running.")
        active_project = state.get(settings.CURRENT_PROJECT)
        if active_project in data:
            say(f"Active project: [blue]{escape(active_project)}[/blue]")
    breakdown = digest_handler.collect(data, *digest_handler.day_window())
    today_seconds = sum(
        info["seconds"] for tasks in breakdown.values() for info in tasks.values()
    )
    say(f"Today: {format_duration(today_seconds)}")
    if not running:
        hint("Start a timer with `pytm start TASK_NAME`.")


@click.command(hidden=True)
def show():
    """Same as `pytm project list`."""
    print_projects()


def _saved_config(section):
    state = data_handler.load_data(settings.state_filepath)
    return state.get("config", {}).get(section, {})


def _any_given(*options):
    return any(option is not None for option in options)


def _changed(before, answers):
    return {k: v for k, v in answers.items() if k not in before or before[k] != v}


def _save_config(section, before, answers):
    """
    Applies only the changed `answers` to a fresh copy of the state, as one
    locked update. Prompts can stay open for minutes while other terminals
    (or shell hooks) keep tracking, so saving the state that was loaded
    before prompting would undo everything they did in the meantime.
    """

    def save(state):
        saved = state.setdefault("config", {}).setdefault(section, {})
        saved.update(_changed(before, answers))
        return state

    data_handler.update(save, settings.state_filepath)


@click.group(cls=Group)
def config():
    """
    Save your details, invoice texts and client details.

    Without options, these commands ask for each value. With options, they
    change only what you pass.
    """


@config.command(name="show")
def show_config():
    """Show your saved details and invoice texts."""
    defaults = {
        "week_start": settings.DEFAULT_WEEK_START,
        "title": DEFAULT_INVOICE_TITLE,
        "invoice_number": DEFAULT_INVOICE_NUMBER,
    }
    for section, labels in (
        (
            "user",
            {
                "name": "Name",
                "email": "Email",
                "phone": "Phone",
                "address": "Address",
                "website": "Website",
                "hourly_rate": "Hourly rate in USD",
                "week_start": "First day of the week",
            },
        ),
        (
            "invoice",
            {
                "title": "Title",
                "logo": "Logo",
                "foot_note": "Foot note",
                "invoice_number": "Next invoice number",
            },
        ),
    ):
        saved = _saved_config(section)
        console.print(f"[bold]{section.capitalize()}[/bold]")
        for key, label in labels.items():
            value = str(saved.get(key) or defaults.get(key, ""))
            say(f"  {label}: {escape(value) if value else '[dim]not set[/dim]'}")
    hint("Change these with `pytm config user` and `pytm config invoice`.")


@config.command()
@click.option("--name", default=None, help="Your name.")
@click.option("--email", default=None, help="Your email.")
@click.option("--phone", default=None, help="Your phone number.")
@click.option("--address", default=None, help="Your address.")
@click.option("--website", default=None, help="Your website.")
@click.option(
    "--hourly-rate", "hourly_rate", default=None, help="Your hourly rate in USD."
)
@click.option(
    "--week-start",
    "week_start",
    default=None,
    type=click.Choice(list(settings.WEEKDAYS), case_sensitive=False),
    help="The day `pytm week` starts on. Default: saturday.",
)
@click.option(
    "--non-interactive",
    is_flag=True,
    default=False,
    help="Never prompt; keep the saved value of anything not passed.",
)
def user(
    name, email, phone, address, website, hourly_rate, week_start, non_interactive
):
    """Save your own details, shown on invoices."""
    non_interactive = non_interactive or _any_given(
        name, email, phone, address, website, hourly_rate, week_start
    )
    current_user = _saved_config("user")
    answers = {}
    answers["name"] = prompt_value(
        name, "Name", current_user.get("name", ""), non_interactive
    )
    answers["email"] = prompt_value(
        email, "Email", current_user.get("email", ""), non_interactive
    )
    answers["phone"] = prompt_value(
        phone, "Phone", current_user.get("phone", ""), non_interactive
    )
    answers["address"] = prompt_value(
        address, "Address", current_user.get("address", ""), non_interactive
    )
    answers["website"] = prompt_value(
        website, "Website", current_user.get("website", ""), non_interactive
    )
    answers["hourly_rate"] = prompt_value(
        hourly_rate,
        "Hourly rate in USD",
        current_user.get("hourly_rate", ""),
        non_interactive,
        check=check_default_hourly_rate,
    )
    default_week_start = current_user.get("week_start", settings.DEFAULT_WEEK_START)
    if week_start is not None:
        answers["week_start"] = week_start
    elif non_interactive:
        answers["week_start"] = default_week_start
    else:
        answers["week_start"] = Prompt.ask(
            "First day of the week",
            choices=list(settings.WEEKDAYS),
            default=default_week_start,
        )
    _save_config("user", current_user, answers)
    say("Saved your details.")


@config.command("invoice")
@click.option("--title", default=None, help="Invoice title.")
@click.option("--logo", default=None, help=f"Path of your logo: {LOGO_TYPES}.")
@click.option("--foot-note", "foot_note", default=None, help="Invoice foot note.")
@click.option(
    "--invoice-number",
    "invoice_number",
    default=None,
    help="Number of the next invoice.",
)
@click.option(
    "--non-interactive",
    is_flag=True,
    default=False,
    help="Never prompt; use the flags above (or the existing/default value) for anything not passed.",
)
def config_invoice(title, logo, foot_note, invoice_number, non_interactive):
    """Save the title, logo, foot note and number of your invoices."""
    non_interactive = non_interactive or _any_given(
        title, logo, foot_note, invoice_number
    )
    saved = _saved_config("invoice")
    answers = {}
    answers["title"] = prompt_value(
        title,
        "Invoice title",
        saved.get("title", DEFAULT_INVOICE_TITLE),
        non_interactive,
    )
    saved_logo = saved.get("logo", "")
    answers["logo"] = prompt_value(
        logo,
        f"Path of your logo ({LOGO_TYPES})",
        saved_logo,
        non_interactive,
        # A saved logo that has gone missing shouldn't block other changes.
        check=lambda value: value == saved_logo or check_logo_file(value),
    )
    if answers["logo"] and answers["logo"] != saved_logo:
        stored_logo = os.path.join(settings.data_folder, "invoice-logo.png")
        try:
            shutil.copy2(os.path.expanduser(answers["logo"]), stored_logo)
        except shutil.SameFileError:
            pass  # the logo that's already saved, given by its path
        except OSError as error:
            fail(f"Couldn't copy the logo: {error}")
        answers["logo"] = stored_logo

    answers["foot_note"] = prompt_value(
        foot_note,
        "Foot note",
        saved.get("foot_note", "Thank you for your business."),
        non_interactive,
    )
    answers["invoice_number"] = prompt_value(
        invoice_number,
        "Next invoice number",
        saved.get("invoice_number", DEFAULT_INVOICE_NUMBER),
        non_interactive,
    )
    _save_config("invoice", saved, answers)
    say("Saved your invoice settings.")


@config.command(name="project")
@project_argument()
@click.option("--title", default=None, help="Title to show on invoices.")
@click.option(
    "--billable/--not-billable",
    "billable",
    default=None,
    help="Whether the project can be invoiced.",
)
@click.option("--client-name", "client_name", default=None, help="Client name.")
@click.option("--client-email", "client_email", default=None, help="Client email.")
@click.option("--client-phone", "client_phone", default=None, help="Client phone.")
@click.option(
    "--client-address", "client_address", default=None, help="Client address."
)
@click.option(
    "--client-website", "client_website", default=None, help="Client website."
)
@click.option(
    "--non-interactive",
    is_flag=True,
    default=False,
    help="Never prompt; use the flags above (or the existing/default value) for anything not passed.",
)
def config_project(
    project_name,
    title,
    billable,
    client_name,
    client_email,
    client_phone,
    client_address,
    client_website,
    non_interactive,
):
    """Save a project's title, client details and billable status."""
    data, state = load()
    meta = data[find_project(data, state, project_name)].get("meta", {})
    non_interactive = non_interactive or _any_given(
        title,
        billable,
        client_name,
        client_email,
        client_phone,
        client_address,
        client_website,
    )
    answers = {}
    answers["title"] = prompt_value(
        title, "Project title", meta.get("title", ""), non_interactive
    )
    answers["billable"] = confirm_value(
        billable, "Billable?", meta.get("billable", True), non_interactive
    )
    answers["client_name"] = prompt_value(
        client_name, "Client name", meta.get("client_name", ""), non_interactive
    )
    answers["client_email"] = prompt_value(
        client_email, "Client email", meta.get("client_email", ""), non_interactive
    )
    answers["client_phone"] = prompt_value(
        client_phone, "Client phone", meta.get("client_phone", ""), non_interactive
    )
    answers["client_address"] = prompt_value(
        client_address,
        "Client address",
        meta.get("client_address", ""),
        non_interactive,
    )
    answers["client_website"] = prompt_value(
        client_website,
        "Client website",
        meta.get("client_website", ""),
        non_interactive,
    )

    def save_meta(data):
        # Removed or renamed while the prompts were open.
        if project_name not in data:
            fail(f"Project '{project_name}' no longer exists.")
        data[project_name].setdefault("meta", {}).update(_changed(meta, answers))
        return data

    data_handler.update(save_meta)
    say(f"Saved the details of project: [blue]{escape(project_name)}[/blue].")


@click.group(cls=Group)
def invoice():
    """
    Create invoices, from tracked time or by hand.

    They are saved as HTML files in ~/.pytm/invoices.
    """


# Everything on an invoice except its tasks: option, label in prompts, help
# text, and what makes an answer valid.
INVOICE_FIELDS = {
    "invoice_number": (
        "Invoice number",
        "Invoice number. Default: the next one.",
        None,
    ),
    "title": ("Invoice title", "Invoice title.", None),
    "foot_note": ("Foot note", "Text at the bottom of the invoice.", None),
    "logo": ("Logo path", f"Path of the logo: {LOGO_TYPES}.", check_logo),
    "project_title": ("Project title", "Project title to show.", None),
    "project_date": (
        "Project date (YYYY-MM-DD)",
        "Project date (YYYY-MM-DD).",
        parse_project_date,
    ),
    "user_name": ("Your name", "Your name.", None),
    "user_email": ("Your email", "Your email.", None),
    "user_phone": ("Your phone", "Your phone number.", None),
    "user_address": ("Your address", "Your address.", None),
    "user_website": ("Your website", "Your website.", None),
    "hourly_rate": (
        "Your hourly rate in USD",
        "Your hourly rate in USD.",
        parse_hourly_rate,
    ),
    "client_name": ("Client name", "Client name.", None),
    "client_address": ("Client address", "Client address.", None),
    "client_phone": ("Client phone", "Client phone.", None),
    "client_email": ("Client email", "Client email.", None),
    "client_website": ("Client website", "Client website.", None),
    "discount": (
        "Discount in USD",
        "Amount in USD to take off the total.",
        parse_discount,
    ),
}


def invoice_options(command):
    """The options `invoice auto` and `invoice manual` have in common."""
    command = click.option(
        "--non-interactive",
        is_flag=True,
        default=False,
        help="Never prompt; use the saved or default value of anything not passed.",
    )(command)
    for field, (_, text, _) in reversed(INVOICE_FIELDS.items()):
        name = "--" + field.replace("_", "-")
        command = click.option(name, default=None, help=text)(command)
    return command


def _invoice_defaults(project, default_title):
    """The value of every invoice field, from the saved settings."""
    saved = data_handler.load_data(settings.state_filepath).get("config", {})
    texts, user = saved.get("invoice", {}), saved.get("user", {})
    meta = project.get("meta", {})
    details = {
        "invoice_number": texts.get("invoice_number", DEFAULT_INVOICE_NUMBER),
        "title": texts.get("title") or DEFAULT_INVOICE_TITLE,
        "foot_note": texts.get("foot_note", ""),
        "logo": texts.get("logo", ""),
        "project_title": meta.get("title") or default_title,
        "project_date": project["created_at"][:10],
        "hourly_rate": user.get("hourly_rate", ""),
        "discount": "",
    }
    for key in ("name", "email", "phone", "address", "website"):
        details[f"user_{key}"] = user.get(key, "")
        details[f"client_{key}"] = meta.get(f"client_{key}", "")
    return details


def _ask_field(details, field, value=None, non_interactive=False):
    label, _, check = INVOICE_FIELDS[field]
    if field == "logo" and value is None:
        check = None  # a saved logo that can't be used is left out, with a warning
    details[field] = prompt_value(value, label, details[field], non_interactive, check)


def _create_invoice(details, project):
    """Saves the invoice and returns its path."""

    def part(prefix):
        return {
            key.removeprefix(prefix): value
            for key, value in details.items()
            if key.startswith(prefix)
        }

    project["created_at"] = details["project_date"]
    project["meta"] = {
        "title": details["project_title"],
        **{f"client_{key}": value for key, value in part("client_").items()},
    }
    html = invoice_handler.generate(
        details["invoice_number"],
        {key: details[key] for key in ("title", "foot_note", "logo")},
        {**part("user_"), "hourly_rate": details["hourly_rate"]},
        project,
        parse_discount(details["discount"]),
    )
    return save_invoice(html, details["title"], details["invoice_number"])


def _warn_about_logo(details):
    try:
        invoice_handler.logo_source(details["logo"])
    except ValueError as error:
        say(f"[yellow]{escape(str(error))} The invoice won't have a logo.[/yellow]")


def _warn_about_missing_names(details, client_hint):
    missing = [
        label
        for label, field in (
            ("your name", "user_name"),
            ("a client name", "client_name"),
        )
        if not str(details[field]).strip()
    ]
    if missing:
        say(f"[yellow]This invoice doesn't have {' or '.join(missing)}.[/yellow]")
        hint(
            f"Save your details with `pytm config user`, the client's with {client_hint}."
        )


def _print_invoice(details, project):
    """Shows what the invoice will say, with the figures it will have."""

    def party(prefix):
        name = str(details[f"{prefix}_name"]).strip()
        rest = [
            escape(str(details[f"{prefix}_{key}"]))
            for key in ("address", "email", "phone", "website")
            if details[f"{prefix}_{key}"]
        ]
        return ", ".join([escape(name) if name else "[yellow]no name[/yellow]"] + rest)

    figures = invoice_handler.calculate(
        project, details["hourly_rate"], parse_discount(details["discount"])
    )
    console.print(f"\n[bold]Invoice {escape(str(details['invoice_number']))}[/bold]")
    console.print(f"From:    {party('user')}", highlight=False)
    console.print(f"Bill to: {party('client')}", highlight=False)
    console.print(
        f"Project: {escape(details['project_title'])} ({details['project_date']})",
        highlight=False,
    )
    table = Table(show_footer=True)
    table.add_column("Task", footer="Subtotal\nDiscount\nTotal")
    described = any(row["description"].strip(" -") for row in figures["rows"])
    if described:
        table.add_column("Description")
    table.add_column(
        "Hours",
        justify="right",
        footer=f"{sum(r['hours'] for r in figures['rows']):,.2f}",
    )
    table.add_column(
        f"Fee at {figures['hourly_rate']:,.2f} USD/h",
        justify="right",
        footer=f"{figures['subtotal']:,.2f}\n{figures['discount']:,.2f}\n"
        f"{figures['total']:,.2f}",
    )
    for row in figures["rows"]:
        style = None if row["hours"] else "yellow"
        table.add_row(
            escape(row["name"]),
            *([escape(row["description"])] if described else []),
            f"{row['hours']:,.2f}",
            f"{row['fee']:,.2f}",
            style=style,
        )
    console.print(table)
    if details["foot_note"]:
        console.print(f"Foot note: {escape(details['foot_note'])}", highlight=False)
    _warn_about_logo(details)

    aborted = [
        name
        for name, task in project["tasks"].items()
        if task["status"] == settings.ABORTED
    ]
    if aborted:
        console.print(f"Left out, because aborted: {escape(', '.join(aborted))}")
    if not figures["subtotal"]:
        say("[yellow]There is nothing to bill on this invoice.[/yellow]")
    elif not all(row["hours"] for row in figures["rows"]):
        say("[yellow]Some tasks have no billable time.[/yellow]")
    if figures["total"] < 0:
        say("[yellow]The discount is more than the subtotal.[/yellow]")


def _new_task(name, hours, description="-"):
    """A task that's typed in, for `invoice manual`."""
    return {
        "name": name,
        "description": description,
        "duration": hours * 3600,
        "status": settings.FINISHED,
    }


def _task_list(tasks):
    """Not keyed by name: the same task can be on an invoice more than once."""
    return {str(number): task for number, task in enumerate(tasks, start=1)}


def _ask_task(number, task=None):
    """Asks for a new task, or for changes to one. None if it's to be removed."""
    task = task or _new_task(f"Task {number}", 0)
    name = prompt_value(None, "Task name", task["name"])
    if name == "-":
        return None
    description = prompt_value(None, "Task description", task["description"])
    hours = f"{task['duration'] / 3600:g}"
    answer = prompt_value(
        None, "Hours worked, like 2.5 or 1h30m", hours, check=parse_task_hours
    )
    # Unchanged hours are kept exactly, not as they're shown.
    exact = task["duration"] / 3600 if answer == hours else parse_task_hours(answer)
    return _new_task(name, exact, description)


def _edit_tasks(project, position):
    """Changes the task at `position`, or adds one if that's past the last."""
    tasks = list(project["tasks"].values())
    if position < len(tasks):
        hint("Enter keeps the current value, - as the name removes the task.")
        changed = _ask_task(position + 1, tasks[position])
        tasks[position : position + 1] = [changed] if changed else []
    else:
        added = _ask_task(position + 1)
        tasks += [added] if added else []
    project["tasks"] = _task_list(tasks)


def _print_numbered(lines, start=1):
    console.print()
    for number, line in enumerate(lines, start=start):
        console.print(f"{number:>3}. {line}", highlight=False)


def _task_lines(project):
    return [
        f"Task: {escape(task['name'])}, {task['duration'] / 3600:,.2f} hours"
        for task in project["tasks"].values()
    ] + ["Add a task"]


def _edit_invoice(details, project, can_edit_tasks):
    """Lets the user change details one at a time, until they're done."""
    fields = list(INVOICE_FIELDS)
    lines = [
        f"{label}: {escape(str(details[field])) or '[dim]not set[/dim]'}"
        for field, (label, _, _) in INVOICE_FIELDS.items()
    ]
    if can_edit_tasks:
        lines += _task_lines(project)
    _print_numbered(lines)
    count = len(lines)
    hint(
        "Changes are for this invoice only."
        if can_edit_tasks
        else "Changes are for this invoice only. To correct hours, cancel and use "
        "`pytm task edit`."
    )

    def check_number(value):
        if value and value not in [str(number) for number in range(1, count + 1)]:
            raise click.ClickException(f"Type a number from 1 to {count}.")

    while True:
        choice = prompt_value(
            None, "Number to change, or Enter to go back", check=check_number
        )
        if not choice:
            return
        position = int(choice) - 1
        if position >= len(fields):
            _edit_tasks(project, position - len(fields))
            lines = _task_lines(project)
            _print_numbered(lines, start=len(fields) + 1)
            count = len(fields) + len(lines)
            continue
        field = fields[position]
        label, _, check = INVOICE_FIELDS[field]
        if details[field] and field != "hourly_rate":
            hint("Enter keeps the current value, - clears it.")

        def check_change(value, check=check, field=field):
            if check and value != "-":
                check(value)
            elif value == "-" and field in ("hourly_rate", "project_date"):
                raise click.ClickException("This can't be empty.")

        answer = prompt_value(None, label, details[field], check=check_change)
        details[field] = "" if answer == "-" else answer


def _review_invoice(details, project, can_edit_tasks=False):
    """Shows the invoice until it's approved. Stops the command if it isn't."""

    def check_answer(value):
        if value.lower() not in ("y", "yes", "e", "edit", "n", "no"):
            raise click.ClickException("Type y, e or n.")

    while True:
        _print_invoice(details, project)
        answer = prompt_value(
            None, "\nCreate this invoice? (y)es, (e)dit, (n)o", "y", check=check_answer
        ).lower()
        if answer.startswith("y"):
            return
        if answer.startswith("n"):
            say("No invoice was created.")
            raise click.exceptions.Exit(1)
        _edit_invoice(details, project, can_edit_tasks)


def _remember(project_name, details, fields):
    """
    Saves what had to be asked because it wasn't known yet, so it's only
    asked once.
    """
    user = {
        field.removeprefix("user_"): details[field]
        for field in fields
        if field != "client_name" and str(details[field]).strip()
    }
    client_name = details["client_name"] if "client_name" in fields else ""
    if user:
        _save_config("user", {}, user)
    if client_name.strip():

        def save_client(data):
            if project_name in data:
                data[project_name].setdefault("meta", {})["client_name"] = client_name
            return data

        data_handler.update(save_client)
    saved = [
        INVOICE_FIELDS[field][0].replace("Your", "your").replace("Client", "client")
        for field in fields
        if str(details[field]).strip()
    ]
    if saved:
        say(f"Saved for your next invoices: {', '.join(saved)}.")


def _is_missing(details, field):
    check = INVOICE_FIELDS[field][2]
    try:
        if check:
            check(details[field])
    except click.ClickException:
        details[field] = ""  # an unusable rate, saved by an older version
    return not str(details[field]).strip()


def _invoice_label(entry):
    day = entry["at"][:10]
    if entry["file"] is None:
        return f"the time marked as invoiced on {day}"
    return f"invoice {entry['number']} from {day}"


def _print_invoiced_before(project_name, stored_project, project, details):
    """
    Says which time is left out because it was invoiced before. Stops the
    command if that's all of it.
    """
    last = invoice_handler.last_invoice(stored_project)
    if last is None:
        files = invoice_handler.find_files(
            invoices_folder(), stored_project, details["project_title"]
        )
        if files:
            say(
                f"[yellow]There may already be an invoice for this project "
                f"({escape(files[-1])}), but no time is marked as invoiced. If it was "
                "billed before, mark it first, or it's billed again:[/yellow]"
            )
            say(f"  pytm invoice mark '{escape(project_name)}' --until YYYY-MM-DD")
        return
    if all(info["status"] == settings.ABORTED for info in project["tasks"].values()):
        fail(
            f"Project '{project_name}' has no new time since {_invoice_label(last)}.",
            f"To invoice that time again, run `pytm invoice undo {project_name}` first.",
        )
    tasks = stored_project["tasks"].values()
    before = sum(invoice_handler.invoiced_seconds(task) for task in tasks)
    say(
        f"Left out {format_duration(before)} that was invoiced before, most recently "
        f"{escape(_invoice_label(last))}."
    )
    for name, info in stored_project["tasks"].items():
        seconds = invoice_handler.uninvoiced_seconds(info)
        if info.get("invoiced") and round(seconds) < 0:
            say(
                f"[yellow]Task '{escape(name)}' was corrected to "
                f"{format_duration(-seconds)} less than what was invoiced. That comes "
                "off the next time tracked on it.[/yellow]"
            )


def _check_unchanged(project_name, stored_project):
    """
    Another terminal may have invoiced, renamed or removed something while
    the review was open. The time couldn't be recorded correctly then.
    """

    def invoiced(project):
        return {
            name: task.get("invoiced")
            for name, task in project.get("tasks", {}).items()
        }

    now = invoiced(data_handler.load_data().get(project_name, {}))
    if any(
        name not in now or now[name] != entries
        for name, entries in invoiced(stored_project).items()
    ):
        fail(
            f"Project '{project_name}' was changed in the meantime.",
            "No invoice was created. Run the command again.",
        )


def _record_invoice(project_name, project, number, html_file):
    billed = {
        name: task["duration"]
        for name, task in project["tasks"].items()
        if task["status"] != settings.ABORTED
    }

    def save(data):
        invoice_handler.record(
            data[project_name], billed, str(number), os.path.basename(html_file)
        )
        return data

    data_handler.update(save)


@invoice.command()
@project_argument()
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Create the invoice even if the project is marked as not billable.",
)
@invoice_options
def auto(project_name, force, non_interactive, **options):
    """
    Create an invoice from the time tracked on a project.

    Only bills time that isn't on an earlier invoice of the project. Shows
    the invoice first, so you can check it and change any detail. Only asks
    for your name, hourly rate and client if they aren't saved yet.
    """
    data, state = load()
    project = data[find_project(data, state, project_name)]
    if not force and not project.get("meta", {}).get("billable", True):
        fail(
            f"Project '{project_name}' is marked as not billable.",
            "Pass --force to invoice it anyway, or run "
            f"`pytm config project {project_name} --billable`.",
        )
    for running_project, task_name, _ in task_handler.running_tasks(data):
        if running_project == project_name:
            say(
                f"[yellow]Task '{escape(task_name)}' is still running; "
                "it's billed up to this moment.[/yellow]"
            )
    stored_project, project = project, invoice_handler.billable(project)
    details = _invoice_defaults(project, project_name)
    _print_invoiced_before(project_name, stored_project, project, details)
    asked = []
    if not non_interactive:
        asked = [
            field
            for field in ("user_name", "hourly_rate", "client_name")
            if options[field] is None and _is_missing(details, field)
        ]
    for field in INVOICE_FIELDS:
        _ask_field(details, field, options[field], non_interactive=field not in asked)
    if not non_interactive:
        _review_invoice(details, project)
    _check_unchanged(project_name, stored_project)
    html_file = _create_invoice(details, project)
    _record_invoice(project_name, project, details["invoice_number"], html_file)
    _remember(project_name, details, asked)
    if non_interactive:
        _warn_about_logo(details)
        _warn_about_missing_names(details, "`pytm config project PROJECT_NAME`")
    else:
        open_invoice(html_file)


@invoice.command()
@project_argument()
@yes_option
def undo(project_name, yes):
    """
    Make the time of a project's last invoice billable again.

    Use this when an invoice was wrong and you want to create it again. The
    file itself isn't deleted.
    """
    data, state = load()
    last = invoice_handler.last_invoice(data[find_project(data, state, project_name)])
    if not last:
        fail(f"Project '{project_name}' has no recorded invoices.")
    confirm(
        f"Make the {format_duration(last['seconds'])} of {_invoice_label(last)} "
        "billable again?",
        yes,
    )

    def forget(data):
        if project_name in data:
            invoice_handler.forget(data[project_name], last["at"])
        return data

    data_handler.update(forget)
    say(
        f"{format_duration(last['seconds'])} of {escape(_invoice_label(last))} can be "
        "invoiced again."
    )
    if last["file"]:
        hint(
            f"The file {escape(last['file'])} is still there. To use the same number "
            f"again, pass --invoice-number {escape(str(last['number']))}."
        )


@invoice.command()
@project_argument()
@click.option(
    "--until",
    type=click.DateTime(["%Y-%m-%d"]),
    metavar="YYYY-MM-DD",
    help="Only mark time up to and including this day. Default: all time so far.",
)
def mark(project_name, until):
    """
    Mark time as already invoiced, without creating an invoice.

    For time you billed some other way, or with a version before 0.0.20,
    which didn't keep track of it. `pytm invoice undo` reverses this.
    """
    data, state = load()
    find_project(data, state, project_name)
    marked = {}

    def mark_tasks(data):
        if project_name not in data:
            return data
        project = data[project_name]
        before_until = {}
        if until:
            before_until = digest_handler.collect(
                {project_name: project},
                datetime.datetime.min,
                until + datetime.timedelta(days=1),
            ).get(project_name, {})
        for name, info in project["tasks"].items():
            seconds = invoice_handler.uninvoiced_seconds(info)
            if until:
                tracked = before_until.get(name, {}).get("seconds", 0)
                seconds = min(seconds, tracked - invoice_handler.invoiced_seconds(info))
            if info["status"] != settings.ABORTED and seconds > 0:
                marked[name] = seconds
        invoice_handler.record(project, marked)
        return data

    data_handler.update(mark_tasks)
    if not marked:
        fail(f"Project '{project_name}' has no uninvoiced time to mark.")
    for name, seconds in marked.items():
        say(f"  [green]{escape(name)}[/green]: {format_duration(seconds)}")
    say(
        f"Marked {format_duration(sum(marked.values()))} of "
        f"[blue]{escape(project_name)}[/blue] as already invoiced."
    )


@invoice.command()
@click.option(
    "--task",
    "tasks",
    multiple=True,
    help='Add a billable task as "NAME:HOURS[:DESCRIPTION]". Repeatable. '
    "With --non-interactive this is the only way to add tasks.",
)
@invoice_options
def manual(tasks, non_interactive, **options):
    """
    Create an invoice by entering the tasks and hours yourself.

    Shows the invoice first, so you can check it and change any detail or
    task. Tracked time isn't used, or marked as invoiced.
    """
    entered = []
    for i, entry in enumerate(tasks, start=1):
        parts = entry.split(":", 2)
        task_name = parts[0] or f"Task {i}"
        hours = (
            parse_amount(parts[1], f"Hours for task '{task_name}'")
            if len(parts) > 1 and parts[1]
            else 0.0
        )
        entered.append(_new_task(task_name, hours, *parts[2:]))

    project = {"created_at": f"{datetime.datetime.now()}"}
    details = _invoice_defaults(project, "")
    unsaved = questions = []
    if not non_interactive:
        unsaved = [
            field
            for field in ("user_name", "hourly_rate")
            if options[field] is None and _is_missing(details, field)
        ]
        questions = [*unsaved, "client_name", "project_title"]
    for field in INVOICE_FIELDS:
        _ask_field(
            details, field, options[field], non_interactive=field not in questions
        )

    if not non_interactive and not entered:
        another = True
        while another:
            added = _ask_task(len(entered) + 1)
            entered += [added] if added else []
            another = Confirm.ask("Add another task?", default=False)
    project["tasks"] = _task_list(entered)
    if not non_interactive:
        _review_invoice(details, project, can_edit_tasks=True)
    html_file = _create_invoice(details, project)
    _remember(None, details, unsaved)
    if non_interactive:
        _warn_about_logo(details)
        _warn_about_missing_names(details, "`--client-name`")
    else:
        open_invoice(html_file)


@click.command()
def summary():
    """Show the time spent on every task, by project."""
    data, state = load()
    if not data:
        say("No projects yet.")
        hint("Create one with `pytm project start PROJECT_NAME`.")
        return
    for project_name, project_info in data.items():
        print_summary(state, project_name, project_info)


def _configured_week_start():
    state = data_handler.load_data(settings.state_filepath)
    return (
        state.get("config", {})
        .get("user", {})
        .get("week_start", settings.DEFAULT_WEEK_START)
    )


def _print_digest(title, window_start, window_end):
    breakdown = digest_handler.collect(
        data_handler.load_data(), window_start, window_end
    )
    console.print(
        f"[bold blue]{title}[/bold blue] "
        f"({window_start:%Y-%m-%d %H:%M} through now)"
    )
    if not breakdown:
        say("Nothing logged.")
        return

    total = 0
    has_legacy = False
    for project_name, tasks in breakdown.items():
        tree = Tree(f"[bold blue]{escape(project_name)}[/bold blue]")
        project_total = 0
        for task_name, info in tasks.items():
            project_total += info["seconds"]
            total += info["seconds"]
            has_legacy = has_legacy or info["legacy"]
            suffix = " [i](legacy, approximate)[/i]" if info["legacy"] else ""
            tree.add(
                f"[green]{escape(task_name)}[/green]: "
                f"{format_duration(info['seconds'])}{suffix}"
            )
        console.print(Panel.fit(tree))
        # Below the panel rather than in its border, which cuts off long text.
        console.print(
            f"[blue bold]Subtotal[/blue bold]: {format_duration(project_total)}"
        )
    console.print(f"[bold blue]Total[/bold blue]: {format_duration(total)}")
    if has_legacy:
        console.print(
            "[i]Entries marked (legacy, approximate) were tracked before PyTM "
            "recorded each session. Their whole time counts on the day they "
            "were finished.[/i]"
        )


@click.command()
def today():
    """Show the time logged today, across all projects."""
    start, end = digest_handler.day_window()
    _print_digest("Today", start, end)


@click.command()
def week():
    """
    Show the time logged this week, across all projects.

    Weeks start on Saturday; change that with
    `pytm config user --week-start monday`.
    """
    start, end = digest_handler.week_window(_configured_week_start())
    _print_digest("This week", start, end)


cli.add_command(init)
cli.add_command(start)
cli.add_command(stop)
cli.add_command(status)
cli.add_command(project)
cli.add_command(task)
cli.add_command(hook)
cli.add_command(backup)
cli.add_command(show)
cli.add_command(config)
cli.add_command(invoice)
cli.add_command(summary)
cli.add_command(today)
cli.add_command(week)

if __name__ == "__main__":
    cli()
