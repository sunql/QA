# 本体驱动的通用知识增强 NL2SQL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让问答链路「读懂本体 + 读懂文档中心」：问句 → 召回本体对象 → 按对象定位文档知识 → LLM 结合两者生成 SQL → 查库 → 结果再结合文档知识给出分析。**通用链路，不绑定业务场景。**

**Architecture:** 五项改造（G1–G5）落在既有骨架上：G1 解析管线自动建立「文档↔本体」关联（LLM 抽取 + 置信度分流，挂点紧邻既有条款抽取）；G2 问句召回的本体对象转 `entityKeys` 传给已有文档检索钩子；G3 文档依据块透传进 SQL 生成阶段（6 处纯透传）；G4 本体口径补进 prompt（类 description 渲染 + 指标三字段进契约）；G5 两开关独立灰度。

**Tech Stack:** Python 3.12 / SQLAlchemy 2.x async / Alembic / FastAPI / PostgreSQL（真实 PG 测试库）/ pytest + pytest-asyncio / React + antd + vitest。

**设计稿（SSOT）：** `docs/superpowers/specs/2026-12-08-ontology-driven-knowledge-augmented-nl2sql-design.md`

---

## Global Constraints

以下约束适用于**每个** Task，违反即视为实现错误：

1. **数据为准**：文档依据**不得改写**查询结果数值；冲突时并列呈现「文档说 X / 数据为 Y」。沿用既有 prompt 口径（`chat_document_context.py:80`）。
2. **文档是增强项**：检索失败/无命中/格式化失败/LLM 抽取失败 ⇒ **降级为空、不阻断**（与 RAG 路「失败不阻断」口径一致）。
3. **LLM 输出受控**：抽取出的 `entityKey` 必须命中本体白名单（类名 / 指标名 / `类名.属性名`，与 `document_relation_targets.py:92-149` 生成口径一致），否则**丢弃该条**。
4. **密级与状态闸不绕过**：文档检索仍走 `searchProcurementDocuments` 的三道闸（密级 / 目录状态 / 有效期）+ `ai_context_enabled`（`knowledge/document_search.py:70-95, 195-205`）。
5. **开关灰度**：`CHAT_DOC_CONTEXT`（答案阶段）与 `CHAT_DOC_CONTEXT_SQL`（SQL/计划阶段）**独立**，默认关；先开答案阶段再开 SQL 阶段。
6. **测试一律真实 PG**（禁 sqlite）；判定/抽取的 LLM 调用在测试中注入假 client。
7. **命名**：Python `camelCase` 函数 / `PascalCase` 类 / `UPPER_SNAKE_CASE` 常量；ORM 字段 `snake_case`；TS 类型 `PascalCase`、函数 `camelCase`。
8. **提交粒度**：每个 Task 一次提交，`<type>: <描述>`。
9. **本批不做的**：通用规则引擎；替换现有任何硬编码口径；改 SQL Guard / 只读约束；改 worker 状态机；删/改 `wiki_ontology_link` 链路。

## 环境事实（实施前核对）

```bash
# 后端测试库（真实 PG，qa-pg-a1:5434，库名必须 qa_metadata_test*；共享库已被采购线占用 ⇒ 用独立库）
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@127.0.0.1:5434/qa_metadata_test_ontonl2sql'
export TEST_NEO4J_URI='bolt://127.0.0.1:7688'
export TEST_NEO4J_PASSWORD='qa_neo4j_dev_2026'
cd backend && uv run pytest app/tests/unit/test_x.py -q
```

- 迁移 head 现状 = **0199**（`0199_home_dashboard.py`）⇒ 本批新迁移 **0200**。
- **生产素材**：53 篇文档 / 36 篇已发布可检索 / 51 篇 AI 可用（`document_catalog`）。
- `searchProcurementDocuments` 钩子：`knowledge/document_search.py:149-175`，已支持 `entityKeys`。
- `entityKeys` 匹配口径：`"TYPE:KEY"`、**两侧大写**、`split(":", 1)` 后元组必须完全相等；无 `:` 的 key 被丢弃（`document_search.py:68-88`）。
- `generateSql` 当前**无知识块位**（`chat_service.py:1737-1749`）；`_buildSystemPrompt`（SQL 阶段）签名在 `nl2sql_prompts.py:479-489`，门面副本在 `nl2sql_service.py:464-478`（**必须同步**，否则静默吞参）。
- `ScoredOntology` 只有 `type/id/recall_score`，**无 name**（`wiki_injector.py:21-24`）⇒ entityKeys 构造需按 id 反查名称。
- worker 挂点：`document_worker.py:649-655`（`runContractClauseExtractionGuarded` 旁，同款守卫范式）。
- `document_service.createRelation(session, dto)`（`:704`）**无 HTTP 依赖**但**自带 `commit()`** ⇒ worker 必须用独立 session。

---

## 文件结构（改动清单）

| 文件 | 动作 | 职责 |
|---|---|---|
| `backend/alembic/versions/0200_doc_entity_relation_candidate.py` | 新建 | 待复核关联表 |
| `backend/app/domain/document_pipeline_models.py` | 改 | 新增 `DocumentEntityRelationCandidate` ORM |
| `backend/app/services/document_relation_extraction_service.py` | 新建 | LLM 抽取「文档讲哪些本体对象」+ 白名单校验 + 置信度分流 |
| `backend/app/services/document_relation_extraction_prompt.py` | 新建 | 提示词 + JSON 解析（纯函数，可单测） |
| `backend/app/workers/document_worker.py` | 改 | 发布后挂钩抽取（守卫包装） |
| `backend/app/api/v1/document_relations_review.py` | 新建 | 待复核关联的列表/确认/否决 API |
| `backend/app/main.py` | 改 | 注册新 router |
| `backend/app/services/knowledge_entity_keys.py` | 新建 | 本体召回结果 → entityKeys（按 id 反查名称） |
| `backend/app/services/chat_document_context.py` | 改 | `buildDocumentContext` 加 `entityKeys` 参数 |
| `backend/app/services/chat_service.py` | 改 | 构造 entityKeys 并传入；`_twoStageGenerate`/`generateSql` 透传 documentContext |
| `backend/app/services/nl2sql_service.py` | 改 | `generateSql` 签名 + 调用点 + 门面 `_buildSystemPrompt` |
| `backend/app/services/nl2sql_prompts.py` | 改 | SQL 阶段 `_buildSystemPrompt` 加 documentContext 块 |
| `backend/app/services/nl2sql_schema.py` | 改 | 类 description 渲染 |
| `backend/app/services/kpi_contract_builder.py` | 改 | 指标 `filter_expression`/`time_grain`/`time_column` 进契约 |
| `frontend/src/api/documentRelationsReview.ts` | 新建 | 待复核关联 API client |
| `frontend/src/pages/DocumentRelationReviewPage.tsx` | 新建 | 待复核关联确认页 |
| `frontend/src/App.tsx` + `backend/scripts/seed_menu_config.py` | 改 | 路由 + 菜单（⚠️ 双侧同步） |
| `backend/app/tests/unit/test_document_relation_extraction_prompt.py` | 新建 | 抽取解析单测 |
| `backend/app/tests/unit/test_knowledge_entity_keys.py` | 新建 | entityKeys 构造单测 |
| `backend/app/tests/integration/test_document_relation_extraction.py` | 新建 | 抽取→分流→复核 集成 |
| `backend/app/tests/unit/test_nl2sql_schema_class_description.py` | 新建 | 类 description 渲染单测 |
| `backend/app/tests/integration/test_sql_stage_document_context.py` | 新建 | SQL 阶段注入集成 |
| `frontend/src/tests/documentRelationReview.test.tsx` | 新建 | 前端复核页测试 |
| `Harness/changes/2026-12-08-ontology-driven-knowledge-nl2sql/summary.md` | 新建 | 变更记录（9 段） |

---

# 批 1 · 自动关联抽取

### Task 1.1：待复核关联表 + ORM + 迁移 0200

**Files:**
- Create: `backend/alembic/versions/0200_doc_entity_relation_candidate.py`
- Modify: `backend/app/domain/document_pipeline_models.py`（追加 ORM）
- Test: `backend/app/tests/integration/test_doc_relation_candidate_table.py`

**Interfaces:**
- Produces: ORM `DocumentEntityRelationCandidate`（表 `document_entity_relation_candidate`），供 Task 1.2/1.3 使用。

- [ ] **Step 1: 写失败的迁移测试**

新建 `backend/app/tests/integration/test_doc_relation_candidate_table.py`：

```python
"""document_entity_relation_candidate 表结构（真实 PG）。"""

from __future__ import annotations

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate


async def test_table_exists_with_expected_columns(dbSession) -> None:
    rows = (await dbSession.execute(text(
        "select column_name from information_schema.columns "
        "where table_name = 'document_entity_relation_candidate' order by column_name"
    ))).all()
    names = {r[0] for r in rows}
    assert {
        "id", "document_id", "entity_type", "entity_key", "relation_type",
        "confidence", "reason", "status", "extracted_by", "reviewed_by",
        "reviewed_time", "created_time", "updated_time",
    } <= names


async def test_status_check_rejects_bogus(dbSession) -> None:
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-1", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=0.9, status="BOGUS",
    ))
    with pytest.raises(IntegrityError):
        await dbSession.commit()
    await dbSession.rollback()


async def test_confidence_range_check(dbSession) -> None:
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-1", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=1.5, status="PENDING",
    ))
    with pytest.raises(IntegrityError):
        await dbSession.commit()
    await dbSession.rollback()
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/integration/test_doc_relation_candidate_table.py -q
```
Expected: FAIL —— `ImportError: cannot import name 'DocumentEntityRelationCandidate'`。

- [ ] **Step 3: 写迁移 0200**

新建 `backend/alembic/versions/0200_doc_entity_relation_candidate.py`（**`down_revision = "0199"`**）：

```python
"""0200：文档↔本体自动关联的待复核队列（低置信分流）。

自动抽取的「文档讲哪些本体对象」：高置信自动写 document_entity_relation，
低置信进本表待人工确认。纯新增表，零数据回填 ⇒ downgrade = drop 表。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0200"
down_revision = "0199"
branch_labels = None
depends_on = None

_TABLE = "document_entity_relation_candidate"
_STATUS_CHECK = "status IN ('PENDING','ACCEPTED','REJECTED')"
_CONFIDENCE_CHECK = "confidence >= 0 AND confidence <= 1"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("document_id", sa.String(length=50), nullable=False),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_key", sa.String(length=100), nullable=False),
        sa.Column("relation_type", sa.String(length=30), nullable=False, server_default="OTHER"),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("extracted_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_doc_rel_candidate_status"),
        sa.CheckConstraint(_CONFIDENCE_CHECK, name="ck_doc_rel_candidate_confidence"),
    )
    op.create_index(
        "uq_doc_rel_candidate_pending",
        _TABLE,
        ["document_id", "entity_type", "entity_key"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )
    op.create_index(
        "ix_doc_rel_candidate_status",
        _TABLE,
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_doc_rel_candidate_status", table_name=_TABLE)
    op.drop_index("uq_doc_rel_candidate_pending", table_name=_TABLE)
    op.drop_table(_TABLE)
```

- [ ] **Step 4: 写 ORM**

在 `backend/app/domain/document_pipeline_models.py` **末尾**追加：

```python
class DocumentEntityRelationCandidate(Base, TimestampMixin):
    """文档↔本体自动关联的待复核队列（低置信分流）。

    与 ``document_entity_relation``（生效关联）同构但独立：低置信候选**不参与**
    检索定位，人工 ACCEPT 后才转正（写生效表 + 本行置 ACCEPTED）。
    """

    __tablename__ = "document_entity_relation_candidate"

    __table_args__ = (
        sa.Index(
            "uq_doc_rel_candidate_pending",
            "document_id", "entity_type", "entity_key",
            unique=True,
            postgresql_where=sa.text("status = 'PENDING'"),
        ),
        sa.Index("ix_doc_rel_candidate_status", "status"),
        sa.CheckConstraint(
            DOC_REL_CANDIDATE_STATUS_CHECK, name="ck_doc_rel_candidate_status"
        ),
        sa.CheckConstraint(
            DOC_REL_CANDIDATE_CONFIDENCE_CHECK, name="ck_doc_rel_candidate_confidence"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_key: Mapped[str] = mapped_column(String(100), nullable=False)
    relation_type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="OTHER"
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    extracted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
```

同文件顶部补常量与所需导入（`Float` 若未导入则补）：

```python
DOC_REL_CANDIDATE_STATUS_CHECK = "status IN ('PENDING','ACCEPTED','REJECTED')"
DOC_REL_CANDIDATE_CONFIDENCE_CHECK = "confidence >= 0 AND confidence <= 1"
```

- [ ] **Step 5: 跑迁移与测试确认通过**

```bash
cd backend
export DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@127.0.0.1:5434/qa_metadata_test_ontonl2sql'
uv run alembic upgrade head
uv run pytest app/tests/integration/test_doc_relation_candidate_table.py -q
uv run alembic check
```
Expected: 迁移到 0200；用例 PASS；`alembic check` 无漂移。

- [ ] **Step 6: 提交**

```bash
git add backend/alembic/versions/0200_doc_entity_relation_candidate.py \
        backend/app/domain/document_pipeline_models.py \
        backend/app/tests/integration/test_doc_relation_candidate_table.py
git commit -m "feat: document_entity_relation_candidate 表（0200）—— 自动关联待复核队列"
```

---

### Task 1.2：抽取解析与白名单校验（纯函数）

**Files:**
- Create: `backend/app/services/document_relation_extraction_prompt.py`
- Test: `backend/app/tests/unit/test_document_relation_extraction_prompt.py`

**Interfaces:**
- Consumes: `stripJsonFence`（`app/security/prompt_sanitizer.py`）
- Produces:
  - `AUTO_RELATION_THRESHOLD: float = 0.85`
  - `VALID_ENTITY_TYPES: frozenset[str]` = `{"ONTOLOGY_CLASS","ONTOLOGY_METRIC","ONTOLOGY_PROPERTY"}`
  - `VALID_RELATION_TYPES: frozenset[str]`（与 `domain/enums.py:361-376` 的 `DocEntityRelationType` 取值一致：`CONTRACT / 8D_REPORT / AUDIT_REPORT / SPEC / SOP / QUALITY_AGREEMENT / INSPECTION_SPEC / REMEDIATION_REPORT / OTHER`）
  - `class JudgmentFormatError(Exception)`
  - `def extractionMessages(title: str, blocks: Sequence[str]) -> list[dict[str, str]]`
  - `def parseExtractionReply(raw: Mapping[str, Any]) -> list[dict[str, Any]]` —— 返回 `[{entityType, entityKey, relationType, confidence, reason}]`；非法**逐条丢弃**（不整批失败），全部非法 ⇒ 空列表

- [ ] **Step 1: 写失败的解析单测**

新建 `backend/app/tests/unit/test_document_relation_extraction_prompt.py`：

```python
"""文档→本体自动关联抽取：LLM 回复解析与白名单校验。"""

from __future__ import annotations

from app.services.document_relation_extraction_prompt import (
    AUTO_RELATION_THRESHOLD,
    JudgmentFormatError,
    parseExtractionReply,
)


def test_parses_valid_reply() -> None:
    rows = parseExtractionReply({"relations": [
        {"entityType": "ONTOLOGY_CLASS", "entityKey": "DIM_SUPPLIER",
         "relationType": "CONTRACT", "confidence": 0.92, "reason": "全文围绕供应商维度"},
        {"entityType": "ONTOLOGY_METRIC", "entityKey": "到货及时率",
         "relationType": "SOP", "confidence": 0.7, "reason": "含到货及时率口径"},
    ]})
    assert len(rows) == 2
    assert rows[0]["confidence"] == 0.92


def test_drops_unknown_entity_type() -> None:
    """非法 entityType 只丢该条，不整批失败。"""
    rows = parseExtractionReply({"relations": [
        {"entityType": "WIDGET", "entityKey": "X", "relationType": "OTHER", "confidence": 0.9},
        {"entityType": "ONTOLOGY_CLASS", "entityKey": "DIM_PO", "relationType": "OTHER", "confidence": 0.8},
    ]})
    assert len(rows) == 1
    assert rows[0]["entityKey"] == "DIM_PO"


def test_drops_entity_key_not_in_whitelist_shape() -> None:
    """ONTOLOGY_PROPERTY 的 key 必须是「类名.属性名」形态（含点）。"""
    rows = parseExtractionReply({"relations": [
        {"entityType": "ONTOLOGY_PROPERTY", "entityKey": "没有点", "relationType": "OTHER", "confidence": 0.9},
        {"entityType": "ONTOLOGY_PROPERTY", "entityKey": "DIM_PO.QTY", "relationType": "OTHER", "confidence": 0.9},
    ]})
    assert len(rows) == 1
    assert rows[0]["entityKey"] == "DIM_PO.QTY"


def test_drops_out_of_range_confidence() -> None:
    rows = parseExtractionReply({"relations": [
        {"entityType": "ONTOLOGY_CLASS", "entityKey": "DIM_PO", "relationType": "OTHER", "confidence": 1.2},
    ]})
    assert rows == []


def test_drops_invalid_relation_type() -> None:
    rows = parseExtractionReply({"relations": [
        {"entityType": "ONTOLOGY_CLASS", "entityKey": "DIM_PO", "relationType": "MARRIAGE", "confidence": 0.9},
    ]})
    assert rows == []


def test_empty_or_missing_relations_returns_empty() -> None:
    assert parseExtractionReply({"relations": []}) == []
    assert parseExtractionReply({}) == []


def test_threshold_value() -> None:
    assert AUTO_RELATION_THRESHOLD == 0.85
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/unit/test_document_relation_extraction_prompt.py -q
```
Expected: FAIL —— `ModuleNotFoundError`。

- [ ] **Step 3: 写解析与提示词模块**

新建 `backend/app/services/document_relation_extraction_prompt.py`：

```python
"""文档→本体自动关联抽取：提示词 + 回复解析 + 白名单校验（纯函数）。

⚠️ **白名单纪律**：抽取出的 entityKey 必须命中本体真实名称集合
（类名 / 指标名 / 「类名.属性名」）——调用方（service 层）负责对字典校验；
本模块只做**形态级**校验（类型枚举 / key 形态 / 置信度区间 / 关系类型枚举）。
非法逐条丢弃 ⇒ 宁可少关联，不可错关联。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

AUTO_RELATION_THRESHOLD = 0.85

VALID_ENTITY_TYPES: frozenset[str] = frozenset({
    "ONTOLOGY_CLASS", "ONTOLOGY_METRIC", "ONTOLOGY_PROPERTY",
})

#: 与 ``domain/enums.py`` 的 DocEntityRelationType 取值一致。
VALID_RELATION_TYPES: frozenset[str] = frozenset({
    "CONTRACT", "8D_REPORT", "AUDIT_REPORT", "SPEC", "SOP",
    "QUALITY_AGREEMENT", "INSPECTION_SPEC", "REMEDIATION_REPORT", "OTHER",
})

_SYSTEM_PROMPT = (
    "你是文档结构化助手。只输出 JSON 对象，不要解释。"
    "输出 {\"relations\": [...]}，每个元素含："
    "entityType(ONTOLOGY_CLASS|ONTOLOGY_METRIC|ONTOLOGY_PROPERTY)、"
    "entityKey(类名 或 指标名 或 类名.属性名)、"
    "relationType(CONTRACT|8D_REPORT|AUDIT_REPORT|SPEC|SOP|"
    "QUALITY_AGREEMENT|INSPECTION_SPEC|REMEDIATION_REPORT|OTHER)、"
    "confidence(0~1)、reason(中文一句话依据)。"
    "只列文档真正讲到的本体对象；文档没讲到就不要编。"
)


class ExtractionFormatError(Exception):
    """LLM 回复整体不合法（顶层非对象 / relations 非数组）。"""


def extractionMessages(title: str, blocks: Sequence[str]) -> list[dict[str, str]]:
    """构造 LLM 消息。blocks 为文档块文本（调用方已截断总量）。"""
    joined = "\n".join(f"[块{i+1}] {b}" for i, b in enumerate(blocks[:20]))
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": f"文档标题：{title}\n\n{joined}"},
    ]


def parseExtractionReply(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    """逐条校验；非法**丢弃该条**（不整批失败），全部非法 ⇒ 空列表。"""
    relations = raw.get("relations")
    if not isinstance(relations, list):
        raise ExtractionFormatError("relations 必须是数组")

    out: list[dict[str, Any]] = []
    for item in relations:
        if not isinstance(item, Mapping):
            continue
        entityType = str(item.get("entityType") or "").strip().upper()
        if entityType not in VALID_ENTITY_TYPES:
            continue
        entityKey = str(item.get("entityKey") or "").strip()
        if not entityKey or len(entityKey) > 100:
            continue
        if entityType == "ONTOLOGY_PROPERTY" and "." not in entityKey:
            # 属性 key 约定 = 「类名.属性名」（document_relation_targets.py:145-149）
            continue
        relationType = str(item.get("relationType") or "").strip().upper()
        if relationType not in VALID_RELATION_TYPES:
            continue
        confidence = item.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) \
                or not (0 <= float(confidence) <= 1):
            continue
        reason = str(item.get("reason") or "").strip() or None
        out.append({
            "entity_type": entityType,
            "entity_key": entityKey,
            "relation_type": relationType,
            "confidence": float(confidence),
            "reason": reason,
        })
    return out
```

> ⚠️ 白名单**字典校验**（entityKey 是否为真实类名/指标名）在 **Task 1.3 的 service 层**做：service 拿到解析结果后按 `entityType` 分组，用 `select(OntologyClass.class_name).where(...in_...)` / `OntologyMetric.metric_name` / 属性 join 批量比对，**不在白名单内的整条丢弃**。本 Task 只做形态校验。

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && uv run pytest app/tests/unit/test_document_relation_extraction_prompt.py -q
```
Expected: 7 passed。

- [ ] **Step 5: 提交**

```bash
git add backend/app/services/document_relation_extraction_prompt.py \
        backend/app/tests/unit/test_document_relation_extraction_prompt.py
git commit -m "feat: 文档→本体关联抽取解析（白名单 + 逐条丢弃）"
```

---

### Task 1.3：抽取服务 + worker 挂点 + 待复核复核 API

**Files:**
- Create: `backend/app/services/document_relation_extraction_service.py`
- Modify: `backend/app/workers/document_worker.py`（发布后挂钩）
- Create: `backend/app/api/v1/document_relations_review.py`
- Modify: `backend/app/main.py`（注册 router）
- Modify: `backend/app/domain/schemas.py`（`DocEntityRelationCandidateRead`）
- Test: `backend/app/tests/integration/test_document_relation_extraction.py`

**Interfaces:**
- Consumes: `parseExtractionReply` / `extractionMessages`（Task 1.2）、`createRelation`（`document_service.py:704`，**自带 commit**）、`DocumentEntityRelationCandidate`（Task 1.1）、`createClient`（`infrastructure/llm/factory.py:117`，**可能返回 None** ⇒ 503）
- Produces:
  - `document_relation_extraction_service.py`:
    - `async def extractAndRouteRelations(sessionFactory: async_sessionmaker[AsyncSession], *, catalogId: int, llmClient: BaseLlmClient | None = None, extractedBy: str | None = None) -> dict[str, int]` —— 返回 `{"auto": n, "pending": m, "skipped": k}`；**守卫版** `runRelationExtractionGuarded(sessionFactory, *, catalogId) -> dict | None`（吞全部异常）
    - `async def reviewRelationCandidate(session: AsyncSession, *, candidateId: int, accept: bool, reviewerId: str) -> DocumentEntityRelationCandidate`
    - `async def listRelationCandidates(session: AsyncSession, *, status: str | None = None) -> list[DocumentEntityRelationCandidate]`
  - API（新 router，prefix `/api/v1/document-relations-review`，**getAdminOnlyActor**）：
    - `GET  /api/v1/document-relations-review?status=PENDING` → 候选列表
    - `POST /api/v1/document-relations-review/{candidateId}/review` body `{accept: bool}` → 200
  - 复核 ACCEPT 的语义：写 `document_entity_relation`（经 `createRelation`）+ 候选行置 ACCEPTED

- [ ] **Step 1: 写失败的集成测试**

新建 `backend/app/tests/integration/test_document_relation_extraction.py`：

```python
"""自动关联抽取：抽取→分流→复核转正 集成链（真实 PG + 假 LLM）。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from httpx import AsyncClient

from app.domain.models import DocumentCatalog
from app.domain.document_pipeline_models import DocumentEntityRelationCandidate

AUTH = {"X-User-Id": "admin", "X-User-Roles": "admin"}


class _FakeClient:
    """假 LLM：返回固定抽取结果。"""

    async def complete(self, messages, *, model=None, temperature=None, maxTokens=None, **kwargs):
        from app.infrastructure.llm.base_client import LlmResponse

        return LlmResponse(
            content='{"relations": ['
            '{"entityType": "ONTOLOGY_CLASS", "entityKey": "DIM_SUPPLIER", '
            '"relationType": "CONTRACT", "confidence": 0.95, "reason": "围绕供应商"}, '
            '{"entityType": "ONTOLOGY_METRIC", "entityKey": "到货及时率", '
            '"relationType": "SOP", "confidence": 0.60, "reason": "提到口径"}]}',
            modelName="fake", promptTokens=10, completionTokens=20, totalTokens=30,
        )


async def _seedPublishedCatalog(dbSession, *, catalogId: int = 1) -> DocumentCatalog:
    catalog = DocumentCatalog(
        id=catalogId, document_id=f"DOC-T{catalogId}", document_name="测试合同",
        document_type="CONTRACT", status="ACTIVE", security_level="L1",
        ai_context_enabled=True,
    )
    dbSession.add(catalog)
    await dbSession.commit()
    return catalog


async def test_extraction_routes_by_confidence(client: AsyncClient, dbSession) -> None:
    """高置信自动转正；低置信进待复核。"""
    await _seedPublishedCatalog(dbSession, catalogId=1)
    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=1",
        headers=AUTH, json={},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["auto"] == 1      # 0.95 ≥ 0.85 ⇒ 自动
    assert body["pending"] == 1   # 0.60 < 0.85 ⇒ 待复核

    from sqlalchemy import select
    from app.domain.models import DocumentEntityRelation
    rels = (await dbSession.execute(select(DocumentEntityRelation))).scalars().all()
    assert len(rels) == 1
    assert rels[0].entity_key == "DIM_SUPPLIER"

    candidates = (await dbSession.execute(
        select(DocumentEntityRelationCandidate).where(
            DocumentEntityRelationCandidate.status == "PENDING")
    )).scalars().all()
    assert len(candidates) == 1


async def test_accept_promotes_candidate(client: AsyncClient, dbSession) -> None:
    await _seedPublishedCatalog(dbSession, catalogId=2)
    await client.post(
        "/api/v1/document-relations-review/extract?catalogId=2",
        headers=AUTH, json={},
    )
    listed = await client.get(
        "/api/v1/document-relations-review?status=PENDING", headers=AUTH,
    )
    candidateId = listed.json()[0]["id"]
    resp = await client.post(
        f"/api/v1/document-relations-review/{candidateId}/review",
        headers=AUTH, json={"accept": True},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ACCEPTED"

    from sqlalchemy import select
    from app.domain.models import DocumentEntityRelation
    rels = (await dbSession.execute(select(DocumentEntityRelation).where(
        DocumentEntityRelation.document_id == "DOC-T2"))).scalars().all()
    assert len(rels) == 1


async def test_extraction_skips_when_already_related(client: AsyncClient, dbSession) -> None:
    """幂等：已有同键生效关联 ⇒ skipped。"""
    await _seedPublishedCatalog(dbSession, catalogId=3)
    # 先跑一次（产出 1 自动 + 1 待复核）
    await client.post(
        "/api/v1/document-relations-review/extract?catalogId=3",
        headers=AUTH, json={},
    )
    # 再跑一次 ⇒ 自动那条被幂等跳过
    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=3",
        headers=AUTH, json={},
    )
    assert resp.status_code == 200
    assert resp.json()["skipped"] >= 1
```

> ⚠️ 测试端点需 LLM ⇒ 与仓内范式一致：service 层 `extractAndRouteRelations` 的 `llmClient` 参数默认 None ⇒ 内部 `createClient(None)`；测试通过 `monkeypatch.setattr(serviceModule, "createClient", lambda *a, **kw: _FakeClient())` 注入。

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/integration/test_document_relation_extraction.py -q
```
Expected: FAIL —— 404（端点未注册）。

- [ ] **Step 3: 写抽取服务**

新建 `backend/app/services/document_relation_extraction_service.py`：

```python
"""文档→本体自动关联抽取：发布后对已解析文档抽「讲哪些本体对象」。

挂点：document_worker 发布成功之后（与 runContractClauseExtractionGuarded 同款
守卫范式 —— 发布真正生效才跑、失败吞掉不阻塞管线、幂等在服务内）。

分流：confidence ≥ AUTO_RELATION_THRESHOLD ⇒ 自动写 document_entity_relation
（复用 createRelation，自带 commit ⇒ 用独立 session）；
否则写 document_entity_relation_candidate（待复核）。
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.contract_clause_models import ClauseJudgment  # noqa: F401  (示例占位)
from app.domain.document_pipeline_models import DocumentBlock, DocumentEntityRelationCandidate
from app.domain.models import DocumentCatalog, DocumentEntityRelation, OntologyClass, OntologyMetric, OntologyProperty
from app.domain.exceptions import NotFoundError, ValidationError
from app.security.prompt_sanitizer import stripJsonFence
from app.services.document_relation_extraction_prompt import (
    AUTO_RELATION_THRESHOLD,
    ExtractionFormatError,
    extractionMessages,
    parseExtractionReply,
)

logger = logging.getLogger(__name__)

MSG_CATALOG_NOT_FOUND = "文档目录不存在：{catalogId}"
MSG_CATALOG_NOT_PUBLISHED = "文档尚未发布（无 published_version_id），跳过关联抽取"
MSG_CATALOG_NOT_AI_ENABLED = "该文档已被关闭 AI 上下文，跳过关联抽取"

#: 单次抽取的块文本总量上限（字符）—— 有界，防 prompt 爆炸。
MAX_BLOCKS = 20
MAX_CHARS_PER_BLOCK = 600


async def extractAndRouteRelations(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    llmClient: Any,
    extractedBy: str | None = None,
) -> dict[str, int]:
    """对一篇已发布文档抽取「讲哪些本体对象」并按置信度分流。"""
    # ── 会话 1：读目录 / 块 / 本体白名单 ──
    async with sessionFactory() as session:
        catalog = (
            await session.execute(
                select(DocumentCatalog).where(DocumentCatalog.id == catalogId)
            )
        ).scalar_one_or_none()
        if catalog is None:
            raise NotFoundError(MSG_CATALOG_NOT_FOUND.format(catalogId=catalogId))
        if catalog.published_version_id is None:
            logger.info("关联抽取跳过：%s", MSG_CATALOG_NOT_PUBLISHED)
            return {"auto": 0, "pending": 0, "skipped": 0}
        if catalog.ai_context_enabled is not True:
            logger.info("关联抽取跳过：%s", MSG_CATALOG_NOT_AI_ENABLED)
            return {"auto": 0, "pending": 0, "skipped": 0}

        # 块取数键路径（实测）：document_block.parse_run_id → document_parse_run.version_id
        #   → document_version.id == catalog.published_version_id（只取发布版本的块）
        from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion

        blocks = (
            await session.execute(
                select(DocumentBlock.text)
                .join(DocumentParseRun, DocumentParseRun.id == DocumentBlock.parse_run_id)
                .join(DocumentVersion, DocumentVersion.id == DocumentParseRun.version_id)
                .where(DocumentVersion.id == catalog.published_version_id)
                .order_by(DocumentBlock.id)
                .limit(MAX_BLOCKS)
            )
        ).scalars().all()

        # 本体白名单（真实类名 / 指标名）
        classNames = set(
            (await session.execute(select(OntologyClass.class_name).where(
                OntologyClass.valid_to.is_(None)))).scalars().all()
        )
        metricNames = set(
            (await session.execute(select(OntologyMetric.metric_name))).scalars().all()
        )
        propKeys = {
            f"{cn}.{pn}"
            for cn, pn in (
                await session.execute(
                    select(OntologyClass.class_name, OntologyProperty.property_name)
                    .join(OntologyProperty, OntologyProperty.class_id == OntologyClass.id)
                )
            ).all()
        }

        # 已有生效关联（幂等比对用）
        existing = set(
            (await session.execute(
                select(
                    DocumentEntityRelation.entity_type,
                    DocumentEntityRelation.entity_key,
                ).where(DocumentEntityRelation.document_id == catalog.document_id)
            )).all()
        )

    # ── 白名单校验 + 幂等过滤（在 service 内存里做，不碰 DB）──
    clipped = [(b or "")[:MAX_CHARS_PER_BLOCK] for b in blocks]
    response = await llmClient.complete(
        extractionMessages(catalog.document_name, clipped), temperature=0.0,
    )
    try:
        body = json.loads(stripJsonFence(response.content or ""))
    except (json.JSONDecodeError, TypeError) as exc:
        raise ExtractionFormatError(f"LLM 回复不是合法 JSON：{exc}") from exc
    if not isinstance(body, dict):
        raise ExtractionFormatError("LLM 回复必须是 JSON 对象")
    rows = parseExtractionReply(body)

    autoCount = pendingCount = skippedCount = 0
    for row in rows:
        entityType, entityKey = row["entity_type"], row["entity_key"]
        # 字典校验（真实名称白名单）
        if entityType == "ONTOLOGY_CLASS" and entityKey not in classNames:
            continue
        if entityType == "ONTOLOGY_METRIC" and entityKey not in metricNames:
            continue
        if entityType == "ONTOLOGY_PROPERTY" and entityKey not in propKeys:
            continue
        if (entityType, entityKey) in existing:
            skippedCount += 1
            continue

        if row["confidence"] >= AUTO_RELATION_THRESHOLD:
            # ── 会话 2：自动转正（createRelation 自带 commit ⇒ 独立 session）──
            async with sessionFactory() as writeSession:
                from app.domain.schemas import DocEntityRelationCreate
                await DocumentService().createRelation(writeSession, DocEntityRelationCreate(
                    document_id=catalog.document_id,
                    entity_type=entityType,
                    entity_key=entityKey,
                    relation_type=row["relation_type"],
                ))
            autoCount += 1
        else:
            async with sessionFactory() as writeSession:
                writeSession.add(DocumentEntityRelationCandidate(
                    document_id=catalog.document_id,
                    entity_type=entityType,
                    entity_key=entityKey,
                    relation_type=row["relation_type"],
                    confidence=row["confidence"],
                    reason=row["reason"],
                    status="PENDING",
                    extracted_by=extractedBy,
                ))
                await writeSession.commit()
            pendingCount += 1

    return {"auto": autoCount, "pending": pendingCount, "skipped": skippedCount}


async def runRelationExtractionGuarded(
    sessionFactory: async_sessionmaker[AsyncSession], *, catalogId: int
) -> dict[str, int] | None:
    """worker 守卫版：吞全部异常记 warning 返回 None（发布是主流程，抽取是增值）。"""
    try:
        from app.infrastructure.llm.factory import createClient

        llmClient = createClient(None)
        if llmClient is None:
            logger.warning("关联抽取跳过：LLM 客户端不可用")
            return None
        return await extractAndRouteRelations(
            sessionFactory, catalogId=catalogId, llmClient=llmClient,
            extractedBy="document-worker",
        )
    except Exception as exc:  # noqa: BLE001 - 守卫边界
        logger.warning("关联抽取失败 catalogId=%s: %s", catalogId, exc, exc_info=True)
        return None
```

> ⚠️ 实测确认：`DocumentService` **无 `__init__`**（`document_service.py:222` 类体直接进方法）⇒ `DocumentService().createRelation(writeSession, dto)` 无参构造可直接用；`createRelation` 自带 `commit()`（`:734`）⇒ 必须如上用独立 `writeSession`。

- [ ] **Step 4: 写复核 API + worker 挂点**

新建 `backend/app/api/v1/document_relations_review.py`：

```python
"""文档↔本体自动关联的待复核 API（admin）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getAdminOnlyActor, getDb
from app.domain.schemas import DocEntityRelationCandidateRead

router = APIRouter(prefix="/document-relations-review", tags=["document-relations-review"])


@router.get("")
async def list_candidates(
    status: str | None = None,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
):
    rows = await listRelationCandidates(session, status=status)
    return [
        DocEntityRelationCandidateRead.model_validate(r, from_attributes=True).model_dump(mode="json")
        for r in rows
    ]


@router.post("/{candidateId}/review")
async def review_candidate(
    candidateId: int,
    body: CandidateReviewRequest,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
):
    row = await reviewRelationCandidate(
        session, candidateId=candidateId, accept=body.accept, reviewerId=_admin.userId,
    )
    return DocEntityRelationCandidateRead.model_validate(row, from_attributes=True).model_dump(mode="json")


@router.post("/extract")
async def extract(
    catalogId: int,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session_factory: ... = Depends(getSessionFactoryDep),
):
    llmClient = createClient(None)
    if llmClient is None:
        raise HTTPException(status_code=503, detail="LLM 客户端不可用")
    result = await extractAndRouteRelations(
        session_factory, catalogId=catalogId, llmClient=llmClient, extractedBy=_admin.userId,
    )
    return result
```

> ⚠️ **sessionFactory 依赖实测不存在**（`app/dependencies.py` 只有 `getDb`/`getSessionDep`，无 factory 依赖）⇒ 新增（放 `dependencies.py` 末尾）：

```python
def getSessionFactoryDep() -> async_sessionmaker[AsyncSession]:
    """worker/批处理型端点用的会话工厂（createRelation 自带 commit ⇒ 需独立 session）。"""
    from app.infrastructure.database import getSessionFactory

    return getSessionFactory()
```

> 端点签名用 `session_factory: async_sessionmaker[AsyncSession] = Depends(getSessionFactoryDep)`。
> ⚠️ `DocEntityRelationCandidateRead` 与 `CandidateReviewRequest`（`accept: bool`）加进 `domain/schemas.py`。

在 `document_worker.py:649-655` 旁追加（与 `runContractClauseExtractionGuarded` 并列）：

```python
    from app.services.document_relation_extraction_service import (
        runRelationExtractionGuarded,
    )

    await runRelationExtractionGuarded(session_factory, catalogId=catalogId)
```

- [ ] **Step 5: 跑集成测试确认通过**

```bash
cd backend && uv run pytest app/tests/integration/test_document_relation_extraction.py -q
```
Expected: 3 passed。

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/document_relation_extraction_service.py \
        backend/app/api/v1/document_relations_review.py \
        backend/app/workers/document_worker.py backend/app/main.py \
        backend/app/domain/schemas.py backend/app/dependencies.py \
        backend/app/tests/integration/test_document_relation_extraction.py
git commit -m "feat: 文档↔本体自动关联抽取（置信度分流 + 待复核 API + worker 挂点）"
```

---

# 批 2 · 按本体对象定位文档

### Task 2.1：entityKeys 构造 + buildDocumentContext 接线

**Files:**
- Create: `backend/app/services/knowledge_entity_keys.py`
- Modify: `backend/app/services/chat_document_context.py`（`buildDocumentContext` 加 `entityKeys` 参数）
- Modify: `backend/app/services/chat_service.py`（构造并传入）
- Test: `backend/app/tests/unit/test_knowledge_entity_keys.py`

**Interfaces:**
- Consumes: `self._ontology.listClasses/listMetrics/listProperties`（按 id 反查名称）、`pc.classes`（原始 `OntologyClass` 对象，带 `class_name`/`class_alias`）
- Produces:
  - `knowledge_entity_keys.py`:
    - `def classEntityKey(className: str) -> str` ⇒ `"ONTOLOGY_CLASS:DIM_SUPPLIER"`
    - `def metricEntityKey(metricName: str) -> str`
    - `def propertyEntityKey(className: str, propertyName: str) -> str` ⇒ `"ONTOLOGY_PROPERTY:DIM_PO.QTY"`
    - `def entityKeysFromRecall(classNames: Iterable[str], metricNames: Iterable[str], propertyKeys: Iterable[str]) -> list[str]` —— 大写化 + 去重 + 保序
  - `chat_document_context.buildDocumentContext(..., entityKeys: list[str] | None = None)` 并传给 `searchProcurementDocuments`

- [ ] **Step 1: 写失败的构造单测**

新建 `backend/app/tests/unit/test_knowledge_entity_keys.py`：

```python
"""本体召回结果 → entityKeys（"TYPE:KEY"，两侧大写）。"""

from __future__ import annotations

from app.services.knowledge_entity_keys import (
    classEntityKey,
    entityKeysFromRecall,
    metricEntityKey,
    propertyEntityKey,
)


def test_class_key_format() -> None:
    assert classEntityKey("DIM_SUPPLIER") == "ONTOLOGY_CLASS:DIM_SUPPLIER"


def test_metric_key_format() -> None:
    assert metricEntityKey("到货及时率") == "ONTOLOGY_METRIC:到货及时率"


def test_property_key_format() -> None:
    assert propertyEntityKey("DIM_PO", "QTY") == "ONTOLOGY_PROPERTY:DIM_PO.QTY"


def test_entity_keys_dedup_and_preserve_order() -> None:
    out = entityKeysFromRecall(
        classNames=["DIM_SUPPLIER", "DIM_PO"],
        metricNames=["到货及时率"],
        propertyKeys=["DIM_PO.QTY"],
    )
    assert out == [
        "ONTOLOGY_CLASS:DIM_SUPPLIER",
        "ONTOLOGY_CLASS:DIM_PO",
        "ONTOLOGY_METRIC:到货及时率",
        "ONTOLOGY_PROPERTY:DIM_PO.QTY",
    ]


def test_empty_inputs_yield_empty_list() -> None:
    assert entityKeysFromRecall([], [], []) == []
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/unit/test_knowledge_entity_keys.py -q
```
Expected: FAIL —— `ModuleNotFoundError`。

- [ ] **Step 3: 写构造模块**

新建 `backend/app/services/knowledge_entity_keys.py`：

```python
"""本体召回结果 → entityKeys（文档检索的「按本体对象定位」入参）。

匹配口径（``knowledge/document_search.py:68-88``）：``"TYPE:KEY"``、两侧大写、
元组必须完全相等 ⇒ 本模块输出大写形态。
"""

from __future__ import annotations

from typing import Iterable


def classEntityKey(className: str) -> str:
    return f"ONTOLOGY_CLASS:{className.strip().upper()}"


def metricEntityKey(metricName: str) -> str:
    return f"ONTOLOGY_METRIC:{metricName.strip().upper()}"


def propertyEntityKey(className: str, propertyName: str) -> str:
    return f"ONTOLOGY_PROPERTY:{className.strip().upper()}.{propertyName.strip().upper()}"


def entityKeysFromRecall(
    classNames: Iterable[str],
    metricNames: Iterable[str],
    propertyKeys: Iterable[str],
) -> list[str]:
    """按 类 → 指标 → 属性 顺序产出，去重保序。"""
    out: list[str] = []
    seen: set[str] = set()
    for key in (
        *(classEntityKey(n) for n in classNames),
        *(metricEntityKey(n) for n in metricNames),
        *(propertyEntityKey(*k.split(".", 1)) if "." in k else k for k in propertyKeys),
    ):
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out
```

- [ ] **Step 4: 接线 buildDocumentContext 与 chat_service**

`chat_document_context.py` 的 `buildDocumentContext` 签名加 `entityKeys: list[str] | None = None`，并透传：

```python
        evidence = await searchProcurementDocuments(
            session, user, query=question, topK=topK, entityKeys=entityKeys or None,
        )
```

`chat_service.py` 的 `_planAndGenerateSql`（`:1270` 附近，紧邻 wiki 块）：

```python
        # 按本体对象定位文档（G2）：召回的类/属性/指标 ⇒ entityKeys
        entityKeys = await self._buildEntityKeysFromRecall(session, pc)
        documentContext = await _documentContextForPlan(
            session, user, sub_question, dto.question, entityKeys=entityKeys,
        )
```

新增方法（放 `chat_service.py` wiki 块方法旁）：

```python
    async def _buildEntityKeysFromRecall(self, session: AsyncSession, pc: Any) -> list[str]:
        """召回的本体对象 ⇒ entityKeys（类名直接取自 pc.classes；属性/指标按 id 反查名称）。"""
        from app.services.knowledge_entity_keys import (
            classEntityKey, entityKeysFromRecall, metricEntityKey, propertyEntityKey,
        )

        classNames = [
            str(getattr(c, "class_name") or "").strip()
            for c in pc.classes if getattr(c, "class_name", None)
        ]
        scoredExtra = await self._recallExtraOntologyScores(
            session, getattr(pc, "question", "") or "", {"property", "metric"},
        )
        metricIds = [s.id for s in scoredExtra if s.type == "metric"]
        propIds = [s.id for s in scoredExtra if s.type == "property"]

        metricNames: list[str] = []
        if metricIds:
            from app.domain.models import OntologyMetric
            metricNames = list((await session.execute(
                select(OntologyMetric.metric_name).where(OntologyMetric.id.in_(metricIds))
            )).scalars().all())

        propKeys: list[str] = []
        if propIds:
            from app.domain.models import OntologyClass, OntologyProperty
            propKeys = [
                f"{cn}.{pn}" for cn, pn in (await session.execute(
                    select(OntologyClass.class_name, OntologyProperty.property_name)
                    .join(OntologyProperty, OntologyProperty.class_id == OntologyClass.id)
                    .where(OntologyProperty.id.in_(propIds))
                )).all()
            ]

        return entityKeysFromRecall(classNames, metricNames, propKeys)
```

> ⚠️ `_recallExtraOntologyScores(session, question, types)` 需要 question ⇒ `pc` 上若无 question 字段，则把 question 作为方法参数传入（签名带 `question: str`）。
> ⚠️ `_documentContextForPlan` 签名同步加 `entityKeys` keyword-only 参数并透传。

- [ ] **Step 5: 跑测试确认通过**

```bash
cd backend && uv run pytest app/tests/unit/test_knowledge_entity_keys.py -q
uv run pytest app/tests/integration/ -k "document_context or chat" -q   # 回归
```
Expected: 构造单测 PASS；回归无新增红。

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/knowledge_entity_keys.py \
        backend/app/services/chat_document_context.py backend/app/services/chat_service.py \
        backend/app/tests/unit/test_knowledge_entity_keys.py
git commit -m "feat: 按本体对象定位文档 —— 召回结果转 entityKeys 传给文档检索"
```

---

# 批 3 · 本体口径进 prompt

### Task 3.1：类 description 渲染 + 指标契约补字段

**Files:**
- Modify: `backend/app/services/nl2sql_schema.py:348`（类 description）
- Modify: `backend/app/services/kpi_contract_builder.py:149-193`（指标三字段）
- Test: `backend/app/tests/unit/test_nl2sql_schema_class_description.py`

**Interfaces:**
- Consumes: `buildSchemaText`（`nl2sql_schema.py:294`）、`renderContractEntry`（`kpi_contract_builder.py:149`）
- Produces: 类头之后出现 `  说明: …` 行（有 description 时）；契约条目新增 `过滤表达式` / `时间粒度` / `时间列` 三行（有值时）

- [ ] **Step 1: 写失败的渲染单测**

新建 `backend/app/tests/unit/test_nl2sql_schema_class_description.py`：

```python
"""类级 description 进 schema 文本（G4）。"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.nl2sql_schema import buildSchemaText


def _cls(**overrides):
    base = dict(
        id=1, class_name="DIM_PO", class_alias="采购订单",
        description=None, source_table="PORDER", version=1,
        valid_from=None, valid_to=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_description_rendered_when_present() -> None:
    text = buildSchemaText([_cls(description="采购订单主表，一行一订单")], [])
    assert "说明: 采购订单主表" in text


def test_description_absent_yields_no_empty_line() -> None:
    text = buildSchemaText([_cls(description=None)], [])
    assert "说明:" not in text
```

> ⚠️ `buildSchemaText` 的**真实签名与类属性集合**以 `nl2sql_schema.py:294` 为准（本测试的 `_cls` 形状按真实所需字段调整——实施时先看 `buildSchemaText` 访问了哪些属性，缺的补进 `_cls`）。

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/unit/test_nl2sql_schema_class_description.py -q
```
Expected: FAIL —— `"说明:" not in text`。

- [ ] **Step 3: 写渲染（G4-类）**

`nl2sql_schema.py:348`（`blocks.append(header)` 之后、`blocks.append("  Columns:")` 之前）插入：

```python
        if cls.description:
            blocks.append(f"  说明: {_sanitizeSchemaField(cls.description)}")
```

- [ ] **Step 4: 指标契约补三字段（G4-指标）**

`kpi_contract_builder.py`：
- `ContractEntry`（`:93-113`）加三个字段：`filter_expression: str | None = None`、`time_grain: str | None = None`、`time_column: str | None = None`
- 填充点（`:431-449`，从 `OntologyMetric` 合并处）加三行赋值
- `renderContractEntry`（`:149-193`）追加：

```python
    if entry.filter_expression:
        lines.append(f"  - 固定过滤条件：{_clipField(entry.filter_expression)}")
    if entry.time_grain:
        lines.append(f"  - 时间粒度：{_clipField(entry.time_grain)}")
    if entry.time_column:
        lines.append(f"  - 时间列：{_clipField(entry.time_column)}")
```

- [ ] **Step 5: 跑测试确认通过 + 回归**

```bash
cd backend && uv run pytest app/tests/unit/test_nl2sql_schema_class_description.py -q
uv run pytest app/tests/unit -k "kpi_contract or schema_text" -q      # 回归：契约渲染既有断言
```
Expected: 新用例 PASS；既有 KPI 契约测试若有「条目行数」断言需**同步**（披露面扩大 ⇒ 集合相等型断言必红，改断言不改实现）。

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/nl2sql_schema.py \
        backend/app/services/kpi_contract_builder.py \
        backend/app/tests/unit/test_nl2sql_schema_class_description.py
git commit -m "feat: 本体口径进 prompt —— 类 description 渲染 + 指标三字段进契约"
```

---

# 批 4 · SQL 阶段注入 + 开关灰度

### Task 4.1：documentContext 透传进 SQL 阶段（6 处）

**Files:**
- Modify: `backend/app/services/nl2sql_service.py:699-724`（`generateSql` 签名）+ `:801-806`（调用）+ `:464-478`（门面同步）
- Modify: `backend/app/services/nl2sql_prompts.py:479-489`（`_buildSystemPrompt` 签名）+ `:492-548`（拼接）
- Modify: `backend/app/services/chat_service.py:1663`（`_twoStageGenerate` 签名）+ `:1737-1749`（`generateSql` 实参）
- Test: `backend/app/tests/integration/test_sql_stage_document_context.py`

**Interfaces:**
- Consumes: `planDocumentContext`（`chat_service.py:1292` 已算出，目前只进计划阶段）
- Produces: `generateSql(..., documentContext: str | None = None)` —— SQL 阶段 system prompt 末尾出现文档依据块

- [ ] **Step 1: 写失败的集成测试**

新建 `backend/app/tests/integration/test_sql_stage_document_context.py`：

```python
"""SQL 生成阶段是否真的拿到文档依据（断言实参，非断言 LLM 输出）。"""

from __future__ import annotations

import pytest

from app.services import nl2sql_service as nl2sql_module
from app.services import nl2sql_prompts


@pytest.mark.asyncio
async def test_generate_sql_forwards_document_context(monkeypatch) -> None:
    """generateSql 必须把 documentContext 传给 _buildSystemPrompt。"""
    captured: dict = {}

    def fakeBuild(systemPromptArgs, *args, **kwargs):
        captured["documentContext"] = kwargs.get("documentContext")
        return "PROMPT"

    monkeypatch.setattr(nl2sql_prompts, "_buildSystemPrompt", fakeBuild)
    # 用最小实参调 generateSql（LLM client 注入假对象即可，断言点在 prompt 构造）
    ...
```

> ⚠️ `generateSql` 依赖模型配置/客户端/计划对象 —— 集成测试里用**最小桩**（fake client 返回合法 SQL JSON）驱动到 `_buildSystemPrompt` 调用点即可；桩的形状按 `generateSql` 内部实际访问的属性调整。**备选**：直接单测 `_buildSystemPrompt(..., documentContext="X")` 断言输出含块，再以集成测试断言 `generateSql` 实参透传（monkeypatch `_buildSystemPrompt`）。

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/integration/test_sql_stage_document_context.py -q
```
Expected: FAIL —— `documentContext` 为 None（参数不存在）。

- [ ] **Step 3: 六处透传**

按设计稿 §G3 表逐处改（全部为加参数 + 透传）：

1. `nl2sql_service.py:699` `generateSql` 签名加 `documentContext: str | None = None`
2. `nl2sql_service.py:801-806` `_buildSystemPrompt(...)` 调用追加 `documentContext=documentContext`
3. `nl2sql_prompts.py:479-489` `_buildSystemPrompt` 签名加 `documentContext: str | None = None`
4. `nl2sql_prompts.py:492-548` 拼块区新增：

```python
    documentPart = ""
    if documentContext:
        documentPart = (
            "\n### 文档依据（口径/规则来源；不得据此改写查询结果数值）\n"
            + wrapUntrusted(UntrustedLabel.DOCUMENT_CONTEXT, documentContext)
            + "\n"
        )
```
   并在 return 串中 `fewShotPart` 之后插入 `documentPart`。
5. `chat_service.py:1663` `_twoStageGenerate` 签名加 `documentContext: str | None = None`，`_callWithFallback` 的 `generateSql` lambda 里透传
6. `chat_service.py:1737-1749` `generateSql(...)` 实参追加 `documentContext=planDocumentContext`

**门面同步**（`nl2sql_service.py:464-478`）：`Nl2SqlService._buildSystemPrompt` 副本同样加参数并透传（**漏了 ⇒ 静默吞参**）。

- [ ] **Step 4: 跑测试确认通过 + 回归**

```bash
cd backend && uv run pytest app/tests/integration/test_sql_stage_document_context.py -q
uv run pytest app/tests/unit -k "nl2sql" -q      # 回归：nl2sql 全部单测
```
Expected: PASS；nl2sql 既有单测**净新增红 0**（prompt 快照类断言若有固定串需同步）。

- [ ] **Step 5: 提交**

```bash
git add backend/app/services/nl2sql_service.py \
        backend/app/services/nl2sql_prompts.py backend/app/services/chat_service.py \
        backend/app/tests/integration/test_sql_stage_document_context.py
git commit -m "feat: 文档依据进 SQL 生成阶段（六处透传 + SQL prompt 新块）"
```

---

# 批 5 · 前端复核页 + 收尾

### Task 5.1：待复核关联确认页

**Files:**
- Create: `frontend/src/api/documentRelationsReview.ts`
- Create: `frontend/src/pages/DocumentRelationReviewPage.tsx`
- Modify: `frontend/src/App.tsx`（路由）
- Modify: `backend/scripts/seed_menu_config.py`（菜单项）
- Test: `frontend/src/tests/documentRelationReview.test.tsx`

**Interfaces:**
- Consumes: `GET /api/v1/document-relations-review?status=` / `POST .../{id}/review`（Task 1.3）
- Produces: `/admin/document-relations-review` 页面：待复核列表（文档号 / 对象类型 / key / 置信度 / 理由）+ 确认/否决按钮

- [ ] **Step 1: 写失败的前端测试**

新建 `frontend/src/tests/documentRelationReview.test.tsx`：① 渲染待复核列表（mock API 返回 2 行）② 点「接受」调 review API 且行消失 ③ confidence 高亮（≥0.85 绿 / <0.85 橙）。

- [ ] **Step 2: 跑测试确认失败**

```bash
cd frontend && npx vitest run src/tests/documentRelationReview.test.tsx
```
Expected: FAIL（页面不存在）。

- [ ] **Step 3: 写 API client + 页面 + 路由 + 菜单**

API client（`httpClient` 信封范式）+ 页面（`useTablePagination` + antd Table）+ `App.tsx` 路由 `/admin/document-relations-review` + `seed_menu_config.py` 菜单项（挂在「企业 Wiki」段或「业务基础信息」段，`sort_order` 顺延）。

> ⚠️ **菜单 seed 改动 = CI 面**（菜单家族记忆）：seed 行数断言与前端路由对齐守卫会红 ⇒ **双侧同步改**（`seed_menu_config.py` + `test_seed_menu_config.py` 的 `frontend_routes` 清单），否则 exit 6。

- [ ] **Step 4: 跑测试确认通过**

```bash
cd frontend && npx vitest run src/tests/documentRelationReview.test.tsx && npx tsc -b
cd backend && uv run pytest app/tests/integration/test_seed_menu_config.py -q
```
Expected: 全绿。

- [ ] **Step 5: 提交**

```bash
git add frontend/src/api/documentRelationsReview.ts \
        frontend/src/pages/DocumentRelationReviewPage.tsx \
        frontend/src/App.tsx frontend/src/tests/documentRelationReview.test.tsx \
        backend/scripts/seed_menu_config.py backend/app/tests/integration/test_seed_menu_config.py
git commit -m "feat: 待复核关联确认页（admin）+ 菜单"
```

---

### Task 5.2：变更记录 + wiki + 回归

**Files:**
- Create: `Harness/changes/2026-12-08-ontology-driven-knowledge-nl2sql/summary.md`
- Modify: `Harness/wiki/data-model.md`（`document_entity_relation_candidate` 条目）
- Modify: `Harness/wiki/operations-runbook.md`（两个开关的灰度顺序 + 自动关联怎么看/怎么关）

- [ ] **Step 1: 变更记录**（9 段 + frontmatter；迁移版本 0200；MEMORY 行）
- [ ] **Step 2: wiki 更新**（表条目 + 运维段）
- [ ] **Step 3: 回归**

```bash
cd backend
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@127.0.0.1:5434/qa_metadata_test_ontonl2sql'
export TEST_NEO4J_URI='bolt://127.0.0.1:7688'
export TEST_NEO4J_PASSWORD='qa_neo4j_dev_2026'
uv run pytest app/tests/integration/test_doc_relation_candidate_table.py \
               app/tests/integration/test_document_relation_extraction.py \
               app/tests/unit/test_document_relation_extraction_prompt.py \
               app/tests/unit/test_knowledge_entity_keys.py \
               app/tests/unit/test_nl2sql_schema_class_description.py \
               app/tests/integration/test_sql_stage_document_context.py -q
uv run alembic check
```
Expected: 全绿；`alembic check` 无漂移。

**关键回归红线**：两个注入开关都关（默认态）时，问答 prompt **逐字不变**。

- [ ] **Step 4: 提交**

```bash
git add Harness/changes/2026-12-08-ontology-driven-knowledge-nl2sql/summary.md \
        Harness/wiki/data-model.md Harness/wiki/operations-runbook.md
git commit -m "docs: 通用知识增强 NL2SQL 变更记录 + wiki"
```

---

## 交付顺序与依赖

```
批1 (Task 1.1 → 1.2 → 1.3)   自动关联：表 → 解析 → service+worker 挂点+复核 API
批2 (Task 2.1)                 按对象定位：entityKeys 构造 + 接线
批3 (Task 3.1)                 本体口径进 prompt
批4 (Task 4.1)                 SQL 阶段注入（6 处透传）+ 开关灰度
批5 (Task 5.1 → 5.2)           前端复核页 + 变更记录 + 回归
```

**每批独立可验收**：批 1 ⇒ 解析后自动产出关联（高置信自动/低置信待复核）；批 2 ⇒ 问句召回类 X 后文档检索只命中与 X 关联的文档；批 3 ⇒ schema 文本带类说明；批 4 ⇒ 开关开启后 SQL 阶段 prompt 含文档依据、关闭时逐字不变；批 5 ⇒ 复核页可用 + 合规闭环。

## 不做（本批外）

- 通用规则引擎 / 脚本化判据（另路：条款判据设计稿保留）
- 语义快照路径的类 description 同步（快照已携带，渲染补齐后自动生效）
- `document_entity_relation` 的 FK 化（按名软关联是刻意取舍）
- 删/改 `wiki_ontology_link` 链路（wiki 注入照旧独立运行）
- 生产部署 / 开关翻转（本批只合代码，灰度由用户执行）
- 触发式重新抽取（存量 36 篇文档的批量补抽 = 发版后人工触发端点，本批不自动跑）
