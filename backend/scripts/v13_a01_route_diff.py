"""V1.3 A01 · P1-02：**三入口对照测量**（扩召前后排名 / 延迟 / 真实命中）。

任务书 A01.05：「以**相同用户、版本和时点**对照三入口，记录**扩召前后排名、延迟
与真实命中**。采用入口级旁路或白名单，**禁止全局打开**。」

本脚本做什么
------------
对每个用例 × 每个入口（Chat / Agent / API）× 每条路径（旧路径 / 统一编排）：

1. 用**同一个**身份、**同一个**生效期时点、**同一份**语料跑一次；
2. 记录：**交付条数**、**取数窗口**、**命中排名（ref 序列）**、**延迟**、
   **状态**（超时/零命中/预算耗尽/拒绝可区分）、**是否不完整**；
3. 产出两个专项文件（交 A02 / A03 / A05）：
   - `route-diff.csv`：入口 × 路径 × 排名/延迟/状态对照；
   - `recall.jsonl`：逐题召回判定（命中数 / 应命中数 / 召回率）。

⚠️ **口径声明（不得把替身结论写成真实验收）**
------------------------------------------------
本脚本的**向量召回是替身**（按用例语料构造的确定性命中集，过滤逻辑复用**真实**
`filterDocumentHits` / `buildDocumentEvidence`）⇒ 它验的是

> **入口接线 + 取数窗口 + 既有过滤闸 + 排序口径**

**不是**真实向量召回质量。真实向量侧结论需要 **B01 的已发布有效版本语料**
（任务书 §1「真实联测等 B01 有效版本、D01 授权、D04 路由」）⇒ 产出文件里的
`retrievalMode` 列恒为 `stub`，**不得**当作真实召回率验收。

用法
----
```bash
cd backend
.venv/bin/python -m scripts.v13_a01_route_diff \
    --cases app/tests/fixtures/v13_a01_entry_cases.json \
    --out-dir ../Harness/changes/2026-12-16-v13-a01-p1-02
```
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from app.domain.enums import DocumentSecurityLevel, DocumentStatus
from app.domain.models import DocumentCatalog
from app.services.knowledge.document_search import (
    buildDocumentEvidence,
    filterDocumentHits,
)
from app.services.knowledge.goldset import GoldCase, evaluateGold

#: 入口标识（与 `entry_adapter` 的口径一致）。
ENTRY_CHAT = "chat"
ENTRY_AGENT = "agent"
ENTRY_API = "api"

#: 入口 → 旁路开关（统一编排路径打开它；旧路径关掉它）。
_ENTRY_FLAG = {
    ENTRY_CHAT: "CHAT_DOC_CONTEXT_UNIFIED",
    ENTRY_AGENT: "AGENT_PROCUREMENT_UNIFIED",
    ENTRY_API: "PROCUREMENT_DOCUMENTS_UNIFIED",
}

#: 取数模式标注（**替身召回** ⇒ 恒为 `stub`）。
RETRIEVAL_MODE = "stub"


@dataclass(frozen=True, slots=True)
class Case:
    """一个对照用例（**口径冻结**：身份 / 时点 / 语料 / 期望都在数据里）。"""

    id: str
    question: str
    topK: int
    expectedRefs: tuple[str, ...]
    entityKeys: tuple[str, ...]
    documentTypes: tuple[str, ...]
    effectiveAt: date | None
    corpus: tuple[dict[str, Any], ...]
    agentTool: str = "policy"


def _parseCase(raw: dict[str, Any]) -> Case:
    effectiveAt = raw.get("effectiveAt")
    return Case(
        id=str(raw["id"]),
        question=str(raw["question"]),
        topK=int(raw.get("topK") or 3),
        expectedRefs=tuple(str(ref) for ref in (raw.get("expectedRefs") or ())),
        entityKeys=tuple(str(key) for key in (raw.get("entityKeys") or ())),
        documentTypes=tuple(str(t) for t in (raw.get("documentTypes") or ())),
        effectiveAt=date.fromisoformat(effectiveAt) if effectiveAt else None,
        corpus=tuple(raw.get("corpus") or ()),
        agentTool=str(raw.get("agentTool") or "policy"),
    )


def _catalogOf(item: dict[str, Any]) -> DocumentCatalog:
    """语料项 ⇒ `DocumentCatalog` 行对象（**不落库**，只给真实过滤器用）。"""
    return DocumentCatalog(
        document_id=str(item["ref"]),
        document_name=str(item.get("title") or item["ref"]),
        document_type=str(item.get("documentType") or "SOP"),
        version=str(item.get("version") or "v1.0"),
        status=DocumentStatus(str(item.get("status") or "ACTIVE")),
        security_level=DocumentSecurityLevel(str(item.get("securityLevel") or "L1")),
        effective_date=(
            date.fromisoformat(str(item["effectiveDate"]))
            if item.get("effectiveDate")
            else None
        ),
        owner=None,
    )


def _stubSearch(case: Case):
    """构造**确定性**的检索替身（复用真实过滤闸）。

    形状与真实检索一致：**先按窗口取回（截断到 topK）⇒ 再按目录闸过滤**
    ⇒ 这正是「先取后滤」的固有形态，也是 C01「第 4 条才相关」的成因。
    """

    async def _search(
        session: Any,
        user: Any,
        *,
        query: str,
        topK: int,
        documentTypes: list[str] | None = None,
        entityKeys: list[str] | None = None,
        effectiveAt: date | None = None,
        **kwargs: Any,
    ) -> list[Any]:
        catalogById = {str(item["ref"]): _catalogOf(item) for item in case.corpus}
        relationsByDoc: dict[str, set[tuple[str, str]]] = {}
        for item in case.corpus:
            for key in item.get("entityKeys") or ():
                entityType, _, entityKey = str(key).partition(":")
                relationsByDoc.setdefault(str(item["ref"]), set()).add(
                    (entityType.upper(), entityKey.upper())
                )
        hits = [
            {
                "document_id": str(item["ref"]),
                "chunk_text": str(item.get("snippet") or ""),
                "chunk_sequence": 0,
                "distance": 0.2,
                "score": 0.8,
                "document_name": str(item.get("title") or item["ref"]),
            }
            for item in case.corpus
        ]
        hits = hits[: max(1, min(topK, 50))]
        kept = filterDocumentHits(
            hits,
            catalogById,
            relationsByDoc,
            documentTypes=documentTypes,
            entityKeys=entityKeys,
            effectiveAt=effectiveAt,
        )
        return [
            buildDocumentEvidence(
                hit,
                catalogById[hit["document_id"]],
                tuple(sorted(relationsByDoc.get(hit["document_id"], set()))),
            )
            for hit in kept
        ]

    return _search


def _scopeStub(user: Any):
    """权限口径替身（**同用户、同可见域、同对象类型** ⇒ 三入口同源）。"""

    async def _resolve(session: Any, **kwargs: Any) -> Any:
        from app.services.knowledge.permission import KnowledgeScope

        return KnowledgeScope(
            domain_codes=("PROCUREMENT",),
            org_codes=tuple(getattr(user, "departments", ()) or ()),
            entity_types=("SUPPLIER",),
            max_security_level="L1",
            is_admin=False,
        )

    return _resolve


async def _runChat(case: Case, user: Any) -> tuple[list[str], str, bool]:
    from app.services.chat_document_context import buildDocumentContextResult

    result = await buildDocumentContextResult(
        None,
        user,
        case.question,
        topK=case.topK,
        entityKeys=list(case.entityKeys) or None,
        documentTypes=list(case.documentTypes) or None,
        effectiveAt=case.effectiveAt,
    )
    retrieval = result.retrieval
    if retrieval is None:
        return [], "DISABLED", False
    return list(retrieval.refs), retrieval.outcome, retrieval.incomplete


async def _runAgent(case: Case, user: Any) -> tuple[list[str], str, bool]:
    from types import SimpleNamespace

    from app.services import agent_tools_procurement as mod

    ctx = SimpleNamespace(user=user, actor=getattr(user, "username", None))
    if case.agentTool == "contract":
        result = await mod.contractDocumentSearchHandler(
            None, {"question": case.question, "topK": case.topK}, ctx
        )
    elif case.agentTool == "compliance":
        result = await mod.policyComplianceHandler(
            None, {"claim": case.question}, ctx
        )
    else:
        result = await mod.procurementPolicySearchHandler(
            None, {"question": case.question, "limit": case.topK}, ctx
        )
    refs = [str(item.get("ref")) for item in result.data.get("evidence", [])]
    outcome = "OK" if refs else "EMPTY"
    return refs, outcome, False


async def _runApi(case: Case, user: Any) -> tuple[list[str], str, bool]:
    from fastapi import Response

    from app.api.v1.procurement_knowledge_documents import (
        ProcurementDocumentSearchRequest,
        searchProcurementKnowledgeDocuments,
    )

    body = ProcurementDocumentSearchRequest(
        question=case.question,
        documentTypes=list(case.documentTypes),
        entityKeys=list(case.entityKeys),
        effectiveAt=case.effectiveAt,
        topK=case.topK,
    )
    evidence = await searchProcurementKnowledgeDocuments(Response(), body, user, None)
    refs = [str(item.ref) for item in evidence]
    return refs, ("OK" if refs else "EMPTY"), False


_ENTRY_RUNNER = {
    ENTRY_CHAT: _runChat,
    ENTRY_AGENT: _runAgent,
    ENTRY_API: _runApi,
}


async def _runEntry(
    entry: str,
    case: Case,
    user: Any,
    *,
    unified: bool,
) -> tuple[list[str], str, bool, float]:
    """跑一次入口（**统一编排** 或 **旧路径**），返回 (refs, outcome, incomplete, 延迟ms)。"""
    flag = _ENTRY_FLAG[entry]
    previous = os.environ.get(flag)
    os.environ[flag] = "1" if unified else "0"
    try:
        started = time.perf_counter()
        refs, outcome, incomplete = await _ENTRY_RUNNER[entry](case, user)
        latencyMs = round((time.perf_counter() - started) * 1000, 3)
    finally:
        if previous is None:
            os.environ.pop(flag, None)
        else:
            os.environ[flag] = previous
    return refs, outcome, incomplete, latencyMs


async def runComparison(
    cases: list[Case],
    *,
    user: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """三入口 × 两条路径的对照（返回 (routeRows, recallRows)）。"""
    from types import SimpleNamespace

    import app.services.knowledge.document_search as documentSearch
    import app.services.knowledge.permission as permissionModule
    from app.services import agent_tools_procurement as agentTools

    if user is None:
        user = SimpleNamespace(
            userId="v13-a01",
            username="a01-evaluator",
            roles=("user",),
            departments=("ORG_A",),
        )

    originalSearch = documentSearch.searchProcurementDocuments
    originalScope = permissionModule.resolveKnowledgeScope
    routeRows: list[dict[str, Any]] = []
    recallRows: list[dict[str, Any]] = []
    try:
        for case in cases:
            stub = _stubSearch(case)
            documentSearch.searchProcurementDocuments = stub  # type: ignore[assignment]
            agentTools.searchProcurementDocuments = stub  # type: ignore[assignment]
            permissionModule.resolveKnowledgeScope = _scopeStub(user)  # type: ignore[assignment]
            for entry in (ENTRY_CHAT, ENTRY_AGENT, ENTRY_API):
                for unified in (False, True):
                    refs, outcome, incomplete, latencyMs = await _runEntry(
                        entry, case, user, unified=unified
                    )
                    path = "unified" if unified else "legacy"
                    if path == "legacy":
                        # 旧路径**没有**状态口径（只有「有没有命中」）⇒ 归一到
                        # OK/EMPTY，避免两套词汇混在一张表里。
                        outcome = "OK" if refs else "EMPTY"
                    routeRows.append(
                        {
                            "caseId": case.id,
                            "entry": entry,
                            "path": path,
                            "retrievalMode": RETRIEVAL_MODE,
                            "topK": case.topK,
                            "outcome": outcome,
                            "incomplete": "1" if incomplete else "0",
                            "hitCount": len(refs),
                            "ranking": "|".join(refs),
                            "latencyMs": latencyMs,
                            "effectiveAt": case.effectiveAt.isoformat()
                            if case.effectiveAt
                            else "",
                            "identity": str(getattr(user, "username", "")),
                        }
                    )
                    gold = GoldCase(
                        id=f"{case.id}:{entry}:{path}",
                        question=case.question,
                        expectedRefs=case.expectedRefs,
                        expectedChannels=(),
                        identity=("user",),
                        departments=("ORG_A",),
                        topK=case.topK,
                    )
                    judgement = evaluateGold(gold, refs)
                    recallRows.append(
                        {
                            "id": gold.id,
                            "caseId": case.id,
                            "entry": entry,
                            "path": path,
                            "retrievalMode": RETRIEVAL_MODE,
                            "topK": case.topK,
                            "expectedRefs": list(case.expectedRefs),
                            "hitRefs": refs,
                            "hitCount": judgement.hitCount,
                            "expectedCount": judgement.expectedCount,
                            "recall": judgement.recall,
                            "passed": judgement.passed,
                            "outcome": outcome,
                            "incomplete": incomplete,
                            "latencyMs": latencyMs,
                            "effectiveAt": case.effectiveAt.isoformat()
                            if case.effectiveAt
                            else "",
                        }
                    )
    finally:
        documentSearch.searchProcurementDocuments = originalSearch  # type: ignore[assignment]
        agentTools.searchProcurementDocuments = originalSearch  # type: ignore[assignment]
        permissionModule.resolveKnowledgeScope = originalScope  # type: ignore[assignment]
    return routeRows, recallRows


def _writeRouteDiff(rows: list[dict[str, Any]], path: Path) -> None:
    fieldnames = [
        "caseId",
        "entry",
        "path",
        "retrievalMode",
        "topK",
        "outcome",
        "incomplete",
        "hitCount",
        "ranking",
        "latencyMs",
        "effectiveAt",
        "identity",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _writeRecall(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V1.3 A01 三入口对照测量")
    parser.add_argument("--cases", required=True, help="用例 JSON 路径")
    parser.add_argument("--out-dir", required=True, help="产出目录（写 route-diff.csv / recall.jsonl）")
    args = parser.parse_args(argv)

    raw = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    cases = [_parseCase(item) for item in raw["cases"]]
    routeRows, recallRows = asyncio.run(runComparison(cases))

    outDir = Path(args.out_dir)
    _writeRouteDiff(routeRows, outDir / "route-diff.csv")
    _writeRecall(recallRows, outDir / "recall.jsonl")
    print(f"用例 {len(cases)} 个；对照行 {len(routeRows)} 行；召回行 {len(recallRows)} 行")
    print(f"产出：{outDir / 'route-diff.csv'} / {outDir / 'recall.jsonl'}")
    return 0


if __name__ == "__main__":  # pragma: no cover —— 命令行入口
    raise SystemExit(main())
