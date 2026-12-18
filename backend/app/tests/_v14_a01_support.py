"""A01 · V1.4：**角色边界**夹具支撑（D01 角色快照 → 检索层）。

## 为什么要有这个模块

V1.4 总控把 **W1 优先项**定为「角色边界」：用 **D01 的角色快照**建夹具，
验证**跨组织同名对象**在检索链上是否隔离。

D01 的快照（`Harness/changes/2026-12-17-v14-d01/role-snapshot.json`）给的是
**资产层**的口径（两数据源 `THBI` / `THBI2` × 三档位）⇒ A01 要把它**接到检索链**上，
才有「同一套夹具、跨层对账」。

## 本模块提供什么

1. **两组织 × 同名对象 × 两份同名文档**的隔离副本世界（真实 PostgreSQL 行）：
   - 复用 D01 的 `seedSnapshotWorld`（两数据源 / 两组织 / 三档位 / 三类授权主体）；
   - 追加**两份文档**：**文档名完全相同**、**关联的业务对象也完全相同**
     （`entity_type=PO` / `entity_key=PO001`）⇒ **同名歧义**的最强形态。
2. **一份「仅文档失权」的文档**（`ai_context_enabled=false`）⇒ A01.04 交给
   D07 的**可回放样本**（撤权只发生在文档层，不动对象层授权）。
3. **向量召回替身**（按 `document_id` 列表确定性返回 chunk）⇒ 不写 Milvus。
4. **证据落盘**（仅当 `V14_A01_EVIDENCE_DIR` 指定时写盘）。

## ⚠️ 本夹具刻意制造「同名歧义」

两份文档的 `document_name` 与关联对象**完全一致** ⇒ 这**不是**一个「正常」的
语料，而是**同名歧义的极端形态** ⇒ 用它来暴露「检索链能不能区分跨组织同名」。

隔离结论（V1.4 A01 实测，详见归档 `role-boundary.md`）：

| 层 | 跨组织同名是否隔离 | 依据 |
|---|---|---|
| 资产 / 授权层 | ✅ **隔离** | 资产键含 `database` 段（`v1:UNKNOWN:THBI:…` vs `…:THBI2:…`）⇒ 同名对象的键**不同**；执行层按**整串**比较 |
| 召回候选层（纵深第二层） | ⚠️ **纵深不足** | `filterClassesByAssetKeys` 把 `database` 段**丢弃** ⇒ 比对退化为 `(owner, name)`；隔离实际由「授权集按 `datasource_id` 收窄」保证 |
| 文档检索层 | ❌ **不隔离** | 文档表**没有**组织 / 数据源维度；`document_entity_relation.entity_key` 只到本体 / 业务对象语义键（无 `database` 段）⇒ 跨组织同名文档**不可分辨** |

⇒ 文档层的缺口**需要**文档 ↔ 数据源绑定（**D02 / D03 / C02 的边界**），
本包只取证与登记，不越界改 schema。
"""

from __future__ import annotations

import csv
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import (
    DocEntityRelationType,
    DocumentSecurityLevel,
    DocumentStatus,
    DocumentType,
)
from app.domain.models import DocumentCatalog, DocumentEntityRelation
from app.tests._v14_d01_support import (
    DATASOURCE_A,
    DATASOURCE_B,
    ORG_A,
    ORG_B,
    PROFILE_NONE,
    PROFILE_PARTIAL,
    World,
    resolveScope,
    seedSnapshotWorld,
)

#: 证据落盘目录（未设置 ⇒ ``None`` ⇒ 不落盘，测试只做断言）。
EVIDENCE_DIR_ENV = "V14_A01_EVIDENCE_DIR"

#: 两份**同名**文档（文档名相同 ⇒ 同名歧义）。
DOC_A = "V14DOC_A"
DOC_B = "V14DOC_B"
#: 两份文档共用的**同名业务对象**（跨组织同名 ⇒ 最强歧义形态）。
SHARED_ENTITY_TYPE = "PO"
SHARED_ENTITY_KEY = "PO001"
#: 被「仅文档失权」的文档（``ai_context_enabled=false`` ⇒ 不参与检索）。
DOC_REVOKED = "V14DOC_REVOKED"


@dataclass(frozen=True)
class BoundaryWorld:
    """角色边界世界（D01 的世界 + 文档侧同名歧义）。"""

    world: World
    documentIds: tuple[str, ...]
    sharedEntityType: str
    sharedEntityKey: str


async def seedBoundaryWorld(session: AsyncSession) -> BoundaryWorld:
    """建出「两组织 × 同名对象 × 两份同名文档」的隔离副本。

    复用 D01 的 `seedSnapshotWorld`（资产层世界）⇒ **同一套夹具**跨层对账。
    """
    world = await seedSnapshotWorld(session)
    for docId in (DOC_A, DOC_B):
        session.add(
            DocumentCatalog(
                document_id=docId,
                # ⚠️ **文档名完全相同** ⇒ 同名歧义。
                document_name="采购订单管理制度",
                document_type=DocumentType.SOP,
                version="v1.0",
                status=DocumentStatus.ACTIVE,
                security_level=DocumentSecurityLevel.L1,
                effective_date=date(2026, 1, 1),
                owner=None,
            )
        )
        # ⚠️ **关联的业务对象也完全相同** ⇒ 跨组织同名对象在文档侧不可分辨。
        session.add(
            DocumentEntityRelation(
                document_id=docId,
                entity_type=SHARED_ENTITY_TYPE,
                entity_key=SHARED_ENTITY_KEY,
                relation_type=DocEntityRelationType.SOP,
            )
        )
    # 「仅文档失权」样本：运营在文档中心关掉 AI 上下文 ⇒ 不参与检索。
    session.add(
        DocumentCatalog(
            document_id=DOC_REVOKED,
            document_name="采购订单管理制度（已停用）",
            document_type=DocumentType.SOP,
            version="v1.0",
            status=DocumentStatus.ACTIVE,
            security_level=DocumentSecurityLevel.L1,
            effective_date=date(2026, 1, 1),
            owner=None,
            ai_context_enabled=False,
            ai_context_note="V1.4 A01 · D07 可回放样本：仅文档层失权",
        )
    )
    session.add(
        DocumentEntityRelation(
            document_id=DOC_REVOKED,
            entity_type=SHARED_ENTITY_TYPE,
            entity_key=SHARED_ENTITY_KEY,
            relation_type=DocEntityRelationType.SOP,
        )
    )
    await session.commit()
    return BoundaryWorld(
        world=world,
        documentIds=(DOC_A, DOC_B, DOC_REVOKED),
        sharedEntityType=SHARED_ENTITY_TYPE,
        sharedEntityKey=SHARED_ENTITY_KEY,
    )


def patchVectorRecall(monkeypatch: Any, docIds: Sequence[str]) -> None:
    """向量召回替身：按 ``document_id`` 列表确定性返回 chunk（**不写 Milvus**）。"""

    async def _search(
        self: Any,
        query_text: str,
        *,
        user: Any = None,
        session: Any = None,
        top_k: int = 5,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        return [
            {
                "document_id": docId,
                "chunk_text": f"条款正文 {docId}",
                "chunk_sequence": 0,
                "distance": 0.2,
                "score": 0.8,
                "document_name": "采购订单管理制度",
            }
            for docId in list(docIds)[:top_k]
        ]

    from app.services.rag_service import RagService

    monkeypatch.setattr(RagService, "searchDocuments", _search)


def evidenceDir() -> Path | None:
    """证据目录（未配置 ⇒ ``None`` ⇒ 不落盘）。"""
    raw = os.environ.get(EVIDENCE_DIR_ENV, "").strip()
    if not raw:
        return None
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def writeEvidenceCsv(
    name: str, header: Sequence[str], rows: Sequence[Sequence[Any]]
) -> Path | None:
    """把 CSV 证据写进证据目录（未配置目录 ⇒ 跳过）。"""
    directory = evidenceDir()
    if directory is None:
        return None
    target = directory / name
    with target.open("w", encoding="utf-8", newline="") as handle:
        # lineterminator="\n"：默认的 "\r\n" 会被 git diff --check 判成行尾空白。
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(list(header))
        for row in rows:
            writer.writerow(list(row))
    return target


__all__ = [
    "DATASOURCE_A",
    "DATASOURCE_B",
    "DOC_A",
    "DOC_B",
    "DOC_REVOKED",
    "EVIDENCE_DIR_ENV",
    "ORG_A",
    "ORG_B",
    "PROFILE_NONE",
    "PROFILE_PARTIAL",
    "SHARED_ENTITY_KEY",
    "SHARED_ENTITY_TYPE",
    "BoundaryWorld",
    "evidenceDir",
    "patchVectorRecall",
    "resolveScope",
    "seedBoundaryWorld",
    "seedSnapshotWorld",
    "writeEvidenceCsv",
]
