.. :changelog:

History
-------

0.0.1 (2018-10-23)
------------------

* First release on PyPI.

0.0.2 (2018-11-09)
------------------

* Second release on PyPI.
* Created Skeleton of the command line Interface.

0.0.3 (2023-10-18)
------------------

* Implemented data store in home directory. 
* Made project commands functional.

0.0.4 (2023-10-28)
------------------

* Implemented state.
* Improved project commands.

0.0.5 (2023-10-30)
------------------

* Made task commands functional.
* Improved project summary.
* Project summary now shows total duration of the project.

0.0.6 (2023-10-31)
------------------

* bug fix
* readme and doc update
* Improved Command line interface outputs.

0.0.7 (2023-11-01)
------------------

* Added show sub command for project.
* Added json sub command for project.
* refactored project and task commands output messages.
* fixed bugs in project sub commands.

0.0.8 (2023-11-01)
------------------

* Added config sub command.
* added command to save default user information.
* refactored project and task commands.
* fixed bugs.
* added config command to configure project meta data such as title, billable? etc.
  
0.0.9 (2023-11-02)
------------------

* Added config invoice command for configuring default invoice texts and logo.
* Added invoice sub command.
* Added invoice manual command to generate manual invoice using prompts.
* Added invoice auto <Project> command to generate invoice from existing projects.
* invoice manual and auto command generates HTML invoices using Tailwind CSS and opens it in a Browser.

0.0.10 (2023-11-03)
-------------------

* open invoices using python's standard library.
* code refactor
* bug fix

0.0.11 (2023-11-03)
-------------------

* Major bug fix.

0.0.12 (2023-11-04)
-------------------

* Bug fix.

0.0.13 (2023-11-07)
-------------------

* Made the init command optional.

0.0.14 (2023-11-07)
-------------------

* config invoice command bug fix.
* copy logo instead of moving it permanently when configuring invoice.
* fixed f strings quote issue.
* made init command hidden.
* improved doc strings and help texts.

0.0.15 (2023-11-08)
-------------------

* added new command rename for renaming existing projects.
* added new command rename for renaming existing tasks.
* updated show command to show active task and project when available.
* Simplified project start command.
* New projects can be started without project name. 
* Project started without a name will now have a default name which can be renamed later.
* Simplified task start command.
* New tasks can be started without task name. 
* Task started without a name will have a default name which can be renamed later at ease.
* Bug fix

0.0.16 (2023-11-11)
-------------------

* added new command summary.
* fixed bug and refactored invoice handler.
* added tests for project handler.
* added tests for task handler.
* added tests for invoice handler.
* updated make command to update README coverage percentage while testing.

0.0.22 (unreleased)
-------------------

* **Bill in any currency, with tax and a due date.** `pytm config user` takes
  `--currency`, `--tax-label`, `--tax-percent` and `--payment-days`. Amounts
  are shown like `357.00 EUR`; USD invoices look exactly as before. Yen and other
  currencies without cents have no decimals.
* **Rates per project.** `pytm config project PROJECT --hourly-rate 70`, and the
  same options as above, for a client billed differently. A project in another
  currency than yours needs its own rate, so 50 USD an hour never quietly
  becomes 50 EUR.
* tax is one percentage of the subtotal after the discount.
* `pytm invoice auto PROJECT --until 2026-11-30` only bills the time tracked up
  to the end of that day, so November can be billed on 3 December, and says how
  much is left for a later invoice. `invoice mark --until` cuts the time at the
  same point.
* a `task edit` correction is dated on the day it was made, so `--until` can't
  tell which side of the cut it belongs on. Both commands point such
  corrections out, and `invoice auto --non-interactive` only goes ahead with
  `--force`.
* lines can be renamed in the `invoice auto` review, for this invoice only. A
  task named after a git branch no longer has to show up as `Feature/Login Fix`.
* `invoice auto` and `invoice manual` take `--currency`, `--tax-label`,
  `--tax-percent` and `--due-date`. A currency other than the saved rate's
  needs `--hourly-rate` too.
* changing a rate or currency says how much time that isn't invoiced yet it
  applies to.
* discounts are rounded to the currency's smallest unit, like the fees. A
  discount with more than two decimals used to make the total differ from what
  the invoice showed by a cent.
* if you set a currency and then go back to an older version, it shows your
  rate with `$` again.

0.0.21 (2026-12-16)
-------------------

* **Invoices are complete in themselves.** The logo and the styling are now in
  the invoice file. A client used to see a broken image in place of your logo,
  and an unstyled page without internet. They look the same as before. Invoices
  you already created don't change.
* an invoice without a logo no longer shows a broken image. If your saved logo
  is missing or isn't an image, PyTM says so and leaves it out.
* the logo can be a PNG, JPEG, SVG, GIF or WebP image. Other files are refused.
* `invoice manual` shows the invoice before creating it, to approve, edit or
  cancel, like `invoice auto`. You can also change, add and remove tasks there.
* `invoice manual` only asks for the client's name, the project title and the
  tasks, and for your name and hourly rate if they aren't saved. It used to ask
  for 18 details; you can still change the others in the review. Hours can also
  be typed as `1h30m` or `1:30`.
* `invoice manual` keeps tasks with the same name. Only the last one used to be
  on the invoice, so the others weren't billed.
* `invoice manual` shows task names the way you typed them. "SEO audit" used to
  become "Seo Audit".
* **Ready for the next data format.** A future version of PyTM will store your
  data differently. If you go back to this version or an older one afterwards,
  this version refuses that data instead of misreading it or saving over it, and
  tells you to upgrade.
* `hook link`, `hook unlink` and the `backup` commands that change settings no
  longer undo a change saved at the same moment by another terminal or by the
  shell hook, such as the task it just switched to. `hook link` also no longer
  pauses a project that another terminal started while it ran.
* **Backups can be restored.** `pytm backup list` shows the backups of your
  time data, and
  `pytm backup restore BACKUP` brings one back. Restoring is itself backed
  up, so it can be undone.
* `pytm backup restore --from URL` sets PyTM up on a new computer from your
  backup remote. Anything already in `~/.pytm` is moved aside, not deleted.
* a timer that was running when a backup was made is stopped at that time
  when the backup is restored, instead of counting every hour since.
* restoring a backup made before an invoice warns that the invoice's time
  becomes billable again, and says how to keep it from being billed twice.
* for contributors: releases are only uploaded to PyPI if the tests pass, and
  the contributing guide, `make` commands and tox checks work again.

0.0.20 (2026-12-13)
-------------------

* **Billing fix: time is only invoiced once.** `invoice auto` used to bill all
  of a project's time again on every invoice. It now leaves out what's on an
  earlier invoice, and stops if there is nothing new.

  **If you invoiced a project with an older version**, that wasn't recorded, so
  run `pytm invoice mark PROJECT --until YYYY-MM-DD` once, with the last day you
  billed. `invoice auto` warns you when it finds such an invoice.
* `pytm invoice undo PROJECT` makes the last invoice's time billable again, for
  when an invoice was wrong.
* `project summary` and `summary` show how much time isn't invoiced yet, once a
  project has an invoice.

New:

* `pytm start TASK --project PROJECT`, `pytm stop` and `pytm status`: start a
  timer, stop it, and see what is running.
* `pytm project list` shows every project's status, total time and number of
  tasks. It replaces `pytm show`, which still works.
* `pytm config show` shows your saved details.
* `task pause`, `task finish`, `task abort`, `task status` and their `project`
  versions accept a name, so a paused task or project can be finished without
  starting it again. `project status`, `summary` and `json` use the active
  project when you leave the name out.
* every `task` command accepts `--project`, and `task remove` no longer needs
  the project name.
* `task edit --duration` also accepts `1h30m`, `90m` and `1:30`.
* `-h` works everywhere, and the shell can complete project and task names.

Changed:

* **Scripts:** errors now go to stderr with exit code 1. Most used to exit
  with 0, and unknown names were often reported as a success ("removed").
* removing a project or task asks for confirmation in a terminal, unless you
  pass `--yes`. Scripts aren't asked.
* `pytm config` commands no longer prompt when you pass an option; they
  change only what you pass.
* times look like `3h 48m 00s`, and totals are in hours rather than days.
* starting a task says whether it's new, resumed, or already running, and
  points out an existing task with nearly the same name.
* `pytm --version` prints just `pytm` and the version number.
* only the active project is shown as active; starting a project used to
  leave the others marked as running.
* `invoice auto` shows the invoice in the terminal before creating it, to
  approve, edit or cancel. It used to ask for 18 details every time; now it only
  asks for your name, hourly rate and client name, and only if they aren't
  saved. `--non-interactive` still skips all questions.
* invoice prompts say whether they're about you or your client, and ask again
  after an invalid answer instead of stopping.
* `task switch` is the same as `task start`. It still works, but is no longer
  listed.

Fixed:

* invoices no longer show "Anonymous Client" and "earth" for a client without
  details, or an empty project title.
* a task that was still running kept adding time to an invoice while you
  answered its questions.
* `config user` accepted an hourly rate that isn't a number, which only
  failed when creating an invoice.
* a directory linked with `pytm hook link` now follows its project when that's
  renamed, and is unlinked when it's removed. The hook used to bring the old
  project back.
* fixed `pytm summary` cutting off projects, tasks and totals that didn't
  fit the terminal, and printing a stray `Layout(...)` box when every
  project had tasks (or none did). Projects are now listed one below the
  other, in the same format as `pytm project summary`.
* fixed `pytm today` and `pytm week` cutting off a project's subtotal when
  its task names are short.

0.0.19 (2026-12-13)
--------------------

* **`pytm backup`**: opt-in, git-based local backup. `pytm backup
  enable` turns `~/.pytm` into its own git repo and commits every write
  automatically — commit-only by default, nothing is pushed anywhere
  unless you explicitly configure a remote (`pytm backup remote set
  URL`) and push (`pytm backup push`). `pytm backup status` shows
  enabled/disabled, working-tree clean/dirty, last commit, and any
  configured remote; `pytm backup commit` manually flushes pending
  changes; `pytm backup disable` turns off auto-commit without touching
  existing history. Restoring on a new machine is a plain `git clone` of
  the configured remote into `~/.pytm` — no separate restore command.
* Commits made by PyTM always carry an explicit git identity
  (`user.name`/`user.email`), so backup never fails just because the
  machine has no global git identity configured.
* Concurrent writes (e.g. from two terminals with ambient hooks) commit
  safely: git operations are serialized under their own lock, separate
  from `data_handler`'s per-file locks, so two `pytm` processes can't
  race on git's own index lock and silently drop one commit.
* **Billing fix: only one task runs at a time.** ``task start`` and
  ``project start`` now pause whatever else is running, in any project,
  and say so. ``project finish``/``pause``/``abort`` stop every running
  task in the project. Previously a forgotten task kept accruing time,
  even after its project was finished. If you have one left over from an
  earlier version, the next ``start`` pauses it and reports how long it
  ran; correct it with ``pytm task edit``.
* **Billing fix:** aborted tasks are no longer listed on invoices. They
  were shown with a fee that the total didn't include.
* **Invoice fees are now based on the hours shown**, rounded to 2
  decimals, so hours x rate always matches the fee and the lines add up
  to the subtotal. 20 minutes at $100/hour is 0.33 hours and $33.00
  (was $33.33).
* **Invoices never overwrite each other.** A second invoice with the same
  title is saved as ``TITLE-NUMBER.html``.
* the default invoice number now advances even if ``config invoice`` was
  never run. Every such invoice used to be number 13.
* ``summary``, ``project summary`` and ``invoice auto`` now include the
  time of a task that's still running, instead of counting it as zero.
* fixed ``task edit`` on a running task: the time since it was last
  started is no longer added on top of the corrected duration.
* a missing or invalid hourly rate, discount, project date or task hours
  now gives a clear error instead of a traceback, and a failed invoice no
  longer uses up an invoice number. A ``/`` in an invoice title works.
* text on invoices is now HTML-escaped, so ``&`` and ``<`` show up
  correctly. HTML in a foot note is shown as plain text.
* **Data loss fix:** ``config project``, ``config user`` and ``config
  invoice`` no longer undo what other terminals or shell hooks tracked
  while their prompts were open.
* ``config invoice`` keeps the current invoice number unless you change
  it. It used to fall back to 13, so numbers were handed out twice. It
  also no longer prints an error when you keep the saved logo.
* ``config project`` on a project that doesn't exist exits with an error
  instead of reporting success.
* ``pytm backup`` ignores global git commit signing and hooks, which could
  silently stop the automatic commits. ``backup status`` now says so when
  an automatic commit didn't go through.
* the shell hook, and ``hook link``, no longer reopen a finished or
  aborted project. Run ``pytm project start`` to track it again.
* ``invoice auto`` refuses a project marked as not billable, unless you
  pass ``--force``. The setting used to have no effect.
* resuming a task finished before 0.0.18 no longer drops its earlier time
  from ``today``/``week``.
* ``task edit`` rejects a negative duration.
* names containing square brackets, like ``api [v2]``, are shown in full
  instead of being cut or crashing.
* ``project remove`` clears the active task, and ``task remove`` no longer
  clears it when a task of the same name is removed from another project.
* declared the Python 3.12+ requirement. Earlier versions could be
  installed on older Pythons, where they crashed on launch.

0.0.18 (2026-08-12)
--------------------

* **`pytm task switch NAME`**: atomically pauses the active task (if any)
  and starts/resumes `NAME` in a single locked operation, closing the gap
  where switching used to be two separate, independently-locked commands.
* **`pytm task edit NAME --duration HOURS`**: manually corrects a task's
  recorded duration (e.g. after a hook mis-tracked it). Recorded as a
  dated adjustment so `today`/`week` stay consistent with the correction.
* **`pytm today` / `pytm week`**: digests of time logged today / this
  week, aggregated per project and task from the new per-task session
  log. Tasks recorded before this release (no session log) are shown
  with a best-effort "(legacy, approximate)" attribution bucketed on
  their finish date. `pytm week`'s start day defaults to Saturday and is
  configurable via `pytm config user --week-start DAY`.
* **`pytm hook`**: opt-in ambient tracking. `pytm hook link PROJECT`
  (run inside a directory) tracks that directory (and its
  subdirectories) against `PROJECT`; `pytm hook init bash|zsh` prints a
  shell snippet (`eval "$(pytm hook init zsh)"`) that switches the active
  project/task automatically on `cd` and git branch changes, based only
  on directories you've explicitly linked. Never auto-creates a project
  from an unlinked directory.
* fixed a crash (`ValueError: Invalid isoformat string`) when `task
  pause`/`task finish`/`task abort` were called on a task that wasn't
  currently running (e.g. called twice in a row) — these are now no-ops
  on a task that isn't in the relevant state, instead of raising. This
  matters more now that ambient hooks can call them redundantly.
* fixed `task abort` silently discarding the time logged since the task
  was last resumed instead of folding it into `duration`.
* fixed `task start`/`task switch` on an already-running task resetting
  its start time, which used to silently drop the time already accrued.
* `task_handler.switch` (and so `pytm task switch` and `pytm hook
  resolve --apply`) now pauses *every* running task in the project
  before starting the target task, not just the one `state` happens to
  be tracking — closes a gap where a task left running in the project
  you're switching *into* (started manually, or by an earlier hook
  resolve that didn't get to update state) could end up running
  alongside the new one, both simultaneously marked "running".
* fixed `pytm today`/`pytm week` rendering a downward `task edit`
  correction (one that outweighs other time logged that day) as a
  misleadingly small or zero duration instead of a real negative value.
* fixed `task edit` on a task recorded before per-session tracking
  existed silently dropping its original duration from `today`/`week`
  the moment it was corrected, instead of preserving that original
  day's total and dating the correction itself on the day it was made.
* `pytm hook resolve --apply`'s state updates are now held under one
  lock for its whole read-modify-write sequence, instead of several
  separate load/save round trips — this runs automatically and
  frequently (every shell prompt, potentially from several terminals at
  once), so two invocations racing could otherwise silently clobber
  each other's state update.
* minor: `pytm hook`'s directory matching no longer re-normalizes every
  linked path (a stat syscall each) on every `cd`/branch check — only
  the current directory needs it, since linked paths are already
  normalized when they're stored.

0.0.17 (2026-08-12)
--------------------

* **Billing fix:** invoice generation converted task duration to hours using
  `/360` instead of `/3600`, billing every invoice at 10x the correct
  amount. If you generated an invoice with a prior version, please
  regenerate and re-check it before sending.
* fixed a crash in `project summary` (`TypeError: 'Group' object is not
  subscriptable`).
* fixed a crash in `invoice auto` (`KeyError: 'meta'`) for any project that
  was never configured via `config project`.
* fixed `task rename` silently overwriting the active task pointer when
  renaming a task that wasn't the active one.
* `data.json`/`state.json` writes are now atomic (crash-safe) and
  file-locked (concurrency-safe).
* `save_data` no longer silently drops writes of an empty/falsy store
  (e.g. removing the last project now actually persists).
* added `--non-interactive` support (with per-field flags) to
  `config user`, `config invoice`, `config project`, `invoice auto`, and
  `invoice manual`, so invoices and config can be scripted.
* corrected a boundary bug in duration formatting where exactly 1 hour or
  exactly 24 hours displayed as e.g. "60 mins" instead of rolling over.
* fixed `pytm project`/`task`/`config`/`invoice` (no subcommand) exiting
  with different codes depending on the installed Click version (exit 0
  on Click 8.1.x, exit 2 on Click 8.2+); behavior is now pinned to
  "print help, exit 0" regardless of Click version.
