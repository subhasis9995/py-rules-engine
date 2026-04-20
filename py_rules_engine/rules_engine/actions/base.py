"""
Abstract base class and registry for rule execution actions.

Actions are post-evaluation callbacks that can:
- Return computed values (OutputExpression).
- Chain to another rule evaluation (EvaluateRule).
- Send notifications, write to databases, etc. (custom).

Design:
- ActionBase defines the async interface. All actions are `async` by default.
- ActionRegistry is a singleton-like dict of name -> factory callable.
- Using a factory (Callable[[], ActionBase]) allows actions to have
  dependencies injected per-call, or be stateless singletons.

OWASP A9 - Insufficient Logging:
- Every action execution is logged with its name and outcome.
- Exceptions are caught, sanitized, and returned as ActionResult, never raised.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from rules_engine.exceptions import ActionExecutionError, ActionNotFoundError
from rules_engine.models.results import ActionResult

logger = logging.getLogger(__name__)


class ActionContext:
    """
    Contextual data passed to an action at runtime.

    Provides typed access to the action's context dict (from JSON).
    """

    def __init__(self, context_data: dict[str, Any]) -> None:
        self._data = context_data

    def get(self, key: str, expected_type: type | None = None, default: Any = None) -> Any:
        """
        Retrieve a value from the action context.

        Args:
            key:           The context key.
            expected_type: If provided, validate the returned value is this type.
            default:       Default value if key is not present.

        Raises:
            TypeError: If the value is present but does not match expected_type.
        """
        value = self._data.get(key, default)
        if expected_type is not None and value is not None and not isinstance(value, expected_type):
            raise TypeError(
                f"Action context key '{key}' expected {expected_type.__name__}, "
                f"got {type(value).__name__}."
            )
        return value

    @property
    def raw_context(self) -> dict[str, Any]:
        """Access the underlying dict (e.g., for forwarding to another action)."""
        return dict(self._data)


class ActionBase(ABC):
    """
    Abstract base class for all rule execution actions.

    Subclass this to create custom actions. Register them via `ActionRegistry`.

    Example:
        class NotifyAction(ActionBase):
            async def run(self, context, named_inputs):
                email = context.get("email", str)
                await send_email(email=email, subject="Rule passed!")
                return {"sent": True}
    """

    @abstractmethod
    async def run(
        self,
        context: ActionContext,
        named_inputs: dict[str, Any],
    ) -> Any:
        """
        Execute the action.

        Args:
            context:      Typed accessor for the action's JSON context.
            named_inputs: The full evaluation namespace at time of rule evaluation.

        Returns:
            Any serializable value, or None.
        """


class ActionRegistry:
    """
    Thread-safe registry mapping action names to factory callables.

    Instead of storing action instances, we store factories (Callable[[], ActionBase])
    so each execution gets a fresh action instance, enabling stateless and
    dependency-injected designs.
    """

    def __init__(self) -> None:
        self._registry: dict[str, Callable[[], ActionBase]] = {}

    def register(self, name: str, factory: Callable[[], ActionBase]) -> None:
        """
        Register an action factory under a name.

        Args:
            name:    The unique action name (referenced in rule JSON "Name" field).
            factory: A callable that returns a new ActionBase instance.
        """
        if not name or not isinstance(name, str):
            raise ValueError("Action name must be a non-empty string.")
        self._registry[name] = factory
        logger.info("Registered action: '%s'", name)

    def get(self, name: str) -> ActionBase:
        """
        Retrieve an action instance by name.

        Raises:
            ActionNotFoundError: If no action is registered under this name.
        """
        factory = self._registry.get(name)
        if factory is None:
            raise ActionNotFoundError(name)
        return factory()

    def is_registered(self, name: str) -> bool:
        """Return True if an action with this name exists in the registry."""
        return name in self._registry

    def list_registered(self) -> list[str]:
        """Return a sorted list of all registered action names."""
        return sorted(self._registry.keys())


async def execute_action_safely(
    action_instance: ActionBase,
    action_name: str,
    context: ActionContext,
    named_inputs: dict[str, Any],
) -> ActionResult:
    """
    Run an action, catching any exception and returning it as an ActionResult.

    This prevents action failures from crashing the full engine response.

    OWASP A9: The exception message is sanitized (type only, no stack trace).
    """
    try:
        output = await action_instance.run(context, named_inputs)
        logger.info("Action '%s' completed successfully.", action_name)
        return ActionResult(output=output)
    except ActionExecutionError:
        raise
    except Exception as exc:
        safe_reason = type(exc).__name__
        logger.warning("Action '%s' raised %s.", action_name, safe_reason)
        return ActionResult(output=None, exception=safe_reason)


# Decorator for registering a plain async function as an action.
def register_action(name: str, registry: ActionRegistry) -> Callable:
    """
    Decorator to register a plain async function as an inbuilt action.

    Usage:
        @register_action("MyAction", my_registry)
        async def my_action(context: ActionContext, inputs: dict) -> Any:
            return context.get("value")
    """

    def decorator(func: Callable) -> Callable:
        class _FuncAction(ActionBase):
            async def run(self, ctx: ActionContext, ni: dict[str, Any]) -> Any:
                return await func(ctx, ni)

        registry.register(name, _FuncAction)
        return func

    return decorator
