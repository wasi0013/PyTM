#!/usr/bin/python
# -*- coding: utf-8 -*-
import os

import click
from rich.markup import escape
from rich.panel import Panel
from rich.tree import Tree

from PyTM import __version__, settings
from PyTM.commands.backup import backup
from PyTM.commands.common import Group, load, project_option, task_argument
from PyTM.commands.config import config
from PyTM.commands.hook import hook
from PyTM.commands.invoice import invoice
from PyTM.commands.project import (
    print_long_session_hint,
    print_projects,
    print_summary,
    project,
)
from PyTM.commands.task import start_task, stop_tasks, task
from PyTM.console import console, hint, say
from PyTM.core import data_handler, digest_handler, task_handler
from PyTM.core.durations import format_duration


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
