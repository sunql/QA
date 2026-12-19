"""文档→本体自动关联抽取：发布后对已解析文档抽「讲哪些本体对象」。

挂点：document_worker 发布成功之后（与 runContractClauseExtractionGuarded 同款
守卫范式 —— 发布真正生效才跑、失败吞掉不阻塞管线、幂等在服务内）。

分流：confidence ≥ AUTO_RELATION_THRESHOLD ⇒ 自动写 document_entity_relation
（复用 createRelation，自带 commit ⇒ 用独立 session）；
否则写 document_entity_relation_candidate（待复核）。

白名单纪律：entityKey 必须命中本体真实名称（类名 / 指标名 / 「类名.属性名」）
或其别名；命中别名时**映射回规范名再落库**（检索侧 entityKeys 由规范名构造）。
不在白名单内的整条丢弃 —— 宁可少关联，不可错关联。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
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
from app.models.system_config import SystemConfig
from app.services.document_relation_extraction_prompt import (
    AUTO_RELATION_THRESHOLD,
    MAX_VOCABULARY_TERMS,
    JudgmentFormatError,
    OntologyTerm,
    OntologyVocabulary,
    extractionMessages,
    parseExtractionReply,
)
from app.services.knowledge.relation_access import PendingCandidateConflict
from app.services.llm_json_fence import stripJsonFence
from app.services.token_usage_service import (
    COST_SOURCE_MEASURED,
    COST_SOURCE_UNKNOWN,
    TokenUsageService,
)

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
MSG_NO_BLOCKS = "发布批次没有可用文档块，跳过关联抽取"
MSG_SWITCH_OFF = "关联抽取总开关已关闭（%s=false），跳过"

#: 关联抽取总开关（system_config）。缺失 ⇒ 默认开启（与 wiki 注入同款读法）。
CONFIG_KEY_ENABLED = "DOCUMENT_RELATION_EXTRACT_ENABLED"

#: Token 记账口径（purpose 进 session_token_usage；session_id 为确定性合成值）。
PURPOSE_DOCUMENT_RELATION = "document_relation_extract"
_USAGE_SESSION_ID_PREFIX = "document-relation-extract:"

#: 待复核队列单次返回上限（防无界列表把 admin 页面/DB 拖垮）。
MAX_CANDIDATE_LIST_LIMIT = 200

_THOUSAND = Decimal("1000")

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


@dataclass(frozen=True)
class _ExtractionContext:
    """单会话快照：目录 / 块 / 别名→规范名映射 / 幂等集合 / prompt 词表。"""

    catalog: DocumentCatalog | None
    blocks: list[str]
    classTokens: Mapping[str, str]
    metricTokens: Mapping[str, str]
    propertyTokens: Mapping[str, str]
    existing: set[tuple[str, str, str]]
    vocabulary: OntologyVocabulary


def _normalizeMessages(messages: list[dict[str, str]]) -> list[LlmMessage]:
    """Task 1.2 的 ``extractionMessages`` 返回 dict；BaseLlmClient 要求 LlmMessage。"""
    return [
        message
        if isinstance(message, LlmMessage)
        else LlmMessage(role=message["role"], content=message["content"])
        for message in messages
    ]


def _canonicalEntityKey(
    entityType: str,
    entityKey: str,
    *,
    classTokens: Mapping[str, str],
    metricTokens: Mapping[str, str],
    propertyTokens: Mapping[str, str],
) -> str | None:
    """字典校验 + 别名映射：命中别名时返回**规范名**（检索侧按规范名构造键）。"""
    if entityType == "ONTOLOGY_CLASS":
        return classTokens.get(entityKey)
    if entityType == "ONTOLOGY_METRIC":
        return metricTokens.get(entityKey)
    if entityType == "ONTOLOGY_PROPERTY":
        return propertyTokens.get(entityKey)
    return None


def _addToken(tokens: dict[str, str], token: str | None, canonical: str) -> None:
    """只登记非空 token；规范名优先，别名不覆盖已存在的映射。"""
    text = (token or "").strip()
    if text:
        tokens.setdefault(text, canonical)


def _propertyAliases(
    className: str,
    classAlias: str | None,
    propertyName: str,
    propertyAlias: str | None,
) -> tuple[str, ...]:
    """属性的别名形态：``类别名.属性名`` / ``类名.属性别名`` / 全别名组合。"""
    aliases: set[str] = set()
    clsAlias = (classAlias or "").strip()
    propAlias = (propertyAlias or "").strip()
    if clsAlias:
        aliases.add(f"{clsAlias}.{propertyName}")
    if propAlias:
        aliases.add(f"{className}.{propAlias}")
    if clsAlias and propAlias:
        aliases.add(f"{clsAlias}.{propAlias}")
    aliases.discard(f"{className}.{propertyName}")
    return tuple(sorted(aliases))


async def _isExtractionEnabled(session: AsyncSession) -> bool:
    """读总开关；缺失 ⇒ 默认开启（显式 fail-open，与 wiki 注入同款）。"""
    row = (
        await session.execute(
            select(SystemConfig).where(SystemConfig.key == CONFIG_KEY_ENABLED)
        )
    ).scalar_one_or_none()
    if row is None:
        return True
    return (row.value or "").strip().lower() != "false"


def _costOf(
    config: LlmConfig | None, promptTokens: int, completionTokens: int
) -> Decimal:
    if config is None:
        return Decimal("0")
    inputPrice = Decimal(str(config.cost_per_1k_input or 0))
    outputPrice = Decimal(str(config.cost_per_1k_output or 0))
    return (
        Decimal(int(promptTokens or 0)) / _THOUSAND * inputPrice
        + Decimal(int(completionTokens or 0)) / _THOUSAND * outputPrice
    )


async def _recordExtractionUsage(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    response: Any,
    config: LlmConfig | None,
) -> None:
    """LLM 返回后**立即记账**（钱已花掉；解析失败也不能漏计）。"""
    async with sessionFactory() as session:
        await TokenUsageService().recordUsage(
            session,
            sessionId=f"{_USAGE_SESSION_ID_PREFIX}{catalogId}",
            modelConfigId=config.id if config is not None else None,
            modelName=response.modelName
            or (config.model_name if config is not None else None),
            promptTokens=int(response.promptTokens or 0),
            completionTokens=int(response.completionTokens or 0),
            cost=_costOf(
                config, response.promptTokens or 0, response.completionTokens or 0
            ),
            purpose=PURPOSE_DOCUMENT_RELATION,
            cost_source=(
                COST_SOURCE_MEASURED if config is not None else COST_SOURCE_UNKNOWN
            ),
        )


async def _resolveModelAndClient(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> tuple[BaseLlmClient | None, LlmConfig | None]:
    """优先用 DB 里 active 的 ``LlmConfig``（Model Config 页落的加密 key）。

    仓库常规部署把凭据放在 ``LlmConfig``，``createClient(None)`` 只认环境变量
    ``OPENAI_API_KEY`` —— 只用后者会让 worker 挂点在生产静默失效。逐条尝试
    active 配置（对齐 ``contract_clause_service._resolveModelAndClient``），
    全部不可用再回落 ``createClient(None)``（本地/测试注入路径）。
    返回 ``(client, config)``；回落路径的 config 为 None（计量按 unknown 口径）。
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
            return client, config
    return createClient(None), None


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


def _buildVocabulary(
    classRows: list[tuple[str, str | None]],
    metricRows: list[tuple[str, str | None]],
    propertyRows: list[tuple[str, str | None, str, str | None]],
) -> OntologyVocabulary:
    """DB 行 ⇒ prompt 词表（保留别名，供模型按合同里的中文表述输出）。"""

    def _term(canonical: str, alias: str | None) -> OntologyTerm:
        normalized = (alias or "").strip()
        aliases = (normalized,) if normalized and normalized != canonical else ()
        return OntologyTerm(canonical=canonical, aliases=aliases)

    return OntologyVocabulary(
        classes=tuple(_term(name, alias) for name, alias in classRows),
        metrics=tuple(_term(name, alias) for name, alias in metricRows),
        properties=tuple(
            OntologyTerm(
                canonical=f"{className}.{propertyName}",
                aliases=_propertyAliases(
                    className, classAlias, propertyName, propertyAlias
                ),
            )
            for className, classAlias, propertyName, propertyAlias in propertyRows
        ),
    )


async def _loadExtractionContext(
    session: AsyncSession, catalogId: int
) -> _ExtractionContext:
    """读目录 / 发布版本块 / 本体白名单与别名映射 / 已有生效或待复核关联。"""
    catalog = (
        await session.execute(
            select(DocumentCatalog).where(DocumentCatalog.id == catalogId)
        )
    ).scalar_one_or_none()
    empty = _ExtractionContext(
        catalog=None,
        blocks=[],
        classTokens={},
        metricTokens={},
        propertyTokens={},
        existing=set(),
        vocabulary=OntologyVocabulary(),
    )
    if catalog is None:
        return empty

    blocks: list[str] = []
    classTokens: dict[str, str] = {}
    metricTokens: dict[str, str] = {}
    propertyTokens: dict[str, str] = {}
    existing: set[tuple[str, str, str]] = set()
    if catalog.published_version_id is None or catalog.ai_context_enabled is not True:
        return _ExtractionContext(
            catalog=catalog,
            blocks=blocks,
            classTokens=classTokens,
            metricTokens=metricTokens,
            propertyTokens=propertyTokens,
            existing=existing,
            vocabulary=OntologyVocabulary(),
        )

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

    # 有界词表：多取一条用于判定「是否超限」（prompt 层会截断并说明）；
    # 别名与规范名都进映射，但规范名优先（避免别名撞上另一对象的规范名）。
    classRows = list(
        (
            await session.execute(
                select(OntologyClass.class_name, OntologyClass.class_alias)
                .where(OntologyClass.valid_to.is_(None))
                .order_by(OntologyClass.id)
                .limit(MAX_VOCABULARY_TERMS + 1)
            )
        ).all()
    )
    metricRows = list(
        (
            await session.execute(
                select(OntologyMetric.metric_name, OntologyMetric.metric_alias)
                .order_by(OntologyMetric.id)
                .limit(MAX_VOCABULARY_TERMS + 1)
            )
        ).all()
    )
    propertyRows = list(
        (
            await session.execute(
                select(
                    OntologyClass.class_name,
                    OntologyClass.class_alias,
                    OntologyProperty.property_name,
                    OntologyProperty.property_alias,
                )
                .join(
                    OntologyProperty,
                    OntologyProperty.class_id == OntologyClass.id,
                )
                .where(OntologyClass.valid_to.is_(None))
                .order_by(OntologyClass.id, OntologyProperty.id)
                .limit(MAX_VOCABULARY_TERMS + 1)
            )
        ).all()
    )

    for className, _classAlias in classRows:
        classTokens[className] = className
    for className, classAlias in classRows:
        _addToken(classTokens, classAlias, className)

    for metricName, _metricAlias in metricRows:
        metricTokens[metricName] = metricName
    for metricName, metricAlias in metricRows:
        _addToken(metricTokens, metricAlias, metricName)

    for className, _classAlias, propertyName, _propertyAlias in propertyRows:
        propertyTokens[f"{className}.{propertyName}"] = f"{className}.{propertyName}"
    for className, classAlias, propertyName, propertyAlias in propertyRows:
        canonical = f"{className}.{propertyName}"
        for alias in _propertyAliases(
            className, classAlias, propertyName, propertyAlias
        ):
            _addToken(propertyTokens, alias, canonical)

    # 幂等比对：已有生效关联 + 尚未复核的候选；四元组含 relation_type，
    # 与 `reviewRelationCandidate` 的查重口径一致（同键不同关系类型不算重复）。
    existing = set(
        (
            await session.execute(
                select(
                    DocumentEntityRelation.entity_type,
                    DocumentEntityRelation.entity_key,
                    DocumentEntityRelation.relation_type,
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
                    DocumentEntityRelationCandidate.relation_type,
                ).where(
                    DocumentEntityRelationCandidate.document_id
                    == catalog.document_id,
                    DocumentEntityRelationCandidate.status
                    == CANDIDATE_STATUS_PENDING,
                )
            )
        ).all()
    )
    return _ExtractionContext(
        catalog=catalog,
        blocks=blocks,
        classTokens=classTokens,
        metricTokens=metricTokens,
        propertyTokens=propertyTokens,
        existing=existing,
        vocabulary=_buildVocabulary(classRows, metricRows, propertyRows),
    )


async def _extractRows(
    sessionFactory: async_sessionmaker[AsyncSession],
    llmClient: BaseLlmClient,
    config: LlmConfig | None,
    catalog: DocumentCatalog,
    blocks: list[str],
    vocabulary: OntologyVocabulary,
) -> list[dict[str, Any]]:
    """调 LLM → **先记账** → 解析回复（整批非法 ⇒ JudgmentFormatError）。

    LLM 调用失败统一翻译成 ``LLMUnavailableError``（手动端点 → 503）；
    worker 侧由 ``runRelationExtractionGuarded`` 吞掉，不要在这里分流。
    """
    clipped = [(block or "")[:MAX_CHARS_PER_BLOCK] for block in blocks]
    try:
        response = await llmClient.complete(
            _normalizeMessages(
                extractionMessages(catalog.document_name, clipped, vocabulary)
            ),
            temperature=0.0,
        )
    except LlmClientError as exc:
        raise LLMUnavailableError(
            MSG_LLM_CALL_FAILED.format(detail=exc)
        ) from exc
    except Exception as exc:  # noqa: BLE001 - 外部服务异常统一翻译
        raise LLMUnavailableError(
            MSG_LLM_CALL_FAILED.format(detail=exc)
        ) from exc

    # 钱已经花了：先记账再解析（解析失败也不漏计）。
    await _recordExtractionUsage(
        sessionFactory,
        catalogId=catalog.id,
        response=response,
        config=config,
    )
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
    """对一篇已发布文档抽取「讲哪些本体对象」并按置信度分流。

    入口先读总开关 ``DOCUMENT_RELATION_EXTRACT_ENABLED``（缺失 ⇒ 开）：
    关闭时**不解析模型、不调 LLM**，直接返回零计数。
    """
    async with sessionFactory() as session:
        if not await _isExtractionEnabled(session):
            logger.info(MSG_SWITCH_OFF, CONFIG_KEY_ENABLED)
            return {"auto": 0, "pending": 0, "skipped": 0}
        context = await _loadExtractionContext(session, catalogId)

    catalog = context.catalog
    if catalog is None:
        raise NotFoundError(MSG_CATALOG_NOT_FOUND.format(catalogId=catalogId))
    if catalog.published_version_id is None:
        logger.info("关联抽取跳过：%s", MSG_CATALOG_NOT_PUBLISHED)
        return {"auto": 0, "pending": 0, "skipped": 0}
    if catalog.ai_context_enabled is not True:
        logger.info("关联抽取跳过：%s", MSG_CATALOG_NOT_AI_ENABLED)
        return {"auto": 0, "pending": 0, "skipped": 0}
    if not context.blocks:
        # 没有可用块 ⇒ 调模型只会让它凭空编造；直接跳过（不花费、不落候选）。
        logger.info("关联抽取跳过：%s", MSG_NO_BLOCKS)
        return {"auto": 0, "pending": 0, "skipped": 0}

    config: LlmConfig | None = None
    if llmClient is None:
        llmClient, config = await _resolveModelAndClient(sessionFactory)
    if llmClient is None:
        raise LLMUnavailableError(MSG_CLIENT_UNAVAILABLE)

    try:
        rows = await _extractRows(
            sessionFactory,
            llmClient,
            config,
            catalog,
            context.blocks,
            context.vocabulary,
        )
    except JudgmentFormatError as exc:
        raise ValidationError(MSG_BAD_RESPONSE.format(detail=str(exc))) from exc

    autoCount = pendingCount = skippedCount = 0
    for row in rows:
        # Task 1.2 契约：camelCase 键。
        entityType = row["entityType"]
        entityKey = row["entityKey"]
        canonicalKey = _canonicalEntityKey(
            entityType,
            entityKey,
            classTokens=context.classTokens,
            metricTokens=context.metricTokens,
            propertyTokens=context.propertyTokens,
        )
        if canonicalKey is None:
            continue
        if (entityType, canonicalKey, row["relationType"]) in context.existing:
            skippedCount += 1
            continue

        if row["confidence"] >= AUTO_RELATION_THRESHOLD:
            try:
                await _writeAutoRelation(
                    sessionFactory,
                    documentId=catalog.document_id,
                    entityType=entityType,
                    entityKey=canonicalKey,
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
                entityKey=canonicalKey,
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
            .limit(MAX_CANDIDATE_LIST_LIMIT)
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

    **CAS 是唯一先决条件**：先做「仅 PENDING 才更新」的条件 UPDATE，成功
    之后才写生效关联。CAS 失败（rowcount=0）直接 409 且**不写关联**——
    避免「关联已写、状态却没抢到」的脏写（并发复核）。
    """
    candidate = (
        await session.execute(
            select(DocumentEntityRelationCandidate)
            .where(DocumentEntityRelationCandidate.id == candidateId)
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
    # 1) 先抢状态（唯一裁决点）：并发复核只有一个 rowcount=1。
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

    # 2) 抢到状态之后才写生效关联；createRelation 自带 commit（会一并提交 CAS）。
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
            except PendingCandidateConflict:
                # ⚠️ 同三元组**还有别的未决候选** ⇒ 不能标成 ACCEPTED
                # （否则候选 ACCEPTED 却没有生效关联）。向上抛 409。
                raise
            except ConflictError:
                # 并发下另一复核/抽取已转正 ⇒ 幂等接受（CAS 已在上面成功）。
                logger.info(
                    "候选 %s 转正时关联已存在，按幂等接受处理", candidateId
                )

    await session.commit()
    await session.refresh(candidate)
    return candidate
