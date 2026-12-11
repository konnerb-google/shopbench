.PHONY: install run-ui run-web run-web-cloud run-cli test eval lint mcp-smoke deploy clean

VENV ?= .venv
PYTHON := $(VENV)/bin/python
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
ADK := $(VENV)/bin/adk
SESSION_DB_URL ?= sqlite+aiosqlite:///./data/shopbench_sessions.db

install:
	uv venv $(VENV)
	uv pip install --python $(PYTHON) -e ".[dev]"
	mkdir -p data

run-ui:
	mkdir -p data
	$(PYTHON) -m shopbench.ui.server --host 127.0.0.1 --port 8080

run-web:
	mkdir -p data
	$(ADK) web --session_service_uri="$(SESSION_DB_URL)" .

run-web-cloud:
	mkdir -p data
	ENABLE_CLOUD_TRACE=true $(ADK) web --session_service_uri="$(SESSION_DB_URL)" --trace_to_cloud .

run-cli:
	mkdir -p data
	$(PYTHON) -m shopbench.runner

test:
	$(PYTEST) -v

eval:
	mkdir -p data
	$(ADK) eval shopbench eval/shopbench_golden.evalset.json --config_file_path=eval/test_config.json --print_detailed_results

lint:
	$(RUFF) check .

mcp-smoke:
	$(PYTHON) -c "import asyncio; from shopbench.mcp_server.hardware_catalog_mcp import search_hardware_and_lumber_catalog; res = asyncio.run(search_hardware_and_lumber_catalog(query='cedar', indoor_or_outdoor='outdoor')); assert res['status'] == 'success' and len(res['items']) > 0"

deploy:
	./deploy/deploy_cloud_run.sh

clean:
	rm -rf .pytest_cache .ruff_cache build dist *.egg-info
