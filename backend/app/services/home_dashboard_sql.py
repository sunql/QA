"""首页聚合只读 SQL（批 6 T3）—— 与 ``home_dashboard_service`` 分离以控制文件体量。

只读；本模块**不含任何写语句**，也不含业务函数（便于单测 / 复用）。

⚠️ **两种写法并存及其理由**：

1. **无绑定参数**的查询用裸 SQL 文本（``DATA_SOURCE_VISIBLE_SQL`` /
   ``QUALITY_COUNTS_SQL``）—— 没有绑定参数 ⇒ 没有 asyncpg 的参数类型推断风险，
   且 SQL 形态一眼可读；
2. **带参数 / 带列表参数**的查询用 SQLAlchemy Core ``select()`` 构造器：
   - 列表参数一律用 ``in_()``（SQLAlchemy 展开成多个绑定参数）⇒ **不用**
     ``= ANY(:param)``：asyncpg 对「``text()`` 里没有类型信息的数组参数」没有
     可靠的类型推断，容易在运行期报绑定错误；
   - ``LIMIT`` 用 ``.limit(n)``（带类型）⇒ 不用 ``LIMIT :limit``（裸文本无类型）。

⚠️ **本体归属口径**（批 6 T3 裁决 2）：归属统计取该 datasource 的**全部**
``schema_cache`` 行（Oracle 一源多 owner ⇒ 多行并集），**不**收窄到单个 owner。
理由与漂移检测的差异见 ``app.services.schema_table_index`` 的模块 docstring。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import Select, func, select

from app.domain.models import (
    DocumentCatalog,
    KpiCatalog,
    OntologyClass,
    OntologyJoin,
    OntologyMetric,
    OntologyProperty,
    OntologyRelation,
    SchemaCache,
    SessionMessage,
)
from app.domain.procurement_copilot_models import (
    ProcurementCopilotConversation,
    ProcurementCopilotTurn,
)

#: 近期提问纳入的会话渠道（``session_message.channel``）。
#: ⚠️ **有意排除** ``wiki_qa``（存量仅 9 行，边际价值极小；已批准的设计口径）。
RECENT_QUESTION_CHANNELS = ("chat", "doc_qa")


# ---------------------------------------------------------------------------
# 无绑定参数：裸 SQL 文本
# ---------------------------------------------------------------------------

#: 全部数据源（默认源置顶）；**可见性在 Python 侧判定**（角色口径是业务规则，
#: 写进 SQL 会把「admin 恒可见」「空角色全员可见」两条规则拆散）。
DATA_SOURCE_VISIBLE_SQL = """
SELECT id, name, visible_roles, is_active
FROM data_source
ORDER BY is_default DESC, id
"""

#: 质量问题两类分列（设计稿 §2.1）：数据质量违规总数 + 作业指导书待复核数。
QUALITY_COUNTS_SQL = """
SELECT
  (SELECT COALESCE(SUM(total_violations), 0) FROM data_quality_violation_sample)
    AS dq_violation_count,
  (SELECT count(*) FROM workbook_issue WHERE review_status = 'OPEN')
    AS workbook_issue_count
"""


# ---------------------------------------------------------------------------
# 带参数：Core select 构造器
# ---------------------------------------------------------------------------


def selectDocumentCount(clearanceLevels: Sequence[str]) -> Select:
    """密级可见范围内的文档数。

    ⚠️ **不带状态过滤**：口径 = 「当前用户密级可见的文档目录行数」（设计稿 §2.1），
    含 ACTIVE / EXPIRED / ARCHIVED 全部状态。改口径前先改这里。
    """
    return (
        select(func.count())
        .select_from(DocumentCatalog)
        .where(DocumentCatalog.security_level.in_(list(clearanceLevels)))
    )


def selectSchemaCacheRows(datasourceIds: Sequence[int]) -> Select:
    """指定数据源的**全部** ``schema_cache`` 行（多 owner 行全取 —— 裁决 2）。"""
    return (
        select(SchemaCache.datasource_id, SchemaCache.schema_data)
        .where(SchemaCache.datasource_id.in_(list(datasourceIds)))
    )


def selectValidOntologyClasses() -> Select:
    """全部**有效**本体类（``valid_to IS NULL``）的 (id, source_table)。"""
    return (
        select(OntologyClass.id, OntologyClass.source_table)
        .where(OntologyClass.valid_to.is_(None))
    )


def selectClassSetCounts(classIds: Sequence[int]) -> Select:
    """一个类集合上的四项计数（属性 / 指标 / 关联 / 语义关系）。

    用四个标量子查询合成一行 ⇒ 每个类集合只发一条 SQL（不 N+1）。
    ⚠️ ``in_([])`` 会被 SQLAlchemy 渲染成恒假表达式（计数 0）—— 但调用方
    （service）仍在空集合时直接短路，不发这条 SQL。
    """
    ids = list(classIds)
    return select(
        select(func.count())
        .select_from(OntologyProperty)
        .where(OntologyProperty.class_id.in_(ids))
        .scalar_subquery()
        .label("property_count"),
        select(func.count())
        .select_from(OntologyMetric)
        .where(OntologyMetric.target_class_id.in_(ids))
        .scalar_subquery()
        .label("metric_count"),
        select(func.count())
        .select_from(OntologyJoin)
        .where(
            sa.or_(
                OntologyJoin.source_class_id.in_(ids),
                OntologyJoin.target_class_id.in_(ids),
            )
        )
        .scalar_subquery()
        .label("join_count"),
        select(func.count())
        .select_from(OntologyRelation)
        .where(
            sa.or_(
                OntologyRelation.source_class_id.in_(ids),
                OntologyRelation.target_class_id.in_(ids),
            )
        )
        .scalar_subquery()
        .label("relation_count"),
    )


def selectKpiCountsByDatasource() -> Select:
    """按 ``datasource_id`` 分组的 KPI 计数（``datasource_id`` 为 NULL 也成组）。

    一次查询拿到全部分组 ⇒ 首页的「各数据源 KPI 数 / 未归属 KPI 数 / 合计」
    三档口径都由这一份数据算出，不需要三次查询。
    """
    return (
        select(KpiCatalog.datasource_id, func.count().label("kpi_count"))
        .group_by(KpiCatalog.datasource_id)
    )


def selectRecentQuestions(userId: str, limit: int) -> Select:
    """近期提问（chat / doc_qa 渠道）。

    - 问题文本取 ``content``（**不是** ``question``）：chat 的 question/content 都填，
      但 **doc_qa 的 ``question`` 全 NULL** ⇒ 只有 ``content`` 覆盖两个渠道；
    - 归属：``user_id = :userId`` **或** ``user_id IS NULL``（存量匿名行 = 设计的
      「公共区」）。
    """
    return (
        select(
            SessionMessage.content.label("question"),
            SessionMessage.created_time.label("asked_at"),
            SessionMessage.session_id.label("conversation_id"),
        )
        .where(
            SessionMessage.role == "user",
            SessionMessage.channel.in_(list(RECENT_QUESTION_CHANNELS)),
            sa.or_(SessionMessage.user_id == userId, SessionMessage.user_id.is_(None)),
        )
        .order_by(SessionMessage.created_time.desc())
        .limit(limit)
    )


def selectRecentCopilotTurns(userId: str, limit: int) -> Select:
    """近期提问（Copilot 渠道）—— 按会话归属人 ``created_by`` 严格隔离。"""
    return (
        select(
            ProcurementCopilotTurn.question.label("question"),
            ProcurementCopilotTurn.created_time.label("asked_at"),
            ProcurementCopilotConversation.conversation_id.label("conversation_id"),
        )
        .select_from(ProcurementCopilotTurn)
        .join(
            ProcurementCopilotConversation,
            ProcurementCopilotConversation.conversation_id
            == ProcurementCopilotTurn.conversation_id,
        )
        .where(ProcurementCopilotConversation.created_by == userId)
        .order_by(ProcurementCopilotTurn.created_time.desc())
        .limit(limit)
    )
