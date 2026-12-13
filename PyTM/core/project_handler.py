import datetime

from PyTM import settings


def create(data, project_name):
    """Create & Start the project"""
    if data.get(project_name):
        data[project_name]["status"] = settings.STARTED
    else:
        data[project_name] = {
            "tasks": {},
            "created_at": f"{datetime.datetime.now()}",
            "status": settings.STARTED,
        }
    return data


def start(data, project_name):
    """
    Create or resume the project, and pause any other running one: only one
    project is active at a time.
    """
    for other_name, other in data.items():
        if other_name != project_name and other.get("status") == settings.STARTED:
            other["status"] = settings.PAUSED
    return create(data, project_name)


def pause(data, project_name):
    """Pause the project"""
    if data.get(project_name):
        data[project_name]["status"] = settings.PAUSED
    return data


def finish(data, project_name):
    """Finish the project"""
    if data.get(project_name):
        data[project_name]["status"] = settings.FINISHED
    return data


def summary(data, project_name):
    """Summarize the project"""
    return data.get(project_name, {})


def status(data, project_name):
    """Status of the project"""
    return data.get(project_name, {}).get("status", "")


def is_closed(data, project_name):
    """Whether the project is finished or aborted"""
    return status(data, project_name) in (settings.FINISHED, settings.ABORTED)


def abort(data, project_name):
    """Abort the project"""
    if data.get(project_name):
        data.get(project_name)["status"] = settings.ABORTED
    return data


def remove(data, project_name):
    """Remove the project"""
    if data.get(project_name):
        del data[project_name]
    return data


def rename(data, project_name, new_name):
    if new_name not in data.keys():
        if data.get(project_name):
            data[new_name] = data.pop(project_name)
    return data
