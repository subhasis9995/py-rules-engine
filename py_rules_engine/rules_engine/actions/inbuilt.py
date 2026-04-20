"""
Built-in action implementations for PyRulesEngine.

OutputExpression:
    Evaluates an arbitrary expression from `context["Expression"]`
    and returns the result as the action output. Useful for computing
    derived values (e.g., discounted price) when a rule passes.

EvaluateRule:
    Chains to another rule by name within a workflow. Supports
    input filtering and providing additional computed inputs.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import jmespath

from rules_engine.actions.base import ActionBase, ActionContext
from rules_engine.exceptions import ExpressionEvaluationError

if TYPE_CHECKING:
    from rules_engine.core.engine import RulesEngine

logger = logging.getLogger(__name__)


class OutputExpressionAction(ActionBase):
    """
    Evaluate a single expression and return its value.

    Context keys:
        - Expression (str, required): The expression string to evaluate.

    Example JSON:
        "Actions": {
            "OnSuccess": {
                "Name": "OutputExpression",
                "Context": { "Expression": "input1.total_billed * 0.9" }
            }
        }
    """

    def __init__(self, evaluator: Any) -> None:
        self._evaluator = evaluator

    async def run(self, context: ActionContext, named_inputs: dict[str, Any]) -> Any:
        """Evaluate the expression and return the computed value."""
        expression = context.get("Expression", expected_type=str)
        if not expression:
            raise ValueError(
                "OutputExpression action requires a non-empty 'Expression' in context."
            )

        try:
            result = self._evaluator.evaluate(expression, named_inputs)
            logger.debug("OutputExpression evaluated to: %r", result)
            return result
        except ExpressionEvaluationError:
            raise


class EvaluateRuleAction(ActionBase):
    """
    Chain evaluation to another named rule within the same or different workflow.

    Context keys:
        - workflowName (str, required):   The workflow containing the target rule.
        - ruleName     (str, required):   The rule to evaluate.
        - inputFilter  (list[str], opt):  Only pass these input names to the chained rule.
        - additionalInputs (list[dict]):  Extra computed inputs to inject.

    Example JSON:
        "OnFailure": {
            "Name": "EvaluateRule",
            "Context": {
                "workflowName": "Discounts",
                "ruleName": "GiveDiscount10Percent",
                "inputFilter": ["basicInfo"],
                "additionalInputs": [{"Name": "discount", "Expression": "input1.price * 0.1"}]
            }
        }
    """

    def __init__(self, engine: RulesEngine, evaluator: Any) -> None:
        self._engine = engine
        self._evaluator = evaluator

    async def run(self, context: ActionContext, named_inputs: dict[str, Any]) -> Any:
        """Chain to another rule and return its result tree."""
        # Support both casing for backward/schema compatibility
        workflow_name = context.get("WorkflowName") or context.get("workflowName")
        rule_name = context.get("RuleName") or context.get("ruleName")

        if not workflow_name or not rule_name:
            raise ValueError("EvaluateRule requires 'WorkflowName' and 'RuleName' in context.")

        # Build the chained inputs namespace
        chained_inputs = self._build_chained_inputs(context, named_inputs)

        logger.debug(
            "EvaluateRule chaining to '%s' / '%s' with %d inputs.",
            workflow_name,
            rule_name,
            len(chained_inputs),
        )

        chain_depth = context.get("_chain_depth", expected_type=int, default=1)

        result = await self._engine.execute_rule_async(
            workflow_name=workflow_name,
            rule_name=rule_name,
            named_inputs=chained_inputs,
            chain_depth=chain_depth + 1,
        )
        return result

    def _build_chained_inputs(
        self,
        context: ActionContext,
        named_inputs: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Compose inputs for the chained rule from filter + additional inputs.
        """
        input_filter: list[str] | None = context.get("InputFilter") or context.get("inputFilter")
        additional_inputs_raw: list[dict[str, str]] = (
            context.get("AdditionalInputs") or context.get("additionalInputs") or []
        )

        if input_filter is not None:
            chained = {k: v for k, v in named_inputs.items() if k in input_filter}
        else:
            chained = dict(named_inputs)

        # Evaluate and inject additional inputs
        for raw in additional_inputs_raw:
            extra_name = raw.get("Name", "")
            extra_expr = raw.get("Expression", "")
            if extra_name and extra_expr:
                try:
                    value = self._evaluator.evaluate(extra_expr, named_inputs)
                    chained[extra_name] = value
                except ExpressionEvaluationError as exc:
                    logger.warning(
                        "EvaluateRule: failed to compute additionalInput '%s': %s",
                        extra_name,
                        exc.message,
                    )

        return chained


class TransformDataAction(ActionBase):
    """
    Transform dict/JSON data using JMESPath.

    Context keys:
        - Query (str, required): The JMESPath query.
    """

    async def run(self, context: ActionContext, named_inputs: dict[str, Any]) -> Any:
        query = context.get("Query", expected_type=str)
        if not query:
            raise ValueError("TransformDataAction requires a 'Query'.")

        try:
            result = jmespath.search(query, named_inputs)
            logger.debug("TransformDataAction query evaluated: %s", query)
            return result
        except Exception as exc:
            raise ValueError(f"TransformData error: {exc}") from exc


class ExecuteWorkflowAction(ActionBase):
    """
    Execute another full workflow and return its results.

    Context keys:
        - workflowName (str, required)
        - version (str, optional)
    """

    def __init__(self, engine: RulesEngine, evaluator: Any) -> None:
        self._engine = engine
        self._evaluator = evaluator

    async def run(self, context: ActionContext, named_inputs: dict[str, Any]) -> Any:
        workflow_name = context.get("WorkflowName") or context.get("workflowName")
        version = context.get("Version") or context.get("version")

        if not workflow_name:
            raise ValueError("ExecuteWorkflowAction requires 'WorkflowName'.")

        # Allow optional input mapping similar to EvaluateRule
        inputs_ctx = context.get("Inputs", expected_type=dict)
        if inputs_ctx:
            # Simple mapping for now: {target_key: input_expression}
            mapped_inputs = {}
            for target_key, expr in inputs_ctx.items():
                try:
                    mapped_inputs[target_key] = self._evaluator.evaluate(expr, named_inputs)
                except Exception:
                    mapped_inputs[target_key] = None
            exec_inputs = mapped_inputs
        else:
            exec_inputs = named_inputs

        logger.debug("ExecuteWorkflowAction chaining to workflow '%s'", workflow_name)

        chain_depth = context.get("_chain_depth", expected_type=int, default=1)

        results = await self._engine.execute_all_rules_async(
            workflow_name=workflow_name,
            named_inputs=exec_inputs,
            version=version,
            chain_depth=chain_depth + 1,
        )
        # Convert RuleResults to simple dicts for the action output
        output_results = []
        for r in results:
            d = r.model_dump(by_alias=True)
            # Flatten RuleName for easier accessibility in chaining/tests
            d["RuleName"] = r.rule_name
            output_results.append(d)
        return output_results
