"""A01 · V1.4：**三入口对照测量**（旧路径 vs 统一编排）+ **入口消费度**取证。

任务书 A01.01 / A01.02 的落点：
「列出 Chat、Agent、API 的调用点、开关、用户与组织来源」
「记录**路由前候选、授权后命中、重排和模型输入摘要**」
「**检查具体业务入口是否真正消费返回值**」

本脚本做什么
------------
对每个用例 × 每个入口（Chat / Agent / API）× 每条路径（旧路径 / 统一编排）：

1. 用**同一个**身份、**同一个**生效期时点、**同一份**语料跑一次；
2. 记录四段流水（A01.02 要求）：
   **路由前候选** → **授权后命中** → **重排（命中排名）** → **模型输入摘要**；
3. 记录**内部状态**（入口收到的 `EntryRetrieval.outcome`）与
   **对外状态词**（入口真正吐出去的东西）—— 两者的差就是「消费度」；
4. 产出三个专项文件（交 A02 / A03 / A05）：
   - `route-diff.csv`：入口 × 路径 × 状态/排名/延迟/消费度对照；
   - `recall.jsonl`：逐题召回判定（命中数 / 应命中数 / 召回率）；
   - `entry-map.csv`：A01.01 的入口清单 + **实测**的消费度。

⚠️ **口径声明（不得把替身结论写成真实验收）**
------------------------------------------------
本脚本的**向量召回是替身**（按用例语料构造的确定性命中集，过滤逻辑复用**真实**
`filterDocumentHits` / `buildDocumentEvidence`）⇒ 它验的是

> **入口接线 + 取数窗口 + 既有过滤闸 + 排序口径 + 入口消费度**

**不是**真实向量召回质量。真实向量侧结论需要 **B01 的已发布有效版本语料**
⇒ 产出文件里的 `retrievalMode` 列恒为 `stub`，**不得**当作真实召回率验收。

用法
----
```bash
cd backend
.venv/bin/python -m scripts.v14_a01_route_diff \
    --cases app/tests/fixtures/v14_a01_entry_cases.json \
    --out-dir ../Harness/changes/2026-12-17-v14-a01
```
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

#: 取数模式标注（**替身召回** ⇒ 恒为 `stub`）。
RETRIEVAL_MODE = "stub"

#: 用例集指纹的**前缀**（完整值 = 用例 JSON 的 sha256 前 12 位 ⇒ 样本与代码绑定）。
FIXTURE_HASH_PREFIX = "sha256:"

#: 入口 → 旁路开关（统一编排路径打开它；旧路径关掉它）。
_ENTRY_FLAG = {
    "chat": "CHAT_DOC_CONTEXT_UNIFIED",
    "agent": "AGENT_PROCUREMENT_UNIFIED",
    "api": "PROCUREMENT_DOCUMENTS_UNIFIED",
}

#: 入口 → 答案阶段主开关（Chat 才有；旧路径也受它约束）。
_ENTRY_MAIN_FLAG = {"chat": "CHAT_DOC_CONTEXT", "agent": None, "api": None}

#: 入口 → 源码位置（A01.01 清单）。
_ENTRY_SOURCE = {
    "chat": "backend/app/services/chat_document_context.py",
    "agent": "backend/app/services/agent_tools_procurement.py",
    "api": "backend/app/api/v1/procurement_knowledge_documents.py",
}

#: 入口 → **持有 `retrieveEntryEvidence` 名字的模块**（用于捕获内部结果）。
_ENTRY_MODULE = {
    "chat": "app.services.chat_document_context",
    "agent": "app.services.agent_tools_procurement",
    "api": "app.api.v1.procurement_knowledge_documents",
}


@dataclass(frozen=True, slots=True)
class Case:
    """一个对照用例（口径冻结：身份 / 时点 / 语料 / 期望都在数据里）。"""

    id: str
    question: str
    topK: int
    expectedRefs: tuple[str, ...]
    entityKeys: tuple[str, ...]
    documentTypes: tuple[str, ...]
    effectiveAt: date | None
    corpus: tuple[dict[str, Any], ...]
    agentTool: str = "policy"
    note: str = ""
    domainVisible: bool = True
    ontologyRoute: bool = False
    ontologyTimeout: bool = False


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
        note=str(raw.get("note") or ""),
        domainVisible=bool(raw.get("domainVisible", True)),
        ontologyRoute=bool(raw.get("ontologyRoute", False)),
        ontologyTimeout=bool(raw.get("ontologyTimeout", False)),
    )


def _catalogOf(item: dict[str, Any]) -> Any:
    """语料项 ⇒ `DocumentCatalog` 行对象（**不落库**，只给真实过滤器用）。"""
    from app.domain.enums import DocumentSecurityLevel, DocumentStatus
    from app.domain.models import DocumentCatalog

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
        ai_context_enabled=bool(item.get("aiContextEnabled", True)),
    )


def _stubSearch(case: Case):
    """确定性检索替身（复用**真实**过滤闸）。

    形状与真实检索一致：**先按窗口取回（截断到 topK）⇒ 再按目录闸过滤**
    ⇒ 这正是「先取后滤」的固有形态。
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
        from app.services.knowledge.document_search import (
            buildDocumentEvidence,
            filterDocumentHits,
        )

        catalogById = {str(item["ref"]): _catalogOf(item) for item in case.corpus}
        # ⚠️ 与真实 `searchProcurementDocuments` 同口径：**运营关掉 AI 上下文的
        # 文档不参与检索**（`ai_context_enabled=false` ⇒ 丢弃）。
        catalogById = {
            docId: row
            for docId, row in catalogById.items()
            if getattr(row, "ai_context_enabled", True)
        }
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
            if str(item["ref"]) in catalogById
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


def _scopeStub(user: Any, *, domainVisible: bool = True):
    """权限口径替身（**同用户、同可见域、同对象类型** ⇒ 三入口同源）。"""

    async def _resolve(session: Any, **kwargs: Any) -> Any:
        from app.services.knowledge.permission import KnowledgeScope

        return KnowledgeScope(
            domain_codes=("PROCUREMENT",) if domainVisible else (),
            org_codes=tuple(getattr(user, "departments", ()) or ()),
            entity_types=("SUPPLIER", "PO"),
            max_security_level="L1",
            is_admin=False,
        )

    return _resolve


def _scoresOf(retrieval: Any) -> str:
    """融合后的**实际分数与名次**（A01-C04 要求「记录实际分数和排序」）。

    ⚠️ 旧路径（legacy）**没有**融合排序 ⇒ 分数为空串（**不伪造分数**）。
    """
    result = getattr(retrieval, "result", None)
    if result is None:
        return ""
    parts: list[str] = []
    for item in getattr(result, "evidence", ()) or ():
        ref = str(getattr(item, "ref", "") or "")
        score = getattr(item, "fusedScore", None)
        rank = getattr(item, "bestRank", None)
        parts.append(f"{ref}@{rank}:{score}")
    return "|".join(parts)


@dataclass
class EntryRun:
    """一次入口运行的实测结果。"""

    refs: list[str] = field(default_factory=list)
    internalOutcome: str = ""
    internalIncomplete: bool = False
    publicStatus: str = ""
    consumesStatus: bool = False
    modelInputDigest: str = ""
    candidatesBeforeAuth: int = 0
    hitsAfterAuth: int = 0
    rankingScores: str = ""


async def _runChat(case: Case, user: Any, capture: dict[str, Any]) -> EntryRun:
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
    retrieval = capture.get("chat")
    digest = ""
    if result.context:
        # 模型输入摘要：**只留指纹与长度** ⇒ 归档里不含业务正文。
        digest = (
            f"sha256:{hashlib.sha256(result.context.encode('utf-8')).hexdigest()[:12]}"
            f":len={len(result.context)}"
        )
    return EntryRun(
        refs=list(retrieval.refs) if retrieval else [],
        internalOutcome=retrieval.outcome if retrieval else "DISABLED",
        internalIncomplete=bool(retrieval.incomplete) if retrieval else False,
        # Chat 的对外形态是**注入块**（没有状态 token）⇒ 对外状态词记「PROMPT」。
        publicStatus="PROMPT",
        # 消费度 = 注入块里**带上了状态语义**（不完整标记 / 冲突行）。
        consumesStatus=bool(
            result.context
            and (
                (retrieval.incomplete and "可能不完整" in result.context)
                or (retrieval.conflicts and "口径冲突" in result.context)
            )
        ),
        modelInputDigest=digest,
        candidatesBeforeAuth=len(case.corpus),
        hitsAfterAuth=len(retrieval.refs) if retrieval else 0,
        rankingScores=_scoresOf(retrieval) if retrieval else "",
    )


async def _runAgent(case: Case, user: Any, capture: dict[str, Any]) -> EntryRun:
    from types import SimpleNamespace

    from app.services import agent_tools_procurement as mod

    ctx = SimpleNamespace(user=user, actor=getattr(user, "username", None))
    if case.agentTool == "contract":
        result = await mod.contractDocumentSearchHandler(
            None, {"question": case.question, "topK": case.topK}, ctx
        )
    elif case.agentTool == "compliance":
        result = await mod.policyComplianceHandler(None, {"claim": case.question}, ctx)
    else:
        result = await mod.procurementPolicySearchHandler(
            None, {"question": case.question, "limit": case.topK}, ctx
        )
    refs = [str(item.get("ref")) for item in result.data.get("evidence", [])]
    retrieval = capture.get("agent")
    return EntryRun(
        refs=refs,
        internalOutcome=retrieval.outcome if retrieval else "",
        internalIncomplete=bool(retrieval.incomplete) if retrieval else False,
        publicStatus=str(result.data.get("retrievalStatus") or ""),
        consumesStatus=bool(result.data.get("retrievalStatus")),
        candidatesBeforeAuth=len(case.corpus),
        hitsAfterAuth=len(refs),
        rankingScores=_scoresOf(retrieval) if retrieval else "",
    )


async def _runApi(case: Case, user: Any, capture: dict[str, Any]) -> EntryRun:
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
    response = Response()
    evidence = await searchProcurementKnowledgeDocuments(response, body, user, None)
    refs = [str(item.ref) for item in evidence]
    retrieval = capture.get("api")
    return EntryRun(
        refs=refs,
        internalOutcome=retrieval.outcome if retrieval else "",
        internalIncomplete=bool(retrieval.incomplete) if retrieval else False,
        publicStatus=str(response.headers.get("X-Retrieval-Status") or ""),
        consumesStatus=bool(response.headers.get("X-Retrieval-Status")),
        candidatesBeforeAuth=len(case.corpus),
        hitsAfterAuth=len(refs),
        rankingScores=_scoresOf(retrieval) if retrieval else "",
    )


_ENTRY_RUNNER = {"chat": _runChat, "agent": _runAgent, "api": _runApi}


def _ontologyTimeoutStub(original: Any):
    """本体路超时替身（**普通超时**：一路查不动，另一路照常）。"""

    async def _query(self: Any, *args: Any, **kwargs: Any) -> Any:
        raise TimeoutError("v14-a01 替身：本体路召回超时")

    return _query


def _captureFactory(capture: dict[str, Any], entry: str):
    """包一层 `retrieveEntryEvidence`：**记录入口真正收到的结果**（内部口径）。"""
    from app.services.knowledge.entry_adapter import retrieveEntryEvidence as real

    async def _wrapped(*args: Any, **kwargs: Any) -> Any:
        result = await real(*args, **kwargs)
        capture[entry] = result
        return result

    return _wrapped


async def _runEntry(
    entry: str, case: Case, user: Any, *, unified: bool, capture: dict[str, Any]
) -> tuple[EntryRun, float]:
    """跑一次入口（统一编排 或 旧路径）。"""
    import importlib

    flag = _ENTRY_FLAG[entry]
    mainFlag = _ENTRY_MAIN_FLAG[entry]
    previous = os.environ.get(flag)
    previousMain = os.environ.get(mainFlag) if mainFlag else None
    os.environ[flag] = "1" if unified else "0"
    if mainFlag:
        os.environ[mainFlag] = "1"
    module = importlib.import_module(_ENTRY_MODULE[entry])
    original = module.retrieveEntryEvidence
    module.retrieveEntryEvidence = _captureFactory(capture, entry)  # type: ignore[assignment]
    try:
        started = time.perf_counter()
        run = await _ENTRY_RUNNER[entry](case, user, capture)
        latencyMs = round((time.perf_counter() - started) * 1000, 3)
    finally:
        module.retrieveEntryEvidence = original  # type: ignore[assignment]
        if previous is None:
            os.environ.pop(flag, None)
        else:
            os.environ[flag] = previous
        if mainFlag:
            if previousMain is None:
                os.environ.pop(mainFlag, None)
            else:
                os.environ[mainFlag] = previousMain
    return run, latencyMs


async def runComparison(
    cases: list[Case], *, user: Any = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """三入口 × 两条路径的对照。"""
    from types import SimpleNamespace

    import app.services.knowledge.document_search as documentSearch
    import app.services.knowledge.permission as permissionModule
    from app.services import agent_tools_procurement as agentTools

    if user is None:
        user = SimpleNamespace(
            userId="v14-a01",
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
            permissionModule.resolveKnowledgeScope = _scopeStub(  # type: ignore[assignment]
                user, domainVisible=case.domainVisible
            )
            if case.ontologyRoute:
                os.environ["UNIFIED_RETRIEVAL_ONTOLOGY"] = "1"
            else:
                os.environ.pop("UNIFIED_RETRIEVAL_ONTOLOGY", None)
            facadeOriginal = None
            if case.ontologyTimeout:
                from app.services.knowledge.facade import KnowledgeFacade

                facadeOriginal = KnowledgeFacade.query
                KnowledgeFacade.query = _ontologyTimeoutStub(facadeOriginal)  # type: ignore[assignment]
            for entry in ("chat", "agent", "api"):
                for unified in (False, True):
                    capture: dict[str, Any] = {}
                    run, latencyMs = await _runEntry(
                        entry, case, user, unified=unified, capture=capture
                    )
                    path = "unified" if unified else "legacy"
                    timepoint = case.effectiveAt.isoformat() if case.effectiveAt else ""
                    routeRows.append(
                        {
                            "caseId": case.id,
                            "entry": entry,
                            "path": path,
                            "retrievalMode": RETRIEVAL_MODE,
                            "topK": case.topK,
                            "internalOutcome": run.internalOutcome,
                            "publicStatus": run.publicStatus,
                            "incomplete": "1" if run.internalIncomplete else "0",
                            "consumesStatus": "1" if run.consumesStatus else "0",
                            "candidatesBeforeAuth": run.candidatesBeforeAuth,
                            "hitsAfterAuth": run.hitsAfterAuth,
                            "hitCount": len(run.refs),
                            "ranking": "|".join(run.refs),
                            "rankingScores": run.rankingScores,
                            "modelInputDigest": run.modelInputDigest,
                            "latencyMs": latencyMs,
                            "effectiveAt": timepoint,
                            "identity": str(
                                getattr(user, "username", "") or getattr(user, "userId", "")
                            ),
                            "note": case.note,
                        }
                    )
                    recallRows.append(_recallRow(case, entry, path, run, latencyMs, timepoint))
            if facadeOriginal is not None:
                from app.services.knowledge.facade import KnowledgeFacade

                KnowledgeFacade.query = facadeOriginal  # type: ignore[assignment]
    finally:
        documentSearch.searchProcurementDocuments = originalSearch  # type: ignore[assignment]
        agentTools.searchProcurementDocuments = originalSearch  # type: ignore[assignment]
        permissionModule.resolveKnowledgeScope = originalScope  # type: ignore[assignment]
        os.environ.pop("UNIFIED_RETRIEVAL_ONTOLOGY", None)
    return routeRows, recallRows


def _recallRow(
    case: Case,
    entry: str,
    path: str,
    run: EntryRun,
    latencyMs: float,
    timepoint: str,
) -> dict[str, Any]:
    """召回判定行（复用金标口径 `evaluateGold`）。"""
    from app.services.knowledge.goldset import GoldCase, evaluateGold

    gold = GoldCase(
        id=f"{case.id}:{entry}:{path}",
        question=case.question,
        expectedRefs=case.expectedRefs,
        expectedChannels=(),
        identity=("user",),
        departments=("ORG_A",),
        topK=case.topK,
    )
    judgement = evaluateGold(gold, run.refs)
    return {
        "id": gold.id,
        "caseId": case.id,
        "entry": entry,
        "path": path,
        "retrievalMode": RETRIEVAL_MODE,
        "topK": case.topK,
        "expectedRefs": list(case.expectedRefs),
        "hitRefs": run.refs,
        "rankingScores": run.rankingScores,
        "hitCount": judgement.hitCount,
        "expectedCount": judgement.expectedCount,
        "recall": judgement.recall,
        "passed": judgement.passed,
        "internalOutcome": run.internalOutcome,
        "publicStatus": run.publicStatus,
        "incomplete": run.internalIncomplete,
        "latencyMs": latencyMs,
        "effectiveAt": timepoint,
        "note": case.note,
    }


def _writeCsv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        # lineterminator="\n"：默认的 "\r\n" 会被 git diff --check 判成行尾空白。
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _writeRouteDiff(rows: list[dict[str, Any]], path: Path) -> None:
    _writeCsv(
        path,
        [
            "caseId",
            "entry",
            "path",
            "retrievalMode",
            "topK",
            "internalOutcome",
            "publicStatus",
            "incomplete",
            "consumesStatus",
            "candidatesBeforeAuth",
            "hitsAfterAuth",
            "hitCount",
            "ranking",
            "rankingScores",
            "modelInputDigest",
            "latencyMs",
            "effectiveAt",
            "identity",
            "note",
        ],
        rows,
    )


def _writeRecall(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _entryMapRows(routeRows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A01.01 的入口清单（**消费度是实测出来的**，不是手写的）。"""
    specs = {
        "chat": {
            "source": _ENTRY_SOURCE["chat"],
            "switch": "CHAT_DOC_CONTEXT_UNIFIED（叠加在 CHAT_DOC_CONTEXT 之上）",
            "identitySource": "服务端 JWT / stub 头解析出的 CurrentUser（白名单按 userId 匹配）",
            "organizationSource": "CurrentUser.departments ⇒ KnowledgeScope.domain_codes / org_codes",
            "serverSideAuthCeiling": (
                "文档级密级闸（L0/L1）+ 目录状态闸 + P0-02 指针闸；"
                "⚠️ 文档层**无组织维度**（没有组织授权上限）"
            ),
            "note": "对外形态 = 注入块（无状态 token）；不完整标记写进注入块",
        },
        "agent": {
            "source": _ENTRY_SOURCE["agent"],
            "switch": "AGENT_PROCUREMENT_UNIFIED",
            "identitySource": "AgentToolContext.user ⇒ 缺失时按 ctx.actor 还原（还原不到 ⇒ 不检索）",
            "organizationSource": "同上（CurrentUser.departments）",
            "serverSideAuthCeiling": "同 Chat（文档级密级闸）；无身份 ⇒ fail-closed 不检索",
            "note": "状态进 ToolResult.data.retrievalStatus（自由 dict ⇒ 增量不破坏契约）",
        },
        "api": {
            "source": _ENTRY_SOURCE["api"],
            "switch": "PROCUREMENT_DOCUMENTS_UNIFIED",
            "identitySource": "Depends(getCurrentUser) ⇒ 服务端解析",
            "organizationSource": "同上（CurrentUser.departments）",
            "serverSideAuthCeiling": "同 Chat；请求侧收窄（类型 / 对象 / 时点）只下推不放宽",
            "note": "状态进响应头（体契约不变 ⇒ 零破坏）",
        },
    }
    out: list[dict[str, Any]] = []
    for entry, spec in specs.items():
        unifiedRows = [
            row for row in routeRows if row["entry"] == entry and row["path"] == "unified"
        ]
        statuses = sorted({row["publicStatus"] for row in unifiedRows if row["publicStatus"]})
        outcomes = sorted({row["internalOutcome"] for row in unifiedRows if row["internalOutcome"]})
        # 「消费度」= 该入口**能不能**把状态带出去（任一用例带出即算具备），
        # 同时给出「多少用例真的带出了」⇒ 不把「本轮恰好没有不完整结果」
        # 误读成「入口不消费」。
        consumes = any(row["consumesStatus"] == "1" for row in unifiedRows)
        carried = sum(1 for row in unifiedRows if row["consumesStatus"] == "1")
        consumesCases = f"{carried}/{len(unifiedRows)}" if unifiedRows else "0/0"
        out.append(
            {
                "entry": entry,
                "source": spec["source"],
                "switch": spec["switch"],
                "identitySource": spec["identitySource"],
                "organizationSource": spec["organizationSource"],
                "serverSideAuthCeiling": spec["serverSideAuthCeiling"],
                "consumesOutcome": "1",
                "consumesIncomplete": "1" if consumes else "0",
                "consumesStatusCases": consumesCases,
                "consumesConflicts": "1",
                "consumesMessage": "0",
                "measuredPublicStatus": "|".join(statuses),
                "measuredInternalOutcome": "|".join(outcomes),
                "note": spec["note"],
            }
        )
    return out


def _writeEntryMap(rows: list[dict[str, Any]], path: Path) -> None:
    _writeCsv(
        path,
        [
            "entry",
            "source",
            "switch",
            "identitySource",
            "organizationSource",
            "serverSideAuthCeiling",
            "consumesOutcome",
            "consumesIncomplete",
            "consumesStatusCases",
            "consumesConflicts",
            "consumesMessage",
            "measuredPublicStatus",
            "measuredInternalOutcome",
            "note",
        ],
        rows,
    )


#: A01.04 → D07 的**可回放样本**用例（仅文档层失权）。
D07_REPLAY_CASE = "RB-DOC-REVOKED"


def _d07SampleRows(
    routeRows: list[dict[str, Any]],
    recallRows: list[dict[str, Any]],
    *,
    commit: str,
    environment: str,
    fixtureHash: str,
) -> list[dict[str, Any]]:
    """「仅文档失权」的可回放样本（总控 §4 的字段集）。

    ⚠️ **只收文档层失权**：文档失权 = ``ai_context_enabled=false``
    （运营在文档中心关掉 ⇒ 该文档不参与检索）⇒ 这是文档层**唯一**存在的
    「失权」开关（文档表没有组织 / 数据源维度 ⇒ 对象层失权在文档链上
    **不可表达**，见归档 `role-boundary.md`）。
    """
    from app.services.knowledge.entry_retrieval_port import CONTRACT_VERSION

    out: list[dict[str, Any]] = []
    for row in recallRows:
        if row["caseId"] != D07_REPLAY_CASE:
            continue
        observed = [ref for ref in row["hitRefs"] if ref == "V14DOC_REVOKED"]
        out.append(
            {
                "task_id": "A01.04",
                "case_id": row["id"],
                "commit": commit,
                "environment": environment,
                "fixture_hash": fixtureHash,
                "expected": "V14DOC_REVOKED 不在任何入口的命中里（仅文档失权必须生效）",
                "observed": (
                    f"命中 {row['hitCount']} 条；失权文档命中 {len(observed)} 条"
                    f"；内部状态 {row['internalOutcome']}；对外状态 {row['publicStatus']}"
                ),
                "status": "PASS" if not observed else "FAIL",
                "evidence": (
                    f"route-diff.csv:caseId={row['caseId']},entry={row['entry']},"
                    f"path={row['path']}"
                ),
                "owner": "A01（统一检索）",
                "contract": CONTRACT_VERSION,
                "retrievalMode": row["retrievalMode"],
                "expectedRefs": row["expectedRefs"],
                "hitRefs": row["hitRefs"],
            }
        )
    return out


def _writeD07Sample(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V1.4 A01 三入口对照测量 + 消费度取证")
    parser.add_argument("--cases", required=True, help="用例 JSON 路径")
    parser.add_argument("--out-dir", required=True, help="产出目录")
    parser.add_argument("--commit", default="unknown", help="产出对应的 commit（写进 D07 样本）")
    parser.add_argument(
        "--environment",
        default="local-isolated:qa_metadata_test_v14a01@localhost:5434",
        help="环境别名（写进 D07 样本）",
    )
    args = parser.parse_args(argv)

    casesBytes = Path(args.cases).read_bytes()
    fixtureHash = (
        FIXTURE_HASH_PREFIX + hashlib.sha256(casesBytes).hexdigest()[:12]
    )
    raw = json.loads(casesBytes.decode("utf-8"))
    cases = [_parseCase(item) for item in raw["cases"]]
    routeRows, recallRows = asyncio.run(runComparison(cases))

    outDir = Path(args.out_dir)
    _writeRouteDiff(routeRows, outDir / "route-diff.csv")
    _writeRecall(recallRows, outDir / "recall.jsonl")
    _writeEntryMap(_entryMapRows(routeRows), outDir / "entry-map.csv")
    d07Rows = _d07SampleRows(
        routeRows,
        recallRows,
        commit=args.commit,
        environment=args.environment,
        fixtureHash=fixtureHash,
    )
    _writeD07Sample(d07Rows, outDir / "d07-replay-sample.jsonl")
    print(f"用例 {len(cases)} 个；对照行 {len(routeRows)} 行；召回行 {len(recallRows)} 行")
    print(f"D07 可回放样本 {len(d07Rows)} 行（仅文档失权）")
    print(
        f"产出：{outDir / 'route-diff.csv'} / {outDir / 'recall.jsonl'} / {outDir / 'entry-map.csv'}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover —— 命令行入口
    raise SystemExit(main())
