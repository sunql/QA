"""P4 图谱路（GRAPH）：从**发布快照**召回类 / 属性 / JOIN。

语义源：语义层（类 / 属性 / JOIN 关系）—— 不是业务实体子图
（业务实体子图没有发布版本，只直读 Neo4j 主图 ⇒ 与「引用可回溯」冲突，
已登记为遗留 L-P4-6）。

召回口径
--------
1. **先切域**：只有请求域的条目参与召回（见 `domain_slice`）。
2. **再匹配**：类级词项 = 类名 / 类别名 / 各属性的名字与别名；
   属性级词项 = 属性名 / 属性别名 / 业务别名（`businessAliases`）。
3. **JOIN 附带**：命中类所参与的 JOIN 也进证据（两端都在本域切片内）。
4. **上限**：`topK` 限制本路返回的**证据条数**（超出按得分截断）。
5. **发布面不可用 ⇒ 显式降级**（`DEGRADED` + 原因），**绝不假装是发布读**。
6. **条款事实（批 4a Task 6 → 批 5a Task 5）**：有 session 时直读图内
   `Fact` 节点及其证据列表，产出 `kind=CLAUSE` / `source=LIVE` 证据
   （逐证据 ACL fail-closed；引用锚点取自证据边的 documentId/page）。

前 5 条是**纯函数**（不吃 DB、不吃 session）⇒ 可直接单测；第 6 条是加成的
图侧事实，只在编排层传了 session 时尝试，失败只是少一类证据（不改变其余行为）。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from app.domain.knowledge_schemas import (
    KNOWLEDGE_CHANNEL_GRAPH,
    KNOWLEDGE_ROUTE_DEGRADED,
    KNOWLEDGE_ROUTE_EMPTY,
    KNOWLEDGE_ROUTE_OK,
    KNOWLEDGE_SOURCE_RELEASE,
    KnowledgeEvidenceRead,
    KnowledgeEvidenceSourceRef,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import neo4j_client as neo4j
from app.services.knowledge.clause_evidence import buildClauseEvidence
from app.services.knowledge.domain_slice import DomainSlice, sliceManifestByDomain
from app.services.knowledge.matching import (
    classTerms,
    clipText,
    matchTerms,
    propertyTerms,
    sortScored,
    textOrNone,
)
from app.services.knowledge.messages import MSG_RELEASE_UNAVAILABLE
from app.services.knowledge.release_context import ResolvedRelease
from app.services.knowledge.route_input import RouteInput
from app.services.knowledge.route_outcome import RouteOutcome

logger = logging.getLogger(__name__)

#: 证据种类。
EVIDENCE_KIND_CLASS = "CLASS"
EVIDENCE_KIND_PROPERTY = "PROPERTY"
EVIDENCE_KIND_JOIN = "JOIN"

#: 片段文本上限（响应体不该被单个长描述撑爆）。
MAX_SNIPPET_LENGTH = 240


def _propertySummary(cls: Mapping[str, Any]) -> str:
    """没有描述时的兜底摘要：「属性：A、B」。"""
    properties = cls.get("properties")
    if not isinstance(properties, list) or not properties:
        return ""
    names: list[str] = []
    for prop in properties:
        if not isinstance(prop, Mapping):
            continue
        label = textOrNone(prop.get("propertyAlias")) or textOrNone(prop.get("propertyName"))
        if label:
            names.append(label)
    if not names:
        return ""
    return "属性：" + "、".join(names)


def _evidence(
    *,
    kind: str,
    ref: str,
    title: str,
    snippet: str,
    release: ResolvedRelease,
    objectName: str | None = None,
) -> KnowledgeEvidenceRead:
    return KnowledgeEvidenceRead(
        channel=KNOWLEDGE_CHANNEL_GRAPH,
        kind=kind,
        ref=ref,
        title=title,
        snippet=clipText(snippet) if snippet else None,
        release_id=release.release_id,
        release_version=release.version,
        source=KNOWLEDGE_SOURCE_RELEASE,
        # I2-B：GRAPH 路溯源（对象 = 类名；记录键 = 证据 ref）
        source_ref=KnowledgeEvidenceSourceRef(
            object=objectName,
            record_key=ref,
        ),
    )


async def _listFactsSafe() -> list[dict[str, Any]]:
    """读事实节点及其证据列表（Neo4j 同步驱动放线程池；失败 warning 后返回空）。"""
    try:
        return await asyncio.to_thread(neo4j.listFacts)
    except Exception as exc:  # noqa: BLE001 - 条款证据是加成，图挂不得带崩路由
        logger.warning(
            "GRAPH 路条款证据读取失败（Neo4j 不可用），跳过：%s", exc, exc_info=True
        )
        return []


def _evidencedDocumentIds(facts: list[dict[str, Any]]) -> list[str]:
    """事实证据里出现过的 documentId 全集（ACL 判定所需的 catalog 行）。"""
    documentIds: set[str] = set()
    for fact in facts:
        evidences = fact.get("evidences")
        if not isinstance(evidences, list):
            continue
        for evidence in evidences:
            if not isinstance(evidence, Mapping):
                continue
            documentId = textOrNone(evidence.get("documentId"))
            if documentId:
                documentIds.add(documentId)
    return sorted(documentIds)


async def _loadCatalogLevels(
    session: Any, documentIds: list[str]
) -> list[tuple[str, str | None, bool | None]]:
    """读条款所属文档的密级 + AI 上下文开关（ACL fail-closed 双闸依据）。"""
    rows = await session.execute(
        select(
            DocumentCatalog.document_id,
            DocumentCatalog.security_level,
            DocumentCatalog.ai_context_enabled,
        ).where(DocumentCatalog.document_id.in_(documentIds))
    )
    return [
        (str(documentId), level, aiEnabled)
        for documentId, level, aiEnabled in rows.all()
    ]


async def _appendClauseEvidence(
    inp: RouteInput, evidence: list[KnowledgeEvidenceRead]
) -> None:
    """把图里的事实证据追加到本条路证据（受剩余 topK 预算约束）。

    ``session`` 必须是可执行查询的会话才继续：unit 作用域的 facade 用例传的是
    占位对象（不碰库）⇒ 这里先判 ``execute`` 能力，**避免为了读图而先连 Neo4j**
    （unit 作用域没有测试图实例隔离，不该有任何图侧连接）。

    **entity_filter fail-closed**：事实节点没有实体键，无法按请求侧实体收窄；
    只要 ``entity_filter is not None``（含空元组 = 收窄到空）就跳过条款证据，
    绝不做「忽略收窄、返回任意匹配文档条款」的 fail-open。
    """
    if inp.entity_filter is not None:
        return
    remaining = inp.top_k - len(evidence)
    if remaining <= 0 or not hasattr(inp.session, "execute"):
        return
    facts = await _listFactsSafe()
    if not facts:
        return
    documentIds = _evidencedDocumentIds(facts)
    if not documentIds:
        return
    catalogRows = await _loadCatalogLevels(inp.session, documentIds)
    evidence.extend(
        buildClauseEvidence(
            facts,
            catalogRows=catalogRows,
            question=inp.question,
            maxLevel=inp.scope.max_security_level,
            topK=remaining,
        )
    )


async def runGraphRoute(inp: RouteInput) -> RouteOutcome:
    """图谱路召回。

    Args:
        inp: 编排层给的统一输入（问题 / 域 / 发布面 / 权限口径 / 上限）。

    Returns:
        路由结果（`OK` / `EMPTY` / `DEGRADED`）。
    """
    question = inp.question
    release = inp.release
    domainCode = inp.domain_code
    topK = inp.top_k
    if release.degraded or release.manifest is None:
        return RouteOutcome(
            channel=KNOWLEDGE_CHANNEL_GRAPH,
            status=KNOWLEDGE_ROUTE_DEGRADED,
            degraded_reason=release.reason or MSG_RELEASE_UNAVAILABLE,
        )

    slice_: DomainSlice = sliceManifestByDomain(
        release.manifest, domainCode, entityTypes=inp.entity_filter
    )
    scored: list[tuple[int, str, Any]] = []
    for cls in slice_.classes:
        matched = matchTerms(question, classTerms(cls))
        if not matched:
            continue
        score = sum(item.weight for item in matched)
        scored.append((score, str(cls.get("className")), (cls, matched)))

    evidence: list[KnowledgeEvidenceRead] = []
    matchedClassNames: set[str] = set()
    for _score, className, payload in sortScored(scored):
        if len(evidence) >= topK:
            break
        cls, matched = payload
        matchedClassNames.add(className)
        description = textOrNone(cls.get("description"))
        summary = description or _propertySummary(cls)
        evidence.append(
            _evidence(
                kind=EVIDENCE_KIND_CLASS,
                ref=className,
                title=textOrNone(cls.get("classAlias")) or className,
                snippet=summary or "命中：" + "、".join(item.text for item in matched),
                release=release,
                objectName=className,
            )
        )
        for prop in cls.get("properties") or []:
            if len(evidence) >= topK:
                break
            if not isinstance(prop, Mapping):
                continue
            propertyMatched = matchTerms(question, propertyTerms(prop))
            if not propertyMatched:
                continue
            propertyName = textOrNone(prop.get("propertyName"))
            if not propertyName:
                continue
            evidence.append(
                _evidence(
                    kind=EVIDENCE_KIND_PROPERTY,
                    ref=f"{className}.{propertyName}",
                    title=textOrNone(prop.get("propertyAlias")) or propertyName,
                    snippet=textOrNone(prop.get("description"))
                    or "命中：" + "、".join(item.text for item in propertyMatched),
                    release=release,
                    objectName=className,
                )
            )

    for join in slice_.joins:
        if len(evidence) >= topK:
            break
        source = textOrNone(join.get("sourceClassName"))
        target = textOrNone(join.get("targetClassName"))
        if source not in matchedClassNames and target not in matchedClassNames:
            continue
        joinKey = textOrNone(join.get("joinKey"))
        if not joinKey:
            continue
        evidence.append(
            _evidence(
                kind=EVIDENCE_KIND_JOIN,
                ref=joinKey,
                title=f"{source} → {target}",
                snippet=textOrNone(join.get("description"))
                or f"{textOrNone(join.get('joinType')) or 'JOIN'} / "
                f"{textOrNone(join.get('relationType')) or '-'}",
                release=release,
            )
        )

    # 批 4a Task 6：条款事实证据（图侧直读，source=LIVE）。
    # 只有拿到 DB session 才尝试（纯函数路径跳过）；任何失败都只是「少一类
    # 加成证据」，既有四路行为逐字不变。
    if inp.session is not None:
        try:
            await _appendClauseEvidence(inp, evidence)
        except Exception as exc:  # noqa: BLE001 - 条款证据是加成，失败不得带崩路由
            logger.warning("GRAPH 路条款证据装配失败，跳过：%s", exc, exc_info=True)

    status = KNOWLEDGE_ROUTE_OK if evidence else KNOWLEDGE_ROUTE_EMPTY
    return RouteOutcome(channel=KNOWLEDGE_CHANNEL_GRAPH, status=status, evidence=tuple(evidence))


__all__ = [
    "EVIDENCE_KIND_CLASS",
    "EVIDENCE_KIND_JOIN",
    "EVIDENCE_KIND_PROPERTY",
    "runGraphRoute",
]
