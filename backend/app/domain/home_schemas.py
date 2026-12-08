"""默认首页响应 DTO（批 6 T4）。

字段形状 SSOT：``docs/superpowers/specs/2026-12-07-home-dashboard-design.md``
§2.1 的 JSON 示例，逐字段照抄；内部字段名 snake_case（与本仓 ORM / Pydantic
约定一致），经 ``CamelModel`` 的别名生成器输出 camelCase。

⚠️ **本体资产三档口径（T3 审查定稿）** —— 注释随代码走，改口径必须先改
``app.services.home_dashboard_assets_service``：

- ``totals`` 是**全局口径**（所有数据源合计，含不可见 / 停用数据源的实体）；
- ``unbound`` 是**真·未归属**（不绑定任何**存在**的数据源；停用 / 不可见
  数据源的类**不算**未归属）；
- **三者不可相加当合计**：``Σrows`` 可能 **>** ``totals``（同名物理表跨数据源时
  同一个类被多行各记一次）⇒ 前端展示「一共定义了多少本体」**必须取 ``totals``**。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.domain.schemas import CamelModel


class HomeGreeting(CamelModel):
    """问候语（显示名 / 角色码 / 当天日期）。"""

    display_name: str
    role_codes: list[str]
    date: str


class HomeMetrics(CamelModel):
    """顶部指标卡。

    ⚠️ ``ontology_asset_total`` = **全局合计**（``totals.classCount``），
    **不是**「未归属 + 各数据源之和」（三档不可相加 —— 见模块 docstring）。
    """

    document_count: int
    pending_approval_count: int
    quality_issue_count: int
    dq_violation_count: int
    workbook_issue_count: int
    ontology_asset_total: int
    datasource_count: int


class HomeApprovalItem(CamelModel):
    """待办项（``due_at`` 可为空）。"""

    id: int
    title: str
    due_at: datetime | None
    link_url: str
    type: str


class HomeApprovals(CamelModel):
    """待办块。

    ⚠️ ``available=False`` = 该用户的待办**不可展示**（未实名 / 聚合降级），
    **不等于**「没有待办」⇒ 前端据此提示「需使用正式账号查看待办」。
    """

    items: list[HomeApprovalItem]
    total: int
    available: bool


class HomeRecentQuestion(CamelModel):
    """近期提问项（chat / doc_qa 与 Copilot 两源合并）。"""

    source: str
    question: str
    asked_at: datetime
    conversation_id: str | None
    link_url: str


class HomeOntologyAssetCounts(CamelModel):
    """本体资产计数块（六个键缺一不可 —— 前端按固定键渲染）。"""

    class_count: int
    property_count: int
    metric_count: int
    kpi_count: int
    join_count: int
    relation_count: int


class HomeOntologyAssetRow(CamelModel):
    """单个可见数据源的本体资产行。"""

    datasource_id: int
    datasource_name: str
    class_count: int
    property_count: int
    metric_count: int
    kpi_count: int
    join_count: int
    relation_count: int
    attribution: str


class HomeOntologyAssets(CamelModel):
    """本体资产块（各可见数据源行 + 未归属桶 + 全局合计）。"""

    datasource_count: int
    rows: list[HomeOntologyAssetRow]
    unbound: HomeOntologyAssetCounts
    totals: HomeOntologyAssetCounts


class HomeFavorites(CamelModel):
    """收藏菜单码集合（T5 落地：真实收藏表 + 可见性过滤）。

    ⚠️ 语义：存量为空 ⇒ 返回**默认组 ∩ 该用户可见的菜单**
    （默认组 = ``item.home`` / ``item.chat`` / ``item.documents`` /
    ``item.opsDashboard``，见 ``app.services.home_favorites_service``）。
    """

    codes: list[str]


class HomeFavoritesUpdate(CamelModel):
    """收藏全量覆盖请求体（PUT）。

    ⚠️ 不可见 / 不存在的菜单码**不报错**：service 层静默忽略（记 warning），
    避免侧栏 ☆ 交互带着已下架的菜单码回来时整页报错。
    """

    codes: list[str] = Field(default_factory=list)


class HomeCopilotSupplier(CamelModel):
    """到货跟踪卡 · 单个供应商行。

    ⚠️ 字段映射：``arrivalRate`` ← 既有结构的 ``orderArrivalRate``；
    ``overdueCount`` ← ``notArrivedOrders``（**未到货订单数**，不是行数）。
    """

    supplier_code: str
    supplier_name: str | None = None
    arrival_rate: float | None = None
    overdue_count: int = 0


class HomeCopilotTotals(CamelModel):
    """到货跟踪卡 · 合计（``arrivalRate`` ← ``orderArrivalRate``）。"""

    overdue_count: int = 0
    arrival_rate: float | None = None


class HomeCopilotCard(CamelModel):
    """常用智能体卡（当前只有到货跟踪一张）。

    ⚠️ ``scope`` 三态：``ALL``（admin 全量）/ ``MY_ORDERS``（按采购员工号
    归属，``users.username`` = ``BUYER_CODE``）/ ``NONE``（username 为空 ⇒
    **不查数据源**，卡片为空但有值）。
    ``error`` 非空 = 该卡降级（「数据源不可用」），其余首页块不受影响。
    """

    type: str
    title: str
    scope: str
    scope_label: str
    summary: list[HomeCopilotSupplier] = Field(default_factory=list)
    total: HomeCopilotTotals = Field(default_factory=HomeCopilotTotals)
    as_of: str
    error: str | None = None


class HomeCopilotCards(CamelModel):
    """常用智能体卡列表（裸 DTO，无信封）。"""

    cards: list[HomeCopilotCard] = Field(default_factory=list)


class HomeOverview(CamelModel):
    """首页汇总响应（裸 DTO，无信封）。"""

    greeting: HomeGreeting
    metrics: HomeMetrics
    approvals: HomeApprovals
    recent_questions: list[HomeRecentQuestion]
    ontology_assets: HomeOntologyAssets
    favorites: list[str]
