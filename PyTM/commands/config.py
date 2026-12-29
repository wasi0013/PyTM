"""`pytm config`: your details, invoice texts and client details."""

import os
import shutil

import click
from rich.markup import escape
from rich.prompt import Prompt

from PyTM import settings
from PyTM.commands.common import Group, find_project, load, project_argument
from PyTM.commands.inputs import (
    LOGO_TYPES,
    check_default_hourly_rate,
    check_logo_file,
    confirm_value,
    parse_currency,
    parse_payment_days,
    parse_project_tax_percent,
    parse_tax_percent,
    prompt_value,
)
from PyTM.console import console, fail, hint, say
from PyTM.core import data_handler, invoice_handler, money
from PyTM.core.durations import format_duration

TAX_LABEL_HELP = "Name of the tax on your invoices, like VAT or GST."
TAX_PERCENT_HELP = "Tax in percent, added after the discount. Empty for no tax."
PAYMENT_DAYS_HELP = "Days clients have to pay. Empty for no due date."


def saved_config(section):
    state = data_handler.load_data(settings.state_filepath)
    return state.get("config", {}).get(section, {})


def any_given(*options):
    return any(option is not None for option in options)


def changed(before, answers):
    return {k: v for k, v in answers.items() if k not in before or before[k] != v}


def user_currency(user=None):
    user = saved_config("user") if user is None else user
    return user.get("currency") or money.DEFAULT_CURRENCY


def _say_unbilled(data, project_names, user):
    """
    After a rate or currency changed: the time not invoiced yet is billed
    with the new one, and there's no history of rates.
    """
    seconds = sum(
        seconds
        for project_name in project_names
        for name, seconds in invoice_handler.billable_seconds(
            data[project_name]
        ).items()
        if seconds > 0
        and data[project_name]["tasks"][name]["status"] != settings.ABORTED
    )
    if seconds < 36:  # rounds to 0.00 hours
        return
    terms = invoice_handler.terms(user, data[project_names[0]].get("meta", {}))
    rate = terms["hourly_rate"] or "no rate"
    say(
        f"[yellow]{format_duration(seconds)} not invoiced yet will be billed at "
        f"{escape(rate)} {terms['currency']} an hour.[/yellow]"
    )
    hint("To bill it at the old rate, change the rate back and invoice it first.")


def save_config(section, before, answers):
    """
    Applies only the changed `answers` to a fresh copy of the state, as one
    locked update. Prompts can stay open for minutes while other terminals
    (or shell hooks) keep tracking, so saving the state that was loaded
    before prompting would undo everything they did in the meantime.
    """

    def save(state):
        saved = state.setdefault("config", {}).setdefault(section, {})
        saved.update(changed(before, answers))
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
        "currency": money.DEFAULT_CURRENCY,
        "week_start": settings.DEFAULT_WEEK_START,
        "title": settings.DEFAULT_INVOICE_TITLE,
        "invoice_number": settings.DEFAULT_INVOICE_NUMBER,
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
                "currency": "Currency",
                "hourly_rate": f"Hourly rate in {user_currency()}",
                "tax_label": "Tax name",
                "tax_percent": "Tax percent",
                "payment_days": "Days to pay",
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
        saved = saved_config(section)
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
    "--hourly-rate",
    "hourly_rate",
    default=None,
    help="Your hourly rate, in your currency.",
)
@click.option(
    "--currency",
    default=None,
    help="Your currency, like USD or EUR. Default: USD. Goes with your hourly rate.",
)
@click.option("--tax-label", "tax_label", default=None, help=TAX_LABEL_HELP)
@click.option("--tax-percent", "tax_percent", default=None, help=TAX_PERCENT_HELP)
@click.option("--payment-days", "payment_days", default=None, help=PAYMENT_DAYS_HELP)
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
    name,
    email,
    phone,
    address,
    website,
    hourly_rate,
    currency,
    tax_label,
    tax_percent,
    payment_days,
    week_start,
    non_interactive,
):
    """
    Save your own details, shown on invoices, and how you bill.

    Your hourly rate, currency, tax and days to pay are used for every
    project that doesn't have its own, set with `pytm config project`.
    """
    non_interactive = non_interactive or any_given(
        name,
        email,
        phone,
        address,
        website,
        hourly_rate,
        currency,
        tax_label,
        tax_percent,
        payment_days,
        week_start,
    )
    current_user = saved_config("user")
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
    answers["currency"] = parse_currency(
        prompt_value(
            currency,
            "Currency",
            user_currency(current_user),
            non_interactive,
            check=parse_currency,
        )
    )
    saved_rate = str(current_user.get("hourly_rate") or "").strip()
    if (
        non_interactive
        and hourly_rate is None
        and saved_rate
        and answers["currency"] != user_currency(current_user)
    ):
        fail(
            f"Your hourly rate {saved_rate} is in {user_currency(current_user)}.",
            f"Pass --hourly-rate too, in {answers['currency']}.",
        )
    answers["hourly_rate"] = prompt_value(
        hourly_rate,
        f"Hourly rate in {answers['currency']}",
        current_user.get("hourly_rate", ""),
        non_interactive,
        check=check_default_hourly_rate,
    )
    answers["tax_label"] = prompt_value(
        tax_label,
        "Tax name, like VAT",
        current_user.get("tax_label", ""),
        non_interactive,
    )
    answers["tax_percent"] = parse_tax_percent(
        prompt_value(
            tax_percent,
            "Tax percent, empty for no tax",
            current_user.get("tax_percent", ""),
            non_interactive,
            check=parse_tax_percent,
        )
    )
    answers["payment_days"] = parse_payment_days(
        prompt_value(
            payment_days,
            "Days to pay, empty for no due date",
            current_user.get("payment_days", ""),
            non_interactive,
            check=parse_payment_days,
        )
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
    if "currency" not in current_user and answers["currency"] == money.DEFAULT_CURRENCY:
        del answers["currency"]  # not chosen: stays the default
    save_config("user", current_user, answers)
    say("Saved your details.")
    if any(
        answers.get(key, current_user.get(key)) != current_user.get(key)
        for key in ("hourly_rate", "currency")
    ):
        data = data_handler.load_data()
        new_user = saved_config("user")
        following = [
            project_name
            for project_name, project in data.items()
            if not str(project.get("meta", {}).get("hourly_rate") or "").strip()
            and invoice_handler.terms(new_user, project.get("meta", {}))["currency"]
            == user_currency(new_user)
        ]
        if following:
            _say_unbilled(data, following, new_user)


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
    non_interactive = non_interactive or any_given(
        title, logo, foot_note, invoice_number
    )
    saved = saved_config("invoice")
    answers = {}
    answers["title"] = prompt_value(
        title,
        "Invoice title",
        saved.get("title", settings.DEFAULT_INVOICE_TITLE),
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
        saved.get("invoice_number", settings.DEFAULT_INVOICE_NUMBER),
        non_interactive,
    )
    save_config("invoice", saved, answers)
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
    "--hourly-rate",
    "hourly_rate",
    default=None,
    help="The project's own hourly rate. Empty to use yours.",
)
@click.option(
    "--currency",
    default=None,
    help="The project's own currency. One other than yours needs its own rate.",
)
@click.option(
    "--tax-label", "tax_label", default=None, help="Name of the project's tax."
)
@click.option(
    "--tax-percent",
    "tax_percent",
    default=None,
    help="The project's tax in percent. `none` for no tax, empty to use yours.",
)
@click.option(
    "--payment-days",
    "payment_days",
    default=None,
    help="Days this client has to pay. Empty to use yours.",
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
    hourly_rate,
    currency,
    tax_label,
    tax_percent,
    payment_days,
    non_interactive,
):
    """
    Save a project's title, client details, billable status, and how it's
    billed.

    The hourly rate, currency, tax and days to pay are only needed where they
    differ from yours. A project's rate is in the project's currency.
    """
    data, state = load()
    meta = data[find_project(data, state, project_name)].get("meta", {})
    user = saved_config("user")
    yours = user_currency(user)
    non_interactive = non_interactive or any_given(
        title,
        billable,
        client_name,
        client_email,
        client_phone,
        client_address,
        client_website,
        hourly_rate,
        currency,
        tax_label,
        tax_percent,
        payment_days,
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

    answers["currency"] = prompt_value(
        currency,
        f"Currency, empty for yours ({yours})",
        meta.get("currency", ""),
        non_interactive,
        check=lambda value: not str(value).strip() or parse_currency(value),
    )
    if answers["currency"].strip():
        answers["currency"] = parse_currency(answers["currency"])
    billed_in = answers["currency"] or yours
    saved_rate = str(meta.get("hourly_rate") or "").strip()
    saved_currency = meta.get("currency") or yours
    if saved_rate and billed_in != saved_currency and hourly_rate is None:
        if non_interactive:
            fail(
                f"The project's hourly rate {saved_rate} is in {saved_currency}.",
                f"Pass --hourly-rate too, in {billed_in}.",
            )
        saved_rate = ""  # Don't offer the old rate in the new currency.

    def check_rate(value):
        if not str(value).strip() and billed_in != yours:
            raise click.ClickException(
                f"A project billed in {billed_in} needs its own hourly rate, "
                f"because yours is in {yours}."
            )
        check_default_hourly_rate(value)

    answers["hourly_rate"] = prompt_value(
        hourly_rate,
        f"Hourly rate in {billed_in}"
        + (", empty for yours" if billed_in == yours else ""),
        saved_rate,
        non_interactive,
        check=check_rate,
    ).strip()
    # A rate always goes with its currency, so that changing your own
    # currency later can't change what the project's rate is in.
    if answers["hourly_rate"]:
        answers["currency"] = billed_in
    elif answers["currency"] == yours:
        answers["currency"] = ""
    answers["tax_label"] = prompt_value(
        tax_label,
        "Tax name, empty for yours",
        meta.get("tax_label", ""),
        non_interactive,
    )
    answers["tax_percent"] = parse_project_tax_percent(
        prompt_value(
            tax_percent,
            "Tax percent, `none` for no tax, empty for yours",
            meta.get("tax_percent", ""),
            non_interactive,
            check=parse_project_tax_percent,
        )
    )
    answers["payment_days"] = parse_payment_days(
        prompt_value(
            payment_days,
            "Days to pay, empty for yours",
            meta.get("payment_days", ""),
            non_interactive,
            check=parse_payment_days,
        )
    )
    for key in ("currency", "hourly_rate", "tax_label", "tax_percent", "payment_days"):
        if key not in meta and not answers[key]:
            del answers[key]  # not set before, and still not

    def save_meta(data):
        # Removed or renamed while the prompts were open.
        if project_name not in data:
            fail(f"Project '{project_name}' no longer exists.")
        data[project_name].setdefault("meta", {}).update(changed(meta, answers))
        return data

    data_handler.update(save_meta)
    say(f"Saved the details of project: [blue]{escape(project_name)}[/blue].")
    if any(
        answers.get(key, meta.get(key)) != meta.get(key)
        for key in ("hourly_rate", "currency")
    ):
        _say_unbilled(data_handler.load_data(), [project_name], user)
