PY ?= .venv/bin/python

.PHONY: setup check lint types test test-web serve bench version

setup:            ## create the virtual environment and install journey with its dev tools
	python3 -m venv .venv
	$(PY) -m pip install -e ".[dev]"

check: lint types test   ## everything CI runs

lint:
	$(PY) -m ruff check src tests

types:
	$(PY) -m mypy

test:             ## Python tests, which also run the page's tests when node is installed
	$(PY) -m pytest

test-web:         ## only the dashboard page's own tests
	node --test tests/web/

bench:            ## offline benchmark: saved source maps and answer keys -> bench/results.json
	$(PY) -m journey bench --out bench/results.json

serve:            ## the live dashboard at http://127.0.0.1:8787
	$(PY) -m journey serve

version:          ## write a new version everywhere at once: make version V=0.2.2
	$(PY) .github/scripts/bump.py $(V)
