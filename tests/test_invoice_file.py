"""
Tests that an invoice is complete in itself: it's sent to a client, who
doesn't have the logo file and may be offline.
"""

import base64
import re

import pytest
from click.testing import CliRunner

from PyTM.cli import cli
from PyTM.core import data_handler, invoice_handler

PNG = b"\x89PNG\r\n\x1a\n" + b"pixels"
JPEG = b"\xff\xd8\xff\xe0" + b"pixels"
SVG = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"/>'


def run(*args, exit_code=0):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == exit_code, result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    return result.output


def manual(pytm_home, *options):
    """Creates an invoice; returns what was printed and its HTML."""
    output = run(
        "invoice", "manual", "--non-interactive", "--user-name=Ada",
        "--client-name=Acme", "--hourly-rate=50", "--task=Design:2", *options,
    )  # fmt: skip
    files = sorted((pytm_home / "invoices").iterdir(), key=lambda f: f.stat().st_mtime)
    return output, files[-1].read_text()


def data_uri(image_type, content):
    return f'src="data:{image_type};base64,{base64.b64encode(content).decode()}"'


def test_nothing_is_loaded_from_elsewhere(pytm_home, tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(PNG)
    _, html = manual(pytm_home, f"--logo={logo}")
    assert "http" not in html
    assert "<link" not in html
    assert str(tmp_path) not in html


def test_every_class_in_use_has_a_style(pytm_home, tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(PNG)
    _, html = manual(pytm_home, f"--logo={logo}")
    used = {
        name for names in re.findall(r'class="([^"]*)"', html) for name in names.split()
    }
    styles = invoice_handler.STYLES.replace("\\", "")
    assert used
    assert [name for name in used if f".{name} " not in styles] == []


@pytest.mark.parametrize(
    "name, content, image_type",
    [
        ("logo.png", PNG, "image/png"),
        ("really a jpeg.png", JPEG, "image/jpeg"),
        ("R&D 'logo'.svg", SVG, "image/svg+xml"),
        ("logo.gif", b"GIF89a...", "image/gif"),
        ("logo.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
    ],
)
def test_the_saved_logo_is_in_the_invoice(
    pytm_home, tmp_path, name, content, image_type
):
    (tmp_path / name).write_bytes(content)
    run("config", "invoice", "--logo", str(tmp_path / name))
    _, html = manual(pytm_home)
    assert data_uri(image_type, content) in html


def test_logo_in_the_home_folder(pytm_home, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / "logo.png").write_bytes(PNG)
    _, html = manual(pytm_home, "--logo=~/logo.png")
    assert data_uri("image/png", PNG) in html


def test_a_web_address_is_used_as_it_is(pytm_home):
    _, html = manual(pytm_home, "--logo=https://example.com/a.png?x=1&y=2")
    assert 'src="https://example.com/a.png?x=1&amp;y=2"' in html


def test_no_logo_means_no_image(pytm_home):
    output, html = manual(pytm_home)
    assert "<img" not in html
    assert "won't have a logo" not in output


def test_a_saved_logo_that_is_gone_is_left_out_with_a_warning(pytm_home, tmp_path):
    (tmp_path / "logo.png").write_bytes(PNG)
    run("config", "invoice", "--logo", str(tmp_path / "logo.png"))
    (pytm_home / "invoice-logo.png").unlink()
    output, html = manual(pytm_home)
    assert "<img" not in html
    assert "doesn't exist. The invoice won't have a logo." in output.replace("\n", " ")


def test_an_unusable_logo_is_refused_when_it_is_given(pytm_home, tmp_path):
    (tmp_path / "logo.pdf").write_bytes(b"%PDF-1.7")
    given = f"--logo={tmp_path / 'logo.pdf'}"
    for command in (
        ["config", "invoice", given],
        ["invoice", "manual", "--non-interactive", "--hourly-rate=1", given],
    ):
        assert "isn't a PNG, JPEG, SVG, GIF or WebP" in run(*command, exit_code=1)
    run("invoice", "manual", "--non-interactive", "--logo=/nope.png", exit_code=1)
    assert not (pytm_home / "invoices").exists()


def test_config_only_saves_a_logo_file(pytm_home):
    output = run("config", "invoice", "--logo=https://example.com/a.png", exit_code=1)
    assert "must be a file on this computer" in output


def test_a_failed_logo_does_not_mark_time_as_invoiced(pytm_home):
    run("start", "design", "-p", "site")
    run("task", "edit", "design", "--duration", "2")
    run("stop")
    run(
        "invoice", "auto", "site", "--non-interactive", "--hourly-rate=1",
        "--logo=/nope.png", exit_code=1,
    )  # fmt: skip
    assert "invoiced" not in data_handler.load_data()["site"]["tasks"]["design"]
