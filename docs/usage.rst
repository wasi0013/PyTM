=====
Usage
=====

To install PyTM, see :doc:`installation`.

PyTM tracks time against **tasks**, and every task belongs to a **project**.
A typical day looks like this::

    pytm start design --project website    # create both, and start the timer
    pytm start build                       # pause "design", start "build"
    pytm status                            # what is being tracked right now?
    pytm stop                              # stop the timer
    pytm today                             # what did I do today?

Only one task runs at a time: starting a task pauses whatever was running.
Starting a task again resumes it.

The project you last started is the **active** one. Commands use it, and its
running task, whenever you leave out a name.

Add ``--help`` or ``-h`` to any command to see its options, for example
``pytm invoice auto -h``.


Projects
--------

Except for ``rename`` and ``remove``, a command without a project name uses the
active project.

* List all projects with their status and total time::

    pytm project list

* Make a project the active one, creating it if needed. This doesn't start a
  timer yet. Without a name, PyTM makes a new project and picks its name::

    pytm project start PROJECT_NAME

* Pause a project, or mark it as finished or aborted::

    pytm project pause
    pytm project finish
    pytm project abort PROJECT_NAME

* Check a project's status, or the time spent on each of its tasks::

    pytm project status
    pytm project summary PROJECT_NAME

* Print a project's raw data as JSON::

    pytm project json PROJECT_NAME

* Rename a project::

    pytm project rename PROJECT_NAME NEW_NAME

* Remove a project with all its tasks and tracked time. It asks first; add
  ``--yes`` to skip the question::

    pytm project remove PROJECT_NAME


Tasks
-----

These commands work on the active project. Add ``--project PROJECT_NAME`` (or
``-p``) for another one.

* Start a new task, or resume an existing one. ``pytm start`` does the same::

    pytm task start TASK_NAME

* Pause a task, or mark it as finished or aborted. Without a name, this is the
  running task. Invoices leave out aborted tasks::

    pytm task pause
    pytm task finish
    pytm task abort TASK_NAME

* Check a task's status and total time::

    pytm task status
    pytm task status TASK_NAME

* Correct a task's total time, for example when you forgot to stop the timer.
  A plain number is hours::

    pytm task edit TASK_NAME --duration 2.5
    pytm task edit TASK_NAME --duration 1h30m

* Rename a task::

    pytm task rename TASK_NAME NEW_NAME

* Remove a task and its tracked time. Like removing a project, this asks
  first::

    pytm task remove TASK_NAME


Reports
-------

* What is running right now, for how long, and today's total::

    pytm status

* Time logged today or this week, across all projects::

    pytm today
    pytm week

  Weeks start on Saturday unless you choose another day::

    pytm config user --week-start monday

* Time spent on every task, by project::

    pytm summary


Invoices
--------

* Save your own details, your invoice texts and logo, and the client's details
  for a project. Without options, each command asks for every value::

    pytm config user
    pytm config invoice
    pytm config project PROJECT_NAME

  With options, it changes only what you pass::

    pytm config user --hourly-rate 50
    pytm config project PROJECT_NAME --client-name "Acme"

* See what you've saved::

    pytm config show

* Bill in another currency, add a tax, and give clients a due date. These
  apply to every project that doesn't have its own::

    pytm config user --currency EUR --hourly-rate 60
    pytm config user --tax-label VAT --tax-percent 19 --payment-days 14

  Your hourly rate is in your currency. Amounts on invoices are shown with the
  currency's code after them, like ``357.00 EUR``; USD invoices keep the ``$``.
  Yen and other currencies without cents are shown without decimals.

* Give a project its own rate, currency or tax, where they differ from
  yours. A project billed in another currency needs its own rate, so that 60
  EUR an hour never quietly becomes 60 GBP::

    pytm config project PROJECT_NAME --hourly-rate 70
    pytm config project PROJECT_NAME --currency GBP --hourly-rate 45
    pytm config project PROJECT_NAME --tax-percent none

  Tax is one percentage of the subtotal after the discount. Invoices with two
  taxes, like Canada's GST and PST, aren't covered. Changing a rate applies to
  all the time that isn't invoiced yet; PyTM says how much that is.

* Create an invoice from the time tracked on a project::

    pytm invoice auto PROJECT_NAME

  This shows the invoice first, with the hours and fee of every task and the
  total. Answer ``y`` to create it, ``e`` to change any detail, such as the
  discount, or ``n`` to cancel. Changes you make here are for this invoice only.
  You can also rename its lines, for example when a task is named after a git
  branch; the hours stay as they were tracked.

* Bill a month after it ended. Only time tracked up to the end of that day is
  on the invoice, and a session that passes midnight is cut there. The rest is
  left for the next invoice::

    pytm invoice auto PROJECT_NAME --until 2026-11-30

  If your name, hourly rate or the client's name isn't saved yet, you're asked
  for it once. A task that's still running is billed up to the moment the
  invoice is shown, and keeps running.

  A project marked as not billable is only invoiced with ``--force``.

  Each invoice only has the time that isn't on an earlier invoice of the
  project. ``pytm project summary`` shows how much still has to be invoiced.

* Create the last invoice again because something on it was wrong. This makes
  its time billable again; it doesn't delete the file::

    pytm invoice undo PROJECT_NAME
    pytm invoice auto PROJECT_NAME

* Mark time as already invoiced, if you billed it some other way::

    pytm invoice mark PROJECT_NAME
    pytm invoice mark PROJECT_NAME --until 2026-11-30

  Versions before 0.0.20 didn't keep track of what was invoiced. If you invoiced
  a project with one of those, do this once before its next invoice.

* Create an invoice by typing in the tasks and hours yourself::

    pytm invoice manual

  This also shows the invoice first. Answer ``e`` to change any detail, or to
  change, add or remove a task. It doesn't use the time you tracked, or mark it
  as invoiced.

Invoices are HTML files saved in ``~/.pytm/invoices``. A new invoice never
overwrites an earlier one. The file has everything in it, including your logo, so
you can send it to a client as it is, or print it to a PDF from your browser.

The logo can be a PNG, JPEG, SVG, GIF or WebP image::

    pytm config invoice --logo ~/Pictures/logo.png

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

* See the backups of your time data, newest first::

    pytm backup list

* Bring one back. Only the time data changes; settings and linked folders
  stay as they are. Restoring is itself backed up, and PyTM prints the
  command that undoes it::

    pytm backup restore 1a2b3c4d

To restore on a new machine, download everything from the remote::

    pytm backup restore --from git@github.com:you/pytm-backup.git

Anything already in ``~/.pytm`` there is moved aside, not deleted. A timer
that was running when the backup was made is stopped at that time, and
linked folders that don't exist on the new machine are listed.


Tab completion
--------------

To complete commands, and your own project and task names, with the Tab key,
add one of these lines to your shell's startup file and open a new terminal::

    eval "$(_PYTM_COMPLETE=bash_source pytm)"   # in ~/.bashrc
    eval "$(_PYTM_COMPLETE=zsh_source pytm)"    # in ~/.zshrc

For zsh, the line must come after ``compinit``.


Using PyTM in scripts
---------------------

Errors are printed to stderr, and the exit code is then not 0: 1 when PyTM
can't do what you asked, 2 when the command itself is mistyped. Questions
about removing something are only asked in a terminal.

``pytm project json`` prints a project's data in a form that's meant for other
programs. The wording of the other commands can change between versions.


Version and help
----------------

::

    pytm --version
    pytm --help
