import json as json_module

import click
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.tree import Tree

from PyTM import settings
from PyTM.commands.common import (
    Group,
    active_task,
    confirm,
    find_project,
    load,
    project_argument,
    set_active,
    similar,
    yes_option,
)
from PyTM.console import console, fail, hint, say
from PyTM.core import data_handler, invoice_handler, project_handler, task_handler
from PyTM.core.durations import format_duration

# Above this, a task was more likely forgotten than worked on.
LONG_SESSION_SECONDS = 8 * 3600


def print_long_session_hint(project_name, task_name, seconds):
    if seconds < LONG_SESSION_SECONDS:
        return
    say(
        "[yellow]That's a long session. If it was left running by "
        "mistake, correct it with:[/yellow]"
    )
    say(
        f"  pytm task edit '{escape(task_name)}' --project '{escape(project_name)}' "
        "--duration HOURS"
    )


def print_paused(data_before, keep=None):
    """
    Reports the tasks that starting something else just paused. Never
    silent, because the paused time ends up on an invoice: a session long
    enough to be a forgotten timer also gets a hint on how to correct it.
    """
    for project_name, task_name, seconds in task_handler.running_tasks(data_before):
        if (project_name, task_name) == keep:
            continue
        total = task_handler.total_duration(
            data_before[project_name]["tasks"][task_name]
        )
        say(
            f"Paused task: [green]{escape(task_name)}[/green] "
            f"([blue]{escape(project_name)}[/blue]) after {format_duration(seconds)}. "
            f"Total: {format_duration(total)}."
        )
        print_long_session_hint(project_name, task_name, seconds)


def print_opened(data_before, state_before, project_name):
    """Reports how a project became the active one, if it wasn't already."""
    name = f"[blue]{escape(project_name)}[/blue]"
    if project_name not in data_before:
        say(f"Created project: {name}.")
        match = similar(project_name, data_before)
        if match:
            hint(f"There is also a project named '{escape(match)}'.")
    elif project_handler.is_closed(data_before, project_name):
        status = project_handler.status(data_before, project_name)
        say(f"Reopened project: {name} (it was {status}).")
    elif state_before.get(settings.CURRENT_PROJECT) != project_name:
        say(f"Resumed project: {name}.")


def project_status(state, project_name, project_info):
    """
    The status to show. A project is stored as "running" once it's started,
    whether or not a task is, so it's called active here; stores from before
    0.0.20 can have several of those, of which only one really is.
    """
    status = project_info.get("status", "")
    if status != settings.STARTED:
        return status
    active = state.get(settings.CURRENT_PROJECT) == project_name
    return "active" if active else settings.PAUSED


def total_seconds(project_info):
    return sum(
        int(round(task_handler.total_duration(task)))
        for task in project_info.get("tasks", {}).values()
    )


def print_summary(state, project_name, project_info):
    """
    Prints a project's tasks with their durations, and its total time.
    """
    tree = Tree(
        f"[bold blue]{escape(project_name)}[/bold blue] "
        f"([i]{project_status(state, project_name, project_info)}[/i])"
    )
    tasks = project_info.get("tasks", {})
    if not tasks:
        tree.add("[i]No tasks yet.[/i]")
    for task, t in tasks.items():
        duration = int(round(task_handler.total_duration(t)))
        tree.add(
            f"[green]{escape(task)}[/green]: {format_duration(duration)} ([i]{t['status']}[/i])"
        )
    console.print(Panel.fit(tree))
    # Below the panel rather than in its border, which cuts off long text.
    console.print(
        f"[bold]Total time[/bold]: {format_duration(total_seconds(project_info))}"
    )
    last = invoice_handler.last_invoice(project_info)
    if last:
        seconds = sum(
            max(0, invoice_handler.uninvoiced_seconds(task))
            for task in tasks.values()
            if task["status"] != settings.ABORTED
        )
        console.print(
            f"[bold]Not invoiced yet[/bold]: {format_duration(seconds)} "
            f"(last invoiced on {last['at'][:10]})"
        )


def print_projects():
    data, state = load()
    if not data:
        say("No projects yet.")
        hint("Create one with `pytm project start PROJECT_NAME`.")
        return
    table = Table()
    table.add_column("Project", style="blue")
    table.add_column("Status")
    table.add_column("Tasks", justify="right")
    table.add_column("Total time", justify="right")
    table.add_column("Created")
    for name, info in data.items():
        table.add_row(
            escape(name),
            project_status(state, name, info),
            str(len(info.get("tasks", {}))),
            format_duration(total_seconds(info)),
            info["created_at"][:16],
        )
    console.print(table)


def _stop_project(project_name, verb, stop_project, stop_task):
    """
    Applies `stop_project`/`stop_task` to the project and its active task,
    and pauses anything else still running in it, as one locked write: a
    stopped project must never have a task that keeps accruing time.
    """
    data, state = load()
    project_name = find_project(data, state, project_name)
    is_active = state.get(settings.CURRENT_PROJECT) == project_name
    task_name = active_task(state, project_name)

    def stop(data):
        data = stop_project(data, project_name)
        if task_name:
            data = stop_task(data, project_name, task_name)
        return task_handler.pause_all(data, project_name)

    data_handler.update(stop)
    if is_active:
        set_active("", "")
    total = total_seconds(data_handler.load_data()[project_name])
    say(
        f"{verb} project: [blue]{escape(project_name)}[/blue]. "
        f"Total: {format_duration(total)}."
    )


@click.group(cls=Group)
def project():
    """
    Start, stop and manage projects.

    Commands that take an optional PROJECT_NAME use the active project when
    it's left out.
    """


@project.command(name="list")
def list_projects():
    """List all projects with their status and total time."""
    print_projects()


@project.command()
@project_argument(required=False)
def start(project_name):
    """
    Make a project the active one, creating it if needed.

    This doesn't start a timer by itself: follow it with `pytm task start`.
    Anything running in another project is paused.
    """
    data, state = load()
    if project_name is None:
        num = len(data) + 1
        while f"UNNAMED_{num}" in data:
            num += 1
        project_name = f"UNNAMED_{num}"

    # Re-starting the project that's already active keeps its active task.
    current_task = active_task(state, project_name)
    keep = (project_name, current_task)

    def start_project(data):
        data = task_handler.pause_running(data, keep=keep)
        return project_handler.start(data, project_name)

    data_handler.update(start_project)
    set_active(project_name, current_task)
    print_paused(data, keep=keep)
    if project_name in data and state.get(settings.CURRENT_PROJECT) == project_name:
        say(f"Project [blue]{escape(project_name)}[/blue] is already active.")
    else:
        print_opened(data, state, project_name)
    if not current_task:
        hint("No task is running yet. Start one with `pytm task start TASK_NAME`.")


@project.command()
@project_argument(required=False)
def pause(project_name):
    """Pause a project and its running task."""
    _stop_project(project_name, "Paused", project_handler.pause, task_handler.pause)


@project.command()
@project_argument(required=False)
def finish(project_name):
    """Mark a project, and its active task, as finished."""
    _stop_project(project_name, "Finished", project_handler.finish, task_handler.finish)


@project.command()
@project_argument(required=False)
def abort(project_name):
    """
    Mark a project, and its active task, as aborted.

    Invoices leave out the time of aborted tasks.
    """
    _stop_project(project_name, "Aborted", project_handler.abort, task_handler.abort)


@project.command()
@project_argument(required=False)
def status(project_name):
    """Show whether a project is active, paused, finished or aborted."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    say(
        f"[blue]{escape(project_name)}[/blue]: "
        f"{project_status(state, project_name, data[project_name])}"
    )


@project.command()
@project_argument(required=False)
def summary(project_name):
    """Show the time spent on each task of a project."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    print_summary(state, project_name, data[project_name])


@project.command()
@project_argument(required=False)
def json(project_name):
    """Print a project's stored data as JSON."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    console.print_json(json_module.dumps(data[project_name]))


def _update_links(project_name, new_name=None):
    """
    Keeps directories linked by `pytm hook link` in step with a renamed or
    removed project. The hook creates the project a directory is linked to,
    so a leftover link would bring the old one back. Returns how many
    directories were linked.
    """
    changed = []

    def save(state):
        links = state.get("hooks", {}).get("links", {})
        changed.extend(path for path, name in links.items() if name == project_name)
        for path in changed:
            if new_name is None:
                del links[path]
            else:
                links[path] = new_name
        return state

    data_handler.update(save, settings.state_filepath)
    return len(changed)


@project.command()
@project_argument()
@click.argument("new_name")
def rename(project_name, new_name):
    """Rename a project."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    if new_name in data:
        fail(f"Project '{new_name}' already exists.", "Choose a different name.")
    data_handler.update(
        lambda data: project_handler.rename(data, project_name, new_name)
    )
    if state.get(settings.CURRENT_PROJECT) == project_name:
        set_active(new_name, state.get(settings.CURRENT_TASK) or "")
    _update_links(project_name, new_name)
    say(
        f"Renamed project: [blue]{escape(project_name)}[/blue] "
        f"to [blue]{escape(new_name)}[/blue]."
    )


@project.command()
@project_argument()
@yes_option
def remove(project_name, yes):
    """Delete a project with all its tasks and tracked time."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    info = data[project_name]
    count = len(info.get("tasks", {}))
    confirm(
        f"Delete project '{project_name}' with {count} task{'' if count == 1 else 's'} "
        f"and {format_duration(total_seconds(info))} of tracked time?",
        yes,
    )
    data_handler.update(lambda data: project_handler.remove(data, project_name))
    if state.get(settings.CURRENT_PROJECT) == project_name:
        set_active("", "")
    unlinked = _update_links(project_name)
    say(f"Removed project: [blue]{escape(project_name)}[/blue].")
    if unlinked:
        say(f"Unlinked {unlinked} director{'y' if unlinked == 1 else 'ies'} from it.")
