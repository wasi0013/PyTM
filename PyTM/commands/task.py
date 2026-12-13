import click
from rich.markup import escape

from PyTM import settings
from PyTM.commands.common import (
    Group,
    active_task,
    complete_removal,
    confirm_removal,
    find_project,
    find_task,
    load,
    project_option,
    set_active,
    similar,
    task_argument,
    yes_option,
)
from PyTM.commands.project import print_opened, print_paused
from PyTM.console import fail, hint, say
from PyTM.core import data_handler, project_handler, task_handler
from PyTM.core.durations import format_duration, parse_hours


def _label(project_name, task_name):
    return f"[green]{escape(task_name)}[/green] ([blue]{escape(project_name)}[/blue])"


def start_task(task_name, project_name=None):
    """
    Starts or resumes a task, and says which of the two it was: a typo in
    the name of an existing task silently creates a new one otherwise. A
    project given by name is made active, and created if needed.
    """
    data, state = load()
    if project_name is None:
        project_name = find_project(data, state)
    tasks = data.get(project_name, {}).get("tasks", {})
    if task_name is None:
        num = len(tasks) + 1
        while f"UNTITLED_{num}" in tasks:
            num += 1
        task_name = f"UNTITLED_{num}"

    def start(data):
        data = project_handler.start(data, project_name)
        return task_handler.start(data, project_name, task_name)

    data_handler.update(start)
    set_active(project_name, task_name)
    print_paused(data, keep=(project_name, task_name))
    print_opened(data, state, project_name)

    label = _label(project_name, task_name)
    before = tasks.get(task_name)
    if before is None:
        say(f"Started new task: {label}.")
        match = similar(task_name, tasks)
        if match:
            hint(f"There is also a task named '{escape(match)}' in this project.")
        return
    total = format_duration(task_handler.total_duration(before))
    if before["status"] == settings.STARTED:
        say(f"Task is already running: {label}. Total: {total}.")
    elif before["status"] == settings.PAUSED:
        say(f"Resumed task: {label}. Total so far: {total}.")
    else:
        say(
            f"Reopened task: {label} (it was {before['status']}). Total so far: {total}."
        )


def stop_tasks():
    """Pauses whatever is running, in any project."""
    data, state = load()
    running = task_handler.running_tasks(data)
    if not running:
        fail("No task is running.", "Start one with `pytm start TASK_NAME`.")
    data_handler.update(task_handler.pause_running)
    set_active(state.get(settings.CURRENT_PROJECT) or "", "")
    print_paused(data)


def _stop_task(project_name, task_name, action, verb, stop, stoppable):
    """Pauses, finishes or aborts a task, the active one by default."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    task_name = find_task(data, state, project_name, task_name, action)
    before = data[project_name]["tasks"][task_name]
    if before["status"] not in stoppable:
        fail(f"Task '{task_name}' is not running, it's {before['status']}.")
    session = task_handler.live_seconds(before)
    data_handler.update(lambda data: stop(data, project_name, task_name))
    if active_task(state, project_name) == task_name:
        set_active(project_name, "")
    after = data_handler.load_data()[project_name]["tasks"][task_name]
    say(
        f"{verb} task: {_label(project_name, task_name)}"
        + (f" after {format_duration(session)}" if session else "")
        + f". Total: {format_duration(task_handler.total_duration(after))}."
    )


@click.group(cls=Group)
def task():
    """
    Start, stop and manage tasks.

    Commands use the active project unless you pass --project. Those that
    take an optional TASK_NAME use the active task when it's left out.
    """


@task.command()
@task_argument(required=False)
@project_option("Project to work in. Becomes active, and is created if needed.")
def start(task_name, project_name):
    """
    Start a timer on a new or existing task.

    Only one task runs at a time: whatever was running is paused.
    """
    start_task(task_name, project_name)


# The same as `start`, which has also paused the other tasks since 0.0.19.
@task.command(hidden=True)
@task_argument()
@project_option("Project to work in. Becomes active, and is created if needed.")
def switch(task_name, project_name):
    """Same as `pytm task start TASK_NAME`."""
    start_task(task_name, project_name)


@task.command()
@task_argument(required=False)
@project_option()
def pause(task_name, project_name):
    """Pause a task. Start it again to resume."""
    _stop_task(
        project_name,
        task_name,
        "pause",
        "Paused",
        task_handler.pause,
        (settings.STARTED,),
    )


@task.command()
@task_argument(required=False)
@project_option()
def finish(task_name, project_name):
    """Mark a running or paused task as finished."""
    _stop_task(
        project_name,
        task_name,
        "finish",
        "Finished",
        task_handler.finish,
        (settings.STARTED, settings.PAUSED),
    )


@task.command()
@task_argument(required=False)
@project_option()
def abort(task_name, project_name):
    """
    Mark a running or paused task as aborted.

    Invoices leave out the time of aborted tasks.
    """
    _stop_task(
        project_name,
        task_name,
        "abort",
        "Aborted",
        task_handler.abort,
        (settings.STARTED, settings.PAUSED),
    )


@task.command()
@task_argument(required=False)
@project_option()
def status(task_name, project_name):
    """Show a task's status and total time."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    task_name = find_task(data, state, project_name, task_name, "status")
    info = data[project_name]["tasks"][task_name]
    say(
        f"{_label(project_name, task_name)}: {info['status']}. "
        f"Total: {format_duration(task_handler.total_duration(info))}."
    )


def _parse_duration(ctx, param, value):
    try:
        return parse_hours(value)
    except ValueError:
        raise click.BadParameter(
            f"'{value}' must be 0 or more hours, like 2.5, 1h30m, 90m or 1:30."
        )


@task.command()
@task_argument()
@click.option(
    "--duration",
    "duration_hours",
    metavar="DURATION",
    required=True,
    callback=_parse_duration,
    help="The task's correct total time. A plain number is hours (2.5); "
    "1h30m, 90m and 1:30 also work.",
)
@project_option()
def edit(task_name, duration_hours, project_name):
    """
    Correct the total time of a task.

    Use this after forgetting to stop the timer, for example. The
    correction counts towards today in `pytm today` and `pytm week`.
    """
    data, state = load()
    project_name = find_project(data, state, project_name)
    task_name = find_task(data, state, project_name, task_name)
    before = task_handler.total_duration(data[project_name]["tasks"][task_name])
    data_handler.update(
        lambda data: task_handler.edit(data, project_name, task_name, duration_hours)
    )
    say(
        f"Corrected task: {_label(project_name, task_name)} from "
        f"{format_duration(before)} to {format_duration(duration_hours * 3600)}."
    )


@task.command()
@task_argument()
@click.argument("new_name")
@project_option()
def rename(task_name, new_name, project_name):
    """Rename a task."""
    data, state = load()
    project_name = find_project(data, state, project_name)
    task_name = find_task(data, state, project_name, task_name)
    if new_name in data[project_name]["tasks"]:
        fail(
            f"Task '{new_name}' already exists in project '{project_name}'.",
            "Choose a different name.",
        )
    data_handler.update(
        lambda data: task_handler.rename(data, project_name, task_name, new_name)
    )
    if active_task(state, project_name) == task_name:
        set_active(project_name, new_name)
    say(
        f"Renamed task: [green]{escape(task_name)}[/green] to {_label(project_name, new_name)}."
    )


@task.command()
@click.argument(
    "names",
    nargs=-1,
    required=True,
    metavar="[PROJECT_NAME] TASK_NAME",
    shell_complete=complete_removal,
)
@project_option()
@yes_option
def remove(names, project_name, yes):
    """Delete a task and its tracked time."""
    if len(names) > 2 or (len(names) == 2 and project_name is not None):
        raise click.UsageError(
            "Give one task name, and its project either before it or with --project."
        )
    if len(names) == 2:
        project_name = names[0]
    data, state = load()
    project_name = find_project(data, state, project_name)
    task_name = find_task(data, state, project_name, names[-1])
    info = data[project_name]["tasks"][task_name]
    confirm_removal(
        f"Delete task '{task_name}' of project '{project_name}' with "
        f"{format_duration(task_handler.total_duration(info))} of tracked time?",
        yes,
    )
    data_handler.update(lambda data: task_handler.remove(data, project_name, task_name))
    if active_task(state, project_name) == task_name:
        set_active(project_name, "")
    say(f"Removed task: {_label(project_name, task_name)}.")
