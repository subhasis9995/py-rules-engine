"""
Custom exception hierarchy for PyRulesEngine.

All engine-specific errors derive from RulesEngineError, allowing
callers to handle them granularly or catch the base class.

OWASP Notes:
- Exception messages NEVER expose internal stack traces or file paths.
- Error codes are opaque integers to prevent information disclosure.
"""

from __future__ import annotations


class RulesEngineError(Exception):
    """Base exception for all rules engine errors."""

    code: str = "RE_000"

    def __init__(self, message: str) -> None:
        # Do NOT expose raw system exceptions or internal paths in messages.
        super().__init__(message)
        self.message = message

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(code={self.code}, message={self.message!r})"


class WorkflowNotFoundError(RulesEngineError):
    """Raised when the requested workflow does not exist in storage."""

    code = "RE_101"

    def __init__(self, workflow_name: str) -> None:
        super().__init__(f"Workflow '{workflow_name}' was not found.")
        self.workflow_name = workflow_name


class WorkflowVersionNotFoundError(RulesEngineError):
    """Raised when a specific version of a workflow cannot be found."""

    code = "RE_102"

    def __init__(self, workflow_name: str, version: str) -> None:
        super().__init__(f"Version '{version}' of workflow '{workflow_name}' was not found.")
        self.workflow_name = workflow_name
        self.version = version


class DuplicateWorkflowError(RulesEngineError):
    """Raised when attempting to add a workflow that already exists."""

    code = "RE_103"

    def __init__(self, workflow_name: str) -> None:
        super().__init__(f"Workflow '{workflow_name}' already exists. Use update instead.")
        self.workflow_name = workflow_name


class RuleValidationError(RulesEngineError):
    """Raised when a rule or workflow fails schema validation."""

    code = "RE_201"

    def __init__(self, message: str) -> None:
        super().__init__(f"Rule validation failed: {message}")


class ExpressionEvaluationError(RulesEngineError):
    """Raised when an expression cannot be evaluated safely."""

    code = "RE_301"

    def __init__(self, expression: str, reason: str) -> None:
        # OWASP: Truncate unsafe expression output to prevent log injection.
        safe_expr = expression[:80].replace("\n", " ")
        super().__init__(f"Expression evaluation failed ['{safe_expr}']: {reason}")
        self.expression = expression


class ActionNotFoundError(RulesEngineError):
    """Raised when a rule references an action name that is not registered."""

    code = "RE_401"

    def __init__(self, action_name: str) -> None:
        super().__init__(f"Action '{action_name}' is not registered.")
        self.action_name = action_name


class ActionExecutionError(RulesEngineError):
    """Raised when an action raises an unhandled exception during execution."""

    code = "RE_402"

    def __init__(self, action_name: str, reason: str) -> None:
        super().__init__(f"Action '{action_name}' failed during execution: {reason}")
        self.action_name = action_name


class StorageProviderError(RulesEngineError):
    """Raised when the underlying storage layer encounters an error."""

    code = "RE_501"

    def __init__(self, reason: str) -> None:
        super().__init__(f"Storage provider error: {reason}")


class CircularParameterReferenceError(RulesEngineError):
    """Raised when LocalParams or GlobalParams form a circular dependency."""

    code = "RE_601"

    def __init__(self, param_name: str) -> None:
        super().__init__(f"Circular parameter reference detected for param '{param_name}'.")
        self.param_name = param_name
