import base64
import copy
import datetime
import os
import re
from decimal import ROUND_HALF_UP, Decimal
from html import escape

from PyTM import settings
from PyTM.core import digest_handler, money, task_handler
from PyTM.core.durations import get_duration_str

# In the invoice itself, so that it looks the same offline and for a client.
STYLES = """
    *, ::before, ::after { box-sizing: border-box; border: 0 solid; }
    html { line-height: 1.5; -webkit-text-size-adjust: 100%; }
    body {
        margin: 0;
        font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont,
            "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif;
    }
    h1, h2, p { margin: 0; font-size: inherit; font-weight: inherit; }
    img { display: block; max-width: 100%; }
    table { border-collapse: collapse; text-indent: 0; }
    .bg-gray-100 { background: #f3f4f6; }
    .bg-white { background: #fff; }
    .border { border-width: 1px; }
    .border-gray-300 { border-color: #d1d5db; }
    .rounded-lg { border-radius: 0.5rem; }
    .shadow-lg {
        box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.1),
            0 4px 6px -2px rgba(0, 0, 0, 0.05);
    }
    .flex { display: flex; }
    .items-center { align-items: center; }
    .justify-between { justify-content: space-between; }
    .justify-end { justify-content: flex-end; }
    .container { width: 100%; }
    .mx-auto { margin-left: auto; margin-right: auto; }
    .w-full { width: 100%; }
    .w-1\\/2 { width: 50%; }
    .p-2 { padding: 0.5rem; }
    .p-8 { padding: 2rem; }
    .py-1 { padding-top: 0.25rem; padding-bottom: 0.25rem; }
    .py-8 { padding-top: 2rem; padding-bottom: 2rem; }
    .mt-4 { margin-top: 1rem; }
    .mb-4 { margin-bottom: 1rem; }
    .mr-4 { margin-right: 1rem; }
    .text-left { text-align: left; }
    .text-right { text-align: right; }
    .text-sm { font-size: 0.875rem; line-height: 1.25rem; }
    .text-2xl { font-size: 1.5rem; line-height: 2rem; }
    .font-semibold { font-weight: 600; }
    @media (min-width: 640px) { .container { max-width: 640px; } }
    @media (min-width: 768px) { .container { max-width: 768px; } }
    @media (min-width: 1024px) { .container { max-width: 1024px; } }
    @media (min-width: 1280px) { .container { max-width: 1280px; } }
    @media (min-width: 1536px) { .container { max-width: 1536px; } }
    @media print {
        .bg-gray-100 { background: none; }
        .shadow-lg { box-shadow: none; }
        tr { break-inside: avoid; }
    }
"""


def _round(value):
    """
    Rounds to 2 decimals, halves up, like a client's calculator would.
    (`round()` on floats turns e.g. 21.125 into 21.12.)
    """
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _escaped(values):
    return {
        key: escape(str(value)) if value is not None else ""
        for key, value in values.items()
    }


def _safe_filename(text):
    """Replaces characters that are path separators or illegal on Windows."""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", str(text)).strip(" .")


def save(html, folder, title, invoice_number):
    """
    Writes an invoice and returns its path, never replacing an existing
    file: an invoice that was already sent must stay retrievable. The
    first one is `TITLE.html`, later ones `TITLE-NUMBER.html`, then
    `TITLE-NUMBER-2.html` and so on.
    """
    os.makedirs(folder, exist_ok=True)
    name = _safe_filename(title) or "Invoice"
    numbered = f"{name}-{_safe_filename(invoice_number)}"
    candidate, attempt = name, 1
    while True:
        path = os.path.join(folder, f"{candidate}.html")
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(html)
            return path
        except FileExistsError:
            candidate = numbered if attempt == 1 else f"{numbered}-{attempt}"
            attempt += 1


def is_url(logo):
    return re.match(r"(https?://|data:)", str(logo), re.IGNORECASE) is not None


def _image_type(content):
    """Goes by the content: the saved logo is a .png whatever it really is."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    if b"<svg" in content[:4096]:
        return "image/svg+xml"
    return None


def logo_source(logo):
    """
    What goes in the `src` of the logo: the image itself, because a client
    doesn't have the file. A web address is used as it is. Empty without a
    logo. Raises ValueError, saying why, if the logo can't be used.
    """
    if not logo or is_url(logo):
        return logo or ""
    try:
        with open(os.path.expanduser(logo), "rb") as f:
            content = f.read()
    except FileNotFoundError:
        raise ValueError(f"Logo file '{logo}' doesn't exist.")
    except OSError as error:
        raise ValueError(f"Can't read logo file '{logo}': {error.strerror}.")
    image_type = _image_type(content)
    if image_type is None:
        raise ValueError(
            f"Logo file '{logo}' isn't a PNG, JPEG, SVG, GIF or WebP image."
        )
    return f"data:{image_type};base64,{base64.b64encode(content).decode()}"


def _logo_tag(logo, name):
    """Nothing without a usable logo: a client would see a broken image."""
    try:
        source = logo_source(logo)
    except ValueError:
        return ""
    if not source:
        return ""
    return f"""<img src="{escape(source)}" width=150 alt="{name}" class="mr-4" style="height:auto;">"""


def invoiced_seconds(task):
    """Seconds of a task that are on earlier invoices."""
    return sum(entry["seconds"] for entry in task.get("invoiced", []))


def terms(user, meta):
    """
    What a project is billed with: `hourly_rate`, `currency`, `tax_label`,
    `tax_percent` and `payment_days`, as text. A project's own value comes
    first, then the user's. A rate always goes with its currency: a project
    billed in another currency than the user's never gets the user's rate,
    so 50 USD an hour can't quietly become 50 EUR.
    """

    def own(source, key):
        return str(source.get(key) or "").strip()

    user_currency = own(user, "currency") or money.DEFAULT_CURRENCY
    currency = own(meta, "currency") or user_currency
    if own(meta, "hourly_rate"):
        hourly_rate = own(meta, "hourly_rate")
    elif currency == user_currency:
        hourly_rate = own(user, "hourly_rate")
    else:
        hourly_rate = ""
    picked = {
        key: own(meta, key) or own(user, key)
        for key in ("tax_label", "tax_percent", "payment_days")
    }
    if picked["tax_percent"].lower() == "none":
        picked["tax_percent"] = ""
    return {"hourly_rate": hourly_rate, "currency": currency, **picked}


def billable_seconds(project, until=None):
    """
    `{task_name: seconds}` that aren't invoiced yet. With `until`, a date,
    only what was tracked up to the end of that day: a session that passes
    midnight is cut there.
    """
    tracked = {}
    if until:
        end = datetime.datetime(until.year, until.month, until.day)
        tracked = digest_handler.collect(
            {"": project}, datetime.datetime.min, end + datetime.timedelta(days=1)
        ).get("", {})
    result = {}
    for name, task in project.get("tasks", {}).items():
        seconds = uninvoiced_seconds(task)
        if until:
            before = tracked.get(name, {}).get("seconds", 0)
            seconds = min(seconds, before - invoiced_seconds(task))
        result[name] = seconds
    return result


def corrections_after(project, until):
    """
    `[(task_name, "YYYY-MM-DD", seconds), ...]`: corrections made after the
    day `until`, on tasks that still have time to invoice. A correction is
    dated on the day it was made, not the day it corrects, so a cut at
    `until` can't tell which side it belongs on.
    """
    end = datetime.datetime(until.year, until.month, until.day) + datetime.timedelta(
        days=1
    )
    found = []
    for name, task in project.get("tasks", {}).items():
        if task.get("status") == settings.ABORTED or not round(
            uninvoiced_seconds(task)
        ):
            continue
        for session in task.get("sessions") or []:
            start = datetime.datetime.fromisoformat(session["start"])
            if "delta" in session and start >= end:
                found.append((name, f"{start:%Y-%m-%d}", session["delta"]))
    return found


def uninvoiced_seconds(task):
    """
    Seconds of a task that still have to be invoiced. Negative if the task
    was corrected to less than what was already invoiced: that comes off the
    next time that's tracked on it.
    """
    return task_handler.total_duration(task) - invoiced_seconds(task)


def _is_billable(seconds):
    return _round(seconds / 3600) > 0


def billable(project, until=None):
    """
    Returns a copy of the project with only the time that hasn't been
    invoiced yet, as of this moment: the invoice that's reviewed is the one
    that gets created. The stored tasks aren't changed, and keep running.
    With `until`, a date, only the time tracked up to the end of that day.

    Once a project has an invoice, or with `until`, tasks without new time
    are left out. So is time that rounds to 0.00 hours; it's billed along
    with later time.
    """
    project = copy.deepcopy(project)
    leave_out_empty = until is not None or last_invoice(project) is not None
    seconds_by_task = billable_seconds(project, until)
    tasks = {}
    for name, task in project.get("tasks", {}).items():
        seconds = seconds_by_task[name]
        if leave_out_empty and not _is_billable(seconds):
            continue
        task["duration"] = seconds
        if task["status"] == settings.STARTED:
            task["status"] = settings.PAUSED
        tasks[name] = task
    project["tasks"] = tasks
    return project


def record(project, seconds_by_task, number=None, file=None):
    """
    Remembers on each task how much of it was invoiced. Everything recorded
    in one call has the same `at`, which is what identifies the invoice:
    numbers are free text, and don't have to be unique.
    """
    at = f"{datetime.datetime.now()}"
    for name, seconds in seconds_by_task.items():
        if _is_billable(seconds):
            project["tasks"][name].setdefault("invoiced", []).append(
                {"at": at, "seconds": seconds, "number": number, "file": file}
            )


def last_invoice(project):
    """
    The latest recorded invoice as `{at, number, file, seconds}`, or None.
    """
    entries = [
        entry
        for task in project.get("tasks", {}).values()
        for entry in task.get("invoiced", [])
    ]
    if not entries:
        return None
    last = max(entries, key=lambda entry: entry["at"])
    seconds = sum(entry["seconds"] for entry in entries if entry["at"] == last["at"])
    return {**last, "seconds": seconds}


def forget(project, at):
    """Makes the time of the invoice recorded at `at` billable again."""
    for task in project.get("tasks", {}).values():
        if "invoiced" in task:
            task["invoiced"] = [e for e in task["invoiced"] if e["at"] != at]
            if not task["invoiced"]:
                del task["invoiced"]


def display_name(task_name):
    return task_name.replace("_", " ").replace("-", " ").title()


def find_files(folder, project, project_title):
    """
    Names of the saved invoices that look like they're for a project: they
    have its title or, because versions before 0.0.20 left that empty unless
    it was set, no title but one of its tasks.
    """
    titled = f">Project: {escape(project_title)}</h1>"
    cells = [f">{escape(display_name(name))}</td>" for name in project["tasks"]]
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith(".html"):
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8", errors="replace") as f:
                html = f.read()
            if titled in html or (
                ">Project: </h1>" in html and any(cell in html for cell in cells)
            ):
                found.append(name)
    return found


def calculate(
    project,
    hourly_rate,
    discount=0,
    currency=money.DEFAULT_CURRENCY,
    tax_percent="",
):
    """
    Works out every figure on an invoice. Fees are billed from the rounded
    hours shown on it, and the subtotal from the rounded fees, so a client
    can check them all. Tax, if there's a `tax_percent`, is on the subtotal
    after the discount.
    """
    hourly_rate = Decimal(str(hourly_rate).strip())
    discount = money.rounded(Decimal(str(discount or 0)), currency)
    seconds, subtotal, rows = 0, Decimal(0), []
    for name, task in project["tasks"].items():
        if task["status"] == settings.ABORTED:
            continue
        duration = task_handler.total_duration(task)
        hours = _round(duration / 3600)
        fee = money.rounded(hours * hourly_rate, currency)
        seconds += int(round(duration))
        subtotal += fee
        rows.append(
            {
                # Typed by hand, for `invoice manual`, so shown as it is.
                "name": str(task["name"]) if "name" in task else display_name(name),
                "description": str(task.get("description", "-")),
                "hours": hours,
                "fee": fee,
            }
        )
    after_discount = subtotal - discount
    tax = None
    if str(tax_percent or "").strip():
        percent = Decimal(str(tax_percent).strip())
        # No tax on a discount that's more than the subtotal.
        base = max(after_discount, Decimal(0))
        tax = {
            "percent": percent,
            "amount": money.rounded(base * percent / 100, currency),
        }
    return {
        "hourly_rate": hourly_rate,
        "currency": currency,
        "rows": rows,
        "seconds": seconds,
        "subtotal": subtotal,
        "discount": discount,
        "tax": tax,
        "total": after_discount + (tax["amount"] if tax else 0),
    }


def generate(
    invoice_number,
    invoice_texts,
    user,
    project,
    discount=0,
    currency=money.DEFAULT_CURRENCY,
    tax_label="",
    tax_percent="",
    due_date="",
):
    figures = calculate(project, user["hourly_rate"], discount, currency, tax_percent)
    places = money.decimals(currency)

    def priced(value):
        # USD looks as it always has: the symbol right after the number.
        if currency == "USD":
            return f"{value:,.02f}$"
        return f"{money.formatted(value, currency)} {escape(currency)}"

    due = (
        f"""\n                    <p class="text-sm">Due: {escape(str(due_date))}</p>"""
        if str(due_date or "").strip()
        else ""
    )
    tax = figures["tax"]
    tax_row = (
        f"""
                            <tr>
                                <td class="py-1">{escape(tax_label or "Tax")} ({money.percent(tax["percent"])}%):</td>
                                <td class="text-right py-1">{priced(tax["amount"])}</td>
                            </tr>"""
        if tax
        else ""
    )
    texts, user, meta = (
        _escaped(invoice_texts),
        _escaped(user),
        _escaped(project["meta"]),
    )
    title, foot_note = texts["title"], texts["foot_note"]
    logo_tag = _logo_tag(invoice_texts["logo"], user["name"])
    invoice_number = escape(str(invoice_number))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>{STYLES}    </style>
</head>
<body class="bg-gray-100">
    <div class="container mx-auto py-8">
        <div class="bg-white rounded-lg shadow-lg p-8">
            <div class="flex justify-between">
                <div class="flex items-center">
                    {logo_tag}
                    <div>
                        {f"""<h1 class="text-2xl font-semibold">{user['name']}</h1>""" if user["name"] else ""}
                        {f"<p>{user['address']}</p>"if user['address'] else ''}
                        {f"<p>{user['email']}</p>"if user['email'] else ''}
                        {f"<p>{user['phone']}</p>"if user['phone'] else ''}
                        {f"<p>{user['website']}</p>"if user['website'] else ''}
                        </div>
                </div>
                <div class="text-right">
                    <p class="text-sm">Invoice {invoice_number}</p>
                    <p class="text-sm">Date: {datetime.datetime.now().date()}</p>{due}
                    <h2 class="font-semibold">Bill to</h2>
                    {f"<p>{meta['client_name']}</p>" if meta['client_name'] else ''}
                    {f"<p>{meta['client_address']}</p>"if meta['client_address'] else ''}
                    {f"<p>{meta['client_email']}</p>"if meta['client_email'] else ''}
                    {f"<p>{meta['client_phone']}</p>"if meta['client_phone'] else ''}
                    {f"<p>{meta['client_website']}</p>"if meta['client_website'] else ''}
                </div>
            </div>
            <div class="text-left mb-4">
                <h1 class="text-2xl font-semibold">Project: {meta['title']}</h1>
                <p>Date: {datetime.datetime.fromisoformat(project['created_at']).date()}</p>
                <p>Duration: {get_duration_str(figures['seconds'])}</p>
            </div>
            <div class="mt-4">
                <table class="w-full border border-gray-300">
                    <thead>
                        <tr>
                            <th class="p-2 border border-gray-300">Task</th>
                            <th class="p-2 border border-gray-300">Description</th>
                            <th class="p-2 border border-gray-300">Hours</th>
                            <th class="p-2 border border-gray-300">Hourly Rate</th>
                            <th class="p-2 border border-gray-300">Fee</th>
                        </tr>
                    </thead>
                    <tbody>

                        {"\n".join(f'''<tr>
                            <td class="p-2 border border-gray-300">{escape(row["name"])}</td>
                            <td class="p-2 border border-gray-300">{escape(row["description"])}</td>
                            <td class="p-2 border border-gray-300">{row["hours"]:,.02f}</td>
                            <td class="p-2 border border-gray-300">{priced(figures['hourly_rate'])}</td>
                            <td class="p-2 border border-gray-300">{row["fee"]:,.{places}f}</td>
                        </tr>''' for row in figures['rows'])}
                        
                    </tbody>
                </table>
            </div>
            <div class="mt-4">
                <div class="flex justify-end">
                    <div class="w-1/2">
                        <table class="w-full">
                            <tr>
                                <td class="py-1">Subtotal:</td>
                                <td class="text-right py-1">{priced(figures['subtotal'])}</td>
                            </tr>
                            <tr>
                                <td class="py-1">Discount:</td>
                                <td class="text-right py-1">{priced(figures['discount'])}</td>
                            </tr>{tax_row}
                            <tr>
                                <td class="py-1"><strong>Total:</strong></td>
                                <td class="text-right py-1">{priced(figures['total'])}</td>
                            </tr>
                        </table>
                    </div>
                </div>
            </div>
            <div class="mt-4">
                <p class="text-left text-sm">{foot_note}</p>
            </div>
        </div>
    </div>
</body>
</html>
"""
