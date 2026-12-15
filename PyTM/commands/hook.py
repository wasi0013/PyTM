import os
from functools import partial

import click
from rich.markup import escape
from rich.table import Table

from PyTM import settings
from PyTM.commands.common import Group, project_argument
from PyTM.console import console, fail, hint, say
from PyTM.core import data_handler, hook_handler, project_handler, task_handler

BASH_SNIPPET = """\
# pytm ambient tracking hook (bash)
_pytm_hook_check() {
  local _pytm_exit=$?
  local branch=""
  if git rev-parse --git-dir >/dev/null 2>&1; then
    branch="$(git symbolic-ref --short HEAD 2>/dev/null)"
  fi
  if [ "$PWD" != "$_PYTM_LAST_PWD" ] || [ "$branch" != "$_PYTM_LAST_BRANCH" ]; then
    _PYTM_LAST_PWD="$PWD"
    _PYTM_LAST_BRANCH="$branch"
    pytm hook resolve --apply >/dev/null 2>&1
  fi
  return $_pytm_exit
}
case ";$PROMPT_COMMAND;" in
  *";_pytm_hook_check;"*) ;;
  *) PROMPT_COMMAND="_pytm_hook_check;${PROMPT_COMMAND}" ;;
esac
"""

ZSH_SNIPPET = """\
# pytm ambient tracking hook (zsh)
_pytm_hook_check() {
  local branch=""
  if git rev-parse --git-dir >/dev/null 2>&1; then
    branch="$(git symbolic-ref --short HEAD 2>/dev/null)"
  fi
  if [ "$PWD" != "$_PYTM_LAST_PWD" ] || [ "$branch" != "$_PYTM_LAST_BRANCH" ]; then
    _PYTM_LAST_PWD="$PWD"
    _PYTM_LAST_BRANCH="$branch"
    pytm hook resolve --apply >/dev/null 2>&1
  fi
  return 0
}
autoload -Uz add-zsh-hook 2>/dev/null
if typeset -f add-zsh-hook >/dev/null 2>&1; then
  add-zsh-hook precmd _pytm_hook_check
else
  precmd_functions+=(_pytm_hook_check)
fi
"""


@click.group(cls=Group)
def hook():
    """Track time automatically by directory and git branch."""


@hook.command()
@project_argument()
@click.option(
    "--path",
    default=None,
    help="Directory to link. Defaults to the current directory.",
)
def link(project_name, path):
    """
    Link a directory, and everything in it, to a project.

    Creates the project if it doesn't exist yet.
    """
    target = hook_handler.normalize(path or os.getcwd())
    created = []

    def create_if_missing(data):
        # Checked under the lock: a project another terminal has just
        # started must not be paused here.
        if project_name not in data:
            # Not started: linking a directory doesn't track anything yet.
            project_handler.pause(
                project_handler.create(data, project_name), project_name
            )
            created.append(project_name)
        return data

    data_handler.update(create_if_missing)
    if created:
        say(f"Created project: [blue]{escape(project_name)}[/blue].")

    def add_link(state):
        state.setdefault("hooks", {}).setdefault("links", {})[target] = project_name
        return state

    data_handler.update(add_link, settings.state_filepath)
    console.print(
        f"Linked [blue]{escape(target)}[/blue] to [bold blue]{escape(project_name)}[/bold blue]."
    )
    data = data_handler.load_data()
    if project_handler.is_closed(data, project_name):
        console.print(
            f"[yellow]{escape(project_name)} is {project_handler.status(data, project_name)}, "
            "so it won't be tracked until you start it with "
            "`pytm project start`.[/yellow]"
        )


@hook.command()
@click.option(
    "--path",
    default=None,
    help="Directory to unlink. Defaults to the current directory.",
)
def unlink(path):
    """Remove a directory's link."""
    target = hook_handler.normalize(path or os.getcwd())
    removed = []

    def remove_link(state):
        links = state.get("hooks", {}).get("links", {})
        if target in links:
            del links[target]
            removed.append(target)
        return state

    data_handler.update(remove_link, settings.state_filepath)
    if not removed:
        fail(f"{target} isn't linked.", "See the links with `pytm hook list`.")
    console.print(f"Unlinked [blue]{escape(target)}[/blue].")


@hook.command(name="list")
def list_links():
    """List the linked directories."""
    state = data_handler.load_data(settings.state_filepath)
    links = state.get("hooks", {}).get("links", {})
    if not links:
        say("No directories linked yet.")
        hint("Run `pytm hook link PROJECT_NAME` inside a project's directory.")
        return
    table = Table()
    table.add_column("Path", style="blue")
    table.add_column("Project", style="bold blue")
    for path, project_name in sorted(links.items()):
        table.add_row(escape(path), escape(project_name))
    console.print(table)


@hook.command()
@click.option(
    "--apply",
    "do_apply",
    is_flag=True,
    default=False,
    help="Actually switch project/task. Without this, only prints what would happen.",
)
@click.option(
    "--path",
    default=None,
    help="Directory to resolve. Defaults to the current directory.",
)
def resolve(do_apply, path):
    """
    Show which project and task a directory would track.

    With --apply, switch to them. That is what the shell hook runs when you
    change directory or branch, so it stays silent and exits with 0, unless
    your data was saved by a newer PyTM.
    """
    try:
        cwd = hook_handler.normalize(path or os.getcwd())

        if not do_apply:
            state = data_handler.load_data(settings.state_filepath)
            links = state.get("hooks", {}).get("links", {})
            project_name = hook_handler.resolve_project(links, cwd)
            branch = hook_handler.current_branch(cwd)
            if project_name:
                suffix = f", task: {escape(branch)}" if branch else ""
                console.print(f"project: {escape(project_name)}{suffix}")
                data = data_handler.load_data()
                if project_handler.is_closed(data, project_name):
                    console.print(
                        f"Not tracked: the project is "
                        f"{project_handler.status(data, project_name)}."
                    )
            else:
                console.print("No link for this directory.")
            return

        # The whole read-modify-write below is one locked unit: `resolve
        # --apply` runs automatically and frequently (every shell prompt,
        # potentially from several terminals in linked directories at
        # once), so two invocations racing on plain load/mutate/save
        # could otherwise clobber each other's state update. A short
        # timeout means a rare lock collision just skips this tick
        # silently rather than risking a noticeable shell hang.
        with data_handler.locked(settings.state_filepath, timeout=2):
            state = data_handler.load_data(settings.state_filepath)
            links = state.get("hooks", {}).get("links", {})
            project_name = hook_handler.resolve_project(links, cwd)
            if not project_name:
                return
            # Walking into the directory of a finished/aborted project must
            # not reopen it and start billing again; that takes an explicit
            # `pytm project start`.
            if project_handler.is_closed(data_handler.load_data(), project_name):
                return
            branch = hook_handler.current_branch(cwd)

            current_project = state.get(settings.CURRENT_PROJECT)
            current_task = state.get(settings.CURRENT_TASK)

            if current_project != project_name:
                # Pause every running task, not just the one `state`
                # happens to point at — another task can be left running
                # from an earlier visit, and leaving it running would
                # silently keep accruing time while we're elsewhere.
                data_handler.update(task_handler.pause_running)
                data_handler.update(
                    partial(project_handler.start, project_name=project_name)
                )
                state[settings.CURRENT_PROJECT] = project_name
                state[settings.CURRENT_TASK] = ""
                data_handler.write_unlocked(state, settings.state_filepath)
                current_task = ""

            if branch and branch != current_task:
                # `switch` pauses every running task itself (not just
                # `current_task`) before starting `branch` — covers a
                # task left running from an earlier, untracked visit too.
                data_handler.update(
                    partial(
                        task_handler.switch,
                        project_name=project_name,
                        to_task_name=branch,
                    )
                )
                state[settings.CURRENT_TASK] = branch
                data_handler.write_unlocked(state, settings.state_filepath)
    except Exception:
        # An ambient hook must never break the user's shell, no matter
        # what goes wrong (missing git, corrupt state, permissions,
        # lock contention...).
        pass


@hook.command()
@click.argument("shell", type=click.Choice(["bash", "zsh"]))
def init(shell):
    """
    Print the shell code that turns automatic tracking on.

    \b
    Add one of these to your shell's startup file:
      eval "$(pytm hook init bash)"   # ~/.bashrc
      eval "$(pytm hook init zsh)"    # ~/.zshrc
    """
    click.echo(ZSH_SNIPPET if shell == "zsh" else BASH_SNIPPET)
