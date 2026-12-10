PY     ?= .venv/bin/python
PIP    ?= .venv/bin/pip
SRC    := _build/src
WEEK   ?=

.PHONY: help venv data build verify test all clean clean-nb

help:
	@echo "make venv     create .venv and install requirements.txt"
	@echo "make data     generate data/*.csv (deterministic, ~19 MB)"
	@echo "make build    regenerate every notebook from _build/src/*.py"
	@echo "make verify   execute all notebooks: student must be clean + red,"
	@echo "              solution must print ALL CHECKS PASSED"
	@echo "make test     run the fxkit pytest suite"
	@echo "make all      venv data build verify test"
	@echo ""
	@echo "Week-scoped:  make build WEEK=w3   /   make verify WEEK=w3"

venv:
	python3 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	$(PY) -m ipykernel install --user --name python3

data:
	$(PY) -m fxkit.datafiles

build:
	$(PY) _build/build.py $(if $(WEEK),--only $(WEEK))

verify:
	$(PY) _build/verify.py $(if $(WEEK),--only $(WEEK)) --timeout 1800

test:
	$(PY) -m pytest -q

all: data build verify test

clean-nb:
	find notebooks solutions -name '.ipynb_checkpoints' -prune -exec rm -rf {} +

clean: clean-nb
	find . -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache
