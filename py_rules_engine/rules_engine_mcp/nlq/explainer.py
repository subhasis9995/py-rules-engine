"""
Rule explainer — converts a stored Workflow back to plain English.

Uses the LLM to generate a human-readable description of the rules so that
non-technical stakeholders can understand what a workflow does without
reading raw JSON.

The explainer deliberately does NOT inject the full schema into the prompt —
it only sends the workflow JSON and asks for a plain-English summary.
"""

from __future__ import annotations

import json

from rules_engine.models.workflow import Workflow
from rules_engine_mcp.logging_utils import get_logger
from rules_engine_mcp.nlq.backends import AbstractLLMBackend

logger = get_logger(__name__)

_EXPLAIN_SYSTEM_PROMPT = """\
You are a business analyst. You will be given a workflow definition in JSON format
from an automated rules engine. Your job is to explain what the rules do in plain,
non-technical English that a business stakeholder can understand.

Guidelines:
- Use bullet points for each rule.
- State the condition(s) required and what happens when they are met or not met.
- Do not mention JSON, Pydantic, expressions, or technical internals.
- Be concise — one short paragraph per top-level rule.
"""


class RuleExplainer:
    """
    Generates plain-English explanations of stored workflows using an LLM.

    Args:
        backend: The configured :class:`AbstractLLMBackend` instance.
    """

    def __init__(self, backend: AbstractLLMBackend) -> None:
        self._backend = backend

    async def explain(self, workflow: Workflow, *, session_id: str) -> str:
        """
        Ask the LLM to describe *workflow* in plain English.

        Args:
            workflow:   The validated Workflow model to explain.
            session_id: Correlation ID for log tracing.

        Returns:
            A plain-English string description of the workflow's rules.
        """
        logger.info(
            "Generating explanation for workflow '%s'",
            workflow.workflow_name,
            extra={"workflow": workflow.workflow_name, "version": workflow.version},
        )

        workflow_json = json.dumps(
            workflow.model_dump(by_alias=True, mode="json", exclude_none=True),
            indent=2,
        )

        user_prompt = (
            f"Here is the workflow definition:\n\n```json\n{workflow_json}\n```\n\n"
            "Please explain what this workflow does in plain English."
        )

        raw = await self._backend.generate(
            system_prompt=_EXPLAIN_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            session_id=session_id,
            json_mode=False,  # We want natural language, not JSON.
        )

        explanation = raw.strip()
        logger.info(
            "Explanation generated",
            extra={"explanation_length": len(explanation)},
        )
        return explanation
