import copy
import datetime
import os
import re
from decimal import ROUND_HALF_UP, Decimal
from html import escape

from PyTM import settings
from PyTM.core import task_handler
from PyTM.core.durations import get_duration_str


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


def invoiced_seconds(task):
    """Seconds of a task that are on earlier invoices."""
    return sum(entry["seconds"] for entry in task.get("invoiced", []))


def uninvoiced_seconds(task):
    """
    Seconds of a task that still have to be invoiced. Negative if the task
    was corrected to less than what was already invoiced: that comes off the
    next time that's tracked on it.
    """
    return task_handler.total_duration(task) - invoiced_seconds(task)


def _is_billable(seconds):
    return _round(seconds / 3600) > 0


def billable(project):
    """
    Returns a copy of the project with only the time that hasn't been
    invoiced yet, as of this moment: the invoice that's reviewed is the one
    that gets created. The stored tasks aren't changed, and keep running.

    Once a project has an invoice, tasks without new time are left out. So is
    time that rounds to 0.00 hours; it's billed along with later time.
    """
    project = copy.deepcopy(project)
    invoiced_before = last_invoice(project) is not None
    tasks = {}
    for name, task in project.get("tasks", {}).items():
        seconds = uninvoiced_seconds(task)
        if invoiced_before and not _is_billable(seconds):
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


def _display_name(task_name):
    return task_name.replace("_", " ").replace("-", " ").title()


def find_files(folder, project, project_title):
    """
    Names of the saved invoices that look like they're for a project: they
    have its title or, because versions before 0.0.20 left that empty unless
    it was set, no title but one of its tasks.
    """
    titled = f">Project: {escape(project_title)}</h1>"
    cells = [f">{escape(_display_name(name))}</td>" for name in project["tasks"]]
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


def calculate(project, hourly_rate, discount=0):
    """
    Works out every figure on an invoice. Fees are billed from the rounded
    hours shown on it, and the subtotal from the rounded fees, so a client
    can check them all.
    """
    hourly_rate = Decimal(str(hourly_rate).strip())
    discount = Decimal(str(discount or 0))
    seconds, subtotal, rows = 0, Decimal(0), []
    for name, task in project["tasks"].items():
        if task["status"] == settings.ABORTED:
            continue
        duration = task_handler.total_duration(task)
        hours = _round(duration / 3600)
        fee = _round(hours * hourly_rate)
        seconds += int(round(duration))
        subtotal += fee
        rows.append(
            {
                "name": _display_name(name),
                "description": str(task.get("description", "-")),
                "hours": hours,
                "fee": fee,
            }
        )
    return {
        "hourly_rate": hourly_rate,
        "rows": rows,
        "seconds": seconds,
        "subtotal": subtotal,
        "discount": discount,
        "total": subtotal - discount,
    }


def generate(invoice_number, invoice_texts, user, project, discount=0):
    figures = calculate(project, user["hourly_rate"], discount)
    texts, user, meta = (
        _escaped(invoice_texts),
        _escaped(user),
        _escaped(project["meta"]),
    )
    title, logo, foot_note = texts["title"], texts["logo"], texts["foot_note"]
    invoice_number = escape(str(invoice_number))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <link href="https://cdn.jsdelivr.net/npm/tailwindcss@2.2.15/dist/tailwind.min.css" rel="stylesheet">
</head>
<body class="font-sans bg-gray-100">
    <div class="container mx-auto py-8">
        <div class="bg-white rounded-lg shadow-lg p-8">
            <div class="flex justify-between">
                <div class="flex items-center">
                    <img src="{logo}" width=150 alt="{user["name"]}" class="h-12 mr-4" style="height:auto;">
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
                    <p class="text-sm">Date: {datetime.datetime.now().date()}</p>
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
                <table class="w-full border-collapse border border-gray-300">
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
                            <td class="p-2 border border-gray-300">{figures['hourly_rate']:,.02f}$</td>
                            <td class="p-2 border border-gray-300">{row["fee"]:,.02f}</td>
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
                                <td class="text-right py-1">{figures['subtotal']:,.02f}$</td>
                            </tr>
                            <tr>
                                <td class="py-1">Discount:</td>
                                <td class="text-right py-1">{figures['discount']:,.02f}$</td>
                            </tr>
                            <tr>
                                <td class="py-1"><strong>Total:</strong></td>
                                <td class="text-right py-1">{figures['total']:,.02f}$</td>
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
