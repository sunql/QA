"""文档→本体自动关联抽取：发布后对已解析文档抽「讲哪些本体对象」。

挂点：document_worker 发布成功之后（与 runContractClauseExtractionGuarded 同款
守卫范式 —— 发布真正生效才跑、失败吞掉不阻塞管线、幂等在服务内）。

分流：confidence ≥ AUTO_RELATION_THRESHOLD ⇒ 自动写 document_entity_relation
（复用 createRelation，自带 commit ⇒ 用独立 session）；
否则写 document_entity_relation_candidate（待复核）。

白名单纪律：entityKey 必须命中本体真实名称（类名 / 指标名 / 「类名.属性名」），
不在白名单内的整条丢弃 —— 宁可少关联，不可错关联。
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    DocumentBlock,
    DocumentEntityRelationCandidate,
    DocumentParseRun,
)
from app.domain.exceptions import (
    ConflictError,
    LlmClientError,
    LLMUnavailableError,
    NotFoundError,
    ValidationError,
)
from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    LlmConfig,
    OntologyClass,
    OntologyMetric,
    OntologyProperty,
)
from app.infrastructure.llm.base_client import BaseLlmClient, LlmMessage
from app.infrastructure.llm.factory import createClient
from app.services.document_relation_extraction_prompt import (
    AUTO_RELATION_THRESHOLD,
    JudgmentFormatError,
    extractionMessages,
    parseExtractionReply,
)
from app.services.llm_json_fence import stripJsonFence

logger = logging.getLogger(__name__)

MSG_CATALOG_NOT_FOUND = "文档目录不存在：{catalogId}"
MSG_CATALOG_NOT_PUBLISHED = "文档尚未发布（无 published_version_id），跳过关联抽取"
MSG_CATALOG_NOT_AI_ENABLED = "该文档已被关闭 AI 上下文，跳过关联抽取"
MSG_CLIENT_UNAVAILABLE = "LLM 客户端不可用"
MSG_CANDIDATE_NOT_FOUND = "关联候选不存在：{candidateId}"
MSG_CANDIDATE_TERMINAL = "关联候选已处于终态 status={status}，不可重复复核"
MSG_STATUS_INVALID = "候选状态非法：{status}（仅 PENDING / ACCEPTED / REJECTED）"
MSG_BAD_RESPONSE = "关联抽取回复不合法：{detail}"
MSG_LLM_CALL_FAILED = "关联抽取调用模型失败：{detail}"
MSG_MODEL_CONFIG_UNUSABLE = "模型配置不可用（config=%s）：%s"

CANDIDATE_STATUS_PENDING = "PENDING"
CANDIDATE_STATUS_ACCEPTED = "ACCEPTED"
CANDIDATE_STATUS_REJECTED = "REJECTED"
CANDIDATE_STATUSES: frozenset[str] = frozenset({
    CANDIDATE_STATUS_PENDING,
    CANDIDATE_STATUS_ACCEPTED,
    CANDIDATE_STATUS_REJECTED,
})

#: 单次抽取的块文本总量上限（字符）—— 有界，防 prompt 爆炸。
MAX_BLOCKS = 20
MAX_CHARS_PER_BLOCK = 600


def _normalizeMessages(messages: list[dict[str, str]]) -> list[LlmMessage]:
    """Task 1.2 的 ``extractionMessages`` 返回 dict；BaseLlmClient 要求 LlmMessage。"""
    return [
        message
        if isinstance(message, LlmMessage)
        else LlmMessage(role=message["role"], content=message["content"])
        for message in messages
    ]


def _passesWhitelist(
    entityType: str,
    entityKey: str,
    *,
    classNames: set[str],
    metricNames: set[str],
    propKeys: set[str],
) -> bool:
    """字典校验：只放行真实存在的本体类 / 指标 / 属性。"""
    if entityType == "ONTOLOGY_CLASS":
        return entityKey in classNames
    if entityType == "ONTOLOGY_METRIC":
        return entityKey in metricNames
    if entityType == "ONTOLOGY_PROPERTY":
        return entityKey in propKeys
    return False


async def _resolveLlmClient(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> BaseLlmClient | None:
    """优先用 DB 里 active 的 ``LlmConfig``（Model Config 页落的加密 key）。

    仓库常规部署把凭据放在 ``LlmConfig``，``createClient(None)`` 只认环境变量
    ``OPENAI_API_KEY`` —— 只用后者会让 worker 挂点在生产静默失效。逐条尝试
    active 配置（对齐 ``contract_clause_service._resolveModelAndClient``），
    全部不可用再回落 ``createClient(None)``（本地/测试注入路径）。
    """
    async with sessionFactory() as session:
        configs = (
            await session.execute(
                select(LlmConfig)
                .where(LlmConfig.is_active.is_(True))
                .order_by(LlmConfig.id)
            )
        ).scalars().all()
    for config in configs:
        try:
            client = createClient(config)
        except Exception as exc:  # noqa: BLE001 - 单条配置坏 ⇒ 尝试下一条
            logger.warning(MSG_MODEL_CONFIG_UNUSABLE, config.id, exc)
            continue
        if client is not None:
            return client
    return createClient(None)


async def _resolvePublishedParseRun(
    session: AsyncSession, catalog: DocumentCatalog
) -> DocumentParseRun | None:
    """定位「发布版本」对应的**单一** parse run（防跨 run 混块）。

    发布批次指针优先（``published_index_run_id``）；存量目录没有批次指针时，
    回落到该发布版本**最新**的 READY run —— 同一版本重试/REINDEX 会留下多个
    READY run，按 version_id 直接 join 会把新旧 run 的块混在一起。
    """
    if catalog.published_index_run_id is not None:
        indexRun = await session.get(
            DocumentIndexRun, catalog.published_index_run_id
        )
        if indexRun is not None and indexRun.parse_run_id:
            return await session.get(DocumentParseRun, indexRun.parse_run_id)
    return (
        await session.execute(
            select(DocumentParseRun)
            .where(
                DocumentParseRun.version_id == catalog.published_version_id,
                DocumentParseRun.quality_status == PARSE_STATUS_READY,
            )
            .order_by(DocumentParseRun.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _loadExtractionContext(
    session: AsyncSession, catalogId: int
) -> tuple[DocumentCatalog | None, list[str], set[str], set[str], set[str], set[tuple[str, str]]]:
    """读目录 / 发布版本块 / 本体白名单 / 已有生效或待复核关联（单会话快照）。"""
    catalog = (
        await session.execute(
            select(DocumentCatalog).where(DocumentCatalog.id == catalogId)
        )
    ).scalar_one_or_none()
    if catalog is None:
        return None, [], set(), set(), set(), set()

    blocks: list[str] = []
    classNames: set[str] = set()
    metricNames: set[str] = set()
    propKeys: set[str] = set()
    existing: set[tuple[str, str]] = set()
    if catalog.published_version_id is None or catalog.ai_context_enabled is not True:
        return catalog, blocks, classNames, metricNames, propKeys, existing

    # 块只取**发布批次指向的单一 parse run**（对齐条款抽取）：同一版本重试/
    # REINDEX 会留多个 READY run，按 version_id join 会跨 run 且可能只取旧 run。
    parseRun = await _resolvePublishedParseRun(session, catalog)
    if parseRun is not None:
        blocks = list(
            (
                await session.execute(
                    select(DocumentBlock.text)
                    .where(DocumentBlock.parse_run_id == parseRun.id)
                    .order_by(DocumentBlock.block_no)
                    .limit(MAX_BLOCKS)
                )
            ).scalars().all()
        )
    classNames = set(
        (
            await session.execute(
                select(OntologyClass.class_name).where(
                    OntologyClass.valid_to.is_(None)
                )
            )
        ).scalars().all()
    )
    metricNames = set(
        (await session.execute(select(OntologyMetric.metric_name))).scalars().all()
    )
    propKeys = {
        f"{className}.{propertyName}"
        for className, propertyName in (
            await session.execute(
                select(OntologyClass.class_name, OntologyProperty.property_name)
                .join(
                    OntologyProperty,
                    OntologyProperty.class_id == OntologyClass.id,
                )
                .where(OntologyClass.valid_to.is_(None))
            )
        ).all()
    }
    # 幂等比对：已有生效关联 + 尚未复核的候选（后者的部分唯一索引会拒绝重复插入）。
    existing = set(
        (
            await session.execute(
                select(
                    DocumentEntityRelation.entity_type,
                    DocumentEntityRelation.entity_key,
                ).where(DocumentEntityRelation.document_id == catalog.document_id)
            )
        ).all()
    )
    existing |= set(
        (
            await session.execute(
                select(
                    DocumentEntityRelationCandidate.entity_type,
                    DocumentEntityRelationCandidate.entity_key,
                ).where(
                    DocumentEntityRelationCandidate.document_id
                    == catalog.document_id,
                    DocumentEntityRelationCandidate.status
                    == CANDIDATE_STATUS_PENDING,
                )
            )
        ).all()
    )
    return catalog, blocks, classNames, metricNames, propKeys, existing


async def _extractRows(llmClient: BaseLlmClient, catalog: DocumentCatalog, blocks: list[str]) -> list[dict[str, Any]]:
    """调 LLM 并解析回复（整批非法 ⇒ JudgmentFormatError）。"""
    clipped = [(block or "")[:MAX_CHARS_PER_BLOCK] for block in blocks]
    try:
        response = await llmClient.complete(
            _normalizeMessages(extractionMessages(catalog.document_name, clipped)),
            temperature=0.0,
        )
    except LlmClientError:
        raise
    except Exception as exc:  # noqa: BLE001 - 外部服务异常统一翻译
        raise LlmClientError(MSG_LLM_CALL_FAILED.format(detail=exc)) from exc
    try:
        body = json.loads(stripJsonFence(response.content or ""))
    except (json.JSONDecodeError, TypeError) as exc:
        raise JudgmentFormatError(f"LLM 回复不是合法 JSON：{exc}") from exc
    if not isinstance(body, dict):
        raise JudgmentFormatError("LLM 回复必须是 JSON 对象")
    return parseExtractionReply(body)


async def _writeAutoRelation(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: str,
) -> None:
    """自动转正：createRelation 自带 commit ⇒ 独立 session。"""
    from app.domain.schemas import DocEntityRelationCreate
    from app.services.document_service import DocumentService

    async with sessionFactory() as writeSession:
        await DocumentService().createRelation(
            writeSession,
            DocEntityRelationCreate(
                document_id=documentId,
                entity_type=entityType,
                entity_key=entityKey,
                relation_type=relationType,
            ),
        )


async def _writePendingCandidate(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: str,
    confidence: float,
    reason: str | None,
    extractedBy: str | None,
) -> bool:
    """写待复核候选；并发下撞部分唯一索引 ⇒ 视为已存在（False）。"""
    async with sessionFactory() as writeSession:
        writeSession.add(
            DocumentEntityRelationCandidate(
                document_id=documentId,
                entity_type=entityType,
                entity_key=entityKey,
                relation_type=relationType,
                confidence=confidence,
                reason=reason,
                status=CANDIDATE_STATUS_PENDING,
                extracted_by=extractedBy,
            )
        )
        try:
            await writeSession.commit()
        except IntegrityError:
            await writeSession.rollback()
            return False
    return True


async def extractAndRouteRelations(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    llmClient: BaseLlmClient | None = None,
    extractedBy: str | None = None,
) -> dict[str, int]:
    """对一篇已发布文档抽取「讲哪些本体对象」并按置信度分流。"""
    if llmClient is None:
        llmClient = await _resolveLlmClient(sessionFactory)
    if llmClient is None:
        raise LLMUnavailableError(MSG_CLIENT_UNAVAILABLE)

    async with sessionFactory() as session:
        context = await _loadExtractionContext(session, catalogId)
    catalog, blocks, classNames, metricNames, propKeys, existing = context
    if catalog is None:
        raise NotFoundError(MSG_CATALOG_NOT_FOUND.format(catalogId=catalogId))
    if catalog.published_version_id is None:
        logger.info("关联抽取跳过：%s", MSG_CATALOG_NOT_PUBLISHED)
        return {"auto": 0, "pending": 0, "skipped": 0}
    if catalog.ai_context_enabled is not True:
        logger.info("关联抽取跳过：%s", MSG_CATALOG_NOT_AI_ENABLED)
        return {"auto": 0, "pending": 0, "skipped": 0}

    try:
        rows = await _extractRows(llmClient, catalog, blocks)
    except JudgmentFormatError as exc:
        raise ValidationError(MSG_BAD_RESPONSE.format(detail=str(exc))) from exc

    autoCount = pendingCount = skippedCount = 0
    for row in rows:
        # Task 1.2 契约：camelCase 键。
        entityType = row["entityType"]
        entityKey = row["entityKey"]
        if not _passesWhitelist(
            entityType,
            entityKey,
            classNames=classNames,
            metricNames=metricNames,
            propKeys=propKeys,
        ):
            continue
        if (entityType, entityKey) in existing:
            skippedCount += 1
            continue

        if row["confidence"] >= AUTO_RELATION_THRESHOLD:
            try:
                await _writeAutoRelation(
                    sessionFactory,
                    documentId=catalog.document_id,
                    entityType=entityType,
                    entityKey=entityKey,
                    relationType=row["relationType"],
                )
            except ConflictError:
                # 并发下另一抽取/复核已转正 ⇒ 幂等跳过。
                skippedCount += 1
                continue
            autoCount += 1
        else:
            created = await _writePendingCandidate(
                sessionFactory,
                documentId=catalog.document_id,
                entityType=entityType,
                entityKey=entityKey,
                relationType=row["relationType"],
                confidence=row["confidence"],
                reason=row["reason"],
                extractedBy=extractedBy,
            )
            if created:
                pendingCount += 1
            else:
                skippedCount += 1
    return {"auto": autoCount, "pending": pendingCount, "skipped": skippedCount}


async def runRelationExtractionGuarded(
    sessionFactory: async_sessionmaker[AsyncSession], *, catalogId: int
) -> dict[str, int] | None:
    """worker 守卫版：吞全部异常记 warning 返回 None（发布是主流程，抽取是增值）。"""
    try:
        return await extractAndRouteRelations(
            sessionFactory,
            catalogId=catalogId,
            extractedBy="document-worker",
        )
    except Exception as exc:  # noqa: BLE001 - 守卫边界：失败只观测不传播
        logger.warning("关联抽取失败 catalogId=%s: %s", catalogId, exc, exc_info=True)
        return None


async def listRelationCandidates(
    session: AsyncSession, *, status: str | None = None
) -> list[DocumentEntityRelationCandidate]:
    """待复核队列（按 id 倒序）。status 非法 ⇒ 422（不静默返回空列表）。"""
    if status is not None and status not in CANDIDATE_STATUSES:
        raise ValidationError(MSG_STATUS_INVALID.format(status=status))
    query = select(DocumentEntityRelationCandidate)
    if status is not None:
        query = query.where(DocumentEntityRelationCandidate.status == status)
    rows = (
        await session.execute(
            query.order_by(DocumentEntityRelationCandidate.id.desc())
        )
    ).scalars().all()
    return list(rows)


async def reviewRelationCandidate(
    session: AsyncSession,
    *,
    candidateId: int,
    accept: bool,
    reviewerId: str,
) -> DocumentEntityRelationCandidate:
    """复核候选：ACCEPT ⇒ 写生效关联并置 ACCEPTED；否则置 REJECTED。

    终态不可逆：已 ACCEPTED / REJECTED 再复核 ⇒ ConflictError（→ 409）。
    """
    candidate = (
        await session.execute(
            select(DocumentEntityRelationCandidate)
            .where(DocumentEntityRelationCandidate.id == candidateId)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if candidate is None:
        raise NotFoundError(MSG_CANDIDATE_NOT_FOUND.format(candidateId=candidateId))
    if candidate.status != CANDIDATE_STATUS_PENDING:
        raise ConflictError(
            MSG_CANDIDATE_TERMINAL.format(status=candidate.status)
        )

    newStatus = (
        CANDIDATE_STATUS_ACCEPTED if accept else CANDIDATE_STATUS_REJECTED
    )
    if accept:
        from app.domain.schemas import DocEntityRelationCreate
        from app.services.document_service import DocumentService

        existingRelation = (
            await session.execute(
                select(DocumentEntityRelation.id).where(
                    DocumentEntityRelation.document_id == candidate.document_id,
                    DocumentEntityRelation.entity_type == candidate.entity_type,
                    DocumentEntityRelation.entity_key == candidate.entity_key,
                    DocumentEntityRelation.relation_type == candidate.relation_type,
                )
            )
        ).scalar_one_or_none()
        if existingRelation is None:
            try:
                await DocumentService().createRelation(
                    session,
                    DocEntityRelationCreate(
                        document_id=candidate.document_id,
                        entity_type=candidate.entity_type,
                        entity_key=candidate.entity_key,
                        relation_type=candidate.relation_type,
                    ),
                )
            except ConflictError:
                # createRelation 自带 commit；并发下另一复核/抽取已转正 ⇒ 幂等接受。
                logger.info(
                    "候选 %s 转正时关联已存在，按幂等接受处理", candidateId
                )

    # CAS 终态保护：上面的 ``with_for_update`` 行锁会被 createRelation 的
    # 内部 commit 释放 ⇒ 并发复核可能互相覆盖。用「仅 PENDING 才更新」的
    # 条件 UPDATE 作为唯一裁决点；rowcount=0 ⇒ 另一个复核者已先落终态。
    result = await session.execute(
        update(DocumentEntityRelationCandidate)
        .where(
            DocumentEntityRelationCandidate.id == candidateId,
            DocumentEntityRelationCandidate.status == CANDIDATE_STATUS_PENDING,
        )
        .values(
            status=newStatus,
            reviewed_by=reviewerId,
            reviewed_time=datetime.now(UTC),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        await session.rollback()
        current = await session.get(DocumentEntityRelationCandidate, candidateId)
        status = current.status if current is not None else "UNKNOWN"
        raise ConflictError(MSG_CANDIDATE_TERMINAL.format(status=status))

    await session.commit()
    await session.refresh(candidate)
    return candidate
