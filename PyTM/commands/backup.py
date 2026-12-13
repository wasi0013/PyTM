import os

import click
from rich.markup import escape

from PyTM import settings
from PyTM.commands.common import Group
from PyTM.console import console, fail
from PyTM.core import backup_handler, data_handler


def _repo_root():
    return os.path.abspath(settings.data_folder)


def _backup_config(state):
    return state.setdefault("config", {}).setdefault("backup", {})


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
    state = data_handler.load_data(settings.state_filepath)
    _backup_config(state)["enabled"] = True
    data_handler.save_data(state, settings.state_filepath)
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
    state = data_handler.load_data(settings.state_filepath)
    _backup_config(state)["enabled"] = False
    data_handler.save_data(state, settings.state_filepath)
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
    state = data_handler.load_data(settings.state_filepath)
    _backup_config(state)["remote_name"] = name
    data_handler.save_data(state, settings.state_filepath)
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
    state = data_handler.load_data(settings.state_filepath)
    cfg = _backup_config(state)
    if cfg.get("remote_name") == name:
        cfg["remote_name"] = None
    data_handler.save_data(state, settings.state_filepath)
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
