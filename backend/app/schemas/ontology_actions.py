"""ONT-05 · 规则函数与动作绑定 DTO（C6 契约 + 配置面 + 运行时间线）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.domain.schemas import CamelModel


class Ont05Model(CamelModel):
    """严格 DTO：拒绝多余字段（禁止前端传入 role/organization 等授权依据）。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        protected_namespaces=(),
        extra="forbid",
    )


class ActionDryRunRequest(Ont05Model):
    object_code: str = Field(min_length=1, max_length=20)
    item_code: str = Field(min_length=1, max_length=64)
    action_id: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    request_id: str = Field(min_length=1, max_length=128)
    entry_point: Literal["WEB", "AGENT"] = "WEB"
    grant_handles: list[str] = Field(default_factory=list, max_length=8)
    binding_version: int | None = Field(default=None, ge=1)
    tool_version: int | None = Field(default=None, ge=1)


class ActionExecuteRequest(Ont05Model):
    object_code: str = Field(min_length=1, max_length=20)
    item_code: str = Field(min_length=1, max_length=64)
    action_id: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    request_id: str = Field(min_length=1, max_length=128)
    entry_point: Literal["WEB", "AGENT"] = "WEB"
    intent_id: str = Field(min_length=36, max_length=36)
    grant_handles: list[str] = Field(default_factory=list, max_length=8)
    binding_version: int | None = Field(default=None, ge=1)
    tool_version: int | None = Field(default=None, ge=1)


class ActionDecisionRead(Ont05Model):
    execution_id: str
    run_id: str
    intent_id: str
    preview_id: str | None = None
    decision: str
    reason_code: str | None = None
    intent_summary: dict[str, Any] = Field(default_factory=dict)
    versions: dict[str, Any] = Field(default_factory=dict)
    target_qty: float | None = None
    rule_conclusion: str | None = None
    failure_reason: str | None = None
    status: str | None = None
    expires_at: datetime | None = None
    grant_id: str | None = None
    simulation_id: str | None = None
    draft_id: None = None
    business_task_id: None = None
    # V1.4 接线消费线（W3）：P1-06 执行上下文投影
    # （executionId / stepId / attempt / organization，全部服务端派生）。
    step_id: str | None = None
    attempt: int = 0
    organization: str | None = None


class GrantCreateRequest(Ont05Model):
    preview_id: str = Field(min_length=36, max_length=36)
    request_id: str | None = Field(default=None, max_length=128)


class GrantDecisionRequest(Ont05Model):
    reason: str | None = Field(default=None, max_length=200)
    request_id: str | None = Field(default=None, max_length=128)


class GrantRead(Ont05Model):
    grant_id: str
    intent_id: str
    preview_id: str
    status: str
    operator: str
    approver: str | None = None
    expires_at: datetime
    created_time: datetime
    decided_time: datetime | None = None
    revoked_time: datetime | None = None
    revoke_reason: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    versions: dict[str, Any] = Field(default_factory=dict)


class CapabilityCreateRequest(Ont05Model):
    kind: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=64)
    version: int = Field(ge=1, le=100000)
    handler_ref: str = Field(min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=500)
    params_schema: dict[str, Any] = Field(default_factory=dict)


class CapabilityDisableRequest(Ont05Model):
    reason: str = Field(min_length=1, max_length=128)
    request_id: str | None = Field(default=None, max_length=128)


class CapabilityRead(Ont05Model):
    id: int
    kind: str
    name: str
    version: int
    handler_ref: str
    description: str | None = None
    params_schema: dict[str, Any] = Field(default_factory=dict)
    status: str
    disabled_reason: str | None = None
    available: bool = True
    created_by: str | None = None
    created_time: datetime
    updated_time: datetime | None = None


class BindingUpsertRequest(Ont05Model):
    object_code: str = Field(min_length=1, max_length=20)
    kind: str = Field(min_length=1, max_length=16)
    capability_name: str = Field(min_length=1, max_length=64)
    capability_version: int | None = Field(default=None, ge=1)
    allowed_roles: list[str] = Field(min_length=1, max_length=20)
    enabled: bool = True
    expected_revision: int = Field(ge=0)
    request_id: str | None = Field(default=None, max_length=128)


class BindingRead(Ont05Model):
    id: int
    object_code: str
    kind: str
    capability_name: str
    capability_id: int
    capability_version: int
    capability_status: str
    disabled_reason: str | None = None
    allowed_roles: list[str] = Field(default_factory=list)
    enabled: bool
    effective_available: bool
    revision: int
    updated_by: str | None = None
    updated_time: datetime


class CapabilitiesView(Ont05Model):
    capabilities: list[CapabilityRead] = Field(default_factory=list)
    bindings: list[BindingRead] = Field(default_factory=list)


class RunEventRead(Ont05Model):
    seq: int
    stage: str
    outcome: str
    reason_code: str | None = None
    versions: dict[str, Any] = Field(default_factory=dict)
    redacted_refs: dict[str, Any] = Field(default_factory=dict)
    created_time: datetime


class RunDetailRead(Ont05Model):
    run_id: str
    intent_id: str
    execution_id: str
    # V1.4 接线消费线（W3）：P1-06 执行上下文投影（服务端派生）。
    step_id: str | None = None
    attempt: int = 0
    organization: str | None = None
    status: str
    reason_code: str | None = None
    simulation_id: str | None = None
    grant_id: str | None = None
    versions: dict[str, Any] = Field(default_factory=dict)
    events: list[RunEventRead] = Field(default_factory=list)
    created_time: datetime
    updated_time: datetime
    finished_time: datetime | None = None
