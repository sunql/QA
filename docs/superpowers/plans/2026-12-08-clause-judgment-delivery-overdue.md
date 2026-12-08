> ⚠️ **已被取代（2026-12-08）**：本稿走的是「条款判据 + 到货逾期垂直切片」路线，
> 与用户最终澄清的期望不符 —— 用户要的是**通用**的知识增强 NL2SQL 链路
> （文档知识 × 本体 → SQL → 结果 × 文档知识 → 分析），不绑定具体业务场景。
> 现行设计 = [本体驱动的通用知识增强 NL2SQL](2026-12-08-ontology-driven-knowledge-augmented-nl2sql-design.md)；
> 本稿保留作对照（判据化是「可复现结论」路线的素材，通用链路跑通后可作第二层）。

# 合同交期判据 → 到货逾期判定 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让合同文档里的交期条款成为采购订单行分析的判据，产出「合同口径逾期 + 口径偏差 + 可回溯原文的依据」。

**Architecture:** 三层解耦 —— 证据层（已有 `contract_clause_candidate`，含页码/块锚点/四眼）→ 判据层（新增 `clause_judgment`，结构化规则 + 复核状态 + 供应商级适用键 + 本体弱关联）→ 计算层（新增判定服务，按供应商取生效判据做**纯函数**计算，产出结论与依据链）。不替换现有逾期口径（并列输出）。

**Tech Stack:** Python 3.12 / SQLAlchemy 2.x async / Alembic / FastAPI / PostgreSQL（真实 PG 测试库）/ oracledb（只读适配器）/ pytest + pytest-asyncio / React + antd + vitest。

**设计稿（SSOT）：** `docs/superpowers/specs/2026-12-08-clause-judgment-delivery-overdue-design.md`

---

## Global Constraints

以下约束适用于**每个** Task，违反即视为实现错误：

1. **不可变优先**：服务层返回新对象，不原地改传入对象；ORM 行在提交前不改共享状态。
2. **fail-closed**：任何不确定（无判据 / 判据冲突 / 条款非 ACCEPTED / 抽取失败 / 口令为空 / 基准字段非法）⇒ **不产出结论、不猜**，返回显式状态码。
3. **LLM 输出绝不进 SQL**：LLM 只能产出**受控枚举**（`judgment_kind` / `params.basis` / `scope_key`）；物理列一律经 `ResolvedBinding.column(propertyName)` 解析（`backend/app/services/ontology_binding_resolver.py:77`，未知属性抛 `BindingResolutionError`）。
4. **密级复核**：引用证据时按当前权限再校验（复用 `backend/app/services/document_clearance.py` 与 `document_service.getDocument`），引用不是绕过权限的后门。
5. **无 DDL 之外的破坏性操作**：本批唯一迁移 `0200` 是纯新增表（零数据回填），downgrade 即 drop 表。
6. **不新增依赖**；不引入通用规则引擎；判据形态收敛为 3 种（`DAYS_WITHIN` / `RATIO` / `BOOLEAN`）。
7. **测试一律真实 PG**（仓内硬规：禁 sqlite）；判定层用**假适配器**注入，**不依赖 Oracle 连通**（本地/生产都可能连不到业务库）。
8. **命名**：Python `camelCase` 函数 / `PascalCase` 类 / `UPPER_SNAKE_CASE` 常量；ORM 字段 `snake_case`；前端 TS 类型 `PascalCase`、函数 `camelCase`。
9. **提交粒度**：每个 Task 一次提交，commit message 用 `<type>: <描述>`。

## 环境事实（实施前核对）

```bash
# 后端测试库（真实 PG，qa-pg-a1:5434，库名必须 qa_metadata_test*）
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@127.0.0.1:5434/qa_metadata_test_clausejudgment'
export TEST_NEO4J_URI='bolt://127.0.0.1:7688'
export TEST_NEO4J_PASSWORD='qa_neo4j_dev_2026'
cd backend && uv run pytest app/tests/unit/test_x.py -q
```

- 迁移 head 现状 = **0199**（`backend/alembic/versions/0199_home_dashboard.py`）⇒ 本批新迁移 **0200**。
- 判定读取路径的唯一数据源硬规则：`THBI_DATASOURCE_ID = 1` / `THBI_SCHEMA_NAME = "THBI"`（`ontology_binding_resolver.py:43-46`）。
- 到货欠交明细端点：`GET /api/v1/procurement/pending-delivery/lines`（`backend/app/api/v1/procurement_analytics.py:231`，router 注册于 `/api/v1/procurement`）。
- 合同条款端点族：`/api/v1/contract-clauses/...`（`backend/app/api/v1/contract_clauses.py:33`）。
- 前端页面：`ContractClauseReviewPage.tsx`（条款复核）、`ProcurementPendingDeliveryPage.tsx`（到货欠交明细）。

---

## 文件结构（改动清单）

| 文件 | 动作 | 职责 |
|---|---|---|
| `backend/alembic/versions/0200_clause_judgment.py` | 新建 | 建表 + 3 索引 + CHECK |
| `backend/app/domain/contract_clause_models.py` | 改 | 新增 `ClauseJudgment` ORM（与 `ContractClauseCandidate` 同文件，列序对称） |
| `backend/app/services/clause_judgment_service.py` | 新建 | 判据抽取/解析/复核/查询（不碰 LLM 调用本身，LLM 调用复用 `contract_clause_prompt` 模式） |
| `backend/app/services/clause_judgment_prompt.py` | 新建 | LLM 提示词 + JSON 解析 + 白名单校验（纯函数，可单测） |
| `backend/app/services/delivery_judgment_service.py` | 新建 | 判定纯函数 + 编排（取判据 → 计算 → 证据链） |
| `backend/app/api/v1/contract_clauses.py` | 改 | 判据抽取/复核/查询端点 |
| `backend/app/api/v1/procurement_analytics.py` | 改 | 判定查询端点 + 欠交明细三列 |
| `backend/app/tests/unit/test_clause_judgment_prompt.py` | 新建 | 抽取解析与白名单单测 |
| `backend/app/tests/unit/test_delivery_judgment_service.py` | 新建 | 判定纯函数单测 |
| `backend/app/tests/integration/test_clause_judgment_api.py` | 新建 | 抽取→复核→生效集成测试（真实 PG） |
| `frontend/src/api/contractClauses.ts` | 改 | 判据 API client |
| `frontend/src/pages/ContractClauseReviewPage.tsx` | 改 | 抽取入口 + 判据列表 + 确认/否决 |
| `frontend/src/pages/ProcurementPendingDeliveryPage.tsx` | 改 | 三列 + 依据抽屉 |
| `frontend/src/tests/contractClauseJudgment.test.tsx` | 新建 | 前端判据交互测试 |
| `Harness/changes/2026-12-08-clause-judgment-delivery-overdue/summary.md` | 新建 | 变更记录（按 `Harness/rules/变更记录强制规范.md` 9 段） |

---

# 批 1 · 判据底座

### Task 1.1：`clause_judgment` 表 + ORM + 迁移 0200

**Files:**
- Create: `backend/alembic/versions/0200_clause_judgment.py`
- Modify: `backend/app/domain/contract_clause_models.py`（追加 `ClauseJudgment`）
- Test: `backend/app/tests/integration/test_clause_judgment_table.py`

**Interfaces:**
- Consumes: `ContractClauseCandidate`（同文件，`id` 主键）、`Base` / `TimestampMixin`（`backend/app/domain/models.py`）
- Produces: ORM `ClauseJudgment`（表 `clause_judgment`），字段与索引见下方代码；供 Task 1.2/1.3 使用。

- [ ] **Step 1: 写失败的迁移测试**

新建 `backend/app/tests/integration/test_clause_judgment_table.py`：

```python
"""clause_judgment 表结构（真实 PG）。"""

from __future__ import annotations

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.contract_clause_models import ClauseJudgment


async def test_table_exists_with_expected_columns(dbSession: AsyncSession) -> None:
    rows = (await dbSession.execute(text(
        "select column_name, data_type from information_schema.columns "
        "where table_name = 'clause_judgment' order by column_name"
    ))).all()
    assert rows, "clause_judgment 表不存在"
    names = {r[0] for r in rows}
    assert {
        "id", "clause_candidate_id", "judgment_kind", "params", "scope_type",
        "scope_key", "target_entity_type", "target_entity_key", "status",
        "extracted_by", "reviewed_by", "reviewed_time", "created_time", "updated_time",
    } <= names


async def test_status_and_kind_checks(dbSession: AsyncSession) -> None:
    from app.domain.models import ContractClauseCandidate
    candidate = ContractClauseCandidate(
        catalog_id=1, version_id=1, status="ACCEPTED", clause_type="date",
        title="t", content="c", llm_model="m", evidence_refs=[{"x": 1}],
    )
    dbSession.add(candidate)
    await dbSession.flush()

    dbSession.add(ClauseJudgment(
        clause_candidate_id=candidate.id, judgment_kind="DAYS_WITHIN",
        params={"days": 30, "basis": "ORDER_DATE"}, scope_type="supplier",
        scope_key="D135", status="DRAFT", extracted_by="u1",
    ))
    await dbSession.commit()

    from sqlalchemy.exc import IntegrityError
    dbSession.add(ClauseJudgment(
        clause_candidate_id=candidate.id, judgment_kind="BOGUS",
        params={}, scope_type="supplier", scope_key="D135", status="DRAFT",
    ))
    with pytest.raises(IntegrityError):
        await dbSession.commit()
    await dbSession.rollback()
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/integration/test_clause_judgment_table.py -q
```
Expected: FAIL —— `ImportError: cannot import name 'ClauseJudgment'`。

- [ ] **Step 3: 写迁移 0200**

新建 `backend/alembic/versions/0200_clause_judgment.py`（**`down_revision = "0199"`**）：

```python
"""0200：合同条款判据（clause_judgment）—— 把条款原文翻译成可判定的结构化规则。

判据 = 证据（条款候选）+ 结构化参数 + 复核状态 + 适用键 + 本体弱关联。
纯新增表，零数据回填 ⇒ downgrade = drop 表。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0200"
down_revision = "0199"
branch_labels = None
depends_on = None

_TABLE = "clause_judgment"
_KIND_CHECK = (
    "judgment_kind IN ('DAYS_WITHIN','RATIO','BOOLEAN')"
)
_STATUS_CHECK = "status IN ('DRAFT','CONFIRMED','REJECTED')"
_SCOPE_CHECK = "scope_type = 'supplier'"
_PARAMS_CHECK = "jsonb_typeof(params) = 'object'"
_TARGET_CHECK = (
    "target_entity_type IS NULL OR "
    "target_entity_type IN ('class','property','metric')"
)


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("clause_candidate_id", sa.BigInteger(), nullable=False),
        sa.Column("judgment_kind", sa.String(length=20), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("scope_type", sa.String(length=20), nullable=False),
        sa.Column("scope_key", sa.String(length=100), nullable=False),
        sa.Column("target_entity_type", sa.String(length=20), nullable=True),
        sa.Column("target_entity_key", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="DRAFT"),
        sa.Column("extracted_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["clause_candidate_id"],
            ["contract_clause_candidate.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(_KIND_CHECK, name="ck_clause_judgment_kind"),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_clause_judgment_status"),
        sa.CheckConstraint(_SCOPE_CHECK, name="ck_clause_judgment_scope_type"),
        sa.CheckConstraint(_PARAMS_CHECK, name="ck_clause_judgment_params_object"),
        sa.CheckConstraint(_TARGET_CHECK, name="ck_clause_judgment_target_type"),
    )
    op.create_index(
        "uq_clause_judgment_scope",
        _TABLE,
        ["clause_candidate_id", "scope_type", "scope_key", "judgment_kind"],
        unique=True,
        postgresql_where=sa.text("status = 'CONFIRMED'"),
    )
    op.create_index(
        "ix_clause_judgment_lookup",
        _TABLE,
        ["scope_type", "scope_key"],
        unique=False,
        postgresql_where=sa.text("status = 'CONFIRMED'"),
    )
    op.create_index(
        "ix_clause_judgment_target",
        _TABLE,
        ["target_entity_type", "target_entity_key"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_clause_judgment_target", table_name=_TABLE)
    op.drop_index("ix_clause_judgment_lookup", table_name=_TABLE)
    op.drop_index("uq_clause_judgment_scope", table_name=_TABLE)
    op.drop_table(_TABLE)
```

- [ ] **Step 4: 写 ORM**

在 `backend/app/domain/contract_clause_models.py` **末尾**追加（与 `ContractClauseCandidate` 同文件，列序与迁移一致）：

```python
class ClauseJudgment(Base, TimestampMixin):
    """合同条款判据：把条款原文（证据）翻译成可判定的结构化规则。

    与 ``ContractClauseCandidate`` 的分工：候选回答「合同第几页第几条说了什么」
    （证据），判据回答「交期多少天」（可执行规则）。两者解耦 ⇒ 判据可增量补抽，
    不必重审条款。

    ⚠️ ``params.basis`` 是**本体属性名**，由 LLM 抽取 ⇒ 绝不直接拼进 SQL；
    物理列一律经 ``ResolvedBinding.column(propertyName)`` 解析（未知属性 fail-closed）。
    """

    __tablename__ = "clause_judgment"

    __table_args__ = (
        sa.Index(
            "uq_clause_judgment_scope",
            "clause_candidate_id", "scope_type", "scope_key", "judgment_kind",
            unique=True,
            postgresql_where=sa.text("status = 'CONFIRMED'"),
        ),
        sa.Index(
            "ix_clause_judgment_lookup",
            "scope_type", "scope_key",
            postgresql_where=sa.text("status = 'CONFIRMED'"),
        ),
        sa.Index(
            "ix_clause_judgment_target",
            "target_entity_type", "target_entity_key",
        ),
        sa.CheckConstraint(JUDGMENT_KIND_CHECK, name="ck_clause_judgment_kind"),
        sa.CheckConstraint(JUDGMENT_STATUS_CHECK, name="ck_clause_judgment_status"),
        sa.CheckConstraint(JUDGMENT_SCOPE_TYPE_CHECK, name="ck_clause_judgment_scope_type"),
        sa.CheckConstraint(JUDGMENT_PARAMS_OBJECT_CHECK, name="ck_clause_judgment_params_object"),
        sa.CheckConstraint(JUDGMENT_TARGET_TYPE_CHECK, name="ck_clause_judgment_target_type"),
        sa.ForeignKeyConstraint(
            ["clause_candidate_id"],
            ["contract_clause_candidate.id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    clause_candidate_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    judgment_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    params: Mapped[dict] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False
    )
    scope_type: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(100), nullable=False)
    target_entity_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    target_entity_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    extracted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

同文件顶部补常量（与迁移文本**逐字一致**）：

```python
JUDGMENT_KIND_CHECK = "judgment_kind IN ('DAYS_WITHIN','RATIO','BOOLEAN')"
JUDGMENT_STATUS_CHECK = "status IN ('DRAFT','CONFIRMED','REJECTED')"
JUDGMENT_SCOPE_TYPE_CHECK = "scope_type = 'supplier'"
JUDGMENT_PARAMS_OBJECT_CHECK = "jsonb_typeof(params) = 'object'"
JUDGMENT_TARGET_TYPE_CHECK = (
    "target_entity_type IS NULL OR "
    "target_entity_type IN ('class','property','metric')"
)
```

> ⚠️ `BigIntPk` / `BigIntFk` / `JSON` / `postgresql` 若该文件未导入，按 `ContractClauseCandidate` 的写法补齐导入（**不要**另起新文件）。

- [ ] **Step 5: 跑迁移与测试确认通过**

```bash
cd backend
export DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@127.0.0.1:5434/qa_metadata_test_clausejudgment'
uv run alembic upgrade head
uv run pytest app/tests/integration/test_clause_judgment_table.py -q
uv run alemic check        # 迁移 ⇄ ORM 无漂移
```
Expected: 迁移到 0200；用例 PASS；`alembic check` 输出 `No new upgrade operations detected`。

- [ ] **Step 6: 提交**

```bash
git add backend/alembic/versions/0200_clause_judgment.py \
        backend/app/domain/contract_clause_models.py \
        backend/app/tests/integration/test_clause_judgment_table.py
git commit -m "feat: clause_judgment 表（0200）+ ORM —— 条款判据底座"
```

---

### Task 1.2：判据抽取（LLM → 结构化 + 白名单校验）

**Files:**
- Create: `backend/app/services/clause_judgment_prompt.py`
- Create: `backend/app/services/clause_judgment_service.py`
- Test: `backend/app/tests/unit/test_clause_judgment_prompt.py`

**Interfaces:**
- Consumes: `ContractClauseCandidate`（Task 1.1 同文件）、`BaseLlmClient.complete(messages, *, model=None, temperature=None, maxTokens=None) -> LlmResponse`（`backend/app/infrastructure/llm/base_client.py:94`）、`stripJsonFence` + `LlmMessage`（`contract_clause_prompt.py` 已用同款）
- Produces:
  - `clause_judgment_prompt.py`:
    - `JUDGMENT_KINDS: frozenset[str]` = `{"DAYS_WITHIN","RATIO","BOOLEAN"}`
    - `BASIS_BY_KIND: dict[str, frozenset[str]]` = `{"DAYS_WITHIN": {"ORDER_DATE","PO_DATE"}, "RATIO": {"RECEIVED_QTY","ORDER_AMOUNT"}, "BOOLEAN": {"RECEIVED_FLAG","DOC_PRESENT"}}`
    - `MAX_DAYS = 3650`
    - `class JudgmentFormatError(Exception)`
    - `def parseJudgmentDraft(raw: Mapping[str, Any]) -> dict[str, Any]` —— 校验并返回 `{"judgment_kind","params","scope_key","target_entity_type","target_entity_key"}`；非法抛 `JudgmentFormatError`
  - `clause_judgment_service.py`:
    - `async def extractClauseJudgment(session: AsyncSession, *, candidateId: int, llmClient: BaseLlmClient, modelId: int | None = None, extractedBy: str) -> ClauseJudgment` —— 落 `status="DRAFT"`

- [ ] **Step 1: 写失败的解析单测**

新建 `backend/app/tests/unit/test_clause_judgment_prompt.py`：

```python
"""判据抽取的解析与白名单校验（纯函数）。"""

from __future__ import annotations

import pytest

from app.services.clause_judgment_prompt import (
    BASIS_BY_KIND,
    JudgmentFormatError,
    parseJudgmentDraft,
)


def test_parses_days_within_draft() -> None:
    draft = parseJudgmentDraft({
        "judgmentKind": "DAYS_WITHIN",
        "params": {"days": 30, "basis": "ORDER_DATE"},
        "scopeKey": "D135",
        "targetEntityType": "property",
        "targetEntityKey": "EXP_RCV_DATE",
    })
    assert draft["judgment_kind"] == "DAYS_WITHIN"
    assert draft["params"] == {"days": 30, "basis": "ORDER_DATE"}
    assert draft["scope_key"] == "D135"
    assert draft["target_entity_type"] == "property"


def test_rejects_unknown_kind() -> None:
    with pytest.raises(JudgmentFormatError):
        parseJudgmentDraft({
            "judgmentKind": "WHATEVER", "params": {},
            "scopeKey": "D135",
        })


def test_rejects_basis_outside_allowlist() -> None:
    """LLM 输出的 basis 必须是受控枚举 —— 绝不能是任意 SQL 片段。"""
    with pytest.raises(JudgmentFormatError):
        parseJudgmentDraft({
            "judgmentKind": "DAYS_WITHIN",
            "params": {"days": 30, "basis": "1); DROP TABLE x--"},
            "scopeKey": "D135",
        })


def test_rejects_non_positive_days() -> None:
    with pytest.raises(JudgmentFormatError):
        parseJudgmentDraft({
            "judgmentKind": "DAYS_WITHIN",
            "params": {"days": 0, "basis": "ORDER_DATE"},
            "scopeKey": "D135",
        })


def test_rejects_ratio_out_of_range() -> None:
    with pytest.raises(JudgmentFormatError):
        parseJudgmentDraft({
            "judgmentKind": "RATIO",
            "params": {"ratio": 1.5, "basis": "ORDER_AMOUNT"},
            "scopeKey": "D135",
        })


def test_rejects_missing_scope_key() -> None:
    with pytest.raises(JudgmentFormatError):
        parseJudgmentDraft({
            "judgmentKind": "DAYS_WITHIN",
            "params": {"days": 30, "basis": "ORDER_DATE"},
            "scopeKey": "",
        })


def test_allowlist_covers_all_kinds() -> None:
    assert set(BASIS_BY_KIND) == {"DAYS_WITHIN", "RATIO", "BOOLEAN"}
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/unit/test_clause_judgment_prompt.py -q
```
Expected: FAIL —— `ModuleNotFoundError: No module named 'app.services.clause_judgment_prompt'`。

- [ ] **Step 3: 写解析与提示词模块**

新建 `backend/app/services/clause_judgment_prompt.py`：

```python
"""判据抽取：LLM 提示词 + 回复解析 + 白名单校验。

⚠️ **安全边界**：LLM 的输出只允许落在受控枚举内 ——
``judgment_kind`` ∈ 3 种、``params.basis`` ∈ 每种各自的属性名白名单、
``scope_key`` 为供应商码（须由调用方对字典校验）。
解析失败 ⇒ 抛 ``JudgmentFormatError`` ⇒ **不落库**（fail-closed）。
"""

from __future__ import annotations

from typing import Any, Mapping

JUDGMENT_KINDS: frozenset[str] = frozenset({"DAYS_WITHIN", "RATIO", "BOOLEAN"})

#: 每种判据允许的**本体属性名**（物理列由 ResolvedBinding.column 解析，不经字符串拼接）。
BASIS_BY_KIND: dict[str, frozenset[str]] = {
    "DAYS_WITHIN": frozenset({"ORDER_DATE", "PO_DATE"}),
    "RATIO": frozenset({"RECEIVED_QTY", "ORDER_AMOUNT"}),
    "BOOLEAN": frozenset({"RECEIVED_FLAG", "DOC_PRESENT"}),
}

MAX_DAYS = 3650
MAX_SCOPE_KEY_LEN = 100

_TARGET_TYPES = frozenset({"class", "property", "metric"})

_SYSTEM_PROMPT = (
    "你是合同条款结构化助手。只输出 JSON 对象，不要解释。"
    "字段：judgmentKind(DAYS_WITHIN|RATIO|BOOLEAN)、"
    "params{days|ratio|expected, basis}、scopeKey(供应商编码)、"
    "targetEntityType(class|property|metric 可省)、targetEntityKey(可省)。"
    "basis 只能取：DAYS_WITHIN→ORDER_DATE|PO_DATE，"
    "RATIO→RECEIVED_QTY|ORDER_AMOUNT，BOOLEAN→RECEIVED_FLAG|DOC_PRESENT。"
)


class JudgmentFormatError(Exception):
    """LLM 回复不满足判据契约（不落库）。"""


def judgmentMessages(title: str, content: str) -> list[dict[str, str]]:
    """构造 LLM 消息（与条款抽取同款 dict 形态）。"""
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"条款标题：{title}\n条款正文：\n{content}\n\n"
            "输出该条款是否可结构化为可判定规则；不可判定时输出 "
            '{"judgmentKind":"NONE"}。',
        },
    ]


def parseJudgmentDraft(raw: Mapping[str, Any]) -> dict[str, Any]:
    """校验 LLM 回复并归一为判据草稿；不合法 ⇒ 抛 ``JudgmentFormatError``。"""
    kind = str(raw.get("judgmentKind") or "").strip()
    if kind not in JUDGMENT_KINDS:
        raise JudgmentFormatError(f"judgmentKind 非法：{kind!r}")

    paramsIn = raw.get("params")
    if not isinstance(paramsIn, Mapping):
        raise JudgmentFormatError("params 必须是对象")
    basis = str(paramsIn.get("basis") or "").strip()
    allowed = BASIS_BY_KIND[kind]
    if basis not in allowed:
        raise JudgmentFormatError(
            f"{kind} 的 basis 必须是 {sorted(allowed)} 之一，收到 {basis!r}"
        )

    params: dict[str, Any] = {"basis": basis}
    if kind == "DAYS_WITHIN":
        days = paramsIn.get("days")
        if not isinstance(days, int) or isinstance(days, bool) or not (0 < days <= MAX_DAYS):
            raise JudgmentFormatError(f"days 必须是 1..{MAX_DAYS} 的整数，收到 {days!r}")
        params["days"] = days
    elif kind == "RATIO":
        ratio = paramsIn.get("ratio")
        if not isinstance(ratio, (int, float)) or isinstance(ratio, bool) or not (0 < float(ratio) <= 1):
            raise JudgmentFormatError(f"ratio 必须在 (0,1]，收到 {ratio!r}")
        params["ratio"] = float(ratio)
    else:
        expected = paramsIn.get("expected")
        if not isinstance(expected, bool):
            raise JudgmentFormatError(f"expected 必须是布尔，收到 {expected!r}")
        params["expected"] = expected

    scopeKey = str(raw.get("scopeKey") or "").strip()
    if not scopeKey or len(scopeKey) > MAX_SCOPE_KEY_LEN:
        raise JudgmentFormatError(f"scopeKey 缺失或超长：{scopeKey!r}")

    targetType = raw.get("targetEntityType")
    targetType = str(targetType).strip() if targetType else None
    if targetType is not None and targetType not in _TARGET_TYPES:
        raise JudgmentFormatError(f"targetEntityType 非法：{targetType!r}")
    targetKey = raw.get("targetEntityKey")
    targetKey = str(targetKey).strip() if targetKey else None

    return {
        "judgment_kind": kind,
        "params": params,
        "scope_key": scopeKey,
        "target_entity_type": targetType,
        "target_entity_key": targetKey,
    }
```

- [ ] **Step 4: 写抽取服务**

新建 `backend/app/services/clause_judgment_service.py`（先只放抽取部分；复核与查询在 Task 1.3 追加）：

```python
"""判据抽取服务：条款候选（证据）→ 结构化判据草稿（DRAFT）。

⚠️ 与条款复核**分离**：条款复核判「证据对不对」，判据抽取判「能不能判定」
⇒ 判据可增量补抽，已 ACCEPTED 的条款随时补抽，不必重审条款。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.contract_clause_models import ContractClauseCandidate, ClauseJudgment
from app.domain.exceptions import NotFoundError, ValidationError
from app.infrastructure.llm.base_client import BaseLlmClient
from app.security.prompt_sanitizer import stripJsonFence
from app.services.clause_judgment_prompt import (
    JudgmentFormatError,
    judgmentMessages,
    parseJudgmentDraft,
)

logger = logging.getLogger(__name__)

MSG_CANDIDATE_NOT_FOUND = "合同条款候选不存在：{candidateId}"
MSG_CANDIDATE_NOT_ACCEPTED = "只有复核通过（ACCEPTED）的条款才能抽取判据"
MSG_CANDIDATE_NOT_AI_ENABLED = "该文档已被关闭 AI 上下文（ai_context_enabled=false）"


async def extractClauseJudgment(
    session: AsyncSession,
    *,
    candidateId: int,
    llmClient: BaseLlmClient,
    modelId: int | None = None,
    extractedBy: str,
) -> ClauseJudgment:
    """从条款候选抽取判据草稿（落 DRAFT，不生效）。"""
    from app.domain.models import DocumentCatalog

    candidate = (
        await session.execute(
            select(ContractClauseCandidate)
            .where(ContractClauseCandidate.id == candidateId)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if candidate is None:
        raise NotFoundError(MSG_CANDIDATE_NOT_FOUND.format(candidateId=candidateId))
    if candidate.status != "ACCEPTED":
        raise ValidationError(MSG_CANDIDATE_NOT_ACCEPTED)

    catalog = (
        await session.execute(
            select(DocumentCatalog).where(DocumentCatalog.id == candidate.catalog_id)
        )
    ).scalar_one_or_none()
    if catalog is None or catalog.ai_context_enabled is not True:
        raise ValidationError(MSG_CANDIDATE_NOT_AI_ENABLED)

    response = await llmClient.complete(
        judgmentMessages(candidate.title, candidate.content),
        model=str(modelId) if modelId is not None else None,
        temperature=0.0,
    )
    try:
        body = json.loads(stripJsonFence(response.content or ""))
    except (json.JSONDecodeError, TypeError) as exc:
        raise JudgmentFormatError(f"LLM 回复不是合法 JSON：{exc}") from exc
    if not isinstance(body, dict):
        raise JudgmentFormatError("LLM 回复必须是 JSON 对象")
    if str(body.get("judgmentKind") or "").strip() not in ("NONE",):
        draft = parseJudgmentDraft(body)
    else:
        raise JudgmentFormatError("LLM 判定该条款不可结构化为判据")

    judgment = ClauseJudgment(
        clause_candidate_id=candidate.id,
        judgment_kind=draft["judgment_kind"],
        params=draft["params"],
        scope_type="supplier",
        scope_key=draft["scope_key"],
        target_entity_type=draft["target_entity_type"],
        target_entity_key=draft["target_entity_key"],
        status="DRAFT",
        extracted_by=extractedBy,
    )
    session.add(judgment)
    await session.flush()
    return judgment
```

- [ ] **Step 5: 跑测试确认通过**

```bash
cd backend && uv run pytest app/tests/unit/test_clause_judgment_prompt.py -q
```
Expected: 7 passed。

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/clause_judgment_prompt.py \
        backend/app/services/clause_judgment_service.py \
        backend/app/tests/unit/test_clause_judgment_prompt.py
git commit -m "feat: 判据抽取（LLM→结构化 + basis 白名单 fail-closed）"
```

---

### Task 1.3：判据复核 API + 查询 + admin 前端

**Files:**
- Modify: `backend/app/services/clause_judgment_service.py`（追加复核/撤销/查询）
- Modify: `backend/app/api/v1/contract_clauses.py`（追加 4 个端点）
- Modify: `backend/app/domain/schemas.py`（追加 `ClauseJudgmentRead`）
- Modify: `frontend/src/api/contractClauses.ts`
- Modify: `frontend/src/pages/ContractClauseReviewPage.tsx`
- Test: `backend/app/tests/integration/test_clause_judgment_api.py`
- Test: `frontend/src/tests/contractClauseJudgment.test.tsx`

**Interfaces:**
- Consumes: `ClauseJudgment`（Task 1.1）、`extractClauseJudgment`（Task 1.2）
- Produces:
  - `clause_judgment_service.py`:
    - `async def reviewClauseJudgment(session: AsyncSession, *, judgmentId: int, accept: bool, reviewerId: str) -> ClauseJudgment`
    - `async def revokeClauseJudgment(session: AsyncSession, *, judgmentId: int, reviewerId: str) -> ClauseJudgment`
    - `async def listClauseJudgments(session: AsyncSession, *, scopeKey: str | None = None, status: str | None = None) -> list[ClauseJudgment]`
  - API（挂在既有 `contract_clauses.router`，prefix `/api/v1/contract-clauses`）：
    - `GET  /api/v1/contract-clauses/judgments?scopeKey=&status=` → `ClauseJudgmentRead[]`
    - `POST /api/v1/contract-clauses/{candidateId}/judgments/extract` → `201` + `ClauseJudgmentRead`
    - `POST /api/v1/contract-clauses/judgments/{judgmentId}/review` → `200` + `ClauseJudgmentRead`
    - `DELETE /api/v1/contract-clauses/judgments/{judgmentId}` → `200` + `ClauseJudgmentRead`
  - 前端 `frontend/src/api/contractClauses.ts`：`listClauseJudgments(params)`、`extractClauseJudgment(candidateId)`、`reviewClauseJudgment(judgmentId, accept)`、`revokeClauseJudgment(judgmentId)`

- [ ] **Step 1: 写失败的集成测试**

新建 `backend/app/tests/integration/test_clause_judgment_api.py`：

```python
"""判据抽取→复核→生效→撤销 集成链（真实 PG）。"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.domain.models import ContractClauseCandidate, DocumentCatalog

AUTH = {"X-User-Id": "admin", "X-User-Roles": "admin"}


async def _seedAcceptedClause(dbSession, *, catalogId: int = 1, versionId: int = 1) -> int:
    candidate = ContractClauseCandidate(
        catalog_id=catalogId, version_id=versionId, status="ACCEPTED",
        clause_type="date", title="交期条款", content="乙方应在订单后 30 日内交付。",
        llm_model="m", evidence_refs=[{"documentId": "D1", "versionId": 1, "pageNumber": 3}],
    )
    dbSession.add(candidate)
    await dbSession.commit()
    return candidate.id


async def test_review_rejects_self_approval(client: AsyncClient, dbSession) -> None:
    """四眼：抽取人 = 复核人 ⇒ 422。"""
    candidateId = await _seedAcceptedClause(dbSession)
    resp = await client.post(
        f"/api/v1/contract-clauses/{candidateId}/judgments/extract",
        headers=AUTH, json={},
    )
    assert resp.status_code == 201, resp.text
    judgmentId = resp.json()["id"]
    resp = await client.post(
        f"/api/v1/contract-clauses/judgments/{judgmentId}/review",
        headers=AUTH, json={"accept": True},
    )
    assert resp.status_code == 422, resp.text


async def test_confirmed_judgment_is_listed(client: AsyncClient, dbSession) -> None:
    candidateId = await _seedAcceptedClause(dbSession)
    judgmentId = (await client.post(
        f"/api/v1/contract-clauses/{candidateId}/judgments/extract",
        headers=AUTH, json={},
    )).json()["id"]
    resp = await client.post(
        f"/api/v1/contract-clauses/judgments/{judgmentId}/review",
        headers={**AUTH, "X-User-Id": "reviewer2"}, json={"accept": True},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "CONFIRMED"

    listed = await client.get(
        "/api/v1/contract-clauses/judgments?status=CONFIRMED", headers=AUTH,
    )
    assert listed.status_code == 200
    assert any(j["id"] == judgmentId for j in listed.json())


async def test_terminal_state_cannot_be_re_reviewed(client: AsyncClient, dbSession) -> None:
    candidateId = await _seedAcceptedClause(dbSession)
    judgmentId = (await client.post(
        f"/api/v1/contract-clauses/{candidateId}/judgments/extract",
        headers=AUTH, json={},
    )).json()["id"]
    await client.post(
        f"/api/v1/contract-clauses/judgments/{judgmentId}/review",
        headers={**AUTH, "X-User-Id": "reviewer2"}, json={"accept": False},
    )
    resp = await client.post(
        f"/api/v1/contract-clauses/judgments/{judgmentId}/review",
        headers={**AUTH, "X-User-Id": "reviewer3"}, json={"accept": True},
    )
    assert resp.status_code == 409, resp.text


async def test_extract_rejected_for_non_accepted_clause(client: AsyncClient, dbSession) -> None:
    candidate = ContractClauseCandidate(
        catalog_id=1, version_id=1, status="CANDIDATE", clause_type="date",
        title="t", content="c", llm_model="m", evidence_refs=[{"x": 1}],
    )
    dbSession.add(candidate)
    await dbSession.commit()
    resp = await client.post(
        f"/api/v1/contract-clauses/{candidate.id}/judgments/extract",
        headers=AUTH, json={},
    )
    assert resp.status_code == 422, resp.text
```

> ⚠️ 抽取端点需要 LLM ⇒ 测试注入假 client。**实现约定（仓内真实范式）**：端点内部用
> `from app.infrastructure.llm.factory import createClient` → `createClient(None)`
> （同 `data_quality_generate.py:101` / `feature_rules.py:134`）；拿不到 client ⇒ 503。
> 测试通过 `monkeypatch.setattr(module, "createClient", lambda *a, **kw: _FakeClient())` 注入假客户端。

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/integration/test_clause_judgment_api.py -q
```
Expected: FAIL —— 404（端点未注册）。

- [ ] **Step 3: 写复核/撤销/查询服务**

在 `backend/app/services/clause_judgment_service.py` 追加：

```python
MSG_JUDGMENT_NOT_FOUND = "判据不存在：{judgmentId}"
MSG_JUDGMENT_TERMINAL = "判据已是终态（{status}），不可再次复核"
MSG_JUDGMENT_SELF_REVIEW = "抽取人不能复核自己抽取的判据"
MSG_JUDGMENT_REVOKED = "判据已撤销"

JUDGMENT_TERMINAL = frozenset({"CONFIRMED", "REJECTED"})


class JudgmentTerminalError(Exception):
    """判据已是终态，不可再次复核（API 层映射为 409）。"""


async def reviewClauseJudgment(
    session: AsyncSession, *, judgmentId: int, accept: bool, reviewerId: str
) -> ClauseJudgment:
    """复核判据：四眼 + 终态不可逆。CONFIRMED 才参与判定。"""
    judgment = (
        await session.execute(
            select(ClauseJudgment)
            .where(ClauseJudgment.id == judgmentId)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if judgment is None:
        raise NotFoundError(MSG_JUDGMENT_NOT_FOUND.format(judgmentId=judgmentId))
    if judgment.status in JUDGMENT_TERMINAL:
        # ⚠️ ValidationError **不支持** status_code（只有 message/detail/details）
        # ⇒ 终态不可逆用自定义异常，由 API 层映射为 409。
        raise JudgmentTerminalError(
            MSG_JUDGMENT_TERMINAL.format(status=judgment.status)
        )
    if judgment.extracted_by == reviewerId:
        raise ValidationError(MSG_JUDGMENT_SELF_REVIEW)

    judgment.status = "CONFIRMED" if accept else "REJECTED"
    judgment.reviewed_by = reviewerId
    judgment.reviewed_time = datetime.now(UTC)
    await session.commit()
    await session.refresh(judgment)
    return judgment


async def revokeClauseJudgment(
    session: AsyncSession, *, judgmentId: int, reviewerId: str
) -> ClauseJudgment:
    """撤销生效判据（软删：置 REJECTED，保留审计痕迹）。"""
    judgment = (
        await session.execute(
            select(ClauseJudgment)
            .where(ClauseJudgment.id == judgmentId)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if judgment is None:
        raise NotFoundError(MSG_JUDGMENT_NOT_FOUND.format(judgmentId=judgmentId))
    judgment.status = "REJECTED"
    judgment.reviewed_by = reviewerId
    judgment.reviewed_time = datetime.now(UTC)
    await session.commit()
    await session.refresh(judgment)
    return judgment


async def listClauseJudgments(
    session: AsyncSession, *, scopeKey: str | None = None, status: str | None = None
) -> list[ClauseJudgment]:
    stmt = select(ClauseJudgment)
    if scopeKey:
        stmt = stmt.where(ClauseJudgment.scope_key == scopeKey)
    if status:
        stmt = stmt.where(ClauseJudgment.status == status)
    rows = (await session.execute(stmt.order_by(ClauseJudgment.id))).scalars().all()
    return list(rows)
```

- [ ] **Step 4: 写端点与 schema**

在 `backend/app/domain/schemas.py` 追加：

```python
class ClauseJudgmentRead(CamelModel):
    """判据读模型。"""

    id: int
    clause_candidate_id: int
    judgment_kind: str
    params: dict
    scope_type: str
    scope_key: str
    target_entity_type: str | None = None
    target_entity_key: str | None = None
    status: str
    extracted_by: str | None = None
    reviewed_by: str | None = None
    reviewed_time: datetime | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None
```

在 `backend/app/api/v1/contract_clauses.py` 追加四个端点（权限一律 `getAdminOnlyActor`，与既有 `contract_clauses` 端点同款）：

```python
@router.get("/judgments")
async def list_judgments(
    scopeKey: str | None = None,
    status: str | None = None,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
):
    rows = await listClauseJudgments(session, scopeKey=scopeKey, status=status)
    return [ClauseJudgmentRead.model_validate(r, from_attributes=True).model_dump(mode="json") for r in rows]


@router.post("/{candidateId}/judgments/extract", status_code=201)
async def extract_judgment(
    candidateId: int,
    body: JudgmentExtractRequest,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
):
    llmClient = createClient(None)
    if llmClient is None:
        raise HTTPException(status_code=503, detail="LLM 客户端不可用")
    judgment = await extractClauseJudgment(
        session, candidateId=candidateId, llmClient=llmClient,
        modelId=body.modelId, extractedBy=_admin.userId,
    )
    await session.commit()
    return ClauseJudgmentRead.model_validate(judgment, from_attributes=True).model_dump(mode="json")


@router.post("/judgments/{judgmentId}/review")
async def review_judgment(
    judgmentId: int,
    body: JudgmentReviewRequest,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
):
    judgment = await reviewClauseJudgment(
        session, judgmentId=judgmentId, accept=body.accept, reviewerId=_admin.userId,
    )
    return ClauseJudgmentRead.model_validate(judgment, from_attributes=True).model_dump(mode="json")


@router.delete("/judgments/{judgmentId}")
async def revoke_judgment(
    judgmentId: int,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
):
    judgment = await revokeClauseJudgment(
        session, judgmentId=judgmentId, reviewerId=_admin.userId,
    )
    return ClauseJudgmentRead.model_validate(judgment, from_attributes=True).model_dump(mode="json")
```

> ⚠️ **路由顺序**：`GET /judgments` 必须定义在 `GET /{candidateId}` **之前**（否则 `judgments` 会被当成 candidateId 解析 ⇒ 422/404）。
> ⚠️ `JudgmentTerminalError` 在 API 层捕获后转 `HTTPException(409, detail=...)`（`ValidationError` 只能产出 422，域异常的 `status_code` 参数**不存在**）。
> ⚠️ `CamelModel` 已配 `from_attributes=True` ⇒ `ClauseJudgmentRead.model_validate(row)` 直接可用。

- [ ] **Step 5: 跑集成测试确认通过**

```bash
cd backend && uv run pytest app/tests/integration/test_clause_judgment_api.py -q
```
Expected: 4 passed。

- [ ] **Step 6: 前端 API client + 页面**

`frontend/src/api/contractClauses.ts` 追加：

```typescript
export interface ClauseJudgment {
  id: number;
  clauseCandidateId: number;
  judgmentKind: "DAYS_WITHIN" | "RATIO" | "BOOLEAN";
  params: { basis: string; days?: number; ratio?: number; expected?: boolean };
  scopeType: string;
  scopeKey: string;
  targetEntityType: string | null;
  targetEntityKey: string | null;
  status: "DRAFT" | "CONFIRMED" | "REJECTED";
  extractedBy: string | null;
  reviewedBy: string | null;
  reviewedTime: string | null;
}

export async function listClauseJudgments(params: { scopeKey?: string; status?: string } = {}): Promise<ClauseJudgment[]> {
  const res = await httpClient.get<ClauseJudgment[]>("/contract-clauses/judgments", { params });
  return res.data;
}

export async function extractClauseJudgment(candidateId: number): Promise<ClauseJudgment> {
  const res = await httpClient.post<ClauseJudgment>(`/contract-clauses/${candidateId}/judgments/extract`, {});
  return res.data;
}

export async function reviewClauseJudgment(judgmentId: number, accept: boolean): Promise<ClauseJudgment> {
  const res = await httpClient.post<ClauseJudgment>(`/contract-clauses/judgments/${judgmentId}/review`, { accept });
  return res.data;
}

export async function revokeClauseJudgment(judgmentId: number): Promise<ClauseJudgment> {
  const res = await httpClient.delete<ClauseJudgment>(`/contract-clauses/judgments/${judgmentId}`);
  return res.data;
}
```

`frontend/src/pages/ContractClauseReviewPage.tsx`：在每条已 ACCEPTED 的条款行加「抽取判据」按钮；抽取后展开判据卡（kind / 参数 / 适用供应商 / 状态），DRAFT 行给「确认 / 否决」按钮。**确认按钮不得对自己抽取的判据可用**（用 `extractedBy === 当前用户` 禁用，与后端四眼一致）。

新建 `frontend/src/tests/contractClauseJudgment.test.tsx`（vitest + RTL，mock api 模块）：① 点击「抽取判据」调用 extract API 并渲染判据卡 ② DRAFT 状态显示确认/否决按钮 ③ 确认调用 review API 且刷新列表。

- [ ] **Step 7: 跑前端测试确认通过**

```bash
cd frontend && npx vitest run src/tests/contractClauseJudgment.test.tsx && npx tsc -b
```
Expected: 3 passed；tsc 无错误。

- [ ] **Step 8: 提交**

```bash
git add backend/app/services/clause_judgment_service.py \
        backend/app/api/v1/contract_clauses.py backend/app/domain/schemas.py \
        backend/app/tests/integration/test_clause_judgment_api.py \
        frontend/src/api/contractClauses.ts \
        frontend/src/pages/ContractClauseReviewPage.tsx \
        frontend/src/tests/contractClauseJudgment.test.tsx
git commit -m "feat: 判据复核/撤销/查询 API + admin 页抽取入口"
```

---

# 批 2 · 判定服务

### Task 2.1：判定纯函数 + 编排服务

**Files:**
- Create: `backend/app/services/delivery_judgment_service.py`
- Test: `backend/app/tests/unit/test_delivery_judgment_service.py`

**Interfaces:**
- Consumes: `ClauseJudgment`（Task 1.1）、`ResolvedBinding.column`（`ontology_binding_resolver.py:77`）
- Produces:
  - `class JudgmentStatus(str, Enum)`：`OK` / `NO_JUDGMENT` / `CONFLICT` / `NOT_RECEIVED` / `NO_PERMISSION`
  - `@dataclass(frozen=True) class EvidenceRef`：`clauseCandidateId:int`、`documentId:str`、`versionId:int|None`、`pageNumber:int|None`、`blockIds:tuple[str,...]`
  - `@dataclass(frozen=True) class DeliveryJudgment`：`status:JudgmentStatus`、`contractDueDate:date|None`、`contractOverdueDays:int|None`、`caliberGapDays:int|None`、`evidence:tuple[EvidenceRef,...]`
  - `def computeContractDueDate(orderDate: date, days: int) -> date`
  - `def judgeDelivery(*, orderDate: date, expectedDate: date | None, receivedDate: date | None, supplierCode: str, judgments: Sequence[ClauseJudgment]) -> DeliveryJudgment`

- [ ] **Step 1: 写失败的纯函数单测**

新建 `backend/app/tests/unit/test_delivery_judgment_service.py`：

```python
"""合同口径判定纯函数（无 DB、无 Oracle）。"""

from __future__ import annotations

from datetime import date

from app.domain.contract_clause_models import ClauseJudgment
from app.services.delivery_judgment_service import (
    JudgmentStatus,
    judgeDelivery,
)


def _judgment(kind: str, *, params: dict, scopeKey: str = "D135", judgmentId: int = 1) -> ClauseJudgment:
    return ClauseJudgment(
        id=judgmentId, clause_candidate_id=1, judgment_kind=kind, params=params,
        scope_type="supplier", scope_key=scopeKey, status="CONFIRMED",
    )


def test_no_judgment_yields_no_conclusion() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 1, 31),
        receivedDate=date(2026, 2, 5), supplierCode="D135", judgments=[],
    )
    assert out.status == JudgmentStatus.NO_JUDGMENT
    assert out.contractOverdueDays is None


def test_supplier_mismatch_is_no_judgment() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 1, 31),
        receivedDate=date(2026, 2, 5), supplierCode="OTHER",
        judgments=[_judgment("DAYS_WITHIN", params={"days": 30, "basis": "ORDER_DATE"})],
    )
    assert out.status == JudgmentStatus.NO_JUDGMENT


def test_within_days_judgment_computes_due_and_overdue() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 1, 31),
        receivedDate=date(2026, 2, 5), supplierCode="D135",
        judgments=[_judgment("DAYS_WITHIN", params={"days": 30, "basis": "ORDER_DATE"})],
    )
    assert out.status == JudgmentStatus.OK
    assert out.contractDueDate == date(2026, 1, 31)
    # 到货 2/5，合同口径 1/31 ⇒ 逾期 5 天
    assert out.contractOverdueDays == 5
    # 系统口径 1/31 = 合同口径 ⇒ 偏差 0
    assert out.caliberGapDays == 0


def test_not_received_yields_no_overdue() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 1, 31),
        receivedDate=None, supplierCode="D135",
        judgments=[_judgment("DAYS_WITHIN", params={"days": 30, "basis": "ORDER_DATE"})],
    )
    assert out.status == JudgmentStatus.NOT_RECEIVED
    assert out.contractDueDate == date(2026, 1, 31)
    assert out.contractOverdueDays is None


def test_two_conflicting_judgments_of_same_kind_yields_conflict() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 1, 31),
        receivedDate=date(2026, 2, 5), supplierCode="D135",
        judgments=[
            _judgment("DAYS_WITHIN", params={"days": 30, "basis": "ORDER_DATE"}, judgmentId=1),
            _judgment("DAYS_WITHIN", params={"days": 45, "basis": "ORDER_DATE"}, judgmentId=2),
        ],
    )
    assert out.status == JudgmentStatus.CONFLICT
    assert out.contractOverdueDays is None


def test_different_kinds_do_not_conflict() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 1, 31),
        receivedDate=date(2026, 2, 5), supplierCode="D135",
        judgments=[
            _judgment("DAYS_WITHIN", params={"days": 30, "basis": "ORDER_DATE"}, judgmentId=1),
            _judgment("RATIO", params={"ratio": 0.05, "basis": "ORDER_AMOUNT"}, judgmentId=2),
        ],
    )
    assert out.status == JudgmentStatus.OK
    assert out.contractOverdueDays == 5


def test_caliber_gap_reports_looser_system_expectation() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 2, 28),
        receivedDate=date(2026, 3, 5), supplierCode="D135",
        judgments=[_judgment("DAYS_WITHIN", params={"days": 30, "basis": "ORDER_DATE"})],
    )
    assert out.caliberGapDays == 28   # 系统期望 2/28 比合同口径 1/31 宽松 28 天


def test_on_due_date_is_not_overdue() -> None:
    out = judgeDelivery(
        orderDate=date(2026, 1, 1), expectedDate=date(2026, 1, 31),
        receivedDate=date(2026, 1, 31), supplierCode="D135",
        judgments=[_judgment("DAYS_WITHIN", params={"days": 30, "basis": "ORDER_DATE"})],
    )
    assert out.contractOverdueDays == 0
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/unit/test_delivery_judgment_service.py -q
```
Expected: FAIL —— `ModuleNotFoundError: No module named 'app.services.delivery_judgment_service'`。

- [ ] **Step 3: 写纯函数与编排**

新建 `backend/app/services/delivery_judgment_service.py`：

```python
"""合同口径到货判定：订单行 + 生效判据 ⇒ 结论 + 依据。

⚠️ 与现有逾期口径**并列**，不替换：现状逾期 = 实际到货 − 订单.EXP_RCV_DATE
（``pending_delivery_query.py:7``）；本模块给出**第二把尺子**——
合同口径到期日 = 订单日 + 合同交期天数，并给出**口径偏差**
（系统期望日比合同口径宽松多少天）。

fail-closed：无判据 / 判据冲突 / 未收货 ⇒ **不产出逾期结论**（显式状态码，不猜）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Sequence

from app.domain.contract_clause_models import ClauseJudgment

logger = logging.getLogger(__name__)


class JudgmentStatus(str, Enum):
    """判定状态（对外契约）。"""

    OK = "OK"
    NO_JUDGMENT = "NO_JUDGMENT"
    CONFLICT = "CONFLICT"
    NOT_RECEIVED = "NOT_RECEIVED"
    NO_PERMISSION = "NO_PERMISSION"


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    """一条依据引用（可点回原文）。"""

    clauseCandidateId: int
    documentId: str
    versionId: int | None = None
    pageNumber: int | None = None
    blockIds: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DeliveryJudgment:
    """合同口径判定结果。"""

    status: JudgmentStatus
    contractDueDate: date | None = None
    contractOverdueDays: int | None = None
    caliberGapDays: int | None = None
    evidence: tuple[EvidenceRef, ...] = ()


def computeContractDueDate(orderDate: date, days: int) -> date:
    """合同口径到期日 = 订单日 + 交期天数。"""
    return orderDate + timedelta(days=days)


def _activeJudgments(
    judgments: Sequence[ClauseJudgment], supplierCode: str
) -> list[ClauseJudgment]:
    return [
        j for j in judgments
        if j.status == "CONFIRMED"
        and j.scope_type == "supplier"
        and j.scope_key == supplierCode
    ]


def judgeDelivery(
    *,
    orderDate: date,
    expectedDate: date | None,
    receivedDate: date | None,
    supplierCode: str,
    judgments: Sequence[ClauseJudgment],
) -> DeliveryJudgment:
    """纯函数判定（无 IO，便于单测与复用）。"""
    active = _activeJudgments(judgments, supplierCode)
    if not active:
        return DeliveryJudgment(status=JudgmentStatus.NO_JUDGMENT)

    byKind: dict[str, list[ClauseJudgment]] = {}
    for j in active:
        byKind.setdefault(j.judgment_kind, []).append(j)

    within = byKind.get("DAYS_WITHIN", [])
    if len(within) > 1:
        return DeliveryJudgment(status=JudgmentStatus.CONFLICT)
    if not within:
        # 只有 RATIO/BOOLEAN 判据时，无法给出到期日 ⇒ 不判定
        return DeliveryJudgment(status=JudgmentStatus.NO_JUDGMENT)

    days = int(within[0].params.get("days", 0))
    dueDate = computeContractDueDate(orderDate, days)

    gap: int | None = None
    if expectedDate is not None:
        gap = (expectedDate - dueDate).days

    if receivedDate is None:
        return DeliveryJudgment(
            status=JudgmentStatus.NOT_RECEIVED,
            contractDueDate=dueDate,
            caliberGapDays=gap,
        )

    overdue = max(0, (receivedDate - dueDate).days)
    return DeliveryJudgment(
        status=JudgmentStatus.OK,
        contractDueDate=dueDate,
        contractOverdueDays=overdue,
        caliberGapDays=gap,
    )
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && uv run pytest app/tests/unit/test_delivery_judgment_service.py -q
```
Expected: 8 passed。

- [ ] **Step 5: 提交**

```bash
git add backend/app/services/delivery_judgment_service.py \
        backend/app/tests/unit/test_delivery_judgment_service.py
git commit -m "feat: 合同口径判定纯函数（无判据/冲突/未收货 均不判定）"
```

---

### Task 2.2：判定端点 + 到货明细三列 + 依据引用

**Files:**
- Modify: `backend/app/services/delivery_judgment_service.py`（追加编排：查判据 + 组证据）
- Modify: `backend/app/api/v1/procurement_analytics.py`（追加判定端点 + 明细三列）
- Modify: `frontend/src/pages/ProcurementPendingDeliveryPage.tsx`
- Modify: `frontend/src/api/procurementCopilot.ts`
- Test: `backend/app/tests/integration/test_delivery_judgment_api.py`
- Test: `frontend/src/tests/pendingDeliveryJudgment.test.tsx`

**Interfaces:**
- Consumes: `judgeDelivery`（Task 2.1）、`listClauseJudgments`（Task 1.3）、`document_clearance`（权限复核）
- Produces:
  - `GET /api/v1/procurement/delivery-tracking/judgment?poNo=&poLineNo=` → `DeliveryJudgmentRead`
  - `GET /api/v1/procurement/pending-delivery/lines` 响应行新增三字段：`contractOverdueDays: int | None`、`caliberGapDays: int | None`、`hasContractJudgment: bool`

- [ ] **Step 1: 写失败的集成测试**

新建 `backend/app/tests/integration/test_delivery_judgment_api.py`：

```python
"""判定端点集成（真实 PG + 假适配器）。"""

from __future__ import annotations

from datetime import date

from httpx import AsyncClient

from app.domain.contract_clause_models import ContractClauseCandidate, ClauseJudgment

AUTH = {"X-User-Id": "admin", "X-User-Roles": "admin"}


async def _seedJudgment(dbSession, *, scopeKey: str = "D135") -> int:
    candidate = ContractClauseCandidate(
        catalog_id=1, version_id=1, status="ACCEPTED", clause_type="date",
        title="交期", content="30 日内交付", llm_model="m",
        evidence_refs=[{"documentId": "DOC-1", "versionId": 2, "pageNumber": 3}],
    )
    dbSession.add(candidate)
    await dbSession.flush()
    judgment = ClauseJudgment(
        clause_candidate_id=candidate.id, judgment_kind="DAYS_WITHIN",
        params={"days": 30, "basis": "ORDER_DATE"}, scope_type="supplier",
        scope_key=scopeKey, status="CONFIRMED", extracted_by="x", reviewed_by="y",
    )
    dbSession.add(judgment)
    await dbSession.commit()
    return judgment.id


async def test_judgment_endpoint_reports_no_judgment_without_data(
    client: AsyncClient, dbSession
) -> None:
    resp = await client.get(
        "/api/v1/procurement/delivery-tracking/judgment?poNo=P1&poLineNo=1",
        headers=AUTH,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] in {"NO_JUDGMENT", "NOT_RECEIVED"}
    assert body.get("contractOverdueDays") is None
```

> ⚠️ 该端点需要查订单行（业务库）。测试里**不连 Oracle**：端点实现要支持「查不到订单行 ⇒ 返回 NO_JUDGMENT + 不报错」，测试只需断言 200 与无结论。

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/integration/test_delivery_judgment_api.py -q
```
Expected: FAIL —— 404。

- [ ] **Step 3: 写编排与端点**

在 `delivery_judgment_service.py` 追加：

```python
async def loadEvidenceRefs(
    session: AsyncSession, judgments: Sequence[ClauseJudgment]
) -> tuple[EvidenceRef, ...]:
    """从判据回溯条款候选 → 证据引用（页码 / 块 id）。"""
    if not judgments:
        return ()
    ids = [j.clause_candidate_id for j in judgments]
    rows = (
        await session.execute(
            select(ContractClauseCandidate).where(ContractClauseCandidate.id.in_(ids))
        )
    ).scalars().all()
    out: list[EvidenceRef] = []
    for row in rows:
        refs = row.evidence_refs or {}
        documentId = str(refs.get("documentId") or "")
        blockIds = refs.get("blockIds") or []
        out.append(EvidenceRef(
            clauseCandidateId=row.id,
            documentId=documentId,
            versionId=refs.get("versionId"),
            pageNumber=refs.get("pageNumber"),
            blockIds=tuple(str(b) for b in blockIds),
        ))
    return tuple(out)


async def judgeDeliveryByOrder(
    session: AsyncSession,
    *,
    supplierCode: str,
    orderDate: date,
    expectedDate: date | None,
    receivedDate: date | None,
) -> DeliveryJudgment:
    """取生效判据 → 纯函数判定 → 附证据。"""
    judgments = [
        j for j in await listClauseJudgments(session, scopeKey=supplierCode, status="CONFIRMED")
    ]
    result = judgeDelivery(
        orderDate=orderDate, expectedDate=expectedDate,
        receivedDate=receivedDate, supplierCode=supplierCode, judgments=judgments,
    )
    if result.status != JudgmentStatus.OK:
        return result
    evidence = await loadEvidenceRefs(session, judgments)
    return DeliveryJudgment(
        status=result.status,
        contractDueDate=result.contractDueDate,
        contractOverdueDays=result.contractOverdueDays,
        caliberGapDays=result.caliberGapDays,
        evidence=evidence,
    )
```

在 `procurement_analytics.py` 追加端点：

```python
@router.get(
    "/delivery-tracking/judgment",
    summary="合同口径到货判定（合同交期条款 → 逾期 + 口径偏差 + 依据）",
)
async def getDeliveryTrackingJudgment(
    poNo: str = Query(..., description="采购订单号"),
    poLineNo: str = Query(..., description="订单行号"),
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
):
    """按订单行给合同口径判定；查不到订单行 ⇒ NO_JUDGMENT（不报错、不猜）。"""
    from app.services.delivery_judgment_service import (
        JudgmentStatus, judgeDeliveryByOrder,
    )

    order = await _loadOrderLine(session, poNo=poNo, poLineNo=poLineNo)
    if order is None:
        return {"status": JudgmentStatus.NO_JUDGMENT.value, "contractOverdueDays": None,
                "caliberGapDays": None, "contractDueDate": None, "evidence": []}
    result = await judgeDeliveryByOrder(
        session,
        supplierCode=order.supplierCode,
        orderDate=order.orderDate,
        expectedDate=order.expectedDate,
        receivedDate=order.receivedDate,
    )
    return {
        "status": result.status.value,
        "contractDueDate": result.contractDueDate.isoformat() if result.contractDueDate else None,
        "contractOverdueDays": result.contractOverdueDays,
        "caliberGapDays": result.caliberGapDays,
        "evidence": [
            {"clauseCandidateId": e.clauseCandidateId, "documentId": e.documentId,
             "versionId": e.versionId, "pageNumber": e.pageNumber, "blockIds": list(e.blockIds)}
            for e in result.evidence
        ],
    }
```

> ⚠️ `_loadOrderLine` 用既有 `pending_delivery_query` 的绑定解析 + `BusinessDbAdapter` 查询（`resolvePendingDeliveryBindings` + `buildPendingDeliveryLinesSql` 同款）；**查不到就返回 None**，绝不抛。

- [ ] **Step 4: 跑集成测试确认通过**

```bash
cd backend && uv run pytest app/tests/integration/test_delivery_judgment_api.py -q
```
Expected: PASS。

- [ ] **Step 5: 前端三列 + 依据抽屉**

`frontend/src/api/procurementCopilot.ts` 追加类型与函数：

```typescript
export interface DeliveryJudgmentEvidence {
  clauseCandidateId: number;
  documentId: string;
  versionId: number | null;
  pageNumber: number | null;
  blockIds: string[];
}

export interface DeliveryJudgment {
  status: "OK" | "NO_JUDGMENT" | "CONFLICT" | "NOT_RECEIVED" | "NO_PERMISSION";
  contractDueDate: string | null;
  contractOverdueDays: number | null;
  caliberGapDays: number | null;
  evidence: DeliveryJudgmentEvidence[];
}

export async function getDeliveryJudgment(poNo: string, poLineNo: string): Promise<DeliveryJudgment> {
  const res = await httpClient.get<DeliveryJudgment>("/procurement/delivery-tracking/judgment", {
    params: { poNo, poLineNo },
  });
  return res.data;
}
```

`frontend/src/pages/ProcurementPendingDeliveryPage.tsx`：在明细表加三列 ——
「合同口径逾期」渲染 `contractOverdueDays == null ? "—" : ${n} 天`；
「口径偏差」渲染 `caliberGapDays != null && caliberGapDays > 0 ? ${n} 天（系统更宽松） : "—"`；
「依据」渲染按钮，点了展开抽屉列出 `evidence`（文档号 + 页码），页码可跳 `/preview?documentId=…&versionId=…&pageNumber=…`。

新建 `frontend/src/tests/pendingDeliveryJudgment.test.tsx`：① 有判据时渲染逾期天数 ② 无判据渲染 "—" ③ 点依据展开证据列表。

- [ ] **Step 6: 跑前端测试 + 类型检查**

```bash
cd frontend && npx vitest run src/tests/pendingDeliveryJudgment.test.tsx && npx tsc -b
```
Expected: 3 passed；tsc 无错误。

- [ ] **Step 7: 提交**

```bash
git add backend/app/services/delivery_judgment_service.py \
        backend/app/api/v1/procurement_analytics.py \
        backend/app/tests/integration/test_delivery_judgment_api.py \
        frontend/src/api/procurementCopilot.ts \
        frontend/src/pages/ProcurementPendingDeliveryPage.tsx \
        frontend/src/tests/pendingDeliveryJudgment.test.tsx
git commit -m "feat: 合同口径判定端点 + 到货明细三列 + 依据引用"
```

---

# 批 3 · 偏差告警与 Copilot 接入

### Task 3.1：口径偏差筛选 + 采购 Copilot 卡接入

**Files:**
- Modify: `backend/app/api/v1/procurement_analytics.py`（`/pending-delivery/lines` 增加 `onlyCaliberGap` 筛选参数）
- Modify: `backend/app/services/home_copilot_cards_service.py`（卡片增加偏差提示）
- Modify: `frontend/src/pages/ProcurementPendingDeliveryPage.tsx`（偏差筛选开关）
- Modify: `frontend/src/components/home/HomeCopilotCards.tsx`
- Test: `backend/app/tests/integration/test_pending_delivery_caliber_gap.py`
- Test: `frontend/src/tests/pendingDeliveryJudgment.test.tsx`（追加用例）

**Interfaces:**
- Consumes: `judgeDeliveryByOrder`（Task 2.2）、`DeliveryJudgment` 类型
- Produces: `GET /api/v1/procurement/pending-delivery/lines?onlyCaliberGap=true` ⇒ 只返回**口径偏差 > 0** 的行；Copilot 卡片新增 `caliberGapCount: int`

- [ ] **Step 1: 写失败的集成测试**

在 `backend/app/tests/integration/test_pending_delivery_caliber_gap.py`：

```python
"""口径偏差筛选：只返回系统期望日比合同宽松的行。"""

from __future__ import annotations

from httpx import AsyncClient

AUTH = {"X-User-Id": "admin", "X-User-Roles": "admin"}


async def test_only_caliber_gap_filter_is_accepted(client: AsyncClient) -> None:
    """参数被接受（即便本环境无订单数据）⇒ 200 而非 422。"""
    resp = await client.get(
        "/api/v1/procurement/pending-delivery/lines?onlyCaliberGap=true",
        headers=AUTH,
    )
    assert resp.status_code == 200, resp.text
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && uv run pytest app/tests/integration/test_pending_delivery_caliber_gap.py -q
```
Expected: FAIL —— 422（未知查询参数被 FastAPI 拒绝）或 404。

- [ ] **Step 3: 实现筛选**

在 `/pending-delivery/lines` 端点签名加 `onlyCaliberGap: bool = Query(default=False)`，并在装配层对每一行调用 `judgeDeliveryByOrder`，只保留 `caliberGapDays` 判为 > 0 的行。**查询失败或无判据的行一律保留**（不因判定不可用而丢数据）。

- [ ] **Step 4: Copilot 卡片**

`home_copilot_cards_service.py` 的到货跟踪卡增加 `caliberGapCount`（口径偏差行数）。前端 `HomeCopilotCards.tsx` 在卡上显示「其中 N 行系统交期宽于合同」。

- [ ] **Step 5: 前端筛选开关**

`ProcurementPendingDeliveryPage.tsx` 顶部加 `onlyCaliberGap` Switch，切换时把参数带进查询。

- [ ] **Step 6: 跑测试确认通过**

```bash
cd backend && uv run pytest app/tests/integration/test_pending_delivery_caliber_gap.py -q
cd frontend && npx vitest run src/tests/pendingDeliveryJudgment.test.tsx && npx tsc -b
```
Expected: 后端 1 passed；前端全部 passed；tsc 无错误。

- [ ] **Step 7: 提交**

```bash
git add backend/app/api/v1/procurement_analytics.py \
        backend/app/services/home_copilot_cards_service.py \
        backend/app/tests/integration/test_pending_delivery_caliber_gap.py \
        frontend/src/pages/ProcurementPendingDeliveryPage.tsx \
        frontend/src/components/home/HomeCopilotCards.tsx
git commit -m "feat: 口径偏差筛选 + 采购 Copilot 卡偏差提示"
```

---

# 收尾

### Task 4.1：变更记录 + wiki + 回归

**Files:**
- Create: `Harness/changes/2026-12-08-clause-judgment-delivery-overdue/summary.md`
- Modify: `Harness/wiki/data-model.md`（加 `clause_judgment` 表条目）
- Modify: `Harness/wiki/operations-runbook.md`（加「合同口径判定」运维段）

- [ ] **Step 1: 写变更记录**（按 `Harness/rules/变更记录强制规范.md` 的 9 段 + frontmatter：日期 / 作者 / Phase / 状态 / 关联变更 / 迁移版本 0200 / MEMORY 路径）

- [ ] **Step 2: wiki 更新** —— `data-model.md` 记 `clause_judgment` 的列/索引/CHECK 与「与本体按名弱关联」的口径；`operations-runbook.md` 记「口径偏差」怎么看、判据冲突/无判据时为什么不出结论、怎么补抽判据。

- [ ] **Step 3: 回归**（既有行为必须逐字不变）

```bash
cd backend
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@127.0.0.1:5434/qa_metadata_test_clausejudgment'
uv run pytest app/tests/integration/test_wiki_link_admin_api.py \
               app/tests/integration/test_contract_clause_api.py \
               app/tests/unit/test_clause_judgment_prompt.py \
               app/tests/unit/test_delivery_judgment_service.py \
               app/tests/integration/test_clause_judgment_api.py \
               app/tests/integration/test_delivery_judgment_api.py -q
uv run alembic check
```
Expected: 全绿；`alembic check` 无漂移。

- [ ] **Step 4: 提交**

```bash
git add Harness/changes/2026-12-08-clause-judgment-delivery-overdue/summary.md \
        Harness/wiki/data-model.md Harness/wiki/operations-runbook.md
git commit -m "docs: 合同口径判定变更记录 + wiki（数据模型 / 运维）"
```

---

## 交付顺序与依赖

```
批1 (Task 1.1 → 1.2 → 1.3)   判据底座：表 → 抽取 → 复核 API + admin 页
批2 (Task 2.1 → 2.2)           判定：纯函数 → 端点 + 明细三列 + 依据
批3 (Task 3.1)                  偏差告警 + Copilot 接入
收尾 (Task 4.1)                 变更记录 + wiki + 回归
```

**每批结束都是一个可独立验收的交付物**：批 1 结束 ⇒ 判据能被抽出来并生效；批 2 结束 ⇒ 能给出合同口径结论与依据；批 3 结束 ⇒ 偏差能被筛出来。

## 不做（本批外）

- 订单 ↔ 合同的自动映射（数据不具备：订单表无合同号字段）
- 物料级适用键（命中率待验证）
- 把判据放进企业 Wiki（无密级，合规风险）
- 通用规则引擎 / 脚本化判据（形态收敛 3 种）
- 替换现有逾期口径
- 生产部署（本批只合代码）
