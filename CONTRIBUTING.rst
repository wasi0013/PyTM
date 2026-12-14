============
Contributing
============

Contributions are welcome, and they are greatly appreciated! Every
little bit helps, and credit will always be given. 

You can contribute in many ways:

Types of Contributions
----------------------

Report Bugs
~~~~~~~~~~~

Report bugs at https://github.com/wasi0013/PyTM/issues.

If you are reporting a bug, please include:

* Your operating system name and version.
* Your Python version, and the PyTM version from ``pytm --version``.
* Any details about your local setup that might be helpful in troubleshooting.
* Detailed steps to reproduce the bug.

Fix Bugs
~~~~~~~~

Look through the GitHub issues for bugs. Anything tagged with "bug"
is open to whoever wants to implement it.

Implement Features
~~~~~~~~~~~~~~~~~~

Look through the GitHub issues for features. Anything tagged with "feature"
is open to whoever wants to implement it.

Write Documentation
~~~~~~~~~~~~~~~~~~~

PyTM could always use more documentation, whether as part of the 
official PyTM docs, in docstrings, or even on the web in blog posts,
articles, and such.

Submit Feedback
~~~~~~~~~~~~~~~

The best way to send feedback is to file an issue at https://github.com/wasi0013/PyTM/issues.

If you are proposing a feature:

* Explain in detail how it would work.
* Keep the scope as narrow as possible, to make it easier to implement.
* Remember that this is a volunteer-driven project, and that contributions
  are welcome :)

Get Started!
------------

Ready to contribute? Here's how to set up `PyTM` for
local development.

1. Fork_ the `PyTM` repo on GitHub.
2. Clone your fork locally::

    $ git clone git@github.com:your_name_here/PyTM.git

3. Create a branch for local development::

    $ git checkout -b name-of-your-bugfix-or-feature

Now you can make your changes locally.

4. Set up the project. With `uv <https://docs.astral.sh/uv/>`_ installed (see
   the `README <https://github.com/wasi0013/PyTM/blob/master/README.rst>`_ for
   how to get it)::

    $ uv venv
    $ uv pip install -r requirements.txt

   To try your changes, run PyTM from the repo folder with::

    $ uv run python -m PyTM --help

   This uses your own data in ``~/.pytm``. If you track time with PyTM, make a
   copy of that folder first.

5. When you're done, format the code, then check the style and run the tests::

    $ make format
    $ make lint
    $ make test

   ``make test-all`` runs every check, with the tests on every supported Python
   version. It uses tox, and downloads any Python you don't have. Run ``make``
   on its own to see the other commands.

6. Commit your changes and push your branch to GitHub::

    $ git add .
    $ git commit -m "Your detailed description of your changes."
    $ git push origin name-of-your-bugfix-or-feature

7. Submit a pull request through the GitHub website.

.. _Fork: https://github.com/wasi0013/PyTM/fork

Pull Request Guidelines
-----------------------

Before you submit a pull request, check that it meets these guidelines:

1. The pull request should include tests.
2. If the pull request adds functionality, the docs should be updated. Put
   your new functionality into a function with a docstring, and add the
   feature to the list in README.rst.
3. The pull request should work for Python 3.12, 3.13 and 3.14. GitHub runs the
   tests for each of them, on Linux and macOS, when you open it.


Tips
----

To run a subset of tests::

    $ uv run pytest tests/test_cli.py

Releasing
---------

For maintainers:

1. Update the version in ``setup.py`` and ``PyTM/__init__.py``, and the notes in
   ``HISTORY.rst``.
2. Run ``make dist`` to check that the package builds.
3. Commit, push, and publish a release on GitHub. GitHub then runs the tests,
   and uploads the package to PyPI only if they pass.
