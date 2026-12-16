import os

data_foldername = "pytm"
data_filename = "data.json"
state_filename = "state.json"
# make data folder hidden in the home directory
data_folder = os.path.expanduser(f"~/.{data_foldername}")
data_filepath = os.path.join(data_folder, data_filename)
state_filepath = os.path.join(data_folder, state_filename)

STARTED = "running"
STOPPED = "stopped"
FINISHED = "finished"
PAUSED = "paused"
ABORTED = "aborted"

# State keys
CURRENT_PROJECT = "current_project"
CURRENT_TASK = "current_task"

# `pytm week` digest
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
DEFAULT_WEEK_START = "saturday"

# Invoices
DEFAULT_INVOICE_TITLE = "Invoice"
DEFAULT_INVOICE_NUMBER = "13"

# `pytm backup`
DEFAULT_BACKUP_REMOTE = "origin"
