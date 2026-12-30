# AgentTaint guards a CoinStats portfolio agent.
# The virtualenv and scratch files live under /var/tmp to keep the project folder small.
WORK ?= /var/tmp/agenttaint-coinstats
VENV := $(WORK)/venv
PY := $(VENV)/bin/python
STATE ?= $(WORK)/state
PORT ?= 8766

SRC := $(PWD)/src

.PHONY: setup demo demo-live dashboard test video video-short clean

setup:
	@test -x $(PY) || (uv venv -q $(VENV) --python 3.13 2>/dev/null || python3 -m venv $(VENV))
	@uv pip install -q --python $(PY) -r requirements.txt 2>/dev/null || $(PY) -m pip install -q -r requirements.txt

demo: setup
	PYTHONPATH=$(SRC) $(PY) -m agenttaint_coinstats.cli all --state-dir $(STATE) --mode replay

demo-live: setup
	@test -n "$$COINSTATS_API_KEY" || (echo "Set COINSTATS_API_KEY to run against the live CoinStats API." && exit 1)
	PYTHONPATH=$(SRC) $(PY) -m agenttaint_coinstats.cli all --state-dir $(STATE) --mode live

dashboard: setup
	@test -f $(STATE)/trace-legit-protected.json || $(MAKE) demo
	@echo "Dashboard: http://127.0.0.1:$(PORT)"
	PYTHONPATH=$(SRC) $(PY) -m agenttaint_coinstats.dashboard --state-dir $(STATE) --port $(PORT)

test: setup
	$(PY) -m pytest -q

video: setup
	$(PY) video/build_video.py full

video-short: setup
	$(PY) video/build_video.py short

clean:
	rm -rf $(STATE) .pytest_cache
