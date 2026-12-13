from functools import partial

import click
from rich.markup import escape
from rich.panel import Panel
from rich.tree import Tree

from PyTM import settings
from PyTM.console import console
from PyTM.core import task_handler
from PyTM.core import data_handler
from PyTM.core import project_handler


def get_duration_str(sum_of_durations):
    m, s = divmod(sum_of_durations, 60)
    duration = ""
    if m >= 60:
        h, m = divmod(m, 60)
        if h >= 24:
            d, h = divmod(h, 24)
            duration = f"{d:d} days {h:d} hours {m:02d} mins {s:02d} secs"
        else:
            duration = f"{h:d} hours {m:02d} mins {s:02d} secs"
    elif m < 1:
        duration = f"{s:02d} seconds"
    else:
        duration = f"{m:02d} mins {s:02d} secs"
    return duration


# Above this, a task was more likely forgotten than worked on.
LONG_SESSION_SECONDS = 8 * 3600


def print_paused(data_before, keep=None):
    """
    Reports the tasks that starting something else just paused. Never
    silent, because the paused time ends up on an invoice: a session long
    enough to be a forgotten timer also gets a hint on how to correct it.
    """
    for project_name, task_name, seconds in task_handler.running_tasks(data_before):
        if (project_name, task_name) == keep:
            continue
        console.print(
            f"Paused task: [green]{escape(task_name)}[/green] "
            f"([bold blue]{escape(project_name)}[/bold blue]) "
            f"after {get_duration_str(int(round(seconds)))}."
        )
        if seconds >= LONG_SESSION_SECONDS:
            console.print(
                "[yellow]That's a long session. If it was left running by "
                "mistake, correct it with:[/yellow]"
            )
            # Unwrapped and on its own line, so it can be copied.
            console.print(
                f"  pytm task edit '{escape(task_name)}' --project '{escape(project_name)}' "
                "--duration HOURS",
                soft_wrap=True,
            )


def print_summary(project_name, project_info):
    """
    Prints a project's tasks with their durations, and its total time.
    """
    tree = Tree(
        f'[bold blue]{escape(project_name)}[/bold blue] ([i]{project_info.get("status", "")}[/i])'
    )
    tasks = project_info.get("tasks", {})
    if project_info and not tasks:
        tree.add("[red]No tasks yet.[/red]")
    duration = 0
    for task, t in tasks.items():
        task_duration = int(round(task_handler.total_duration(t)))
        duration += task_duration
        tree.add(
            f"[green]{escape(task)}[/green]: {get_duration_str(task_duration)} ([i]{t['status']}[/i])"
        )
    console.print(Panel.fit(tree))
    # Below the panel rather than in its border, which cuts off long text.
    console.print(f"[blue bold]Total time[/blue bold]: {get_duration_str(duration)}")


def _stop_project(state, project_name, stop_project, stop_task):
    """
    Applies `stop_project`/`stop_task` to the project and its active task,
    and pauses anything else still running in it, as one locked write: a
    stopped project must never have a task that keeps accruing time.
    """
    task_name = state.get(settings.CURRENT_TASK)

    def stop(data):
        data = stop_project(data, project_name)
        if task_name:
            data = stop_task(data, project_name, task_name)
        return task_handler.pause_all(data, project_name)

    data_handler.update(stop)
    state[settings.CURRENT_PROJECT] = ""
    state[settings.CURRENT_TASK] = ""
    data_handler.save_data(state, settings.state_filepath)


@click.group(invoke_without_command=True)
@click.pass_context
def project(ctx):
    """
    pytm sub-command for managing projects.
    """
    # Explicit no-args-is-help handling: Click's own default for this
    # (exit code 0 vs. a `UsageError` with exit code 2) changed between
    # 8.1.x and 8.2+, so relying on it makes `pytm project`'s exit code
    # depend on whatever Click version happens to be installed.
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@project.command()
def abort():
    """
    - aborts the current project and task.
    """
    state = data_handler.load_data(settings.state_filepath)
    project_name = state.get(settings.CURRENT_PROJECT)
    if project_name:
        _stop_project(state, project_name, project_handler.abort, task_handler.abort)
        console.print(f"[bold blue]{escape(project_name)}[/bold blue] aborted.")
    else:
        console.print("[bold red]No active project.")


@project.command()
def finish():
    """
    - marks the current project as finished.
    """
    state = data_handler.load_data(settings.state_filepath)
    project_name = state.get(settings.CURRENT_PROJECT)
    if project_name:
        _stop_project(state, project_name, project_handler.finish, task_handler.finish)
        console.print(f"[bold blue]{escape(project_name)}[/bold blue] finished.")
    else:
        console.print("[bold red]No active project.")


@project.command()
def pause():
    """
    - pauses the current project, so new tasks can't be started.
    """
    state = data_handler.load_data(settings.state_filepath)
    project_name = state.get(settings.CURRENT_PROJECT)
    if project_name:
        _stop_project(state, project_name, project_handler.pause, task_handler.pause)
        console.print(f"[bold blue]{escape(project_name)}[/bold blue] paused.")
    else:
        console.print("[bold red]No active project.")


@project.command()
@click.argument("project_name", required=False)
def start(project_name):
    """
    - starts an existing project or creates a new project.
    """
    data = data_handler.load_data()

    if project_name is None:
        num = len(data.keys())
        while project_name is None or data.get(project_name):
            num += 1
            project_name = f"UNNAMED_{num}"

    state = data_handler.load_data(settings.state_filepath)
    # Re-starting the project that's already active keeps its active task.
    active_task = ""
    if state.get(settings.CURRENT_PROJECT) == project_name:
        active_task = state.get(settings.CURRENT_TASK) or ""
    keep = (project_name, active_task)

    def start_project(data):
        data = task_handler.pause_running(data, keep=keep)
        return project_handler.create(data, project_name)

    data_handler.update(start_project)
    state[settings.CURRENT_PROJECT] = project_name
    state[settings.CURRENT_TASK] = active_task
    data_handler.save_data(state, settings.state_filepath)
    print_paused(data, keep=keep)
    console.print(f"[bold blue]{escape(project_name)}[/bold blue] started.")
    if project_name not in data.keys():
        console.print(
            f"\n[bold blue i on white]You also might want to run: `pytm config project {escape(project_name)}` to configure project meta data.[/bold blue i on white]"
        )


@project.command()
@click.argument("project_name")
def remove(project_name):
    """
    - deletes a project and related tasks.
    """
    state = data_handler.load_data(settings.state_filepath)
    data_handler.update(partial(project_handler.remove, project_name=project_name))
    if state.get(settings.CURRENT_PROJECT) == project_name:
        state[settings.CURRENT_PROJECT] = ""
        state[settings.CURRENT_TASK] = ""
        data_handler.save_data(state, settings.state_filepath)
    console.print(f"[bold blue]{escape(project_name)}[/bold blue] removed.")


@project.command()
@click.argument("project_name")
def status(project_name):
    """
    - of the project (running, paused, finished, etc).
    """
    console.print(
        f"[bold blue]{escape(project_name)}[/bold blue] status: {project_handler.status(data_handler.load_data(), project_name)}"
    )


@project.command()
@click.argument("project_name")
def summary(project_name):
    """
    - shows total time of the project with task and duration.
    """
    print_summary(
        project_name, project_handler.summary(data_handler.load_data(), project_name)
    )


@project.command()
@click.argument("project_name")
def json(project_name):
    """
    - shows project data in json format.
    """
    console.print_json(
        data=project_handler.summary(data_handler.load_data(), project_name)
    )


@project.command()
@click.argument("project_name")
@click.argument("new_name")
def rename(project_name, new_name):
    """
    - Renames an existing project.
    """
    data = data_handler.load_data()
    state = data_handler.load_data(settings.state_filepath)

    if not data.get(project_name):
        console.print(
            f"[bold red] {escape(project_name)} doesn't exists. Make sure the spelling is correct."
        )
        return
    if data.get(new_name):
        console.print(
            f"[bold red] {escape(new_name)} already exists. Choose a different project name."
        )
        return
    data_handler.update(
        partial(project_handler.rename, project_name=project_name, new_name=new_name)
    )
    console.print(
        f"The project: {escape(project_name)} is renamed to {escape(new_name)}."
    )
    if state.get(settings.CURRENT_PROJECT) == project_name:
        state[settings.CURRENT_PROJECT] = new_name
        data_handler.save_data(state, settings.state_filepath)
