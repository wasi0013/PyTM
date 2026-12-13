import pytest

from PyTM.core.durations import format_duration, get_duration_str, parse_hours


@pytest.mark.parametrize(
    "seconds, text",
    [
        (0, "0s"),
        (59.6, "1m 00s"),
        (3599, "59m 59s"),
        (3600, "1h 00m 00s"),
        (165600, "46h 00m 00s"),
        # A correction can outweigh the rest of the day.
        (-90, "-1m 30s"),
        (-10800, "-3h 00m 00s"),
    ],
)
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text


@pytest.mark.parametrize(
    "seconds, text",
    [
        (0, "00 seconds"),
        (90, "01 mins 30 secs"),
        (3600, "1 hour 00 mins 00 secs"),
        (7200, "2 hours 00 mins 00 secs"),
        (86400, "1 day 0 hours 00 mins 00 secs"),
    ],
)
def test_get_duration_str(seconds, text):
    assert get_duration_str(seconds) == text


@pytest.mark.parametrize(
    "text, hours",
    [
        ("2.5", 2.5),
        ("0", 0),
        ("90", 90),
        ("1h30m", 1.5),
        ("1H 30M", 1.5),
        ("90m", 1.5),
        ("1.5h", 1.5),
        ("1:30", 1.5),
        ("36s", 0.01),
    ],
)
def test_parse_hours(text, hours):
    assert parse_hours(text) == pytest.approx(hours)


@pytest.mark.parametrize("text", ["", " ", "abc", "-1", "nan", "inf", "1:75", "1h30"])
def test_parse_hours_rejects(text):
    with pytest.raises(ValueError):
        parse_hours(text)
