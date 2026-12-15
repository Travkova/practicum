HOST ?= 127.0.0.1
PORT ?= 8000
PYTHON ?= python3
.PHONY: run test evaluate
.venv/.ready: requirements.txt
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt
	touch $@
run: .venv/.ready
	.venv/bin/python -m uvicorn app:app --host $(HOST) --port $(PORT)
test: .venv/.ready
	.venv/bin/python -m unittest -v
evaluate: .venv/.ready
	.venv/bin/python evaluate.py
