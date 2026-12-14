.PHONY: help clean clean-pyc clean-build format lint test test-all coverage docs dist

# Commands run in the .venv described in CONTRIBUTING.rst. To use the tools
# already on your PATH instead: make test RUN=
RUN ?= uv run

help:
	@echo "clean - remove build and Python file artifacts"
	@echo "format - format the code with black"
	@echo "lint - check formatting with black, and look for mistakes with flake8"
	@echo "test - run the tests"
	@echo "test-all - run every check, with the tests on every supported Python"
	@echo "coverage - measure test coverage and update the badge in README.rst"
	@echo "docs - build the HTML documentation"
	@echo "dist - build the package and check it, without uploading"

clean: clean-build clean-pyc

clean-build:
	rm -fr build/
	rm -fr dist/
	rm -fr *.egg-info

clean-pyc:
	find . -name '*.pyc' -exec rm -f {} +
	find . -name '*.pyo' -exec rm -f {} +
	find . -name '*~' -exec rm -f {} +

format:
	$(RUN) black PyTM tests setup.py

lint:
	$(RUN) black --check PyTM tests setup.py
	$(RUN) flake8 PyTM tests setup.py

test:
	$(RUN) pytest

test-all:
	uvx tox

coverage:
	$(RUN) pytest --cov=PyTM --cov-report=term-missing --cov-report=html
	total=$$($(RUN) coverage report --format=total) && \
	sed "s/coverage-[0-9][0-9]*%25/coverage-$$total%25/" README.rst > README.rst.tmp && \
	mv README.rst.tmp README.rst
	@echo "Open htmlcov/index.html to see it line by line."

docs:
	cd docs && $(RUN) sphinx-build -b html . _build/html
	@echo "Open docs/_build/html/index.html to read it."

dist: clean
	$(RUN) python -m build
	$(RUN) twine check --strict dist/*
