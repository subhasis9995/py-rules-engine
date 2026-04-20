"""
Tests for NLQRuleGenerator — uses a mock LLM backend so no API calls are made.

Covers:
  - Happy-path: first-attempt success.
  - Self-healing: first attempt fails, second succeeds.
  - Exhausted retries: all attempts fail → NLQGenerationError.
  - Input sanitisation: empty input, over-length input, control chars.
  - Storage write: validates that the writable provider's save() is called.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from rules_engine_mcp.exceptions import NLQGenerationError, NLQInputError
from rules_engine_mcp.logging_utils import new_session
from rules_engine_mcp.nlq.generator import NLQRuleGenerator
from rules_engine_mcp.nlq.schema_context import SchemaContextBuilder
from rules_engine_mcp.nlq.validator import ValidationFailure, ValidationSuccess, WorkflowValidator

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_VALID_WORKFLOW_JSON = json.dumps(
    [
        {
            "WorkflowName": "TestWorkflow",
            "Version": "1.0.0",
            "Rules": [
                {
                    "RuleName": "CheckAmount",
                    "RuleExpressionType": "LambdaExpression",
                    "Expression": "input1.amount > 100",
                    "ErrorMessage": "Amount too low",
                    "ErrorType": "Error",
                }
            ],
        }
    ]
)

_INVALID_JSON = "this is not json {"


@pytest.fixture
def mock_backend() -> AsyncMock:
    backend = AsyncMock()
    backend.backend_name = "mock"
    backend.model_name = "mock-model"
    return backend


@pytest.fixture
def mock_storage_manager() -> MagicMock:
    manager = MagicMock()
    manager.list_workflows.return_value = []

    provider = MagicMock()
    provider.supports_write.return_value = True
    provider.save.return_value = "/rules/TestWorkflow_1.0.0.json"
    provider.provider_name = "MockProvider"

    manager._providers = [provider]
    return manager


@pytest.fixture
def context_builder(mock_storage_manager) -> SchemaContextBuilder:
    return SchemaContextBuilder(mock_storage_manager)


@pytest.fixture
def validator() -> WorkflowValidator:
    return WorkflowValidator()


@pytest.fixture
def generator(mock_backend, context_builder, validator, mock_storage_manager) -> NLQRuleGenerator:
    return NLQRuleGenerator(
        backend=mock_backend,
        context_builder=context_builder,
        validator=validator,
        storage_manager=mock_storage_manager,
        max_retries=3,
        max_nlq_length=2048,
    )


# ---------------------------------------------------------------------------
# Tests: happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_success_first_attempt(generator, mock_backend):
    """Should succeed on the first attempt when the LLM returns valid JSON."""
    new_session()
    mock_backend.generate.return_value = _VALID_WORKFLOW_JSON

    result = await generator.generate("Orders above 100 get approved")

    assert result.workflow.workflow_name == "TestWorkflow"
    assert result.retries_used == 0
    mock_backend.generate.assert_called_once()


@pytest.mark.asyncio
async def test_generate_success_after_one_retry(generator, mock_backend, mock_storage_manager):
    """Should succeed on the second attempt when first fails validation."""
    new_session()
    mock_backend.generate.side_effect = [
        _INVALID_JSON,  # attempt 1 — invalid
        _VALID_WORKFLOW_JSON,  # attempt 2 — valid
    ]

    result = await generator.generate("Orders above 100 get approved")

    assert result.retries_used == 1
    assert mock_backend.generate.call_count == 2


# ---------------------------------------------------------------------------
# Tests: exhausted retries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_raises_after_all_retries_exhausted(generator, mock_backend):
    """Should raise NLQGenerationError when all retries produce invalid output."""
    new_session()
    mock_backend.generate.return_value = _INVALID_JSON  # always invalid

    with pytest.raises(NLQGenerationError) as exc_info:
        await generator.generate("Some rule")

    assert exc_info.value.attempts == 3
    assert mock_backend.generate.call_count == 3


# ---------------------------------------------------------------------------
# Tests: input sanitisation
# ---------------------------------------------------------------------------


def test_sanitise_empty_input_raises(generator):
    """Empty NLQ input should raise NLQInputError before calling the LLM."""
    with pytest.raises(NLQInputError, match="must not be empty"):
        generator._sanitise_input("")


def test_sanitise_whitespace_only_raises(generator):
    with pytest.raises(NLQInputError, match="must not be empty"):
        generator._sanitise_input("   \n\t  ")


def test_sanitise_over_length_raises(generator):
    long_input = "x" * 3000
    with pytest.raises(NLQInputError, match="too long"):
        generator._sanitise_input(long_input)


def test_sanitise_strips_control_chars(generator):
    """Null bytes and other control chars should be stripped (OWASP A1)."""
    dirty = "Give\x00 10%\x01 discount"
    result = generator._sanitise_input(dirty)
    assert "\x00" not in result
    assert "\x01" not in result
    assert "10%" in result


# ---------------------------------------------------------------------------
# Tests: validator unit tests
# ---------------------------------------------------------------------------


def test_validator_accepts_valid_json():
    v = WorkflowValidator()
    outcome = v.validate(_VALID_WORKFLOW_JSON)
    assert isinstance(outcome, ValidationSuccess)
    assert len(outcome.workflows) == 1
    assert outcome.workflows[0].workflow_name == "TestWorkflow"


def test_validator_rejects_invalid_json():
    v = WorkflowValidator()
    outcome = v.validate("{not json")
    assert isinstance(outcome, ValidationFailure)
    assert any("Invalid JSON" in e for e in outcome.errors)


def test_validator_rejects_missing_required_field():
    """Workflow without WorkflowName should fail Pydantic validation."""
    bad = json.dumps([{"Version": "1.0.0", "Rules": []}])
    v = WorkflowValidator()
    outcome = v.validate(bad)
    assert isinstance(outcome, ValidationFailure)


def test_validator_strips_markdown_fences():
    """LLM sometimes wraps JSON in ```json ... ``` fences even in json mode."""
    fenced = f"```json\n{_VALID_WORKFLOW_JSON}\n```"
    v = WorkflowValidator()
    outcome = v.validate(fenced)
    assert isinstance(outcome, ValidationSuccess)


# ---------------------------------------------------------------------------
# Tests: storage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_calls_provider_save(generator, mock_backend, mock_storage_manager):
    """Generated workflow should be persisted via the writable provider."""
    new_session()
    mock_backend.generate.return_value = _VALID_WORKFLOW_JSON

    result = await generator.generate("Approve orders over 100")

    provider = mock_storage_manager._providers[0]
    provider.save.assert_called_once()
    assert result.storage_path == "/rules/TestWorkflow_1.0.0.json"


@pytest.mark.asyncio
async def test_generate_raises_when_no_writable_provider(mock_backend, context_builder, validator):
    """Should raise StorageWriteError when no provider supports writes."""
    from rules_engine_mcp.exceptions import StorageWriteError

    new_session()
    read_only_provider = MagicMock()
    read_only_provider.supports_write.return_value = False

    read_only_manager = MagicMock()
    read_only_manager.list_workflows.return_value = []
    read_only_manager._providers = [read_only_provider]

    gen = NLQRuleGenerator(
        backend=mock_backend,
        context_builder=context_builder,
        validator=validator,
        storage_manager=read_only_manager,
        max_retries=1,
        max_nlq_length=2048,
    )
    mock_backend.generate.return_value = _VALID_WORKFLOW_JSON

    with pytest.raises(StorageWriteError):
        await gen.generate("Some rule")
