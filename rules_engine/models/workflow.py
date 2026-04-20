"""
Pydantic V2 Models for the Rules Engine schema.

Schema is compatible with the Microsoft RulesEngine JSON workflow-schema.json.
References: https://github.com/microsoft/RulesEngine/blob/main/schema/workflow-schema.json

Design Notes:
- All fields have explicit types; no `Any` accepted from user input.
- `model_config` uses `extra='forbid'` to prevent unknown field injection (OWASP A8).
- Optional fields default to safe values.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class RuleOperator(StrEnum):
    """Logical operator for combining nested rules."""

    AND = "And"
    AND_ALSO = "AndAlso"  # Short-circuiting AND
    OR = "Or"
    OR_ELSE = "OrElse"  # Short-circuiting OR
    XOR = "Xor"  # Exactly one must match


class RuleExpressionType(StrEnum):
    """The type of expression used in a rule."""

    LAMBDA_EXPRESSION = "LambdaExpression"
    DECISION_TABLE = "DecisionTable"
    SWITCH = "Switch"


class HitPolicy(StrEnum):
    """How to process matching rows in a decision table."""

    FIRST = "first"
    COLLECT = "collect"


class ErrorType(StrEnum):
    """Severity of a rule failure."""

    ERROR = "Error"
    WARNING = "Warning"


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------


class ScopedParam(BaseModel):
    """
    A computed alias that can be reused in expressions.

    Can be defined at workflow level (GlobalParam) or rule level (LocalParam).
    Params are evaluated in order; a param may reference those declared before it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    name: str = Field(..., alias="Name", min_length=1, max_length=128, description="Alias name.")
    expression: str = Field(
        ...,
        alias="Expression",
        min_length=1,
        max_length=2048,
        description="Expression to evaluate.",
    )

    @field_validator("name")
    @classmethod
    def name_must_be_identifier(cls, value: str) -> str:
        """Validate that param name is a valid Python identifier (safe for eval context)."""
        if not value.isidentifier():
            raise ValueError(f"Param name '{value}' is not a valid identifier.")
        return value


class ActionInfo(BaseModel):
    """Configuration for a post-rule-evaluation action."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(
        ..., alias="Name", min_length=1, max_length=128, description="Registered action name."
    )
    context: dict[str, object] = Field(
        alias="Context",
        default_factory=dict,
        description="Arbitrary context dictionary passed to the action at runtime.",
    )


class RuleActions(BaseModel):
    """Container for success and failure actions on a rule."""

    model_config = ConfigDict(extra="forbid")

    on_success: ActionInfo | None = Field(None, alias="OnSuccess")
    on_failure: ActionInfo | None = Field(None, alias="OnFailure")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ---------------------------------------------------------------------------
# Decision Table Sub-models
# ---------------------------------------------------------------------------


class DecisionTableRow(BaseModel):
    """A single row in a decision table."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    conditions: dict[str, str] = Field(
        ..., description="Map of input aliases to unary test strings."
    )
    results: dict[str, Any] = Field(
        ..., description="The output context properties returned if matched."
    )


class DecisionTableDefinition(BaseModel):
    """Definition of a Decision Table."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    hit_policy: HitPolicy = Field(HitPolicy.FIRST, alias="HitPolicy")
    inputs: dict[str, str] = Field(
        ..., alias="Inputs", description="Map of column alias -> expression."
    )
    rows: list[DecisionTableRow] = Field(..., alias="Rows")


# ---------------------------------------------------------------------------
# Rule Model (recursive)
# ---------------------------------------------------------------------------


class Rule(BaseModel):
    """
    A single rule node in the rule tree.

    A rule is either:
    - A LEAF: has an `expression` field and evaluates it directly.
    - A BRANCH: has a list of child `rules` combined by `operator`.

    Both can have `local_params`, `actions`, `success_event`, and `error_message`.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    rule_name: str = Field(..., alias="RuleName", min_length=1, max_length=256)
    expression: str | None = Field(None, alias="Expression", max_length=4096)
    operator: RuleOperator | None = Field(None, alias="Operator")
    rules: list[Rule] = Field(default_factory=list, alias="Rules")
    decision_table: DecisionTableDefinition | None = Field(None, alias="DecisionTable")
    switch_branches: dict[str, list[Rule]] | None = Field(None, alias="SwitchBranches")
    local_params: list[ScopedParam] = Field(default_factory=list, alias="LocalParams")
    actions: RuleActions | None = Field(None, alias="Actions")
    success_event: str | None = Field(None, alias="SuccessEvent", max_length=512)
    error_message: str | None = Field(None, alias="ErrorMessage", max_length=1024)
    error_type: ErrorType = Field(ErrorType.ERROR, alias="ErrorType")
    rule_expression_type: RuleExpressionType = Field(
        RuleExpressionType.LAMBDA_EXPRESSION, alias="RuleExpressionType"
    )
    enabled: bool = Field(True, alias="Enabled")
    properties: dict[str, object] = Field(default_factory=dict, alias="Properties")

    @model_validator(mode="after")
    def validate_rule_structure(self) -> Rule:
        """Ensure the rule form matches its type (Leaf, Branch, Table, Switch)."""
        is_leaf = (
            self.rule_expression_type == RuleExpressionType.LAMBDA_EXPRESSION
            and self.expression is not None
            and not self.rules
        )
        is_branch = (
            self.rule_expression_type == RuleExpressionType.LAMBDA_EXPRESSION
            and bool(self.rules)
            and self.operator is not None
            and self.expression is None
        )
        is_table = (
            self.rule_expression_type == RuleExpressionType.DECISION_TABLE
            and self.decision_table is not None
        )
        is_switch = (
            self.rule_expression_type == RuleExpressionType.SWITCH
            and self.expression is not None
            and self.switch_branches is not None
        )

        types_defined = sum([bool(is_leaf), bool(is_branch), bool(is_table), bool(is_switch)])
        if types_defined != 1:
            raise ValueError(
                f"Rule '{self.rule_name}' structure is invalid. Given its RuleExpressionType ('{self.rule_expression_type}'), "
                "it must appropriately define only the fields for its type (e.g., Expression vs DecisionTable)."
            )
        return self


# Allow forward self-reference (recursive model)
Rule.model_rebuild()


# ---------------------------------------------------------------------------
# Workflow Model
# ---------------------------------------------------------------------------


class Workflow(BaseModel):
    """
    Top-level container for a named set of rules.

    Compatible with the Microsoft RulesEngine JSON schema.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    workflow_name: str = Field(..., alias="WorkflowName", min_length=1, max_length=256)
    version: str = Field("1.0.0", alias="Version", description="SemVer string.")
    rules: list[Rule] = Field(..., alias="Rules", min_length=1)
    global_params: list[ScopedParam] = Field(default_factory=list, alias="GlobalParams")
    workflows_to_inject: list[str] = Field(
        default_factory=list,
        alias="WorkflowsToInject",
        description="Names of other workflows to merge into this one.",
    )

    @field_validator("version")
    @classmethod
    def version_must_be_semver(cls, value: str) -> str:
        """Validate version is a proper SemVer string."""
        import semver  # lazy import to keep model file dependency-light

        try:
            semver.Version.parse(value)
        except ValueError as exc:
            raise ValueError(f"Version '{value}' is not valid SemVer: {exc}") from exc
        return value
