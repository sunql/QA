"""对象实例 / 指标 / 知识与证据定位 DTO（ONT-04 · V1.4）。

契约口径（见 ``Harness/changes/2026-12-20-v14-ont04/design.md``）：

- **不暴露** SQL 原文、凭据、数据源地址或直接存储地址（``originalPointer``
  等）；文档只给站内相对回查路径（仍需逐次鉴权）；
- **状态可区分**：无绑定 / 无权 / 无结果 / 服务不可用 / 就绪 各自独立；
- **C4 未交付 / 开关关闭**如实标注（``c4.available=false``、``semanticVersion=null``），
  不编造语义版本；C4 已交付且开关打开时，消费其语义版本 / 粒度 / 单位 /
  过滤 / 时间窗（见 ``C4Availability``）；
- 指标口径复用既有异常量规则：``OPEN_QTY ≥ 1e6`` 单独列出（``excludedRows``），
  不隐去异常也不并入合计。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.domain.controlled_query_schemas import (
    ControlledFilterRead,
    ControlledGrainRead,
    ControlledInstanceKeyContract,
    ControlledMetricRead,
    ControlledSourceRead,
    ControlledTimeWindowRead,
)
from app.domain.schemas import CamelModel

#: 实例列表状态。
INSTANCE_STATE_READY = "READY"
INSTANCE_STATE_EMPTY = "EMPTY"
INSTANCE_STATE_NO_BINDING = "NO_BINDING"
INSTANCE_STATE_FORBIDDEN = "FORBIDDEN"
INSTANCE_STATE_UNAVAILABLE = "UNAVAILABLE"

#: 指标解释状态。
METRIC_STATE_READY = "READY"
METRIC_STATE_UNAVAILABLE = "UNAVAILABLE"

#: 知识面板状态。
KNOWLEDGE_STATE_READY = "READY"
KNOWLEDGE_STATE_EMPTY = "EMPTY"
KNOWLEDGE_STATE_UNAVAILABLE = "UNAVAILABLE"

#: 依据状态（互不混同）。
BASIS_VERIFIED = "VERIFIED"
BASIS_EXPIRED = "EXPIRED"
BASIS_NOT_YET_EFFECTIVE = "NOT_YET_EFFECTIVE"
BASIS_CONFLICT = "CONFLICT"
BASIS_MISSING = "MISSING_BASIS"
BASIS_DEGRADED = "UNAVAILABLE"

#: 证据回查状态。
EVIDENCE_RESOLVED = "resolved"
EVIDENCE_NO_VERSION = "no_version"
EVIDENCE_UNKNOWN_VERSION = "unknown_version"


class InstanceUnitBucket(CamelModel):
    """按计量单位的汇总桶（``UNIT_GROUPING``：不同单位不直接加总 ⇒ 分桶汇报）。"""

    unit: str | None = None
    open_lines: int = 0
    open_qty: float | None = None
    overdue_lines: int = 0
    overdue_qty: float | None = None
    normal_open_lines: int = 0
    normal_open_qty: float | None = None
    missing_date_lines: int = 0
    excluded_rows: int = 0


class InstanceSummary(CamelModel):
    """受控实例 / 指标汇总（分普通未交与逾期；异常行单列计数）。

    **单位口径**：``unit`` 是本次唯一贡献数量的单位；``mixed_units=true`` 表示
    多个单位各自有量 ⇒ **不给跨单位合计数量**（``open_qty`` 等为 ``null``），
    分单位明细见 ``by_unit``。
    """

    open_lines: int = 0
    open_qty: float | None = None
    normal_open_lines: int = 0
    normal_open_qty: float | None = None
    overdue_lines: int = 0
    overdue_qty: float | None = None
    missing_date_lines: int = 0
    excluded_rows: int = 0
    unit: str | None = None
    mixed_units: bool = False
    by_unit: list[InstanceUnitBucket] = Field(default_factory=list)


class InstanceRow(CamelModel):
    """实例行（行键含组织；分页 stable）。"""

    row_key: str
    org_code: str | None = None
    po_no: str | None = None
    po_line: str | None = None
    material_code: str | None = None
    material_desc: str | None = None
    supplier_code: str | None = None
    supplier_name: str | None = None
    # 计量单位（``UNIT_GROUPING``：数量必须能被读成「多少件 / 多少吨」）。
    unit: str | None = None
    ordered_qty: float | None = None
    received_qty: float | None = None
    open_qty: float | None = None
    expected_date: str | None = None
    overdue_days: int | None = None
    is_overdue: bool = False
    date_missing: bool = False
    line_status: str | None = None
    amount: float | None = None
    supplier_href: str | None = None


class ExcludedRowRead(CamelModel):
    """异常行（OPEN_QTY ≥ 1e6）：单列，不并入统计合计。"""

    row_key: str
    org_code: str | None = None
    po_no: str | None = None
    po_line: str | None = None
    ordered_qty: float | None = None
    open_qty: float | None = None
    reason: str = "OPEN_QTY_SANITY_MAX"


class InstanceFilterState(CamelModel):
    """过滤 / 恢复位置（前端返回时还原同一视图）。"""

    org_codes: list[str] = []
    supplier_keys: list[str] = []
    material_keys: list[str] = []
    date_from: str | None = None
    date_to: str | None = None
    months_back: int = 12
    min_overdue_days: int | None = None
    overdue_only: bool = False


class InstanceResumePosition(CamelModel):
    """分页恢复位置（当前页 + 下一页偏移）。"""

    offset: int = 0
    limit: int = 20
    next_offset: int | None = None
    total: int = 0


class InstanceListRead(CamelModel):
    """对象实例列表响应（状态可区分；无权时不返回任何行/合计）。"""

    code: str
    state: str
    reason: str | None = None
    detail: str | None = None
    total: int | None = None
    offset: int = 0
    limit: int = 20
    rows: list[InstanceRow] = []
    summary: InstanceSummary | None = None
    excluded_rows: list[ExcludedRowRead] = []
    filters: InstanceFilterState | None = None
    resume: InstanceResumePosition | None = None
    warnings: list[str] = []
    #: 统一语义查询服务（INT-01）的版本回溯字段；旧路径保持默认 None（加性扩展）。
    semantic_version: str | None = None
    semantic_release_id: int | None = None
    query_hash: str | None = None


class MetricDefinitionRead(CamelModel):
    """挂载到对象上的业务指标（KPI 目录口径）。"""

    id: int
    kpi_code: str
    kpi_name: str
    business_definition: str | None = None
    formula: str | None = None
    numerator: str | None = None
    denominator: str | None = None
    grain: str | None = None
    unit: str | None = None
    data_source: str | None = None
    status: str | None = None
    owner: str | None = None


class C4Availability(CamelModel):
    """P1-04 C4 受控查询的可用性 + 已消费的语义层（未交付时如实标记，不伪造版本）。

    ⚠️ **加性扩展**：C4 未交付 / 开关关闭时，除新增字段保持默认值外，
    ``available=False`` / ``reason="C4_NOT_DELIVERED"`` 与接线前逐字一致。

    新增字段承载**已消费到的 C4 计划**：语义版本标识、单位、粒度、受控过滤、
    时间窗、生效组织、脱敏列、来源与 ``queryHash``。DTO 直接复用
    ``app.domain.controlled_query_schemas`` 的 C4 类型（**不建第二份契约**）。
    """

    available: bool = False
    provider: str = "P1-04"
    reason: str | None = "C4_NOT_DELIVERED"
    required_contract: list[str] = []
    # —— 以下为「C4 已交付且被消费」时填充的语义层 ——
    contract_version: str | None = None
    semantic_release_id: int | None = None
    semantic_manifest_hash: str | None = None
    semantic_schema_version: str | None = None
    semantic_release_domain: str | None = None
    semantic_release_status: str | None = None
    semantic_base_release_id: int | None = None
    source: ControlledSourceRead | None = None
    grain: ControlledGrainRead | None = None
    unit: str | None = None
    metrics: list[ControlledMetricRead] = []
    filters: list[ControlledFilterRead] = []
    time_window: ControlledTimeWindowRead | None = None
    effective_org_codes: list[str] | None = None
    masked_properties: list[str] = []
    query_hash: str | None = None
    instance_key_contract: ControlledInstanceKeyContract | None = None
    #: legacy 过滤中**无法用 C4 语义表达**的部分（如逾期口径 / 明细码）。
    #: 如实登记，不静默丢弃。
    unmapped_legacy_filters: list[str] = []


class MetricTimeWindow(CamelModel):
    """查询时间口径（固定时钟可注入，生产取服务端日期）。"""

    today: str
    date_from: str | None = None
    date_to: str | None = None
    months_back: int = 12


class MetricExplanationRead(CamelModel):
    """指标解释（消费 C4 结果；C4 未交付时以 legacy 只读口径给出并明示）。"""

    code: str
    metric_code: str
    state: str
    metric: MetricDefinitionRead | None = None
    c4: C4Availability
    source: str
    semantic_version: str | None = None
    filters: InstanceFilterState | None = None
    time: MetricTimeWindow | None = None
    summary: InstanceSummary | None = None
    excluded_rows: list[ExcludedRowRead] = []
    drilldown_path: str | None = None
    reason: str | None = None
    warnings: list[str] = []


class KnowledgeRelationRead(CamelModel):
    """有效制度关联（授权后的对象关联；候选不在此列）。"""

    relation_id: int
    document_key: str
    document_name: str | None = None
    version_id: int | None = None
    version_label: str | None = None
    effective_at: str | None = None
    entity_type: str
    entity_key: str
    relation_type: str
    applies_to: list[str] = []
    basis_status: str
    basis_reason: str | None = None
    policy_version: str | None = None

    #: 可由授权入口继续回查证据（相对路径，服务端仍逐次鉴权）。
    evidence_path: str | None = None


class KnowledgeCandidateRead(CamelModel):
    """待复核 / 已拒候选（不参与正式判断；提供审核跳转）。"""

    candidate_id: int
    document_key: str
    document_name: str | None = None
    entity_type: str
    entity_key: str
    relation_type: str
    confidence: float
    status: str
    reason: str | None = None
    review_href: str
    blocks_formal: bool = False


class KnowledgeFactRead(CamelModel):
    """仍可核实的对象事实（检索不可用时仍可显示；不含条款正文）。"""

    kind: str
    label: str
    value: str | None = None


class KnowledgePanelRead(CamelModel):
    """工作台知识面板（正式依据 / 候选 / 仍可核实事实）。"""

    code: str
    state: str
    degraded: bool = False
    basis_state: str = BASIS_VERIFIED
    warnings: list[str] = []
    verifiable_facts: list[KnowledgeFactRead] = []
    formal: list[KnowledgeRelationRead] = []
    candidates: list[KnowledgeCandidateRead] = []
    conflicts: list[str] = []
    coverage_note: str = ""
    #: 本次面板实际读取的业务时点（V1.5.2 INT-01；UTC 带时区；关联有效期判定用）。
    validity_at: datetime | None = None


class EvidenceLocatorRead(CamelModel):
    """脱敏后的定位符（PDF 页框 / Excel 页签范围 / 图片锚点）。"""

    kind: str | None = None
    page: int | None = None
    bbox: list[float] | None = None
    coord_system: str | None = None
    section_name: str | None = None
    paragraph_no: int | None = None
    sheet: str | None = None
    cell_range: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    col_start: int | None = None
    col_end: int | None = None
    image_sha256: str | None = None
    image_ordinal: int | None = None
    block_ids: list[str] = []
    graphics: list[dict] = []


class WorkbenchEvidenceRead(CamelModel):
    """工作台证据回查目标（**不含**直接存储地址与原文正文）。"""

    evidence_id: int
    object_code: str
    source_type: str
    status: str
    reason: str
    document_key: str | None = None
    version_id: int | None = None
    segment_id: str | None = None
    locator: EvidenceLocatorRead | None = None
    content_hash: str | None = None
    excerpt: str | None = None
    source_path: str | None = None
    preview_path: str | None = None
    requires_recheck: bool = True
