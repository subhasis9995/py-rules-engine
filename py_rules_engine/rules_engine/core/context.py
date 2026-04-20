"""
Execution Context Manager.

Handles:
- Mapping of named inputs to the evaluation namespace.
- Sequential resolution of GlobalParams and LocalParams, including
  cross-referencing (a param can use a previously resolved param).
- Snapshot creation for auditing.

Design:
- ContextManager is instantiated per-request (not a singleton).
- It holds an immutable snapshot of inputs and mutates only the
  `_resolved_params` dict during param resolution.
- OWASP A8: Forbidden names are never overwritten by user-supplied inputs.
"""

from __future__ import annotations

import logging
from typing import Any

from rules_engine.exceptions import CircularParameterReferenceError, ExpressionEvaluationError
from rules_engine.models.workflow import ScopedParam

logger = logging.getLogger(__name__)

# These names are part of the engine's safe context and may not be
# overridden by user-provided inputs or param names (OWASP A8).
_FORBIDDEN_INPUT_NAMES: frozenset[str] = frozenset(
    {
        "Linq",
        "len",
        "str",
        "int",
        "float",
        "bool",
        "abs",
        "round",
        "min",
        "max",
        "sum",
        "sorted",
        "list",
        "dict",
        "set",
        "tuple",
        "isinstance",
    }
)


class ContextManager:
    """
    Manages the evaluation namespace for a single workflow execution.

    Responsibilities:
    1. Validate and register named rule inputs.
    2. Resolve GlobalParams once at workflow level.
    3. Resolve LocalParams per-rule, inheriting parent context.
    4. Provide a snapshot of the current namespace for expressions.
    """

    def __init__(self, evaluator: Any) -> None:
        """
        Args:
            evaluator: A RuleExpressionEvaluator instance used to evaluate params.
        """
        self._evaluator = evaluator
        self._inputs: dict[str, Any] = {}
        self._global_params: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def register_inputs(self, inputs: dict[str, Any]) -> None:
        """
        Register named inputs for this execution.

        Args:
            inputs: Dict of input_name -> value pairs.

        Raises:
            ValueError: If an input name shadows a reserved engine name.
        """
        for name in inputs:
            if name in _FORBIDDEN_INPUT_NAMES:
                raise ValueError(
                    f"Input name '{name}' is reserved by the engine and cannot be used."
                )
            if not name.isidentifier():
                raise ValueError(f"Input name '{name}' is not a valid identifier.")
        self._inputs = dict(inputs)
        logger.debug("Registered %d named inputs.", len(inputs))

    def resolve_global_params(self, global_params: list[ScopedParam]) -> None:
        """
        Evaluate and store GlobalParams in order.

        Each param has access to previously resolved params and inputs.
        """
        resolved: dict[str, Any] = {}
        for param in global_params:
            self._assert_no_reserved_name(param.name)
            namespace = {**self._inputs, **resolved}
            value = self._evaluate_param(param, namespace)
            resolved[param.name] = value
            logger.debug("Resolved GlobalParam '%s' = %r", param.name, value)
        self._global_params = resolved

    def build_local_namespace(self, local_params: list[ScopedParam]) -> dict[str, Any]:
        """
        Resolve LocalParams in order, starting from the inherited context.

        Returns:
            A complete namespace dict merging inputs + global + local params.
        """
        namespace: dict[str, Any] = {**self._inputs, **self._global_params}
        seen_names: set[str] = set()

        for param in local_params:
            self._assert_no_reserved_name(param.name)
            if param.name in seen_names:
                # Detect self-referential cycle within the local scope
                raise CircularParameterReferenceError(param.name)
            seen_names.add(param.name)
            value = self._evaluate_param(param, namespace)
            namespace[param.name] = value
            logger.debug("Resolved LocalParam '%s' = %r", param.name, value)

        return namespace

    def build_global_namespace(self) -> dict[str, Any]:
        """Return the namespace containing inputs and global params."""
        return {**self._inputs, **self._global_params}

    def create_inputs_snapshot(self) -> dict[str, Any]:
        """
        Create an audit snapshot of the current inputs.

        Returns a shallow copy of primitive-safe types.
        OWASP: We only snapshot values that are JSON-serializable to
        prevent leaking non-serializable objects into logs.
        """
        snapshot: dict[str, Any] = {}
        for name, value in self._inputs.items():
            try:
                import json

                json.dumps(value, default=str)
                snapshot[name] = value
            except (TypeError, ValueError):
                snapshot[name] = f"<non-serializable: {type(value).__name__}>"
        return snapshot

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _evaluate_param(self, param: ScopedParam, namespace: dict[str, Any]) -> Any:
        """Evaluate a single ScopedParam expression against the given namespace."""
        try:
            return self._evaluator.evaluate(param.expression, namespace)
        except ExpressionEvaluationError as exc:
            raise ExpressionEvaluationError(
                param.expression,
                f"Failed to resolve param '{param.name}': {exc.message}",
            ) from exc

    @staticmethod
    def _assert_no_reserved_name(name: str) -> None:
        """Prevent user params from shadowing engine builtins."""
        if name in _FORBIDDEN_INPUT_NAMES:
            raise ValueError(
                f"Parameter name '{name}' is reserved by the engine and cannot be used."
            )
