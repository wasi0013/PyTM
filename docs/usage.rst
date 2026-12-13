=====
Usage
=====

To install PyTM, see :doc:`installation`.

PyTM tracks time against **tasks**, and every task belongs to a **project**.
A typical session looks like this::

    pytm project start website      # create or resume a project
    pytm task start design          # start the timer
    pytm task switch build          # pause "design", start "build"
    pytm task finish                # stop the timer
    pytm project summary website    # see the time per task

Only one task runs at a time. Starting another task or project pauses whatever
was running.

Add ``--help`` to any command to see its options, for example
``pytm invoice auto --help``.


Projects
--------

* Start a new project, or resume an existing one. Without a name, PyTM picks
  one for you::

    pytm project start PROJECT_NAME

* Pause, finish or abort the active project::

    pytm project pause
    pytm project finish
    pytm project abort

* Check a project's status, or the time spent on each of its tasks::

    pytm project status PROJECT_NAME
    pytm project summary PROJECT_NAME

* Print a project's raw data as JSON::

    pytm project json PROJECT_NAME

* Rename a project::

    pytm project rename PROJECT_NAME NEW_NAME

* Remove a project and all of its tasks::

    pytm project remove PROJECT_NAME


Tasks
-----

Apart from ``remove``, which takes a project name, these commands work on the
active project.

* Start a new task, or resume an existing one. Without a name, PyTM picks one
  for you::

    pytm task start TASK_NAME

* Pause the active task and start or resume another in one step::

    pytm task switch TASK_NAME

* Pause, finish or abort the active task::

    pytm task pause
    pytm task finish
    pytm task abort

* Check the active task's status::

    pytm task status

* Correct a task's total time, in hours. Use this when you forgot to stop the
  timer, for example. Add ``--project`` for a task outside the active project::

    pytm task edit TASK_NAME --duration 2.5
    pytm task edit TASK_NAME --duration 2.5 --project PROJECT_NAME

* Rename a task::

    pytm task rename TASK_NAME NEW_NAME

* Remove a task::

    pytm task remove PROJECT_NAME TASK_NAME


Reports
-------

* Time logged today or this week, across all projects::

    pytm today
    pytm week

  Weeks start on Saturday unless you choose another day::

    pytm config user --week-start monday

* List all projects with their status, or show every project's tasks and
  times::

    pytm show
    pytm summary


Invoices
--------

* Save your own details, your invoice texts and logo, and the client's details
  for a project. Each command prompts for what it needs::

    pytm config user
    pytm config invoice
    pytm config project PROJECT_NAME

* Create an invoice from the time tracked on a project::

    pytm invoice auto PROJECT_NAME

  A project marked as not billable is only invoiced with ``--force``.

* Create an invoice by typing in the tasks and hours yourself::

    pytm invoice manual

Invoices are HTML files saved in ``~/.pytm/invoices``. A new invoice never
overwrites an earlier one.

To use these commands in a script, add ``--non-interactive`` and pass the
values as options. Anything you leave out uses your saved or default value::

    pytm invoice manual --non-interactive --client-name "Acme" \
        --task "Design:2.5:Home page" --task "Build:4"


Automatic tracking
------------------

PyTM can start and switch tasks for you as you move between directories and git
branches. It only does this in directories you link.

1. Link a directory, including its subdirectories, to a project::

    cd ~/code/website
    pytm hook link website

2. Turn the hook on by adding one of these lines to your shell's startup file::

    eval "$(pytm hook init bash)"   # in ~/.bashrc
    eval "$(pytm hook init zsh)"    # in ~/.zshrc

3. Open a new terminal.

Entering a linked directory now makes its project active. If the directory is
in a git repository, PyTM also starts a task named after the current branch,
and switches task when you change branch.

Leaving a linked directory doesn't stop the timer. It keeps running until you
pause it or enter a directory linked to another project. Finished and aborted
projects aren't reopened; run ``pytm project start`` to track them again.

* List the linked directories, or unlink the current one::

    pytm hook list
    pytm hook unlink

* See which project and task the current directory would use, without starting
  anything::

    pytm hook resolve


Backups
-------

PyTM can keep the history of your data in a git repository inside ``~/.pytm``.
This is off by default, and nothing leaves your machine unless you push it.

* Turn backups on. Every change is then committed automatically::

    pytm backup enable

* Check the backup's state::

    pytm backup status

* Commit any pending changes yourself::

    pytm backup commit

* Keep a copy elsewhere. Use a private repository, because your data includes
  client details. PyTM never pushes by itself, so run ``push`` whenever you
  want to update the copy::

    pytm backup remote set git@github.com:you/pytm-backup.git
    pytm backup push

* Stop using that remote::

    pytm backup remote remove

* Turn backups off. The existing history is kept::

    pytm backup disable

To restore on a new machine, clone the repository into ``~/.pytm``::

    git clone git@github.com:you/pytm-backup.git ~/.pytm

Git refuses to do this if ``~/.pytm`` already has files in it, which happens
once you've run ``pytm`` on that machine. Move the folder out of the way
first::

    mv ~/.pytm ~/.pytm.old


Version and help
----------------

::

    pytm --version
    pytm --help
