"""What the command groups share: help layout, lookups and completion."""

import difflib
import re
import sys

import click

from PyTM import settings
from PyTM.console import fail
from PyTM.core import data_handler


class Group(click.Group):
    """
    A group that prints its help when called without a command, and can
    list its commands under headings.
    """

    sections = None

    def parse_args(self, ctx, args):
        # Click's own exit code for this depends on its version: 0 in
        # 8.1.x, 2 in 8.2+.
        if not args and not ctx.resilient_parsing:
            click.echo(ctx.get_help())
            ctx.exit()
        return super().parse_args(ctx, args)

    def format_commands(self, ctx, formatter):
        if not self.sections:
            return super().format_commands(ctx, formatter)
        width = max(len(name) for names in self.sections.values() for name in names)
        for heading, names in self.sections.items():
            with formatter.section(heading):
                formatter.write_dl(
                    [
                        (name.ljust(width), self.commands[name].get_short_help_str(60))
                        for name in names
                    ]
                )


def load():
    """Returns `(data, state)`."""
    return data_handler.load_data(), data_handler.load_data(settings.state_filepath)


def set_active(project_name, task_name):
    """
    Records the active project and task. One locked update, so it can't undo
    what another terminal or a shell hook saved in the meantime.
    """

    def save(state):
        state[settings.CURRENT_PROJECT] = project_name
        state[settings.CURRENT_TASK] = task_name
        return state

    data_handler.update(save, settings.state_filepath)


def similar(name, names):
    """
    The existing name that `name` is probably a typo of, or None. Names that
    differ only in a number (`task-1`, `task-2`) are a series, not a typo.
    """

    def without_numbers(text):
        return re.sub(r"\d+", "", text)

    candidates = [
        other
        for other in names
        if other != name
        and (
            without_numbers(other) != without_numbers(name)
            or other.lower() == name.lower()
        )
    ]
    matches = difflib.get_close_matches(name, candidates, n=1, cutoff=0.8)
    return matches[0] if matches else None


def _doesnt_exist(kind, name, names, where=""):
    match = similar(name, names)
    fail(
        f"{kind} '{name}' doesn't exist{where}.",
        f"Did you mean '{match}'?" if match else None,
    )


def find_project(data, state, project_name=None):
    """Returns the name of an existing project, the active one by default."""
    if project_name is None:
        project_name = state.get(settings.CURRENT_PROJECT)
        if not project_name:
            fail(
                "No active project.",
                "Start one with `pytm project start PROJECT_NAME`, or see them all "
                "with `pytm project list`.",
            )
        if project_name not in data:
            set_active("", "")
    if project_name not in data:
        _doesnt_exist("Project", project_name, data)
    return project_name


def active_task(state, project_name):
    if state.get(settings.CURRENT_PROJECT) == project_name:
        return state.get(settings.CURRENT_TASK) or ""
    return ""


def find_task(data, state, project_name, task_name=None, action=None):
    """
    Returns the name of an existing task, the active one by default.
    `action` is the `pytm task` command to suggest if nothing is active.
    """
    tasks = data[project_name]["tasks"]
    if task_name is None:
        task_name = active_task(state, project_name)
        if not task_name:
            fail(
                "No active task.",
                (
                    f"Name the task you mean: `pytm task {action} TASK_NAME`."
                    if action and tasks
                    else "Start one with `pytm task start TASK_NAME`."
                ),
            )
    if task_name not in tasks:
        _doesnt_exist("Task", task_name, tasks, f" in project '{project_name}'")
    return task_name


def _in_terminal():
    return sys.stdin.isatty()


def confirm(message, yes):
    """
    Asks before doing something that loses information, but only when someone is there to answer: scripts
    that worked before this question existed keep working.
    """
    if not yes and _in_terminal():
        click.confirm(message, abort=True)


def _quietly(complete):
    """
    Completion runs before any command, so a data file it can't read means
    no suggestions rather than a traceback in the middle of typing.
    """

    def wrapper(ctx, param, incomplete):
        try:
            return complete(ctx, param, incomplete)
        except data_handler.NewerDataError:
            return []

    return wrapper


@_quietly
def complete_project(ctx, param, incomplete):
    return [name for name in data_handler.load_data() if name.startswith(incomplete)]


@_quietly
def complete_task(ctx, param, incomplete):
    data, state = load()
    project_name = ctx.params.get("project_name") or state.get(settings.CURRENT_PROJECT)
    tasks = data.get(project_name, {}).get("tasks", {})
    return [name for name in tasks if name.startswith(incomplete)]


@_quietly
def complete_removal(ctx, param, incomplete):
    """For `task remove [PROJECT_NAME] TASK_NAME`."""
    names = ctx.params.get("names") or ()
    if names:
        tasks = data_handler.load_data().get(names[0], {}).get("tasks", {})
        return [name for name in tasks if name.startswith(incomplete)]
    return complete_task(ctx, param, incomplete) + complete_project(
        ctx, param, incomplete
    )


def project_argument(required=True):
    return click.argument(
        "project_name", required=required, shell_complete=complete_project
    )


def task_argument(required=True):
    return click.argument("task_name", required=required, shell_complete=complete_task)


def project_option(text="Project the task belongs to. Defaults to the active one."):
    return click.option(
        "--project",
        "-p",
        "project_name",
        default=None,
        shell_complete=complete_project,
        help=text,
    )


yes_option = click.option(
    "--yes", "-y", is_flag=True, default=False, help="Don't ask for confirmation."
)
