"""`pytm invoice`: invoices from tracked time, or typed in by hand."""

import datetime
import os
import pathlib
import webbrowser

import click
from rich.markup import escape
from rich.prompt import Confirm
from rich.table import Table

from PyTM import settings
from PyTM.commands.common import (
    Group,
    confirm,
    find_project,
    load,
    project_argument,
    yes_option,
)
from PyTM.commands.config import save_config, saved_config, user_currency
from PyTM.commands.inputs import (
    LOGO_TYPES,
    check_logo,
    parse_amount,
    parse_currency,
    parse_discount,
    parse_due_date,
    parse_hourly_rate,
    parse_project_date,
    parse_task_hours,
    parse_tax_percent,
    prompt_value,
)
from PyTM.console import console, fail, hint, say
from PyTM.core import data_handler, invoice_handler, money, task_handler
from PyTM.core.durations import format_duration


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
        if (
            texts.get("invoice_number", settings.DEFAULT_INVOICE_NUMBER)
            == invoice_number
        ):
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


@click.group(cls=Group)
def invoice():
    """
    Create invoices, from tracked time or by hand.

    They are saved as HTML files in ~/.pytm/invoices.
    """


# Everything on an invoice except its tasks: option, label in prompts, help
# text, and what makes an answer valid. `{currency}` in a label is the
# invoice's currency.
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
        "Your hourly rate in {currency}",
        "Hourly rate, in the invoice's currency.",
        parse_hourly_rate,
    ),
    "client_name": ("Client name", "Client name.", None),
    "client_address": ("Client address", "Client address.", None),
    "client_phone": ("Client phone", "Client phone.", None),
    "client_email": ("Client email", "Client email.", None),
    "client_website": ("Client website", "Client website.", None),
    "discount": (
        "Discount in {currency}",
        "Amount to take off the subtotal, before tax.",
        parse_discount,
    ),
    "currency": (
        "Currency",
        "Currency, like USD or EUR. Pass --hourly-rate with it.",
        parse_currency,
    ),
    "tax_label": ("Tax name", "Name of the tax, like VAT.", None),
    "tax_percent": (
        "Tax percent",
        "Tax in percent, added after the discount.",
        parse_tax_percent,
    ),
    "due_date": ("Due date (YYYY-MM-DD)", "When it has to be paid.", parse_due_date),
}

# Changed in the review only, never cleared.
REQUIRED = ("hourly_rate", "project_date", "currency")


def _label(field, details):
    return INVOICE_FIELDS[field][0].format(currency=details["currency"])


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
    terms = invoice_handler.terms(user, meta)
    due_date = ""
    if terms["payment_days"]:
        days = datetime.timedelta(days=int(terms["payment_days"]))
        due_date = (datetime.date.today() + days).isoformat()
    details = {
        "invoice_number": texts.get("invoice_number", settings.DEFAULT_INVOICE_NUMBER),
        "title": texts.get("title") or settings.DEFAULT_INVOICE_TITLE,
        "foot_note": texts.get("foot_note", ""),
        "logo": texts.get("logo", ""),
        "project_title": meta.get("title") or default_title,
        "project_date": project["created_at"][:10],
        "hourly_rate": terms["hourly_rate"],
        "discount": "",
        "currency": terms["currency"],
        "tax_label": terms["tax_label"],
        "tax_percent": terms["tax_percent"],
        "due_date": due_date,
    }
    for key in ("name", "email", "phone", "address", "website"):
        details[f"user_{key}"] = user.get(key, "")
        details[f"client_{key}"] = meta.get(f"client_{key}", "")
    return details


def _ask_field(details, field, value=None, non_interactive=False):
    check = INVOICE_FIELDS[field][2]
    if field == "logo" and value is None:
        check = None  # a saved logo that can't be used is left out, with a warning
    details[field] = prompt_value(
        value, _label(field, details), details[field], non_interactive, check
    )
    if field == "currency":
        details[field] = parse_currency(details[field])


def _ask_fields(details, options, asked):
    """
    Sets every field from its option, or asks for the ones in `asked`. The
    currency goes first: the rate is asked for in it. A currency other than
    the saved one needs a rate in it too.
    """
    saved_currency, saved_rate = details["currency"], details["hourly_rate"]
    _ask_field(details, "currency", options["currency"], non_interactive=True)
    if (
        details["currency"] != saved_currency
        and str(saved_rate).strip()
        and options["hourly_rate"] is None
    ):
        fail(
            f"The hourly rate {saved_rate} is in {saved_currency}.",
            f"Pass --hourly-rate too, in {details['currency']}.",
        )
    for field in INVOICE_FIELDS:
        if field != "currency":
            _ask_field(
                details, field, options[field], non_interactive=field not in asked
            )


def _invoice_terms(details):
    return {
        "currency": details["currency"],
        "tax_label": details["tax_label"],
        "tax_percent": parse_tax_percent(details["tax_percent"]),
    }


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
        due_date=parse_due_date(details["due_date"]),
        **_invoice_terms(details),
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

    terms = _invoice_terms(details)
    figures = invoice_handler.calculate(
        project,
        details["hourly_rate"],
        parse_discount(details["discount"]),
        terms["currency"],
        terms["tax_percent"],
    )
    currency, tax = terms["currency"], figures["tax"]

    def priced(value):
        return money.formatted(value, currency)

    console.print(f"\n[bold]Invoice {escape(str(details['invoice_number']))}[/bold]")
    console.print(f"From:    {party('user')}", highlight=False)
    console.print(f"Bill to: {party('client')}", highlight=False)
    console.print(
        f"Project: {escape(details['project_title'])} ({details['project_date']})",
        highlight=False,
    )
    if details["due_date"]:
        console.print(f"Due:     {escape(details['due_date'])}", highlight=False)
    tax_name = ""
    if tax:
        tax_name = (
            f"{details['tax_label'] or 'Tax'} ({money.percent(tax['percent'])}%)\n"
        )
    table = Table(show_footer=True)
    table.add_column("Task", footer=f"Subtotal\nDiscount\n{escape(tax_name)}Total")
    described = any(row["description"].strip(" -") for row in figures["rows"])
    if described:
        table.add_column("Description")
    table.add_column(
        "Hours",
        justify="right",
        footer=f"{sum(r['hours'] for r in figures['rows']):,.2f}",
    )
    rate = (
        f"{figures['hourly_rate']:,.2f}"
        if currency == "USD"
        else money.formatted(figures["hourly_rate"], currency)
    )
    table.add_column(
        f"Fee at {rate} {currency}/h",
        justify="right",
        footer=f"{priced(figures['subtotal'])}\n{priced(figures['discount'])}\n"
        + (f"{priced(tax['amount'])}\n" if tax else "")
        + f"{priced(figures['total'])}",
    )
    for row in figures["rows"]:
        style = None if row["hours"] else "yellow"
        table.add_row(
            escape(row["name"]),
            *([escape(row["description"])] if described else []),
            f"{row['hours']:,.2f}",
            priced(row["fee"]),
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


def _billed_lines(project):
    """`(key, task)` of each line on an invoice from tracked time."""
    return [
        (key, task)
        for key, task in project["tasks"].items()
        if task["status"] != settings.ABORTED
    ]


def _line_name(key, task):
    return str(task["name"]) if "name" in task else invoice_handler.display_name(key)


def _line_lines(project):
    return [
        f"Line: {escape(_line_name(key, task))}" for key, task in _billed_lines(project)
    ]


def _rename_line(project, position):
    """
    Changes what a line of tracked time is called on this invoice. Its hours
    stay as they were tracked, and the task keeps its name.
    """
    key, task = _billed_lines(project)[position]

    def check_name(value):
        if not str(value).strip():
            raise click.ClickException("The name can't be empty.")

    task["name"] = prompt_value(
        None, "Name on the invoice", _line_name(key, task), check=check_name
    )
    task["description"] = prompt_value(
        None, "Description", task.get("description", "-")
    )


def _edit_invoice(details, project, can_edit_tasks):
    """Lets the user change details one at a time, until they're done."""
    fields = list(INVOICE_FIELDS)

    def field_lines():
        return [
            f"{_label(field, details)}: "
            f"{escape(str(details[field])) or '[dim]not set[/dim]'}"
            for field in fields
        ]

    def task_lines():
        return _task_lines(project) if can_edit_tasks else _line_lines(project)

    lines = field_lines() + task_lines()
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
            if can_edit_tasks:
                _edit_tasks(project, position - len(fields))
            else:
                _rename_line(project, position - len(fields))
            lines = task_lines()
            _print_numbered(lines, start=len(fields) + 1)
            count = len(fields) + len(lines)
            continue
        field = fields[position]
        check = INVOICE_FIELDS[field][2]
        if details[field] and field not in REQUIRED:
            hint("Enter keeps the current value, - clears it.")

        def check_change(value, check=check, field=field):
            if check and value != "-":
                check(value)
            elif value == "-" and field in REQUIRED:
                raise click.ClickException("This can't be empty.")

        before = details[field]
        answer = prompt_value(
            None, _label(field, details), details[field], check=check_change
        )
        details[field] = "" if answer == "-" else answer
        if field == "currency":
            details[field] = parse_currency(answer)
            if details[field] != before:
                say(
                    f"[yellow]The hourly rate, {escape(str(details['hourly_rate']))}, "
                    f"is now in {details[field]}. Check it.[/yellow]"
                )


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
    meta = {}
    if "client_name" in fields and details["client_name"].strip():
        meta["client_name"] = details["client_name"]
    if "hourly_rate" in user:
        saved_meta = (
            data_handler.load_data().get(project_name, {}).get("meta", {})
            if project_name
            else {}
        )
        usual = invoice_handler.terms(saved_config("user"), saved_meta)["currency"]
        if details["currency"] != usual:
            # The currency was changed for this invoice only.
            user.pop("hourly_rate")
            fields = [field for field in fields if field != "hourly_rate"]
            say(
                f"The hourly rate in {details['currency']} isn't saved, because "
                "this invoice's currency is for this invoice only."
            )
        elif usual != user_currency():
            # A rate in another currency than yours belongs to the project,
            # so it isn't used for your other projects.
            meta.update(hourly_rate=user.pop("hourly_rate"), currency=usual)
    if user:
        save_config("user", {}, user)
    if meta:

        def save_meta(data):
            if project_name in data:
                data[project_name].setdefault("meta", {}).update(meta)
            return data

        data_handler.update(save_meta)
    saved = [
        _label(field, details).replace("Your", "your").replace("Client", "client")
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


def _say_corrections_after(project, until):
    """
    Says which corrections `--until` can't place, and returns whether there
    were any.
    """
    found = invoice_handler.corrections_after(project, until)
    for task_name, day, seconds in found:
        say(
            f"[yellow]{escape(task_name)} was corrected by {format_duration(seconds)} "
            f"on {day}, after {until}. Which day that correction is for isn't "
            f"known, so check the hours of {escape(task_name)}.[/yellow]"
        )
    return bool(found)


def _say_held_back(stored_project, project, until):
    """Says how much tracked time `--until` leaves for a later invoice."""
    unbilled = sum(
        max(seconds, 0)
        for name, seconds in invoice_handler.billable_seconds(stored_project).items()
        if stored_project["tasks"][name]["status"] != settings.ABORTED
    )
    billed = sum(
        task["duration"]
        for task in project["tasks"].values()
        if task["status"] != settings.ABORTED
    )
    if unbilled - billed >= 36:  # 0.01 hours
        say(
            f"Left for a later invoice: {format_duration(unbilled - billed)} tracked "
            f"after {until}."
        )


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
    "--until",
    type=click.DateTime(["%Y-%m-%d"]),
    metavar="YYYY-MM-DD",
    help="Only bill time tracked up to and including this day.",
)
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Create the invoice even if the project is marked as not billable, or "
    "with --until, if a correction can't be placed before or after that day.",
)
@invoice_options
def auto(project_name, until, force, non_interactive, **options):
    """
    Create an invoice from the time tracked on a project.

    Only bills time that isn't on an earlier invoice of the project, and with
    --until, only time up to that day: billing November on 3 December leaves
    December's time for the next invoice. Shows the invoice first, so you can
    check it, change any detail and rename its lines. Only asks for your name,
    hourly rate and client if they aren't saved yet.
    """
    until = until.date() if until else None
    data, state = load()
    project = data[find_project(data, state, project_name)]
    if not force and not project.get("meta", {}).get("billable", True):
        fail(
            f"Project '{project_name}' is marked as not billable.",
            "Pass --force to invoice it anyway, or run "
            f"`pytm config project {project_name} --billable`.",
        )
    if until is None or until >= datetime.date.today():
        for running_project, task_name, _ in task_handler.running_tasks(data):
            if running_project == project_name:
                say(
                    f"[yellow]Task '{escape(task_name)}' is still running; "
                    "it's billed up to this moment.[/yellow]"
                )
    stored_project, project = project, invoice_handler.billable(project, until)
    details = _invoice_defaults(project, project_name)
    if until and all(
        task["status"] == settings.ABORTED for task in project["tasks"].values()
    ):
        fail(f"Project '{project_name}' has no time to invoice up to {until}.")
    if until:
        _say_held_back(stored_project, project, until)
        corrected = _say_corrections_after(stored_project, until)
        if corrected and non_interactive and not force:
            fail(
                "No invoice was created.",
                "Check those hours, then pass --force to create it anyway.",
            )
    _print_invoiced_before(project_name, stored_project, project, details)
    asked = []
    if not non_interactive:
        asked = [
            field
            for field in ("user_name", "hourly_rate", "client_name")
            if options[field] is None and _is_missing(details, field)
        ]
    _ask_fields(details, options, asked)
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
    if until:
        _say_corrections_after(data[project_name], until.date())
    marked = {}

    def mark_tasks(data):
        if project_name not in data:
            return data
        project = data[project_name]
        for name, seconds in invoice_handler.billable_seconds(project, until).items():
            if project["tasks"][name]["status"] != settings.ABORTED and seconds > 0:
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
    _ask_fields(details, options, questions)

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
