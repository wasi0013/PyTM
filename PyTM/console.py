import click
from rich.console import Console

console = Console()


def say(message):
    """
    Prints a one-line message. Never wrapped, so that a command or a path
    in it can be copied.
    """
    console.print(message, soft_wrap=True, highlight=False)


def hint(message):
    """Prints what the user can do next."""
    console.print(f"[dim]{message}[/dim]", soft_wrap=True, highlight=False)


def fail(message, next_step=None):
    """
    Stops the command: prints to stderr and exits with code 1. Takes plain
    text, not Rich markup.
    """
    raise click.ClickException(f"{message}\n{next_step}" if next_step else message)
