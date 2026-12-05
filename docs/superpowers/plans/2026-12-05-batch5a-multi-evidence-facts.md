# 批 5a：多证据 / 撤回语义（Fact 节点 + 证据边）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把「合同条款事实」从**文档私有节点**改为**共享事实节点 + 文档维度证据边**，实现设计稿 §5/§7 的「多份文档证明同一事实、撤回一份只移除对应证据」。

**Architecture:** 新增 `Fact` label（业务事实，key = 业务语义键）与 `EVIDENCED_BY` 关系（文档 → 事实，携带 documentId/versionId/pageNumber/blockIds/evidenceHash）；事实节点带 `evidenceCount`；撤文档 = 删该文档的证据边（计数 −1，归零才删事实节点）。抽取管线扩一个 `contract_no` 字段作为跨文档稳定标识（缺则回落，最终退化为文档私有）。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + Alembic（迁移 0195）+ Neo4j（bolt）+ 真实 PG 测试。

**Spec:** `docs/superpowers/specs/2026-12-05-batch5a-multi-evidence-facts-design.md`

## Global Constraints

- **生产图谱无存量 `Clause` 节点**（批 4a 未部署）⇒ 模型可干净重构，**不做存量图谱迁移**；本地冒烟节点可手工清理。
- **事实键**：`fact_key = f"{contractScope}#{clauseNo}"`；`contractScope` 三级回落：① 规范化合同编号 → ② `{counterparty}+{document_type}` 哈希前缀 → ③ `doc:{document_id}`（退化为文档私有，语义安全）。
- **证据边属性**：`documentId / versionId / pageNumber / blockIds / evidenceHash`（文档维度锚点全在边上，**节点上不再放文档维度属性**）。
- **事实节点属性**：`factType / name / clauseType / amount / date / counterparty / evidenceCount`（业务维度 + 计数）。
- **撤回**：删该文档证据边 ⇒ `evidenceCount −1`；归零 ⇒ 删事实节点。**幂等**（重复撤不使计数变负）。
- **只有 ACCEPTED 入图**（沿用 4a 红线）；事实节点在证据边写入时创建。
- 真实 PG 测试：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd`、`TEST_NEO4J_URI=bolt://localhost:7688`；**串行单进程**；跑任何 pytest 前先 `pgrep -fl pytest`（有别的 pytest 进程就停下报告，不要 kill 别人进程——僵尸 pytest 会 TRUNCATE 同一测试库制造幻影失败）。
- 迁移版本：**0195**（head 现为 0194；实施前先 `alembic heads` 核实）。
- 不可变数据；显式错误处理；函数 < 50 行；文件 ≤ 800；`camelCase` 函数 / `UPPER_SNAKE_CASE` 常量 / ORM 字段 snake_case；ruff 只查改动文件（既有债不算）。
- 基线红不算：catalog 2、reconcile 结构红、`test_orm_check_constraints` 2 红、菜单 2 红、chat 流式 1 红、alembic check 既有 diff、ruff 既有 import 债。

## 文件结构图

```
backend/
  app/domain/graph_allowlist.py            # 改：FACT_LABELS / FACT_RELATION_TYPES
  app/domain/contract_clause_models.py      # 改：contract_no 列 + ORM 常量
  app/domain/contract_clause_schemas.py    # 改：DTO 带 contractNo
  app/alembic/versions/0195_*.py            # 新：contract_no 列
  app/infrastructure/neo4j_client.py       # 改：事实读写原语（upsertFact/linkEvidence/deleteEvidence/listFacts）
  app/services/contract_clause_prompt.py   # 改：抽取 contractNo
  app/services/contract_clause_service.py  # 改：落 contract_no + 事实键计算
  app/services/contract_graph_service.py   # 改：入图编排（Fact + 证据边）
  app/services/knowledge/clause_evidence.py # 改：读事实 + 证据聚合
  app/services/document_service.py         # 改：删文档 → 撤证据
  app/tests/...                             # 各任务测试
```

---

### Task 1: 图谱白名单 + 事实读写原语

**Files:**
- Modify: `backend/app/domain/graph_allowlist.py`
- Modify: `backend/app/infrastructure/neo4j_client.py`
- Test: `backend/app/tests/unit/test_graph_fact_primitives.py`（新建）

**Interfaces:**
- Produces:
  - `graph_allowlist.FACT_LABELS = frozenset({"Fact"})`
  - `graph_allowlist.FACT_RELATION_TYPES = frozenset({"EVIDENCED_BY"})`
  - `neo4j_client.upsertFactNode(factKey: str, *, name: str | None, factType: str, properties: dict[str, Any] | None = None) -> None`
  - `neo4j_client.linkFactEvidence(factKey: str, *, documentId: str, documentLabel: str, documentKey: str, evidence: dict[str, Any]) -> None`（证据边 + `evidenceCount + 1`）
  - `neo4j_client.deleteEvidenceByDocument(documentId: str) -> int`（删边 + 计数 −1 + 归零删事实）
  - `neo4j_client.listFacts(limit: int = 500) -> list[dict]`（事实 + 证据聚合）
  - `neo4j_client.getFactNode(factKey: str) -> dict | None`
  - `neo4j_client.deleteFactNode(factKey: str) -> int`（补偿：DETACH DELETE 单个事实节点）

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/unit/test_graph_fact_primitives.py
"""图谱事实原语（批 5a T1）：白名单 + Cypher 形状 + 计数语义（不打真实图）。"""
from __future__ import annotations

import inspect

import pytest

from app.domain import graph_allowlist
from app.infrastructure import neo4j_client as neo4j


def test_fact_allowlists_are_separate_from_business_entities() -> None:
    assert graph_allowlist.FACT_LABELS == frozenset({"Fact"})
    assert graph_allowlist.FACT_RELATION_TYPES == frozenset({"EVIDENCED_BY"})
    # 事实节点**不是**业务实体：两者不得互相污染
    assert "Fact" not in graph_allowlist.BUSINESS_ENTITY_LABELS
    assert "EVIDENCED_BY" not in graph_allowlist.BUSINESS_RELATION_TYPES


def test_fact_primitives_exist_and_are_parameterized() -> None:
    for name in (
        "upsertFactNode", "linkFactEvidence", "deleteEvidenceByDocument",
        "listFacts", "getFactNode", "deleteFactNode",
    ):
        assert hasattr(neo4j, name), name
    # 值必须参数化（不得字符串插值进 CQL）
    src = inspect.getsource(neo4j.deleteEvidenceByDocument)
    assert "$documentId" in src
    assert "MATCH" in src and "DETACH DELETE" in src


def test_list_facts_limit_is_bounded() -> None:
    src = inspect.getsource(neo4j.listFacts)
    assert "LIMIT $limit" in src
```

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/unit/test_graph_fact_primitives.py -q -p no:randomly`
Expected: `AttributeError: module 'app.domain.graph_allowlist' has no attribute 'FACT_LABELS'`。

- [ ] **Step 3: 实现**

`graph_allowlist.py` 追加：

```python
# 事实节点 label（批 5a）：**业务事实**，跨文档共享（同一事实多份文档 ⇒ 同一节点）。
# 与业务实体（BUSINESS_ENTITY_LABELS）**物理分离**：事实不是供应商/合同目录那类实体。
FACT_LABELS = frozenset({"Fact"})

# 事实证据关系（批 5a）：(:Contract 文档锚点)-[EVIDENCED_BY]->(:Fact)
# 证据边承载**文档维度**锚点（documentId/versionId/pageNumber/blockIds/evidenceHash）⇒
# 撤回一份文档 = 删该文档的证据边，事实节点与其他证据保留。
FACT_RELATION_TYPES = frozenset({"EVIDENCED_BY"})
```

`neo4j_client.py` 追加（沿用既有白名单断言风格，label/rel 走独立断言函数）：

```python
_FACT_LABEL = "Fact"
_EVIDENCE_REL = "EVIDENCED_BY"
_MAX_FACT_LIST_LIMIT = 500


def _assertFactLabel(label: str) -> None:
    if label not in FACT_LABELS:
        raise ValueError(f"label {label!r} not in FACT_LABELS")


def upsertFactNode(
    factKey: str, *, name: str | None, factType: str,
    properties: dict[str, Any] | None = None,
) -> None:
    """按 factKey 幂等 upsert 事实节点（MERGE）。属性为 None 时行为与既有节点一致。"""
    _assertFactLabel(_FACT_LABEL)
    driver = getDriver()
    cql = f"""
        MERGE (f:{_FACT_LABEL} {{key: $key}})
        SET f.name = $name, f.factType = $factType, f += $props
        RETURN f
    """
    with driver.session() as session:
        session.run(cql, key=factKey, name=name, factType=factType, props=properties or {})


def linkFactEvidence(
    factKey: str, *, documentId: str, documentLabel: str, documentKey: str,
    evidence: dict[str, Any],
) -> None:
    """写证据边（文档 → 事实）并把事实的 ``evidenceCount`` +1。

    边属性承载文档维度锚点（documentId/versionId/pageNumber/blockIds/evidenceHash）。
    计数用「边新建才 +1」语义（MERGE ... ON CREATE SET f.evidenceCount = ...）⇒
    重复写同一条证据不重复计数。
    """
    _assertFactLabel(_FACT_LABEL)
    _assertBusinessLabel(documentLabel)
    driver = getDriver()
    cql = f"""
        MERGE (d:BusinessEntity:{documentLabel} {{key: $documentKey}})
        MERGE (f:{_FACT_LABEL} {{key: $factKey}})
        MERGE (d)-[e:{_EVIDENCE_REL}]->(f)
        ON CREATE SET f.evidenceCount = coalesce(f.evidenceCount, 0) + 1
        SET e += $evidence, e.documentId = $documentId
        RETURN f
    """
    with driver.session() as session:
        session.run(
            cql, factKey=factKey, documentKey=documentKey, documentId=documentId,
            evidence=evidence or {},
        )


def deleteEvidenceByDocument(documentId: str) -> int:
    """撤回一份文档的证据：删该文档的 EVIDENCED_BY 边，事实计数 −1，归零删事实。

    幂等：重复调用不再改变计数（不会变负）。
    """
    _assertFactLabel(_FACT_LABEL)
    if not isinstance(documentId, str) or not documentId.strip():
        raise ValueError("documentId must be a non-empty string")
    driver = getDriver()
    cql = f"""
        MATCH (d)-[e:{_EVIDENCE_REL}]->(f:{_FACT_LABEL})
        WHERE e.documentId = $documentId
        WITH d, e, f, count(e) AS removed
        DELETE e
        SET f.evidenceCount = coalesce(f.evidenceCount, 0) - removed
        WITH f
        WHERE coalesce(f.evidenceCount, 0) <= 0
        DETACH DELETE f
        RETURN count(f) AS deletedFacts
    """
    with driver.session() as session:
        record = session.run(cql, documentId=documentId).single()
        return int(record["deletedFacts"]) if record else 0


def listFacts(limit: int = 500) -> list[dict]:
    """读事实节点及其证据列表（每行 = 一个事实 + evidence 列表）。"""
    _assertFactLabel(_FACT_LABEL)
    bounded = max(1, min(int(limit), _MAX_FACT_LIST_LIMIT))
    driver = getDriver()
    cql = f"""
        MATCH (f:{_FACT_LABEL})
        OPTIONAL MATCH (d)-[e:{_EVIDENCE_REL}]->(f)
        WITH f, collect({{documentId: e.documentId, versionId: e.versionId,
                         pageNumber: e.pageNumber, blockIds: e.blockIds,
                         evidenceHash: e.evidenceHash}}) AS evidences
        RETURN f.key AS key, f.name AS name, f.factType AS factType,
               f.clauseType AS clauseType, f.amount AS amount,
               f.date AS date, f.counterparty AS counterparty,
               f.evidenceCount AS evidenceCount, evidences
        LIMIT $limit
    """
    with driver.session() as session:
        return [dict(record) for record in session.run(cql, limit=bounded)]


def deleteFactNode(factKey: str) -> int:
    """删除单个事实节点（DETACH DELETE，连带其证据边）；返回删除数（补偿用）。"""
    _assertFactLabel(_FACT_LABEL)
    driver = getDriver()
    cql = f"""
        MATCH (f:{_FACT_LABEL} {{key: $key}})
        DETACH DELETE f
        RETURN count(f) AS deleted
    """
    with driver.session() as session:
        record = session.run(cql, key=factKey).single()
        return int(record["deleted"]) if record else 0


def getFactNode(factKey: str) -> dict | None:
    """按 factKey 读事实节点属性（None = 不存在）。"""
    _assertFactLabel(_FACT_LABEL)
    driver = getDriver()
    cql = f"""
        MATCH (f:{_FACT_LABEL} {{key: $key}})
        RETURN f.key AS key, f.name AS name, f.factType AS factType,
               f.evidenceCount AS evidenceCount
    """
    with driver.session() as session:
        record = session.run(cql, key=factKey).single()
        return dict(record) if record else None
```

⚠️ `neo4j_client` 顶部 import 段补 `FACT_LABELS, FACT_RELATION_TYPES`（照既有 `BUSINESS_*` 的 import 形态）。

- [ ] **Step 4: GREEN**

Run: `.venv/bin/python -m pytest app/tests/unit/test_graph_fact_primitives.py -q -p no:randomly`
Expected: 3 passed。

- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/graph_allowlist.py backend/app/infrastructure/neo4j_client.py \
  backend/app/tests/unit/test_graph_fact_primitives.py
git commit -m "feat(graph): 事实节点白名单 + Neo4j 事实读写原语（证据边/计数/撤回）"
```

---

### Task 2: 事实键 + `contract_no` 列（迁移 0195）+ 抽取管线扩字段

**Files:**
- Create: `backend/alembic/versions/0195_contract_clause_contract_no.py`
- Modify: `backend/app/domain/contract_clause_models.py`
- Modify: `backend/app/domain/contract_clause_schemas.py`
- Modify: `backend/app/services/contract_clause_prompt.py`
- Modify: `backend/app/services/contract_clause_service.py`
- Test: `backend/app/tests/integration/test_contract_clause_contract_no.py`（新建）

**Interfaces:**
- Produces:
  - `contract_clause_models` 新列 `contract_no: Mapped[str | None]`（String(64)）
  - `contract_clause_service.buildFactKey(*, contractNo: str | None, counterparty: str | None, documentType: str, documentId: str, clauseNo: str | None, clauseOrdinal: int | str | None = None) -> str`（纯函数，三级回落）
  - `contract_clause_prompt.ClauseDraft.contractNo: str | None`
  - 抽取 prompt 输出字段 `contractNo`（可空字符串，≤64 字符）
- Consumes: 无（Task 1 的原语在 Task 3 用）。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_contract_clause_contract_no.py
"""批 5a T2：contract_no 列 + 事实键三级回落（真实 PG）。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.domain.contract_clause_models import ContractClauseCandidate
from app.services.contract_clause_service import buildFactKey

pytestmark = pytest.mark.integration


def test_fact_key_uses_contract_number_first() -> None:
    key = buildFactKey(
        contractNo="HT-2026-1205-001", counterparty="苏州精密部件有限公司",
        documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3",
    )
    assert key == "ht-2026-1205-001#2.3"


def test_fact_key_normalizes_contract_number() -> None:
    a = buildFactKey(contractNo=" HT-2026-1205-001 ", counterparty=None,
                     documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3")
    b = buildFactKey(contractNo="ht-2026-1205-001", counterparty=None,
                     documentType="CONTRACT", documentId="DOC-B", clauseNo="2.3")
    assert a == b


def test_fact_key_falls_back_to_counterparty_then_document() -> None:
    withoutNo = buildFactKey(
        contractNo=None, counterparty="苏州精密部件有限公司",
        documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3",
    )
    # 回落键**不含** document_id ⇒ 跨文档可共享
    assert "doc-a" not in withoutNo.lower()
    withoutBoth = buildFactKey(
        contractNo=None, counterparty=None,
        documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3",
    )
    assert "doc-a" in withoutBoth.lower()


def test_fact_key_without_clause_no_is_document_private() -> None:
    key = buildFactKey(
        contractNo="HT-1", counterparty="X", documentType="CONTRACT",
        documentId="DOC-A", clauseNo=None,
    )
    assert "doc-a" in key.lower()


async def test_candidate_row_accepts_contract_no(client):
    from app.infrastructure import database as dbModule
    from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
    from app.domain.models import DocumentCatalog

    factory = dbModule.getSessionFactory()
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id="DOC-CNO-1", document_name="x", document_type="CONTRACT",
        )
        s.add(catalog); await s.flush()
        version = DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x", sha256="a" * 64, mime_type="text/plain",
            file_size=1, created_by="seed", status="PUBLISHED",
        )
        s.add(version); await s.flush()
        run = DocumentParseRun(
            version_id=version.id, run_no=1, parser_name="text-blocks",
            parser_config_hash="h", schema_version=1, quality_status="READY",
        )
        s.add(run); await s.flush()
        row = ContractClauseCandidate(
            catalog_id=catalog.id, version_id=version.id, status="CANDIDATE",
            clause_no="2.3", clause_type="penalty", title="违约金", content="x",
            content_hash="a" * 64, contract_no="HT-2026-1205-001",
            evidence_refs=[{"documentId": "DOC-A"}], llm_model="m",
        )
        s.add(row)
        await s.commit()
        got = (await s.execute(
            select(ContractClauseCandidate).where(
                ContractClauseCandidate.contract_no == "HT-2026-1205-001"
            )
        )).scalars().one()
        assert got.contract_no == "HT-2026-1205-001"
```

（上例已 seed 真实 catalog/version/parse_run 以满足 FK；如需更贴近抽取链，可复用 `test_contract_clause_extract.py` 的 `_seedDocument` 形态。）

- [ ] **Step 2: RED**

Run: `.venv/bin/python -m pytest app/tests/integration/test_contract_clause_contract_no.py -q -p no:randomly`
Expected: `ImportError: cannot import name 'buildFactKey'`。

- [ ] **Step 3: 实现**

迁移 `0195_contract_clause_contract_no.py`：

```python
"""合同条款候选加合同编号列（批 5a T2）：事实键的跨文档稳定标识。

Revision ID: 0195；down_revision: 0194（批 4b 图片索引，实施时以 `alembic heads` 为准）。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0195"
down_revision = "0194"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "contract_clause_candidate",
        sa.Column("contract_no", sa.String(64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("contract_clause_candidate", "contract_no")
```

ORM（`contract_clause_models.py`）加：

```python
    #: 合同编号（抽取所得；批 5a：跨文档识别同一事实的稳定标识；可空）
    contract_no: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
```

`contract_clause_service.py` 顶部补 `import re`（`hashlib` 若未导入则一并补）后加纯函数：

```python
_FACT_KEY_MAX = 96


def _normalizeFactScope(value: str | None) -> str | None:
    """规范化合同编号/对方：小写、去空白与 `_`、`/`→`-`、保留连字符、截断。"""
    if not isinstance(value, str):
        return None
    normalized = re.sub(r"[\s_]+", "", value.strip().lower()).replace("/", "-")  # 连字符保留
    return normalized[:64] or None


def buildFactKey(
    *, contractNo: str | None, counterparty: str | None, documentType: str,
    documentId: str, clauseNo: str | None,
) -> str:
    """事实键：``{contractScope}#{clauseNo}``。

    ``contractScope`` 三级回落：① 规范化合同编号 → ② ``{counterparty}+{documentType}``
    的短哈希（跨文档稳定）→ ③ ``doc:{document_id}``（退化为文档私有，语义安全）。
    ``clauseNo`` 缺失 ⇒ 用文档私有作用域（跨文档无法识别同一事实）。
    """
    scope = _normalizeFactScope(contractNo)
    if scope is None and counterparty:
        counterpart = _normalizeFactScope(counterparty)
        if counterpart:
            digest = hashlib.sha256(
                f"{counterpart}|{documentType}".encode()
            ).hexdigest()[:16]
            scope = f"cp-{digest}"
    if scope is None:
        scope = f"doc-{_normalizeFactScope(documentId) or 'unknown'}"
    clausePart = _normalizeFactScope(clauseNo)
    if clausePart is None:
        # 无条款号 ⇒ 无法跨文档识别同一事实 ⇒ 强制文档私有；用 ordinal 区分同文档不同条款
        scope = f"doc-{_normalizeFactScope(documentId) or 'unknown'}"
        clausePart = f"o{clauseOrdinal}" if clauseOrdinal is not None else "x"
    return f"{scope}#{clausePart}"[:_FACT_KEY_MAX]
```

prompt（`contract_clause_prompt.py`）：`_SYSTEM_PROMPT` 字段清单加 `contractNo（可空字符串，合同编号）`；`ClauseDraft` 加 `contractNo: str | None`；`_optionalText(item, "contractNo", CONTRACT_NO_MAX)` 解析（`CONTRACT_NO_MAX = 64`）；`parseClauseResponse` 组装 draft 时带上。

service（`contract_clause_service.py`）：`_buildCandidate` 落库加 `contract_no=draft.contractNo`；`_extractTarget` 解析出 `documentType`（`target.documentType`）供事实键用（若无该字段，从 catalog 查 `document_type`）。

- [ ] **Step 4: GREEN + 迁移实跑**

```bash
.venv/bin/python -m pytest app/tests/integration/test_contract_clause_contract_no.py -q -p no:randomly
DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' .venv/bin/alembic upgrade head
DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' .venv/bin/alembic check
```
Expected: 测试全绿；upgrade 到 0195；check 零新增 diff。

- [ ] **Step 5: Commit**

```bash
git add backend/alembic/versions/0195_contract_clause_contract_no.py \
  backend/app/domain/contract_clause_models.py backend/app/domain/contract_clause_schemas.py \
  backend/app/services/contract_clause_prompt.py backend/app/services/contract_clause_service.py \
  backend/app/tests/integration/test_contract_clause_contract_no.py
git commit -m "feat(contract): 合同编号字段 + 事实键三级回落（迁移 0195）"
```

---

### Task 3: 入图改造（Fact 节点 + 证据边）

**Files:**
- Modify: `backend/app/services/contract_graph_service.py`
- Modify: `backend/app/services/contract_clause_service.py`（复核通过时的入图调用）
- Test: `backend/app/tests/integration/test_contract_fact_graph.py`（新建）

**Interfaces:**
- Produces:
  - `contract_graph_service.FactGraphPayload`（frozen）：`factKey / documentId / documentName / title / versionId / pageNumber / blockIds / clauseType / amount / date / counterparty / evidenceHash / factType`
  - `contract_graph_service.buildFactGraphPayload(candidate, *, documentId, documentName, documentType) -> FactGraphPayload`
  - `contract_graph_service.publishFactToGraph(payload) -> FactGraphWriteResult`（写 Contract 锚点 → Fact 节点 → EVIDENCED_BY 边）
  - `contract_graph_service.removeFactFromGraph(factKey) -> int`（补偿：删本次新建的事实节点）
- Consumes: Task 1 原语（`upsertFactNode`/`linkFactEvidence`）、Task 2 的 `buildFactKey`。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_contract_fact_graph.py
"""批 5a T3：两文档同事实 ⇒ 1 个 Fact 节点 + 2 条证据边（真实 Neo4j 测试实例）。"""
from __future__ import annotations

import uuid

import pytest

from app.infrastructure import neo4j_client as neo4j
from app.services.contract_graph_service import buildFactGraphPayload, publishFactToGraph

pytestmark = pytest.mark.integration


class _Candidate:
    def __init__(self, **kw):
        self.id = kw.get("id", 1)
        self.version_id = kw.get("version_id", 10)
        self.clause_no = kw.get("clause_no", "2.3")
        self.clause_type = kw.get("clause_type", "penalty")
        self.title = kw.get("title", "违约金")
        self.content = kw.get("content", "逾期违约金 0.5%")
        self.amount = kw.get("amount", None)
        self.effective_date = kw.get("effective_date", None)
        self.counterparty = kw.get("counterparty", "苏州精密部件有限公司")
        self.page_number = kw.get("page_number", 1)
        self.block_ids = kw.get("block_ids", ["b_1_0001"])
        self.content_hash = kw.get("content_hash", "a" * 64)
        self.contract_no = kw.get("contract_no", "HT-2026-1205-001")


@pytest.fixture(autouse=True)
def _cleanGraph():
    neo4j.deleteBusinessGraph()
    yield
    neo4j.deleteBusinessGraph()


async def test_two_documents_share_one_fact_node():
    payloadA = buildFactGraphPayload(
        _Candidate(), documentId="DOC-A", documentName="a.pdf", documentType="CONTRACT"
    )
    payloadB = buildFactGraphPayload(
        _Candidate(), documentId="DOC-B", documentName="b.pdf", documentType="CONTRACT"
    )
    assert payloadA.factKey == payloadB.factKey

    await publishFactToGraph(payloadA)
    await publishFactToGraph(payloadB)

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 2
    assert {e["documentId"] for e in facts[0]["evidences"]} == {"DOC-A", "DOC-B"}


async def test_repeated_publish_same_document_does_not_double_count():
    payload = buildFactGraphPayload(
        _Candidate(), documentId="DOC-A", documentName="a.pdf", documentType="CONTRACT"
    )
    await publishFactToGraph(payload)
    await publishFactToGraph(payload)
    facts = neo4j.listFacts()
    assert len(facts) == 1 and facts[0]["evidenceCount"] == 1


async def test_fact_key_differs_across_contracts():
    a = buildFactGraphPayload(
        _Candidate(contract_no="HT-1"), documentId="DOC-A", documentName="a",
        documentType="CONTRACT",
    )
    b = buildFactGraphPayload(
        _Candidate(contract_no="HT-2"), documentId="DOC-B", documentName="b",
        documentType="CONTRACT",
    )
    assert a.factKey != b.factKey
```

- [ ] **Step 2: RED**

Run: `TEST_NEO4J_URI=bolt://localhost:7688 .venv/bin/python -m pytest app/tests/integration/test_contract_fact_graph.py -q -p no:randomly`
Expected: `ImportError: cannot import name 'buildFactGraphPayload'`。

- [ ] **Step 3: 实现**

`contract_graph_service.py` 改造（保留旧 `ClauseGraphPayload`/`publishClauseToGraph` 一段过渡，或直接替换——**直接替换**，旧 Clause 节点生产不存在）：

```python
SOURCE_CONTRACT_FACT = "contract_clause_fact"
FACT_TYPE_CLAUSE = "clause"


@dataclass(frozen=True, slots=True)
class FactGraphPayload:
    """入图快照：事实节点（共享）+ 该文档的证据边（文档维度锚点）。"""

    factKey: str
    documentId: str
    documentName: str | None
    title: str
    versionId: int
    pageNumber: int | None
    blockIds: list[Any]
    clauseType: str
    amount: str | None
    date: str | None
    counterparty: str | None
    evidenceHash: str


@dataclass(frozen=True, slots=True)
class FactGraphWriteResult:
    factKey: str
    wasPreExisting: bool


def buildFactGraphPayload(
    candidate: Any, *, documentId: str, documentName: str | None, documentType: str
) -> FactGraphPayload:
    """候选 → 事实入图快照（事实键由 Task 2 的 buildFactKey 计算）。"""
    from app.services.contract_clause_service import buildFactKey

    factKey = buildFactKey(
        contractNo=getattr(candidate, "contract_no", None),
        counterparty=getattr(candidate, "counterparty", None),
        documentType=documentType,
        documentId=documentId,
        clauseNo=getattr(candidate, "clause_no", None),
    )
    return FactGraphPayload(
        factKey=factKey, documentId=documentId, documentName=documentName,
        title=candidate.title, versionId=candidate.version_id,
        pageNumber=candidate.page_number, blockIds=list(candidate.block_ids or []),
        clauseType=candidate.clause_type, amount=candidate.amount,
        date=candidate.effective_date, counterparty=candidate.counterparty,
        evidenceHash=candidate.content_hash,
    )


def _writeFactGraph(payload: FactGraphPayload) -> FactGraphWriteResult:
    """Contract 锚点 → Fact 节点 → EVIDENCED_BY 证据边。

    中途失败（Fact MERGE 之后）⇒ 若事实节点是本次新建，best-effort 删除
    （连带证据边），避免「图里有未 ACCEPTED 的孤儿事实」。
    """
    wasPreExisting = neo4j.getFactNode(payload.factKey) is not None
    factUpserted = False
    try:
        neo4j.upsertBusinessEntityNode(
            label="Contract", key=payload.documentId, code=payload.documentId,
            name=payload.documentName, source="document_catalog",
        )
        neo4j.upsertFactNode(
            payload.factKey, name=payload.title, factType=FACT_TYPE_CLAUSE,
            properties={
                "clauseType": payload.clauseType, "amount": payload.amount,
                "date": payload.date, "counterparty": payload.counterparty,
            },
        )
        factUpserted = True
        neo4j.linkFactEvidence(
            payload.factKey, documentId=payload.documentId,
            documentLabel="Contract", documentKey=payload.documentId,
            evidence={
                "documentId": payload.documentId, "versionId": payload.versionId,
                "pageNumber": payload.pageNumber, "blockIds": payload.blockIds,
                "evidenceHash": payload.evidenceHash,
            },
        )
    except Exception:
        if factUpserted and not wasPreExisting:
            try:
                neo4j.deleteFactNode(payload.factKey)
            except Exception as exc:  # noqa: BLE001 - 补偿边界
                logger.warning(MSG_GRAPH_COMPENSATION_FAILED, payload.factKey, exc, exc_info=True)
        raise
    return FactGraphWriteResult(factKey=payload.factKey, wasPreExisting=wasPreExisting)


async def publishFactToGraph(payload: FactGraphPayload) -> FactGraphWriteResult:
    """异步入口（同步驱动放线程池）。失败向上抛 ⇒ 复核 fail-closed。"""
    return await asyncio.to_thread(_writeFactGraph, payload)
```

（`deleteFactNode` 在 Task 1 的 `neo4j_client` 补：`MATCH (f:Fact {key:$key}) DETACH DELETE f RETURN count(f) AS deleted`。）

`contract_clause_service.py` 的复核路径：`publishClauseToGraph(payload)` 改为 `publishFactToGraph(buildFactGraphPayload(candidate, ...))`；`documentType` 从 catalog 读（`_resolveTarget` 里已有 catalog ⇒ 加 `documentType=catalog.document_type`）。

- [ ] **Step 4: GREEN + 回归**

```bash
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_contract_fact_graph.py \
  app/tests/integration/test_contract_clause_review.py -q -p no:randomly
```
Expected: 全绿（既有 review 用例按新模型调整断言：改查 `listFacts()` 而非 `listClauseNodes()`）。

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/contract_graph_service.py backend/app/services/contract_clause_service.py \
  backend/app/infrastructure/neo4j_client.py backend/app/tests/integration/test_contract_fact_graph.py \
  backend/app/tests/integration/test_contract_clause_review.py
git commit -m "feat(graph): 条款事实入图改造（Fact 节点 + EVIDENCED_BY 证据边）"
```

---

### Task 4: 撤回语义（撤文档 ⇒ 只撤其证据）

**Files:**
- Modify: `backend/app/services/document_service.py`（删文档路径）
- Modify: `backend/app/services/graph_relation_service.py`
- Test: `backend/app/tests/integration/test_contract_fact_withdraw.py`（新建）

**Interfaces:**
- Produces: `GraphRelationService.deleteEvidenceByDocument(documentId) -> int`；`document_service._deleteGraphContracts` 内调用（同一 try/except 语义）。
- Consumes: Task 1 的 `deleteEvidenceByDocument`。

- [ ] **Step 1: 写失败测试**

```python
# backend/app/tests/integration/test_contract_fact_withdraw.py
"""批 5a T4：撤回一份文档只移除其证据；事实与其他证据保留（真实 Neo4j）。"""
from __future__ import annotations

import pytest

from app.infrastructure import neo4j_client as neo4j
from app.services.contract_graph_service import buildFactGraphPayload, publishFactToGraph

pytestmark = pytest.mark.integration


class _Candidate:
    id = 1
    version_id = 10
    clause_no = "2.3"
    clause_type = "penalty"
    title = "违约金"
    content = "逾期违约金 0.5%"
    amount = None
    effective_date = None
    counterparty = "苏州精密部件有限公司"
    page_number = 1
    block_ids = ["b_1_0001"]
    content_hash = "a" * 64
    contract_no = "HT-2026-1205-001"


@pytest.fixture(autouse=True)
def _cleanGraph():
    neo4j.deleteBusinessGraph()
    yield
    neo4j.deleteBusinessGraph()


def _publish(documentId: str):
    payload = buildFactGraphPayload(
        _Candidate(), documentId=documentId, documentName=f"{documentId}.pdf",
        documentType="CONTRACT",
    )
    return payload


async def test_withdraw_one_document_keeps_fact_and_other_evidence():
    payloadA = _publish("DOC-A")
    payloadB = _publish("DOC-B")
    await publishFactToGraph(payloadA)
    await publishFactToGraph(payloadB)
    assert len(neo4j.listFacts()) == 1

    neo4j.deleteEvidenceByDocument("DOC-A")

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert {e["documentId"] for e in facts[0]["evidences"]} == {"DOC-B"}


async def test_withdraw_last_evidence_removes_fact():
    payload = _publish("DOC-A")
    await publishFactToGraph(payload)
    neo4j.deleteEvidenceByDocument("DOC-A")
    assert neo4j.listFacts() == []


async def test_withdraw_is_idempotent():
    payload = _publish("DOC-A")
    await publishFactToGraph(payload)
    neo4j.deleteEvidenceByDocument("DOC-A")
    neo4j.deleteEvidenceByDocument("DOC-A")
    assert neo4j.listFacts() == []
```

- [ ] **Step 2: RED**

Run: `TEST_NEO4J_URI=bolt://localhost:7688 .venv/bin/python -m pytest app/tests/integration/test_contract_fact_withdraw.py -q -p no:randomly`
Expected: `AttributeError: module 'app.infrastructure.neo4j_client' has no attribute 'deleteEvidenceByDocument'`（若 Task 1 已加则失败点为计数/删除语义）。

- [ ] **Step 3: 实现**

`graph_relation_service.py`：

```python
    def deleteEvidenceByDocument(self, documentId: str) -> int:
        """撤回一份文档的图谱证据（删该文档的 EVIDENCED_BY 边；事实按计数存活）。"""
        return neo4j.deleteEvidenceByDocument(documentId)
```

`document_service._deleteGraphContracts`：在既有 Contract/Clause 清理之外，加证据撤回（**顺序**：先撤证据边（它会连带删除归零的事实节点），再删 Contract 锚点节点）：

```python
        service.deleteEvidenceByDocument(documentId)
        service.deleteContractNodes(documentId)
```

（旧的 `deleteClauseNodes` 调用移除——文档私有 Clause 节点已不存在。）

- [ ] **Step 4: GREEN + 回归**

```bash
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_contract_fact_withdraw.py \
  app/tests/integration/test_delete_document_relations.py -q -p no:randomly
```
Expected: 全绿。

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/document_service.py backend/app/services/graph_relation_service.py \
  backend/app/tests/integration/test_contract_fact_withdraw.py
git commit -m "feat(graph): 撤回按证据范围——撤文档只移除其证据边（事实按计数存活）"
```

---

### Task 5: GRAPH 路检索改造（事实 + 证据聚合）

**Files:**
- Modify: `backend/app/services/knowledge/clause_evidence.py`
- Modify: `backend/app/services/knowledge/graph_route.py`
- Test: `backend/app/tests/integration/test_graph_evidence_bridge.py`（追加用例）

**Interfaces:**
- Produces: `clause_evidence.buildClauseEvidence(facts, *, catalogRows, question, maxLevel, topK) -> list[KnowledgeEvidenceRead]`（事实 + 证据聚合；证据里的页/块来自**边属性**）。
- Consumes: Task 1 的 `listFacts`。

- [ ] **Step 1: 写失败测试**（追加到既有 `test_graph_evidence_bridge.py`）

```python
async def test_clause_evidence_exposes_evidence_list(client):
    """事实证据：证据里的 documentId/pageNumber 来自证据边（不再是节点属性）。"""
    from app.infrastructure import neo4j_client as neo4j
    from app.services.knowledge import clause_evidence

    neo4j.deleteBusinessGraph()
    try:
        neo4j.upsertBusinessEntityNode(
            label="Contract", key="DOC-F1", code="DOC-F1", name="f1.pdf",
            source="document_catalog",
        )
        neo4j.upsertFactNode(
            "cp-x#2.3", name="逾期违约金", factType="clause",
            properties={"clauseType": "penalty", "counterparty": "苏州精密"},
        )
        neo4j.linkFactEvidence(
            "cp-x#2.3", documentId="DOC-F1", documentLabel="Contract",
            documentKey="DOC-F1",
            evidence={"documentId": "DOC-F1", "versionId": 7, "pageNumber": 3,
                      "blockIds": ["b_1_0002"], "evidenceHash": "a" * 64},
        )
        facts = neo4j.listFacts()
        rows = clause_evidence.buildClauseEvidence(
            facts,
            catalogRows=[("DOC-F1", "L1", True)],
            question="逾期违约金", maxLevel="L1", topK=5,
        )
        assert rows and rows[0].source_ref is not None
        assert rows[0].source_ref.record_key == "cp-x#2.3"
        assert rows[0].source_ref.document_id == "DOC-F1"
        assert rows[0].source_ref.page == 3
    finally:
        neo4j.deleteBusinessGraph()
```

- [ ] **Step 2: RED**

Run: `TEST_NEO4J_URI=bolt://localhost:7688 .venv/bin/python -m pytest app/tests/integration/test_graph_evidence_bridge.py -q -p no:randomly`
Expected: 旧实现读节点属性 ⇒ 新用例失败（record_key/document_id/page 断言不成立）。

- [ ] **Step 3: 实现**

`clause_evidence.py`：输入从「节点列表」改为「事实列表」，每条事实产出**一条证据**（含其证据列表）：

```python
def buildClauseEvidence(
    facts: list[dict[str, Any]],
    *,
    catalogRows: list[tuple[str, str, bool]],
    question: str,
    maxLevel: str,
    topK: int,
) -> list[KnowledgeEvidenceRead]:
    """事实 + 证据 → GRAPH 路条款证据。

    事实节点（共享）⇒ 一条证据；其 ``evidences`` 列表给出各文档的锚点
    （documentId/versionId/pageNumber/blockIds），引用可定位到具体文档位置。
    """
```

要点：
- 访问闸门沿用既有实现（catalog 行缺失/密级超范围/``ai_context_enabled`` 非 True ⇒ 丢弃）——**按证据里的 documentId 逐条判定**（一个事实的多条证据可能跨不同密级文档 ⇒ 取满足访问条件的那条作为引用锚点）。
- 打分：事实名 + clauseType + counterparty 走既有 `matchTerms`。
- `source_ref`：object="Clause"（事实类型）、record_key=factKey、document_id=证据的 documentId、page=证据的 pageNumber。

`graph_route.py`：`_listClauseNodesSafe` → `_listFactsSafe`（调 `neo4j.listFacts`）；`_appendClauseEvidence` 传事实列表。

- [ ] **Step 4: GREEN + 回归**

```bash
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_graph_evidence_bridge.py \
  app/tests/unit/test_knowledge_graph_route.py -q -p no:randomly
```
Expected: 全绿。

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/knowledge/clause_evidence.py backend/app/services/knowledge/graph_route.py \
  backend/app/tests/integration/test_graph_evidence_bridge.py
git commit -m "feat(graph): GRAPH 路条款证据改为事实+证据聚合（锚点取自证据边）"
```

---

### Task 6: 端到端 + A5 回归

**Files:**
- 验证无代码；Modify: `Harness/wiki/document-pipeline.md`、`Harness/changes/2026-12-05-batch5a-multi-evidence-facts/summary.md`、MEMORY

- [ ] **Step 1: 后端回归（串行单进程）**

```bash
pgrep -fl pytest
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest \
  app/tests/unit/test_graph_fact_primitives.py \
  app/tests/integration/test_contract_clause_contract_no.py \
  app/tests/integration/test_contract_fact_graph.py \
  app/tests/integration/test_contract_fact_withdraw.py \
  app/tests/integration/test_graph_evidence_bridge.py \
  app/tests/integration/test_contract_clause_review.py \
  app/tests/integration/test_contract_clause_extract.py \
  app/tests/integration/test_delete_document_relations.py \
  app/tests/integration/test_document_catalog_api.py -q -p no:randomly
```
Expected: 全绿（除 catalog 2 基线红）。

- [ ] **Step 2: A5 回归**

`cd backend && DOCUMENT_VECTOR_COLLECTION=v2 .venv/bin/python -m scripts.eval.run_eval --run --corpus-only`
Expected: 五项逐项等于基线（0.9877/1.0/0.9839/1.0/1.0）。

- [ ] **Step 3: 真栈冒烟**

重建后端镜像（+ 迁移 0195）：上传**两份同合同号**的合同文档 → 复核各确认一条同条款 ⇒ 图里 **1 个** Fact 节点 + 2 条证据边 ⇒ 撤其中一份文档 ⇒ 事实仍在、只剩 1 条证据 ⇒ 撤第二份 ⇒ 事实消失。

- [ ] **Step 4: 文档收口 + Commit**

`Harness/wiki/document-pipeline.md` 新增「多证据 / 撤回语义」节；`Harness/changes/2026-12-05-batch5a-multi-evidence-facts/summary.md`（9 段格式）；MEMORY 新增条目。

```bash
git add Harness/wiki/document-pipeline.md Harness/changes/2026-12-05-batch5a-multi-evidence-facts \
  backend/scripts/eval/results/<本次归档>.json
git commit -m "docs(graph): 批 5a 收口——多证据/撤回语义验证回填"
```

---

## 验证清单

- [ ] 事实键三级回落（合同编号 / counterparty 哈希 / 文档私有）；条款号缺失 ⇒ 文档私有
- [ ] 两文档同事实 ⇒ 1 Fact + 2 证据边 + `evidenceCount=2`
- [ ] 重复发布同文档 ⇒ 计数不增
- [ ] 撤一份 ⇒ 该边消失、计数 1、事实与另一份证据保留
- [ ] 撤最后一份 ⇒ 事实删除
- [ ] 重复撤 ⇒ 幂等、计数不为负
- [ ] GRAPH 路证据：锚点取自证据边（documentId/page/blockIds）
- [ ] 密级与 `ai_context_enabled` 闸在事实-证据聚合下仍 fail-closed
- [ ] 迁移 0195 + `alembic check` 零新增 diff
- [ ] A5 不退步；ruff 净新增 0

## 关键陷阱（写给实现者）

1. **生产无存量 Clause 节点** ⇒ 直接重构模型，不要写存量图谱迁移脚本（本地冒烟节点可清）。
2. **`evidenceCount` 只在证据边新建时 +1**（`ON CREATE SET`）⇒ 重复发布不重复计数；撤边必须同一条 Cypher 内 `−1` 且归零删事实（否则中间态会留下空事实）。
3. **文档维度锚点只在边上**（documentId/versionId/pageNumber/blockIds/evidenceHash）；节点上放业务维度属性 + 计数。检索侧改读边。
4. **事实键回落必须安全**：最差退化成今天的文档私有行为（语义安全），不要因为缺合同编号就丢弃条款。
5. **事实键不得用条款文本哈希做唯一键**（不同合同的同款模板条款会误并）⇒ 文本哈希只做冲突告警。
6. **旧 `listClauseNodes` / `deleteClauseNodesByDocumentId` / `HAS_CLAUSE` 白名单**：随模型重构移除或保留但不再调用（白名单项删除要同步 `semantic_release_design_checks` 的 GRF-001 校验口径）。
7. **测试环境**：跑 pytest 前先 `pgrep -fl pytest`；同库并发 TRUNCATE 会制造幻影失败。
