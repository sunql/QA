"""对象实例 / 指标 / 知识与证据定位 DTO（ONT-04 · V1.4）。

契约口径（见 ``Harness/changes/2026-12-20-v14-ont04/design.md``）：

- **不暴露** SQL 原文、凭据、数据源地址或直接存储地址（``originalPointer``
  等）；文档只给站内相对回查路径（仍需逐次鉴权）；
- **状态可区分**：无绑定 / 无权 / 无结果 / 服务不可用 / 就绪 各自独立；
- **C4 未交付**如实标注（``c4.available=false``、``semanticVersion=null``），
  不编造语义版本；
- 指标口径复用既有异常量规则：``OPEN_QTY ≥ 1e6`` 单独列出（``excludedRows``），
  不隐去异常也不并入合计。
"""

from __future__ import annotations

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


class InstanceSummary(CamelModel):
    """受控实例 / 指标汇总（分普通未交与逾期；异常行单列计数）。"""

    open_lines: int = 0
    open_qty: float | None = None
    normal_open_lines: int = 0
    normal_open_qty: float | None = None
    overdue_lines: int = 0
    overdue_qty: float | None = None
    missing_date_lines: int = 0
    excluded_rows: int = 0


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
    """P1-04 C4 受控查询的可用性（未交付时如实标记，不伪造版本）。"""

    available: bool = False
    provider: str = "P1-04"
    reason: str | None = "C4_NOT_DELIVERED"
    required_contract: list[str] = []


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
