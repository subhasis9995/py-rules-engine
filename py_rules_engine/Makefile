# ===========================================================
# PyRulesEngine — Developer Makefile
#
# Usage (from py_rules_engine/ directory):
#   make install        install dev dependencies into .venv
#   make test           run the full test suite
#   make lint           ruff check (no auto-fix)
#   make format         ruff format + fix auto-fixable lint issues
#   make typecheck      mypy strict type checking
#   make security       bandit security scan
#   make quality        run lint + typecheck + security in one shot
#   make sonar          upload coverage + lint reports to SonarQube
#   make ci             full CI pipeline (quality + test + sonar)
#   make clean          remove generated artefacts
# ===========================================================

PYTHON   := .venv/Scripts/python
PIP      := .venv/Scripts/pip
PYTEST   := .venv/Scripts/pytest
RUFF     := .venv/Scripts/ruff
MYPY     := .venv/Scripts/mypy
BANDIT   := .venv/Scripts/bandit
SONAR    := sonar-scanner

SRC_DIRS := rules_engine rules_engine_mcp
TEST_DIR := tests

.PHONY: all install test lint format typecheck security quality sonar ci clean help

# ---- Default ---------------------------------------------------
all: quality test

# ---- Installation ----------------------------------------------
install:
	$(PIP) install -e ".[mcp-gemini,dev]"

# ---- Testing ---------------------------------------------------
test:
	$(PYTEST) --tb=short -q

test-verbose:
	$(PYTEST) -v

# ---- Linting & formatting -------------------------------------
lint:
	$(RUFF) check $(SRC_DIRS) $(TEST_DIR)

format:
	$(RUFF) format $(SRC_DIRS) $(TEST_DIR)
	$(RUFF) check --fix $(SRC_DIRS) $(TEST_DIR)

lint-report:
	# Produce pylint-compatible output consumed by SonarQube.
	$(RUFF) check --output-format pylint $(SRC_DIRS) > ruff-report.txt || true

# ---- Type checking ---------------------------------------------
typecheck:
	$(MYPY) $(SRC_DIRS)

# ---- Security analysis -----------------------------------------
security:
	$(BANDIT) -r $(SRC_DIRS) -c pyproject.toml -f txt
	@echo ""
	@echo ">>> Run 'make security-json' for machine-readable output."

security-json:
	$(BANDIT) -r $(SRC_DIRS) -c pyproject.toml -f json -o bandit-report.json || true
	@echo "Bandit report written to bandit-report.json"

# ---- Combined quality gate -------------------------------------
quality: lint typecheck security

# ---- SonarQube -------------------------------------------------
sonar: lint-report
	$(PYTEST) --cov-report=xml:coverage.xml -q
	$(SONAR) \
		-Dsonar.python.coverage.reportPaths=coverage.xml \
		-Dsonar.python.pylint.reportPaths=ruff-report.txt

# ---- Full CI pipeline ------------------------------------------
ci: quality test sonar

# ---- Cleanup ---------------------------------------------------
clean:
	Remove-Item -Recurse -Force -ErrorAction SilentlyContinue \
		htmlcov .coverage .coverage.* coverage.xml \
		ruff-report.txt bandit-report.json bandit-report.txt \
		.mypy_cache .ruff_cache .pytest_cache __pycache__ \
		.scannerwork sonar-report.json || true

# ---- Help ------------------------------------------------------
help:
	@echo ""
	@echo "PyRulesEngine Make targets:"
	@echo "  install      Install dev dependencies into .venv"
	@echo "  test         Run test suite with coverage"
	@echo "  lint         Ruff lint check"
	@echo "  format       Ruff format + auto-fix"
	@echo "  typecheck    mypy strict type check"
	@echo "  security     Bandit security scan"
	@echo "  quality      lint + typecheck + security"
	@echo "  sonar        Upload reports to SonarQube"
	@echo "  ci           Full pipeline: quality + test + sonar"
	@echo "  clean        Remove generated artefacts"
	@echo ""
