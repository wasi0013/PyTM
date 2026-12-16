import copy
import datetime
import json
import os
import shutil
import tempfile

import click
from rich.markup import escape
from rich.table import Table

from PyTM import settings
from PyTM.commands.common import Group, confirm, yes_option
from PyTM.console import console, fail, hint, say
from PyTM.core import backup_handler, data_handler, task_handler
from PyTM.core.durations import format_duration


def _repo_root():
    return os.path.abspath(settings.data_folder)


def _backup_config(state):
    return state.setdefault("config", {}).setdefault("backup", {})


def _save_backup_config(change):
    """
    Applies `change` to the backup settings as one locked update, so a
    shell hook saving the state at the same moment isn't undone.
    """

    def save(state):
        change(_backup_config(state))
        return state

    data_handler.update(save, settings.state_filepath)


@click.group(cls=Group)
def backup():
    """
    Keep the history of your data in a local git repository.

    Nothing leaves this machine unless you run `pytm backup push`.
    """


@backup.command()
def enable():
    """
    Turn automatic backups on.

    ~/.pytm becomes a git repository, and every change is committed to it.
    """
    if not backup_handler.is_git_available():
        raise click.ClickException(
            "git isn't installed or isn't on PATH. Install git and try again."
        )
    repo_root = _repo_root()
    if not backup_handler.init_repo(repo_root):
        raise click.ClickException(f"Failed to initialize a git repo at {repo_root}.")
    _save_backup_config(lambda cfg: cfg.update(enabled=True))
    console.print(
        f"[green]Backup enabled.[/green] {escape(repo_root)} is now a git repo; "
        "every write is committed automatically."
    )
    console.print(
        "[i]No remote configured — this stays local-only until you run "
        "`pytm backup remote set URL`.[/i]"
    )


@backup.command()
def disable():
    """Turn automatic backups off. The history and remote are kept."""
    repo_root = _repo_root()
    # Flush anything pending while backup is still enabled, so turning it
    # off doesn't leave the most recent write uncommitted.
    backup_handler.commit_all(repo_root, "PyTM backup: flush before disabling")
    _save_backup_config(lambda cfg: cfg.update(enabled=False))
    # The save above triggers no auto-commit (enabled is now False), so
    # the disable itself is recorded explicitly here instead.
    backup_handler.commit_all(repo_root, "PyTM backup: disabled")
    console.print("[yellow]Backup disabled.[/yellow] Existing history is untouched.")


@backup.command()
def commit():
    """
    Commit any pending changes now.

    Works whether or not automatic backups are on.
    """
    repo_root = _repo_root()
    if not backup_handler.is_repo(repo_root):
        raise click.ClickException(
            "No backup repo yet. Run `pytm backup enable` first."
        )
    if not backup_handler.commit_all(repo_root, "PyTM backup: manual commit"):
        raise click.ClickException("Commit failed, or timed out waiting on a lock.")
    console.print("[green]Backup repo is up to date.[/green]")


@backup.command()
def status():
    """Show whether backups are on, the last commit and the remote."""
    repo_root = _repo_root()
    state = data_handler.load_data(settings.state_filepath)
    cfg = state.get("config", {}).get("backup", {})
    enabled = bool(cfg.get("enabled"))
    console.print(
        "Auto-backup: "
        + ("[green]enabled[/green]" if enabled else "[yellow]disabled[/yellow]")
    )
    if not backup_handler.is_repo(repo_root):
        console.print("[i]No git repo yet. Run `pytm backup enable`.[/i]")
        return
    console.print(f"Repo: [blue]{escape(repo_root)}[/blue]")
    dirty = backup_handler.has_uncommitted_changes(repo_root)
    if dirty is None:
        console.print("[red]Could not read git status.[/red]")
    else:
        console.print(
            "Working tree: "
            + (
                "[yellow]uncommitted changes[/yellow]"
                if dirty
                else "[green]clean[/green]"
            )
        )
    if enabled and dirty:
        console.print(
            "[yellow]The last automatic commit didn't go through. "
            "Run `pytm backup commit` to retry.[/yellow]"
        )
    commit_info = backup_handler.last_commit_info(repo_root)
    if commit_info:
        console.print(
            f"Last commit: [bold]{commit_info['hash'][:8]}[/bold] "
            f"{commit_info['date']} — {escape(commit_info['message'])}"
        )
    else:
        console.print("[i]No commits yet.[/i]")
    remote_name = cfg.get("remote_name")
    if remote_name:
        url = backup_handler.get_remote_url(repo_root, remote_name)
        console.print(
            f"Remote: [blue]{escape(remote_name)}[/blue] -> {escape(url) if url else '[red]missing[/red]'}"
        )
    else:
        console.print(
            "[i]No remote configured. `pytm backup remote set URL` to add one.[/i]"
        )


@backup.group(name="remote", cls=Group)
def remote():
    """Choose where `pytm backup push` sends the backup."""


@remote.command("set")
@click.argument("url")
@click.option("--name", default=None, help="Remote name (default: origin).")
def remote_set(url, name):
    """
    Set the git remote to push to.

    This doesn't push anything; run `pytm backup push` for that.
    """
    name = name or settings.DEFAULT_BACKUP_REMOTE
    repo_root = _repo_root()
    if not backup_handler.is_repo(repo_root):
        raise click.ClickException(
            "No backup repo yet. Run `pytm backup enable` first."
        )
    if not backup_handler.set_remote(repo_root, url, name):
        raise click.ClickException("Failed to configure remote.")
    _save_backup_config(lambda cfg: cfg.update(remote_name=name))
    console.print(
        f"[green]Remote '{escape(name)}' set to {escape(url)}.[/green] "
        "Run `pytm backup push` to push."
    )


@remote.command("remove")
@click.option("--name", default=None, help="Remote name (default: origin).")
def remote_remove(name):
    """Remove the git remote. The backup there isn't deleted."""
    name = name or settings.DEFAULT_BACKUP_REMOTE
    repo_root = _repo_root()
    if not backup_handler.get_remote_url(repo_root, name):
        fail(f"Remote '{name}' doesn't exist.")
    backup_handler.remove_remote(repo_root, name)

    def forget_remote(cfg):
        if cfg.get("remote_name") == name:
            cfg["remote_name"] = None

    _save_backup_config(forget_remote)
    console.print(f"[yellow]Remote '{escape(name)}' removed.[/yellow]")


@backup.command()
@click.option(
    "--name",
    "remote_name",
    default=None,
    help="Remote name (defaults to the configured one, or 'origin').",
)
@click.option(
    "--branch", default=None, help="Branch to push (defaults to the current branch)."
)
def push(remote_name, branch):
    """
    Push the backup to its remote.

    PyTM never pushes by itself, so run this to update the remote copy.
    """
    repo_root = _repo_root()
    if not backup_handler.is_repo(repo_root):
        raise click.ClickException(
            "No backup repo yet. Run `pytm backup enable` first."
        )
    state = data_handler.load_data(settings.state_filepath)
    cfg = state.get("config", {}).get("backup", {})
    name = remote_name or cfg.get("remote_name") or settings.DEFAULT_BACKUP_REMOTE
    ok, message = backup_handler.push(repo_root, name=name, branch=branch)
    if not ok:
        raise click.ClickException(message)
    console.print(f"[green]{escape(message)}[/green]")


def _require_repo(repo_root):
    if not backup_handler.is_repo(repo_root):
        raise click.ClickException(
            "No backup repo yet. Run `pytm backup enable` first."
        )


def _saved_at(commit):
    """When a backup was made, on the clock of the computer that made it."""
    return datetime.datetime.fromisoformat(commit["date"]).replace(tzinfo=None)


def _when(commit):
    """`_saved_at` in the form task times are stored in."""
    return f"{_saved_at(commit)}"


def _short(commit):
    return commit["hash"][:8]


def _data_at(repo_root, commit):
    """
    The time data as it was in `commit`, or None if the backup has none.
    Raises `NewerDataError` for data this version can't read.
    """
    text = backup_handler.file_at(
        repo_root, commit["hash"], os.path.basename(settings.data_filepath)
    )
    if text is None:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        fail(f"The time data in backup {_short(commit)} can't be read.")
    if not isinstance(data, dict):
        fail(f"The time data in backup {_short(commit)} can't be read.")
    return data_handler.check_version(data, f"Backup {_short(commit)}")


def _totals(data):
    """`(projects, seconds tracked)`. Running timers count up to now."""
    seconds = sum(
        task_handler.total_duration(task)
        for project in data.values()
        for task in project.get("tasks", {}).values()
    )
    return len(data), seconds


def _describe(data):
    projects, seconds = _totals(data)
    noun = "project" if projects == 1 else "projects"
    return f"{projects} {noun}, {format_duration(seconds)} tracked"


def _say_stopped(stopped, commit):
    for project_name, task_name in stopped:
        say(
            f"[green]{escape(task_name)}[/green] ([blue]{escape(project_name)}[/blue]) "
            f"was running in that backup. It's stopped at "
            f"{_saved_at(commit):%Y-%m-%d %H:%M}, when the backup was made."
        )
    if stopped:
        hint("Add time worked after that with `pytm task edit`.")


def _invoices(data):
    """
    `{(project_name, at): entry}` for every invoice recorded in `data`. An
    invoice is identified by when it was recorded, as in `invoice_handler`.
    """
    return {
        (project_name, entry["at"]): entry
        for project_name, project in data.items()
        for task in project.get("tasks", {}).values()
        for entry in task.get("invoiced", [])
    }


def _invoice_name(entry, project_name):
    project = f"[blue]{escape(project_name)}[/blue]"
    if entry.get("file") is None:
        return f"The time of {project} marked as invoiced on {entry['at'][:10]}"
    return f"Invoice {escape(str(entry['number']))} ({project})"


def _say_invoice_changes(current, restored, commit):
    """
    Restoring can take invoices out of the data, and their time would then
    be billed again. Said before asking, and also with --yes.
    """
    now, then = _invoices(current), _invoices(restored)
    for (project_name, at), entry in sorted(now.items()):
        if (project_name, at) not in then:
            console.print(
                f"[yellow]{_invoice_name(entry, project_name)} isn't in backup "
                f"{_short(commit)}. Its time becomes billable again.[/yellow]",
                soft_wrap=True,
            )
            hint(
                f"So that it isn't billed twice, run `pytm invoice mark "
                f"{escape(project_name)} --until {at[:10]}` after restoring."
            )
    for (project_name, at), entry in sorted(then.items()):
        if (project_name, at) not in now:
            say(
                f"{_invoice_name(entry, project_name)} is in the backup but was "
                "undone since. Its time counts as invoiced again."
            )


def _forget_active_task(data):
    """
    Clears the active task if it isn't running in `data`. The shell hook
    only starts a branch's task when it differs from the active one, so it
    would otherwise never start tracking again.
    """

    def save(state):
        task_name = state.get(settings.CURRENT_TASK)
        project = data.get(state.get(settings.CURRENT_PROJECT)) or {}
        task = project.get("tasks", {}).get(task_name) if task_name else None
        if task_name and (task is None or task.get("status") != settings.STARTED):
            state[settings.CURRENT_TASK] = ""
        return state

    data_handler.update(save, settings.state_filepath)


@backup.command(name="list")
@click.option(
    "--limit",
    "-n",
    default=20,
    show_default=True,
    type=click.IntRange(min=1),
    help="How many backups to show.",
)
def list_backups(limit):
    """Show the backups of your time data, newest first."""
    repo_root = _repo_root()
    _require_repo(repo_root)
    commits = backup_handler.file_history(
        repo_root, os.path.basename(settings.data_filepath), limit
    )
    if not commits:
        say("No backups of your time data yet.")
        return
    table = Table()
    table.add_column("Backup", style="bold")
    table.add_column("Made")
    table.add_column("Projects", justify="right")
    table.add_column("Tracked", justify="right")
    table.add_column("Running")
    for commit in commits:
        try:
            data = _data_at(repo_root, commit)
        except (data_handler.NewerDataError, click.ClickException):
            data = None
        if data is None:
            projects, tracked, running = "?", "?", ""
        else:
            data = copy.deepcopy(data)
            stopped = task_handler.pause_running_at(data, _when(commit))
            count, seconds = _totals(data)
            projects, tracked = str(count), format_duration(seconds)
            running = ", ".join(
                f"{escape(task)} ({escape(project)})" for project, task in stopped
            )
        table.add_row(
            _short(commit),
            f"{_saved_at(commit):%Y-%m-%d %H:%M:%S}",
            projects,
            tracked,
            running,
        )
    console.print(table)
    hint("Bring one back with `pytm backup restore BACKUP`.")


@backup.command()
@click.argument("backup_name", metavar="[BACKUP]", required=False)
@click.option(
    "--from",
    "url",
    default=None,
    help="Download everything from this backup remote, for example on a new computer.",
)
@yes_option
def restore(backup_name, url, yes):
    """
    Bring back your data from a backup.

    \b
    pytm backup restore BACKUP       your time data as it was in BACKUP,
                                     from `pytm backup list`
    pytm backup restore --from URL   everything, from a backup remote

    Restoring is itself backed up, so it can be undone. Settings, linked
    folders and invoice files are only brought back by --from.
    """
    if bool(backup_name) == bool(url):
        fail(
            "Give either a backup from `pytm backup list`, or --from URL.",
            "Run `pytm backup restore --help` for more.",
        )
    if url:
        _restore_from(url, yes)
    else:
        _restore_backup(backup_name, yes)


def _restore_backup(backup_name, yes):
    repo_root = _repo_root()
    _require_repo(repo_root)
    commit = backup_handler.find_commit(repo_root, backup_name)
    if commit is None:
        fail(f"No backup called '{backup_name}'.", "See them with `pytm backup list`.")
    restored = _data_at(repo_root, commit)
    if restored is None:
        fail(f"Backup {_short(commit)} has no time data.")
    stopped = task_handler.pause_running_at(restored, _when(commit))
    current = data_handler.load_data()
    if restored == current:
        say(f"Your time data already matches backup {_short(commit)}.")
        return
    say(
        f"Backup {_short(commit)}, made {_saved_at(commit):%Y-%m-%d %H:%M}: "
        f"{_describe(restored)}."
    )
    say(f"Now: {_describe(current)}.")
    _say_invoice_changes(current, restored, commit)
    running_now = task_handler.running_tasks(current)
    confirm(f"Replace your time data with backup {_short(commit)}?", yes)

    with data_handler.locked(settings.data_filepath):
        # What's there now goes into the history first, so this can be undone.
        if not backup_handler.commit_all(repo_root, "PyTM backup: before restoring"):
            fail(
                "Couldn't back up your current data first, so nothing was restored.",
                "Try again, or run `pytm backup status`.",
            )
        before = backup_handler.last_commit_info(repo_root)
        data_handler.write_unlocked(restored, settings.data_filepath, backup=False)
        committed = backup_handler.commit_all(
            repo_root, f"PyTM backup: restored data.json from {_short(commit)}"
        )
    _forget_active_task(restored)
    say(f"Restored your time data from backup {_short(commit)}.")
    _say_stopped(stopped, commit)
    for project_name, task_name, _ in running_now:
        say(
            f"[green]{escape(task_name)}[/green] ([blue]{escape(project_name)}[/blue]) "
            "was running. It's stopped, and its time is in the backup that "
            "undoes this."
        )
    if before:
        hint(f"Undo with `pytm backup restore {_short(before)}`.")
    if not committed:
        console.print(
            "[yellow]The restore isn't in the backup history yet. "
            "Run `pytm backup commit`.[/yellow]"
        )


def _lock_names():
    return {
        os.path.basename(settings.data_filepath) + ".lock",
        os.path.basename(settings.state_filepath) + ".lock",
    }


def _worth_keeping(folder):
    """
    False only for a folder holding nothing but the empty files PyTM makes
    on its first run, as on a new computer.
    """
    if not os.path.isdir(folder):
        return False
    names = set(os.listdir(folder)) - _lock_names()
    expected = {
        os.path.basename(settings.data_filepath),
        os.path.basename(settings.state_filepath),
    }
    if names - expected:
        return True
    try:
        data = data_handler.load_data(settings.data_filepath)
        state = data_handler.load_data(settings.state_filepath)
    except Exception:
        return True
    return bool(data) or any(state.values())


def _aside_name(folder):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = f"{folder}-before-restore-{stamp}"
    number = 1
    while os.path.exists(candidate):
        number += 1
        candidate = f"{folder}-before-restore-{stamp}-{number}"
    return candidate


def _restore_from(url, yes):
    folder = os.path.abspath(settings.data_folder)
    workspace = tempfile.mkdtemp(dir=os.path.dirname(folder), prefix=".pytm-restore-")
    try:
        download = os.path.join(workspace, "backup")
        ok, message = backup_handler.clone(url, download)
        if not ok:
            fail(f"Couldn't download the backup: {message}")
        data_path = os.path.join(download, os.path.basename(settings.data_filepath))
        state_path = os.path.join(download, os.path.basename(settings.state_filepath))
        if not os.path.exists(data_path):
            fail("That repository has no data.json, so it isn't a PyTM backup.")
        try:
            restored = data_handler.load_data(data_path)
            state = data_handler.load_data(state_path)
        except ValueError:
            fail("The data in that backup can't be read.")
        commit = backup_handler.last_commit_info(download)
        stopped = (
            task_handler.pause_running_at(restored, _when(commit)) if commit else []
        )
        made = f", made {_saved_at(commit):%Y-%m-%d %H:%M}" if commit else ""
        say(f"Backup{made}: {_describe(restored)}.")
        keep = _worth_keeping(folder)
        aside = _aside_name(folder) if keep else os.path.join(workspace, "empty")
        if keep:
            say(f"What's in {escape(folder)} now will be moved to {escape(aside)}.")
        confirm(f"Restore {folder} from this backup?", yes)

        # Held so that a shell hook can't write in the middle of the swap.
        with data_handler.locked(settings.data_filepath), data_handler.locked(
            settings.state_filepath
        ):
            try:
                os.rename(folder, aside)
            except OSError as error:
                fail(f"Couldn't move {folder} aside: {error}. Nothing was changed.")
            try:
                os.rename(download, folder)
            except OSError as error:
                os.rename(aside, folder)
                fail(f"Couldn't put the backup in place: {error}. Nothing was changed.")
    finally:
        shutil.rmtree(workspace, ignore_errors=True)

    if stopped:
        with data_handler.locked(settings.data_filepath):
            data_handler.write_unlocked(restored, settings.data_filepath, backup=False)
            backup_handler.commit_all(
                folder, "PyTM backup: stopped the timers running in the backup"
            )
    _forget_active_task(restored)
    remote_name = state.get("config", {}).get("backup", {}).get("remote_name")
    if remote_name and remote_name != settings.DEFAULT_BACKUP_REMOTE:
        backup_handler.set_remote(folder, url, remote_name)

    say(f"Restored {escape(folder)} from the backup.")
    if keep:
        say(f"Your previous data is in {escape(aside)}.")
    _say_stopped(stopped, commit)
    links = state.get("hooks", {}).get("links", {})
    missing = sorted(path for path in links if not os.path.isdir(path))
    if missing:
        say("These linked folders don't exist on this computer:")
        for path in missing:
            say(f"  {escape(path)} ({escape(links[path])})")
        hint(
            "Link the project's folder here with `pytm hook link PROJECT_NAME`, "
            "and remove the old one with `pytm hook unlink --path FOLDER`."
        )
    enabled = state.get("config", {}).get("backup", {}).get("enabled")
    say(f"Automatic backups are {'on' if enabled else 'off'}, as they were before.")
