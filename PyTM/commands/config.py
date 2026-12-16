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
    prompt_value,
)
from PyTM.console import console, fail, hint, say
from PyTM.core import data_handler


def saved_config(section):
    state = data_handler.load_data(settings.state_filepath)
    return state.get("config", {}).get(section, {})


def any_given(*options):
    return any(option is not None for option in options)


def changed(before, answers):
    return {k: v for k, v in answers.items() if k not in before or before[k] != v}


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
    non_interactive = non_interactive or any_given(
        name, email, phone, address, website, hourly_rate, week_start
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
    save_config("user", current_user, answers)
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
    non_interactive = non_interactive or any_given(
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
        data[project_name].setdefault("meta", {}).update(changed(meta, answers))
        return data

    data_handler.update(save_meta)
    say(f"Saved the details of project: [blue]{escape(project_name)}[/blue].")
