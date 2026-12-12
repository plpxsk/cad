.PHONY: setup data estimate vectors tags report test eval eval-full

setup:
	python3 -m venv .venv
	.venv/bin/pip install -e '.[test,eval]'

data:
	.venv/bin/python scripts/data/build.py
	.venv/bin/python scripts/data/tables.py
	.venv/bin/python scripts/data/index.py

report:
	.venv/bin/python scripts/data/report.py

test:
	.venv/bin/python -m pytest

eval:
	.venv/bin/python -m evals.run

eval-full:
	.venv/bin/python -m evals.run --full

PAIRS ?= 50000

estimate:
	.venv/bin/python scripts/data/vectors.py --pairs $(PAIRS)

vectors:
	.venv/bin/python scripts/data/vectors.py --pairs $(PAIRS) --build

CONVERSATIONS ?= 100

tags:
	.venv/bin/python scripts/data/tags.py --size $(CONVERSATIONS)
