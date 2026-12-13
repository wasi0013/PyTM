"""Reading and writing durations."""

import math
import re


def format_duration(seconds):
    """
    Short form for the terminal: `42s`, `5m 03s`, `46h 00m 00s`. Hours
    aren't turned into days, because that's what gets billed. Can be
    negative: a `task edit` correction can outweigh the other time logged
    that day.
    """
    seconds = int(round(seconds))
    sign = "-" if seconds < 0 else ""
    minutes, seconds = divmod(abs(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{sign}{hours}h {minutes:02d}m {seconds:02d}s"
    if minutes:
        return f"{sign}{minutes}m {seconds:02d}s"
    return f"{sign}{seconds}s"


def get_duration_str(seconds):
    """Worded form for invoices. `seconds` is an int, 0 or higher."""
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)

    def count(number, unit):
        return f"{number} {unit}" if number == 1 else f"{number} {unit}s"

    if not (days or hours or minutes):
        return f"{seconds:02d} seconds"
    duration = f"{minutes:02d} mins {seconds:02d} secs"
    if days or hours:
        duration = f"{count(hours, 'hour')} {duration}"
    if days:
        duration = f"{count(days, 'day')} {duration}"
    return duration


def parse_hours(text):
    """
    Reads a duration as hours: a plain number is hours (`2.5`), and
    `1h30m`, `90m` and `1:30` mean what they say. Raises ValueError.
    """
    text = text.strip().lower()
    clock = re.fullmatch(r"(\d+):([0-5]\d)", text)
    if clock:
        return int(clock[1]) + int(clock[2]) / 60
    units = re.fullmatch(
        r"(?:(\d+(?:\.\d+)?)\s*h)?\s*(?:(\d+(?:\.\d+)?)\s*m)?\s*(?:(\d+)\s*s)?", text
    )
    if text and units:
        hours, minutes, seconds = (float(part or 0) for part in units.groups())
        return hours + minutes / 60 + seconds / 3600
    hours = float(text)
    if not (math.isfinite(hours) and hours >= 0):
        raise ValueError(text)
    return hours
