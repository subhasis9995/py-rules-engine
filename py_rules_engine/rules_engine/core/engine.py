"""
The core Rules Engine orchestration component.

RulesEngine is the main entry point.
- Holds references to the storage manager, evaluator, and action registry.
- Executes workflows by name, resolving rules and parameters.
- All execution is async-first for compatibility with FastAPI / event loops.

Short-Circuiting Strategy:
- `AndAlso` / `And` with short-circuit: stops on first failure.
- `OrElse`  / `Or`  with short-circuit: stops on first success.
- `Xor`: exactly-one match required; does NOT short-circuit.

Action Execution:
- Actions run AFTER the full rule tree is evaluated (post-execution model).
- This guarantees consistent state for any action that reads results.

OWASP:
- A4 (Insecure Direct Object References): Workflow name is validated against
  the storage layer before execution; no raw user input enters eval context.
- A9 (Insufficient Logging): Every workflow execution is correlated with a
  trace ID for auditing.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from rules_engine.actions.base import (
    ActionContext,
    ActionRegistry,
    execute_action_safely,
)
from rules_engine.actions.inbuilt import (
    EvaluateRuleAction,
    ExecuteWorkflowAction,
    OutputExpressionAction,
    TransformDataAction,
)
from rules_engine.core.context import ContextManager
from rules_engine.core.evaluator import RuleExpressionEvaluator
from rules_engine.exceptions import (
    ExpressionEvaluationError,
    WorkflowNotFoundError,
)
from rules_engine.models.results import ActionResult, RuleResult
from rules_engine.models.workflow import HitPolicy, Rule, RuleExpressionType, RuleOperator, Workflow
from rules_engine.storage.manager import StorageManager

logger = logging.getLogger(__name__)


class RulesEngine:
    """
    Orchestrates loading workflows and evaluating rule trees.

    Usage:
        engine = RulesEngine(storage_manager=manager)
        results = await engine.execute_all_rules_async("Discount", inputs={"input1": data})
    """

    def __init__(
        self,
        storage_manager: StorageManager,
        evaluator: RuleExpressionEvaluator | None = None,
        action_registry: ActionRegistry | None = None,
    ) -> None:
        """
        Initialize the RulesEngine.

        Args:
            storage_manager: Provides workflow loading and caching.
            evaluator:       Custom evaluator; defaults to RuleExpressionEvaluator.
            action_registry: Custom registry; built-in actions are auto-registered.
        """
        self._storage = storage_manager
        self._evaluator = evaluator or RuleExpressionEvaluator()
        self._registry = action_registry or ActionRegistry()
        self._register_inbuilt_actions()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def execute_all_rules_async(
        self,
        workflow_name: str,
        named_inputs: dict[str, Any],
        version: str | None = None,
        chain_depth: int = 1,
    ) -> list[RuleResult]:
        """
        Execute ALL top-level rules in a workflow against the given inputs.

        Args:
            workflow_name: The workflow to execute (loaded from storage).
            named_inputs:  Dict of input_name -> value for use in expressions.
            version:       Optional SemVer string to target a specific workflow version.

        Returns:
            List of RuleResult, one per top-level rule (including skipped ones).

        Raises:
            WorkflowNotFoundError: If the workflow is not found in storage.
        """
        trace_id = str(uuid.uuid4())[:8]
        logger.info(
            "[%s] execute_all_rules: workflow='%s' version=%s inputs=%s depth=%d",
            trace_id,
            workflow_name,
            version or "latest",
            list(named_inputs.keys()),
            chain_depth,
        )

        from rules_engine.config import settings

        if chain_depth > settings.max_nesting_depth:
            raise ValueError(
                f"Workflow chain depth exceeded maximum allowed ({settings.max_nesting_depth}) at '{workflow_name}'."
            )

        workflow = self._load_workflow(workflow_name, version)
        context = self._build_context(workflow, named_inputs)

        results: list[RuleResult] = []
        for rule in workflow.rules:
            if not rule.enabled:
                logger.debug("[%s] Skipping disabled rule: '%s'", trace_id, rule.rule_name)
                results.append(self._make_skipped_result(rule))
                continue

            rule_namespace = context.build_local_namespace(rule.local_params)
            result = self._evaluate_rule(rule, rule_namespace, trace_id)
            results.append(result)

        # Execute post-evaluation actions
        results = await self._execute_actions_for_results(results, context, trace_id, chain_depth)
        return results

    async def execute_rule_async(
        self,
        workflow_name: str,
        rule_name: str,
        named_inputs: dict[str, Any],
        version: str | None = None,
        chain_depth: int = 1,
    ) -> RuleResult:
        """
        Execute a single named rule from a workflow.

        Used by EvaluateRuleAction for chaining.

        Args:
            workflow_name: The workflow containing the target rule.
            rule_name:     The specific rule to execute.
            named_inputs:  Inputs for the rule evaluation context.
            version:       Optional version targeting.

        Returns:
            The RuleResult for the targeted rule.

        Raises:
            WorkflowNotFoundError: If workflow not found.
            ValueError: If the rule_name does not exist in the workflow.
        """
        from rules_engine.config import settings

        if chain_depth > settings.max_nesting_depth:
            raise ValueError(
                f"Workflow chain depth exceeded maximum allowed ({settings.max_nesting_depth}) at rule '{rule_name}'."
            )

        workflow = self._load_workflow(workflow_name, version)
        rule = self._find_rule_by_name(workflow, rule_name)
        context = self._build_context(workflow, named_inputs)
        rule_namespace = context.build_local_namespace(rule.local_params)
        result = self._evaluate_rule(rule, rule_namespace, "chain")
        results = await self._execute_actions_for_results([result], context, "chain", chain_depth)
        return results[0]

    # ------------------------------------------------------------------
    # Workflow Loading
    # ------------------------------------------------------------------

    def _load_workflow(self, workflow_name: str, version: str | None) -> Workflow:
        """Load a workflow from the storage manager."""
        workflow = self._storage.get_workflow(workflow_name, version=version)
        if workflow is None:
            raise WorkflowNotFoundError(workflow_name)
        return workflow

    def _build_context(self, workflow: Workflow, named_inputs: dict[str, Any]) -> ContextManager:
        """Build and initialize the ContextManager for this workflow execution."""
        context = ContextManager(self._evaluator)
        context.register_inputs(named_inputs)
        context.resolve_global_params(workflow.global_params)
        return context

    @staticmethod
    def _find_rule_by_name(workflow: Workflow, rule_name: str) -> Rule:
        """Search for an enabled rule by name in the top-level rules list."""
        for rule in workflow.rules:
            if rule.rule_name == rule_name and rule.enabled:
                return rule
        raise ValueError(
            f"Rule '{rule_name}' not found or is disabled in workflow '{workflow.workflow_name}'."
        )

    # ------------------------------------------------------------------
    # Rule Evaluation (Recursive)
    # ------------------------------------------------------------------

    def _evaluate_rule(
        self,
        rule: Rule,
        namespace: dict[str, Any],
        trace_id: str,
        tree_depth: int = 1,
    ) -> RuleResult:
        """
        Evaluate a single rule node (leaf, branch, table, switch) against the namespace.

        This is the core recursive function.
        """
        start = time.perf_counter()

        from rules_engine.config import settings

        if tree_depth > settings.max_nesting_depth:
            logger.warning("[%s] Max rule nesting depth exceeded at '%s'", trace_id, rule.rule_name)
            return RuleResult(
                rule=rule,
                is_success=False,
                exception_message=f"Max rule nesting depth ({settings.max_nesting_depth}) exceeded.",
                warnings=[f"Depth limit reached at rule '{rule.rule_name}'."],
            )

        if rule.rule_expression_type == RuleExpressionType.LAMBDA_EXPRESSION:
            if rule.expression is not None:
                # LEAF RULE: evaluate expression directly
                result = self._evaluate_leaf(rule, namespace, trace_id)
            else:
                # BRANCH RULE: evaluate children with operator
                result = self._evaluate_branch(rule, namespace, trace_id, tree_depth)
        elif rule.rule_expression_type == RuleExpressionType.DECISION_TABLE:
            result = self._evaluate_decision_table(rule, namespace, trace_id)
        elif rule.rule_expression_type == RuleExpressionType.SWITCH:
            result = self._evaluate_switch(rule, namespace, trace_id)
        else:
            result = RuleResult(
                rule=rule,
                is_success=False,
                exception_message=f"Unknown rule type: {rule.rule_expression_type}",
            )

        duration_ms = (time.perf_counter() - start) * 1000
        # Rebuild result with timing info (Pydantic models are frozen)
        return result.model_copy(update={"duration_ms": duration_ms})

    def _evaluate_leaf(
        self,
        rule: Rule,
        namespace: dict[str, Any],
        trace_id: str,
    ) -> RuleResult:
        """Evaluate a leaf rule (has an expression string)."""
        snapshot = {k: v for k, v in namespace.items() if not callable(v)}
        try:
            is_success = self._evaluator.evaluate_as_bool(rule.expression, namespace)  # type: ignore
            logger.debug("[%s] Leaf '%s' = %s", trace_id, rule.rule_name, is_success)
            return RuleResult(
                rule=rule,
                is_success=is_success,
                inputs_snapshot=snapshot,
            )
        except ExpressionEvaluationError as exc:
            logger.warning("[%s] Leaf '%s' raised: %s", trace_id, rule.rule_name, exc.message)
            error_msg = rule.error_message or exc.message
            return RuleResult(
                rule=rule,
                is_success=False,
                exception_message=error_msg,
                inputs_snapshot=snapshot,
            )

    def _evaluate_branch(
        self,
        rule: Rule,
        namespace: dict[str, Any],
        trace_id: str,
        tree_depth: int,
    ) -> RuleResult:
        """Evaluate a branch rule using its operator and child rules."""
        operator = rule.operator
        child_results: list[RuleResult] = []

        for child_rule in rule.rules:
            if not child_rule.enabled:
                child_results.append(self._make_skipped_result(child_rule))
                continue

            # Inherit parent namespace, resolve child local params on top
            child_namespace = dict(namespace)
            for param in child_rule.local_params:
                try:
                    value = self._evaluator.evaluate(param.expression, child_namespace)
                    child_namespace[param.name] = value
                except ExpressionEvaluationError:
                    pass  # Param resolution failure handled in context

            child_result = self._evaluate_rule(
                child_rule, child_namespace, trace_id, tree_depth + 1
            )
            child_results.append(child_result)

            # Short-circuit evaluation
            if should_short_circuit(operator, child_result.is_success):
                remaining = [
                    self._make_skipped_result(r)
                    for r in rule.rules[len(child_results) :]
                    if r.enabled
                ]
                child_results.extend(remaining)
                break

        is_success = compute_branch_result(operator, child_results)
        return RuleResult(
            rule=rule,
            is_success=is_success,
            child_results=child_results,
        )

    def _evaluate_decision_table(
        self,
        rule: Rule,
        namespace: dict[str, Any],
        trace_id: str,
    ) -> RuleResult:
        """Evaluate a decision table row by row with unary tests."""
        table_def = rule.decision_table
        if not table_def:
            return RuleResult(
                rule=rule, is_success=False, exception_message="DecisionTable missing mapping."
            )

        snapshot = {k: v for k, v in namespace.items() if not callable(v)}
        eval_inputs: dict[str, Any] = {}
        try:
            for alias, expr in table_def.inputs.items():
                eval_inputs[alias] = self._evaluator.evaluate(expr, namespace)
        except ExpressionEvaluationError as exc:
            return RuleResult(
                rule=rule,
                is_success=False,
                exception_message=f"DT Input error: {exc.message}",
                inputs_snapshot=snapshot,
            )

        collected_results = []
        is_success = False

        for row in table_def.rows:
            row_match = True
            for alias, unary_test in row.conditions.items():
                if not unary_test.strip():
                    continue

                if alias not in eval_inputs:
                    row_match = False
                    break

                val = eval_inputs[alias]
                temp_namespace = dict(namespace)
                temp_namespace["__cell_val"] = val

                test_str = unary_test.strip()
                if test_str.startswith((">", "<", "=", "!", "in ")):
                    expr_to_eval = f"__cell_val {test_str}"
                else:
                    expr_to_eval = f"__cell_val == {test_str}"

                try:
                    if not self._evaluator.evaluate_as_bool(expr_to_eval, temp_namespace):  # type: ignore
                        row_match = False
                        break
                except ExpressionEvaluationError:
                    row_match = False
                    break

            if row_match:
                is_success = True
                collected_results.append(row.results)
                if table_def.hit_policy == HitPolicy.FIRST:
                    break

        if not is_success:
            return RuleResult(rule=rule, is_success=False, inputs_snapshot=snapshot)

        output_payload = (
            collected_results if table_def.hit_policy == HitPolicy.COLLECT else collected_results[0]
        )
        action_result = ActionResult(output=output_payload)

        return RuleResult(
            rule=rule, is_success=True, action_result=action_result, inputs_snapshot=snapshot
        )

    def _evaluate_switch(
        self,
        rule: Rule,
        namespace: dict[str, Any],
        trace_id: str,
    ) -> RuleResult:
        """Evaluate a switch node and route execution to matched branch."""
        if not rule.expression or not rule.switch_branches:
            return RuleResult(
                rule=rule, is_success=False, exception_message="Switch missing expression/branches."
            )

        snapshot = {k: v for k, v in namespace.items() if not callable(v)}

        try:
            switch_val = self._evaluator.evaluate(rule.expression, namespace)
            switch_key = str(switch_val)
        except ExpressionEvaluationError as exc:
            return RuleResult(
                rule=rule,
                is_success=False,
                exception_message=f"Switch eval error: {exc.message}",
                inputs_snapshot=snapshot,
            )

        branches = rule.switch_branches.get(switch_key, rule.switch_branches.get("default", []))
        if not branches:
            return RuleResult(
                rule=rule,
                is_success=False,
                exception_message=f"No matching branch for '{switch_key}'.",
                inputs_snapshot=snapshot,
            )

        child_results: list[RuleResult] = []
        for child_rule in branches:
            if not child_rule.enabled:
                child_results.append(self._make_skipped_result(child_rule))
                continue
            child_namespace = dict(namespace)
            for param in child_rule.local_params:
                try:
                    value = self._evaluator.evaluate(param.expression, child_namespace)
                    child_namespace[param.name] = value
                except ExpressionEvaluationError:
                    pass

            child_result = self._evaluate_rule(child_rule, child_namespace, trace_id)
            child_results.append(child_result)

        is_success = all(r.is_success for r in child_results if not r.was_skipped)
        return RuleResult(
            rule=rule, is_success=is_success, child_results=child_results, inputs_snapshot=snapshot
        )

    # ------------------------------------------------------------------
    # Action Execution (Post-Evaluation)
    # ------------------------------------------------------------------

    async def _execute_actions_for_results(
        self,
        results: list[RuleResult],
        context: ContextManager,
        trace_id: str,
        chain_depth: int = 1,
    ) -> list[RuleResult]:
        """Execute actions for all results sequentially including child results (recursive)."""
        updated: list[RuleResult] = []
        for result in results:
            # Recursively process children first
            new_child_results = []
            if result.child_results:
                new_child_results = await self._execute_actions_for_results(
                    result.child_results, context, trace_id, chain_depth
                )

            current_result = result.model_copy(update={"child_results": new_child_results})

            # Execute own action
            updated_result = await self._maybe_execute_action(
                current_result, context, trace_id, chain_depth
            )
            updated.append(updated_result)
        return updated

    async def _maybe_execute_action(
        self,
        result: RuleResult,
        context: ContextManager,
        trace_id: str,
        chain_depth: int = 1,
    ) -> RuleResult:
        """Trigger the appropriate action (OnSuccess or OnFailure) for a result."""
        rule_actions = result.rule.actions
        if rule_actions is None:
            return result

        action_info = rule_actions.on_success if result.is_success else rule_actions.on_failure
        if action_info is None:
            return result

        # Rebuild the specific local namespace for this rule
        namespace = context.build_local_namespace(result.rule.local_params)

        try:
            action_instance = self._registry.get(action_info.name)

            action_context_data = dict(action_info.context) if action_info.context else {}
            action_context_data["_chain_depth"] = chain_depth
            action_ctx = ActionContext(action_context_data)

            action_result = await execute_action_safely(
                action_instance, action_info.name, action_ctx, namespace
            )
            logger.info("[%s] Action '%s' executed.", trace_id, action_info.name)
        except Exception as exc:
            action_result = ActionResult(output=None, exception=type(exc).__name__)

        return result.model_copy(update={"action_result": action_result})

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _register_inbuilt_actions(self) -> None:
        """Register built-in actions."""
        evaluator = self._evaluator
        engine = self

        self._registry.register(
            "OutputExpression",
            lambda: OutputExpressionAction(evaluator),
        )
        self._registry.register(
            "EvaluateRule",
            lambda: EvaluateRuleAction(engine, evaluator),
        )
        self._registry.register(
            "TransformData",
            lambda: TransformDataAction(),
        )
        self._registry.register(
            "ExecuteWorkflow",
            lambda: ExecuteWorkflowAction(engine, evaluator),
        )

    @staticmethod
    def _make_skipped_result(rule: Rule) -> RuleResult:
        """Create a skipped RuleResult for disabled or short-circuited rules."""
        return RuleResult(rule=rule, is_success=False, was_skipped=True)


# ------------------------------------------------------------------
# Pure functions for operator logic (testable in isolation)
# ------------------------------------------------------------------


def should_short_circuit(operator: RuleOperator | None, child_success: bool) -> bool:
    """
    Determine if evaluation should stop after this child result.

    Short-circuits:
    - AND / AndAlso: stop on FIRST failure.
    - OR / OrElse:   stop on FIRST success.
    """
    if operator in (RuleOperator.AND, RuleOperator.AND_ALSO):
        return not child_success  # stop if child failed
    if operator in (RuleOperator.OR, RuleOperator.OR_ELSE):
        return child_success  # stop if child succeeded
    return False  # XOR (RuleOperator.XOR) and unknown: never short-circuit


def compute_branch_result(
    operator: RuleOperator | None,
    child_results: list[RuleResult],
) -> bool:
    """
    Compute the branch result from child results and the operator.
    """
    actual = [r for r in child_results if not r.was_skipped]
    if not actual:
        return False

    successes = sum(1 for r in actual if r.is_success)

    if operator in (RuleOperator.AND, RuleOperator.AND_ALSO):
        return successes == len(actual)
    if operator in (RuleOperator.OR, RuleOperator.OR_ELSE):
        return successes > 0
    if operator == RuleOperator.XOR:
        return successes == 1
    # Default (unknown operator): require all to pass
    return successes == len(actual)
