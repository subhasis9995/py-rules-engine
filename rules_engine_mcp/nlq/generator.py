"""
NLQ Rule Generator — the core orchestration pipeline.

Template Method Pattern
-----------------------
The five pipeline steps are fixed (sanitise → context → generate → validate →
save), but each step delegates to a strategy object (backend, context builder,
validator, storage).  Subclasses may override individual steps for testing.

Async + Parallelism
-------------------
Individual tool calls are fully async.  Parallel generation of multiple
workflows (batch NLQ) is out-of-scope for V1 but the design is ready for it:
``generate_batch()`` can run multiple ``generate()`` calls with
``asyncio.gather()``.

Session Logging
---------------
The ``session_id`` is read from the context variable set by the tool handler.
The generator never has to accept or pass ``session_id`` as a function parameter
— it just reads ``get_session_id()`` at each log call site.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from rules_engine.models.workflow import Workflow
from rules_engine_mcp.config import NLQSettings
from rules_engine_mcp.exceptions import (
    NLQGenerationError,
    NLQInputError,
    StorageWriteError,
)
from rules_engine_mcp.logging_utils import get_logger, get_session_id
from rules_engine_mcp.nlq.backends import AbstractLLMBackend
from rules_engine_mcp.nlq.backends.factory import create_backend
from rules_engine_mcp.nlq.schema_context import SchemaContextBuilder
from rules_engine_mcp.nlq.validator import ValidationFailure, ValidationSuccess, WorkflowValidator

if TYPE_CHECKING:
    from rules_engine.storage.manager import StorageManager

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GenerationResult:
    """The outcome of a successful ``NLQRuleGenerator.generate()`` call."""

    workflow: Workflow
    storage_path: str
    retries_used: int
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------


class NLQRuleGenerator:
    """
    Converts a natural-language description into a validated workflow.

    Pipeline
    --------
    1. Sanitise & validate the NLQ input.
    2. Build schema context + few-shot prompt.
    3. Call the LLM backend.
    4. Validate LLM output (Pydantic); retry with self-healing on failure.
    5. Persist the validated workflow via the write-capable storage provider.

    Args:
        backend:         Configured :class:`AbstractLLMBackend` instance.
        context_builder: :class:`SchemaContextBuilder` with cached prompts.
        validator:       :class:`WorkflowValidator` for post-LLM checks.
        storage_manager: :class:`StorageManager` with at least one writable provider.
        max_retries:     Maximum self-healing retries (from config).
        max_nlq_length:  Hard cap on NLQ character count (OWASP A1).
    """

    def __init__(
        self,
        backend: AbstractLLMBackend,
        context_builder: SchemaContextBuilder,
        validator: WorkflowValidator,
        storage_manager: StorageManager,
        max_retries: int,
        max_nlq_length: int,
    ) -> None:
        self._backend = backend
        self._context = context_builder
        self._validator = validator
        self._storage = storage_manager
        self._max_retries = max_retries
        self._max_nlq_length = max_nlq_length

    # ------------------------------------------------------------------
    # Factory constructor
    # ------------------------------------------------------------------

    @classmethod
    def from_settings(
        cls,
        settings: NLQSettings,
        storage_manager: StorageManager,
    ) -> NLQRuleGenerator:
        """
        Build a fully-wired ``NLQRuleGenerator`` from application settings.

        Args:
            settings:        Resolved :class:`NLQSettings`.
            storage_manager: Pre-loaded :class:`StorageManager`.
        """
        backend = create_backend(settings)
        context_builder = SchemaContextBuilder(storage_manager)
        validator = WorkflowValidator()

        logger.info(
            "NLQRuleGenerator initialised",
            extra={
                "backend": backend.backend_name,
                "model": backend.model_name,
                "max_retries": settings.max_retries,
            },
        )

        return cls(
            backend=backend,
            context_builder=context_builder,
            validator=validator,
            storage_manager=storage_manager,
            max_retries=settings.max_retries,
            max_nlq_length=settings.max_nlq_length,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def generate(
        self,
        nlq: str,
        *,
        workflow_name: str | None = None,
        fmt: str = "yaml",
    ) -> GenerationResult:
        """
        Convert *nlq* into a validated workflow and save it to storage.

        Args:
            nlq:           Natural-language rule description.
            workflow_name: Optional explicit workflow name; inferred from NLQ if None.
            fmt:           Storage format — ``"yaml"`` (default) or ``"json"``.

        Returns:
            :class:`GenerationResult` with the saved Workflow and metadata.

        Raises:
            NLQInputError:     If the NLQ is empty or exceeds the length cap.
            NLQGenerationError: If all retries are exhausted without a valid output.
            StorageWriteError:  If the validated workflow cannot be persisted.
        """
        sid = get_session_id()
        sanitised_nlq = self._sanitise_input(nlq)

        logger.info(
            "Starting NLQ generation",
            extra={
                "nlq_length": len(sanitised_nlq),
                "workflow_name_hint": workflow_name,
                "fmt": fmt,
            },
        )

        # Build the stable system prompt once per request.
        system_prompt = self._context.build_system_prompt()
        user_prompt = self._context.build_user_prompt(sanitised_nlq, workflow_name)

        # Self-healing retry loop.
        last_raw: str = ""
        last_errors: list[str] = []

        for attempt in range(1, self._max_retries + 1):
            if attempt == 1:
                prompt = user_prompt
            else:
                logger.info(
                    "Self-healing retry",
                    extra={"attempt": attempt, "error_count": len(last_errors)},
                )
                prompt = self._context.build_refinement_prompt(sanitised_nlq, last_raw, last_errors)

            raw = await self._backend.generate(
                system_prompt=system_prompt,
                user_prompt=prompt,
                session_id=sid,
                json_mode=True,
            )
            last_raw = raw

            outcome = self._validator.validate(raw)

            if isinstance(outcome, ValidationSuccess):
                workflow = outcome.workflows[0]
                logger.info(
                    "Generation succeeded",
                    extra={
                        "attempt": attempt,
                        "workflow_name": workflow.workflow_name,
                        "version": workflow.version,
                    },
                )
                storage_path = await self._save(workflow, fmt)
                return GenerationResult(
                    workflow=workflow,
                    storage_path=storage_path,
                    retries_used=attempt - 1,
                )

            # Validation failed – record errors and loop.
            if not isinstance(outcome, ValidationFailure):
                # This should not happen given the outcome union types
                logger.error("Unexpected validation outcome type: %s", type(outcome).__name__)
                raise NLQGenerationError(nlq_preview=sanitised_nlq, attempts=attempt)
            
            last_errors = outcome.errors
            logger.warning(
                "Validation failed on attempt %d/%d",
                attempt,
                self._max_retries,
                extra={"errors": last_errors[:5]},
            )

        logger.error(
            "All retries exhausted. Generation failed.",
            extra={"max_retries": self._max_retries},
        )
        raise NLQGenerationError(nlq_preview=sanitised_nlq, attempts=self._max_retries)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _sanitise_input(self, nlq: str) -> str:
        """
        Validate and sanitise the NLQ string before sending to the LLM.

        Security checks (OWASP A1):
        - Empty or whitespace-only input is rejected.
        - Inputs exceeding ``max_nlq_length`` are rejected (not truncated) so
          the caller is aware of the limit rather than silently receiving a
          partial result.
        - Control characters (null bytes, ANSI escapes) are stripped to
          prevent prompt-injection via terminal control codes.
        """
        cleaned = nlq.strip()

        if not cleaned:
            raise NLQInputError("NLQ input must not be empty.")

        if len(cleaned) > self._max_nlq_length:
            raise NLQInputError(
                f"NLQ input is too long ({len(cleaned)} chars). "
                f"Maximum allowed: {self._max_nlq_length} chars."
            )

        # Strip ASCII control characters (0x00-0x1F except tab/newline/CR).
        cleaned = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "", cleaned)

        return cleaned

    async def _save(self, workflow: Workflow, fmt: str) -> str:
        """
        Persist the validated workflow to the first writable storage provider.

        Raises:
            StorageWriteError: If no writable provider is registered or save fails.
        """
        # Find a writable provider.
        for provider in self._storage._providers:
            if provider.supports_write():
                try:
                    path = provider.save(workflow, fmt=fmt)
                    logger.info(
                        "Workflow saved",
                        extra={"storage_path": path, "provider": provider.provider_name},
                    )
                    return path
                except Exception as exc:
                    raise StorageWriteError(
                        f"Failed to save workflow '{workflow.workflow_name}': {exc}"
                    ) from exc

        raise StorageWriteError(
            "No writable storage provider is registered. "
            "Ensure FileStorageProvider (or another writable provider) is configured."
        )
