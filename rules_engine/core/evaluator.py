"""
Sandboxed expression evaluator for PyRulesEngine using CEL (Common Expression Language).

OWASP Security Model (A1 - Injection Prevention):
- ALL expression evaluation goes through Google's `cel-python`.
- CEL is non-Turing complete; infinite loops and RCE are theoretically impossible.
- String length is bounded to prevent ReDoS / memory exhaustion.

Performance:
- Parsed CEL AST nodes are cached securely.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import celpy
from celpy import celtypes

from rules_engine.exceptions import ExpressionEvaluationError

logger = logging.getLogger(__name__)

# Safety limits
MAX_EXPRESSION_LENGTH: int = 4096


class RuleExpressionEvaluator:
    """
    Evaluates rule expressions in a CEL sandboxed environment.
    """

    def __init__(self, extra_functions: dict[str, Any] | None = None) -> None:
        """
        Initialize the evaluator.
        
        Args:
            extra_functions: Ignored in pure CEL mode unless mapped natively 
                             to celpy type extensions.
        """
        self._env = celpy.Environment()
        
        # Define basic math functions for CEL
        self._functions = {
            "abs": lambda val: abs(val),
            "min": lambda *args: min(args),
            "max": lambda *args: max(args),
            "round": lambda val: round(val),
            # Add sum if needed, though CEL usually uses macros for collection operations
        }
        
        self._compiled_cache: dict[str, celpy.Runner] = {}

    def _get_runner(self, expression: str) -> celpy.Runner:
        """Compile expression and return a cached runner."""
        if expression not in self._compiled_cache:
            try:
                ast = self._env.compile(expression)
                # Prevent unbounded memory growth
                if len(self._compiled_cache) > 1000:
                    self._compiled_cache.clear()
                self._compiled_cache[expression] = self._env.program(ast, functions=self._functions)
            except celpy.CELParseError as exc:
                raise ExpressionEvaluationError(expression, f"Syntax error: {exc}") from exc
        return self._compiled_cache[expression]

    def evaluate(
        self,
        expression: str,
        named_inputs: dict[str, Any],
    ) -> Any:
        """
        Evaluate `expression` against the provided named inputs using CEL.

        Returns:
            The result of the expression.
        Raises:
            ExpressionEvaluationError: If evaluation fails for any reason.
        """
        # OWASP A1: Bound input size before processing.
        if len(expression) > MAX_EXPRESSION_LENGTH:
            raise ExpressionEvaluationError(
                expression,
                f"Expression exceeds maximum allowed length of {MAX_EXPRESSION_LENGTH} characters.",
            )

        start = time.perf_counter()
        try:
            prgm = self._get_runner(expression)
            
            # Map standard python objects to CEL safe objects
            activation = celpy.json_to_cel(named_inputs)
            result = prgm.evaluate(activation)
            
            # UnboxCEL native objects back to primitive python objects 
            if isinstance(result, celtypes.BoolType):
                result = bool(result)
            elif isinstance(result, celtypes.IntType):
                result = int(result)
            elif isinstance(result, celtypes.DoubleType):
                result = float(result)
            elif isinstance(result, celtypes.StringType):
                result = str(result)
            
        except ExpressionEvaluationError:
            raise
        except (celpy.CELEvalError, celpy.CELParseError, ValueError, TypeError) as exc:
            # Catch parsing or runtime CEL errors and wrap them for engine handling
            raise ExpressionEvaluationError(expression, str(exc)) from exc
        except Exception as exc:
            logger.warning("Unexpected CEL evaluation error: %s", type(exc).__name__)
            raise ExpressionEvaluationError(expression, "Unexpected evaluation error.") from exc
        else:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.debug("Evaluated CEL expression in %.3fms", elapsed_ms)
            return result

    def evaluate_as_bool(self, expression: str, named_inputs: dict[str, Any]) -> bool:
        """
        Evaluate an expression and coerce the result to bool.
        """
        result = self.evaluate(expression, named_inputs)
        try:
            return bool(result)
        except (TypeError, ValueError) as exc:
            raise ExpressionEvaluationError(
                expression, f"Result '{type(result).__name__}' cannot be coerced to bool."
            ) from exc
