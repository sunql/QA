"""合同条款抽取编排（批 4a Task 4）：发布链完成 → LLM 按块抽取 → 候选落表。

输入 = 已发布文档（``document_catalog.published_index_run_id`` 非空且指向
VERIFIED index_run）的**当前块文本**；输出 = ``contract_clause_candidate`` 行
（CANDIDATE / NEEDS_EVIDENCE）+ 一次 LLM 的 Token 记账。

## 与纯函数的分工

- ``contract_clause_prompt``：块事实整理（有界）、prompt 构造、锚点逐条校验；
- 本模块：解析模型配置 → 调一次 LLM → **先记账再解析** → 落表。

## 四条纪律

1. **钱先记账**：LLM 返回后立刻写 ``session_token_usage`` 并提交，再去解析。
   解析失败时钱已经花了 —— 不记账等于账实不符。
2. **幂等**：同版本已有任意状态候选 ⇒ 不调 LLM，返回 ``ALREADY_EXTRACTED``。
3. **失败不吞**：本模块把 LLM 异常翻译成领域异常后**继续抛**（便于测试与手动
   触发看到错误）；Worker 侧用 :func:`runContractClauseExtractionGuarded`
   吞异常记 warning，发布管线绝不因抽取失败而死。
4. **锚点以输入块为准**：``blockIds`` 必须非空且 ⊆ 输入块集合；所引块有页码
   时必须命中其一，全部无页码（DOCX/XLSX）时接受 ``pageNumber=NULL`` 并强制
   ``NEEDS_EVIDENCE``（纯函数已丢弃幻觉条目）。

⚠️ **零候选时的重复计费**：本批不引入负缓存 —— 若一次抽取的候选全部被锚点/
格式校验丢弃（extracted=0），同版本重跑会**再次调用 LLM 并计费**（幂等守卫只看
「是否有候选行」）。试点语料小、正常只在重索引时触发，接受该已知成本行为。

## 前置守卫（顺序即优先级）

非 CONTRACT ⇒ ``NOT_CONTRACT``；未发布 ⇒ ``NOT_PUBLISHED``；索引批次无版本/
解析 run（哨兵）或没有可用块 ⇒ ``NO_PARSE_RUN``；已有候选 ⇒ ``ALREADY_EXTRACTED``。
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.contract_clause_models import (
    CANDIDATE_STATUS_ACCEPTED,
    CANDIDATE_STATUS_CANDIDATE,
    CANDIDATE_STATUS_NEEDS_EVIDENCE,
    CANDIDATE_STATUS_REJECTED,
    ContractClauseCandidate,
)
from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import DocumentBlock, DocumentVersion
from app.domain.exceptions import (
    ConflictError,
    LlmClientError,
    NoAvailableModelError,
    NotFoundError,
    ValidationError,
)
from app.domain.models import DocumentCatalog, LlmConfig
from app.infrastructure.llm.base_client import BaseLlmClient
from app.infrastructure.llm.factory import createClient
from app.services.audit_service import AuditService
from app.services.contract_clause_prompt import (
    ClauseFormatError,
    ParsedClauseBatch,
    buildClauseBlockFacts,
    buildClauseMessages,
    parseClauseResponse,
)
from app.services.contract_graph_service import (
    FactGraphWriteResult,
    buildFactGraphPayload,
    publishFactToGraph,
    removeFactEvidenceFromGraph,
    removeFactFromGraph,
)
from app.services.token_usage_service import (
    COST_SOURCE_MEASURED,
    TokenUsageService,
)

logger = logging.getLogger(__name__)

#: 跳过原因（对外返回 ``skipped`` 字段的取值词表）。
SKIP_NOT_CONTRACT = "NOT_CONTRACT"
SKIP_NOT_PUBLISHED = "NOT_PUBLISHED"
SKIP_NO_PARSE_RUN = "NO_PARSE_RUN"
SKIP_ALREADY_EXTRACTED = "ALREADY_EXTRACTED"
SKIP_PROMPT_TOO_LARGE = "PROMPT_TOO_LARGE"
SKIP_AI_CONTEXT_DISABLED = "AI_CONTEXT_DISABLED"

#: 文档类型精确判定（字典表是运行时 SSOT，本试点按字符串精确判定）。
_DOCUMENT_TYPE_CONTRACT = "CONTRACT"

#: 抽取 prompt 的硬上限（用户可触发抽取 ⇒ 必须有界，防无限花费/超长 prompt）。
MAX_PROMPT_BLOCKS = 120
MAX_PROMPT_CHARS = 60_000
#: 粗估 token（中文/JSON 混合，约 3 字符 ≈ 1 token；只用于「超限提前跳过」，
#: 精确计量仍以 provider 返回的 usage 为准）。
PROMPT_CHARS_PER_TOKEN = 3
#: 单次抽取的输出上限（条款 JSON 不应无限长）。
EXTRACTION_MAX_TOKENS = 2048

#: Token 记账口径（purpose 进 session_token_usage；session_id 为确定性合成值）。
PURPOSE_CONTRACT_CLAUSE = "contract_clause_extract"
_SESSION_ID_PREFIX = "contract-extract:"
DEFAULT_EXTRACTED_BY = "system:document-worker"

_THOUSAND = Decimal("1000")

MSG_CATALOG_NOT_FOUND = "文档目录 {catalogId} 不存在"
MSG_NO_MODEL = "没有可用的模型配置，无法抽取合同条款"
MSG_CLIENT_UNAVAILABLE = "模型配置 {model} 未就绪（缺少 API Key 或密文不可用）"
MSG_BAD_RESPONSE = "模型回复无法解析为条款 JSON：{detail}"
MSG_GUARDED_FAILURE = "合同条款抽取失败（catalog=%s），不阻塞发布管线：%s"
MSG_PROMPT_TOO_LARGE = (
    "条款抽取 prompt 超限（catalog=%s，blocks=%d，chars=%d），跳过以免无限花费"
)
MSG_MODEL_UNAVAILABLE = "模型配置 {model} 不可用（全部 active 配置均缺少可用客户端）"

#: 复核（Task 5）：决策词表 + 四眼/终态/缺列的显式文案。
REVIEW_DECISION_ACCEPT = "ACCEPT"
REVIEW_DECISION_REJECT = "REJECT"
AUDIT_ENTITY_CANDIDATE = "CONTRACT_CLAUSE_CANDIDATE"
#: 审计动作只能用既有 DB 白名单（0192 无 REVIEW 动作；ACCEPT/REJECT 语义对应）。
AUDIT_ACTION_BY_DECISION = {
    REVIEW_DECISION_ACCEPT: "APPROVE",
    REVIEW_DECISION_REJECT: "REJECT",
}
MAX_DECISION_NOTE_LENGTH = 2000
MSG_DECISION_INVALID = "非法复核决策：{decision}"
MSG_CANDIDATE_NOT_FOUND = "条款候选 {candidateId} 不存在"
MSG_FOUR_EYES_MISSING_EXTRACTOR = "候选缺少抽取触发人（extracted_by），四眼复核不可执行"
MSG_FOUR_EYES_SAME_ACTOR = "四眼：复核人不得是抽取触发人"
MSG_TERMINAL_STATE = "候选已处于终态 {status}，不可再决策"
MSG_NOTE_TOO_LONG = "决策备注过长：{length} > {limit}"
MSG_COMPENSATION_FAILED = "条款入图补偿失败（key=%s），图内可能残留未 ACCEPTED 的事实：%s"

_audit = AuditService()

#: 事实键长度上限（Neo4j 属性键可短，留足余量）。
_FACT_KEY_MAX = 96


def _normalizeFactScope(value: str | None) -> str | None:
    """规范化合同编号/对方：小写、去空白与下划线、斜杠视作连字符、截断。

    连字符**保留**：合同编号 ``HT-2026-1205-001`` 的规范化形态即
    ``ht-2026-1205-001``（设计稿事实键示例；单测钉住）。
    下划线是纯噪声（直接去掉）；斜杠是数字/日期分隔符，统一成连字符
    （``HT_2026/1205-001`` ⇒ ``ht2026-1205-001``）。
    """
    if not isinstance(value, str):
        return None
    normalized = re.sub(r"\s+", "", value.strip().lower())
    normalized = normalized.replace("_", "").replace("/", "-")
    return normalized[:64] or None


def buildFactKey(
    *,
    contractNo: str | None,
    counterparty: str | None,
    documentType: str,
    documentId: str,
    clauseNo: str | None,
    clauseOrdinal: int | str | None = None,
) -> str:
    """事实键：``{contractScope}#{clausePart}``。

    ``contractScope`` 三级回落：① 规范化合同编号 → ② ``{counterparty}+{documentType}``
    的短哈希（跨文档稳定）→ ③ ``doc-{document_id}``（退化为文档私有，语义安全）。

    ``clausePart``：有 ``clauseNo`` ⇒ 规范化条款号；无条款号但有
    ``clauseOrdinal``（同文档内序号，如候选 ``id``）⇒ ``o{ordinal}`` 且强制文档
    私有作用域（同文档不同条款不同键、跨文档不共享）；两者都无 ⇒ ``x`` 兜底
    （此时所有未编号条款塌成一个文档私有键）。
    """
    scope = _normalizeFactScope(contractNo)
    if scope is None and counterparty:
        counterpart = _normalizeFactScope(counterparty)
        if counterpart:
            digest = hashlib.sha256(
                f"{counterpart}|{documentType}".encode()
            ).hexdigest()[:16]
            scope = f"cp-{digest}"
    documentScope = f"doc-{_normalizeFactScope(documentId) or 'unknown'}"
    if scope is None:
        scope = documentScope
    clausePart = _normalizeFactScope(clauseNo)
    if clausePart is None and clauseOrdinal is not None:
        # 无条款号但有文档内序号 ⇒ 同文档不同条款不塌成一个事实键；
        # 序号跨文档不可比 ⇒ 强制文档私有作用域。
        scope = documentScope
        clausePart = f"o{clauseOrdinal}"
    if clausePart is None:
        # 无条款号也无序号 ⇒ 文档私有兜底（跨文档无法识别同一事实）。
        scope = documentScope
        clausePart = "x"
    # 截断上限 96：document scope 可能挤掉 clause 段（极端 documentId 长度）；
    # 这是不变式保护而非精度保证，不要改成哈希（会破坏可读性与键稳定性）。
    return f"{scope}#{clausePart}"[:_FACT_KEY_MAX]


@dataclass(frozen=True, slots=True)
class _ExtractTarget:
    """抽取目标的不可变快照（commit 后仍可安全读取）。"""

    catalogId: int
    documentId: str
    documentType: str
    versionId: int
    parseRunId: int
    #: 抽取触发人（四眼判定输入）：优先显式入参，否则版本行 created_by，再回落 system。
    extractedBy: str


def _result(*, extracted: int = 0, rejected: int = 0, skipped: str | None = None) -> dict[str, Any]:
    return {"extracted": extracted, "rejected": rejected, "skipped": skipped}


class ContractClauseService:
    """条款抽取编排（IO 层）。"""

    def __init__(self, *, llmFactory=createClient) -> None:
        self._llmFactory = llmFactory
        self._usage = TokenUsageService()

    async def extractContractClauses(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        catalogId: int,
        llmClient: BaseLlmClient | None = None,
        modelId: int | None = None,
        extractedBy: str | None = None,
    ) -> dict[str, Any]:
        """对一份已发布合同抽取条款候选（返回 ``{extracted, rejected, skipped}``）。

        ``llmClient``：测试/脚本注入；``None`` ⇒ 按配置创建（无 key 时抛
        ``LlmClientError``）。``modelId``：显式钉模型（给了就只用它）。
        ``extractedBy``：显式触发人（测试/脚本）；``None`` ⇒ 取版本行
        ``document_version.created_by``，再回落 ``system:document-worker``。
        """
        async with session_factory() as session:
            target, reason = await self._resolveTarget(
                session, catalogId, extractedBy=extractedBy
            )
            if target is None:
                return _result(skipped=reason)
            if await self._hasCandidates(session, target.versionId):
                return _result(skipped=SKIP_ALREADY_EXTRACTED)
            blocks = await self._loadBlocks(session, target.parseRunId)
            facts = buildClauseBlockFacts(blocks)
            if not facts:
                return _result(skipped=SKIP_NO_PARSE_RUN)
            if _promptTooLarge(facts):
                logger.warning(
                    MSG_PROMPT_TOO_LARGE,
                    target.catalogId,
                    len(facts),
                    _promptChars(facts),
                )
                return _result(skipped=SKIP_PROMPT_TOO_LARGE)
            config, client = await self._resolveModelAndClient(
                session, modelId, llmClient=llmClient
            )
            estimatedTokens = _estimatePromptTokens(facts)
            maxInputTokens = config.max_input_tokens
            if maxInputTokens is not None and estimatedTokens > int(maxInputTokens):
                logger.warning(
                    "条款抽取 prompt 估算 token 超模型上限（catalog=%s，"
                    "estimated=%d，max_input_tokens=%s），跳过",
                    target.catalogId,
                    estimatedTokens,
                    maxInputTokens,
                )
                return _result(skipped=SKIP_PROMPT_TOO_LARGE)
            response = await self._complete(client, config, facts)
            cost = _costOf(config, response.promptTokens, response.completionTokens)
            await self._usage.recordUsage(
                session,
                sessionId=f"{_SESSION_ID_PREFIX}{catalogId}",
                modelConfigId=config.id,
                modelName=response.modelName or config.model_name,
                promptTokens=response.promptTokens,
                completionTokens=response.completionTokens,
                cost=cost,
                purpose=PURPOSE_CONTRACT_CLAUSE,
                cost_source=COST_SOURCE_MEASURED,
            )
            batch = self._parse(response.content, facts)
            llmModel = response.modelName or config.model_name
            extracted, rejected = await self._persist(
                session,
                target,
                batch,
                llmModel=llmModel,
                extractedBy=target.extractedBy,
            )
            return _result(extracted=extracted, rejected=rejected)

    # ------------------------------------------------------------ 前置守卫

    async def _resolveTarget(
        self, session: AsyncSession, catalogId: int, *, extractedBy: str | None = None
    ) -> tuple[_ExtractTarget | None, str | None]:
        catalog = await session.get(DocumentCatalog, catalogId)
        if catalog is None:
            raise NotFoundError(MSG_CATALOG_NOT_FOUND.format(catalogId=catalogId))
        if catalog.document_type != _DOCUMENT_TYPE_CONTRACT:
            return None, SKIP_NOT_CONTRACT
        # 数据出境闸：运营关掉 AI 上下文的文档不参与任何 LLM 注入/抽取。
        if catalog.ai_context_enabled is not True:
            return None, SKIP_AI_CONTEXT_DISABLED
        if catalog.published_index_run_id is None:
            return None, SKIP_NOT_PUBLISHED
        indexRun = await session.get(DocumentIndexRun, catalog.published_index_run_id)
        if indexRun is None:
            logger.warning(
                "catalog %s 的 published_index_run_id=%s 指向不存在的批次",
                catalogId,
                catalog.published_index_run_id,
            )
            return None, SKIP_NOT_PUBLISHED
        if indexRun.version_id is None or indexRun.parse_run_id is None:
            return None, SKIP_NO_PARSE_RUN
        # 四眼输入：上传/换版人记录在 document_version.created_by（catalog 无此列）。
        version = await session.get(DocumentVersion, indexRun.version_id)
        versionCreator = getattr(version, "created_by", None) if version else None
        return (
            _ExtractTarget(
                catalogId=catalog.id,
                documentId=catalog.document_id,
                documentType=catalog.document_type,
                versionId=indexRun.version_id,
                parseRunId=indexRun.parse_run_id,
                extractedBy=extractedBy or versionCreator or DEFAULT_EXTRACTED_BY,
            ),
            None,
        )

    async def _hasCandidates(self, session: AsyncSession, versionId: int) -> bool:
        count = (
            await session.execute(
                select(func.count())
                .select_from(ContractClauseCandidate)
                .where(ContractClauseCandidate.version_id == versionId)
            )
        ).scalar_one()
        return int(count or 0) > 0

    async def _loadBlocks(self, session: AsyncSession, parseRunId: int) -> Sequence[DocumentBlock]:
        return list(
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id == parseRunId)
                    .order_by(DocumentBlock.block_no)
                )
            )
            .scalars()
            .all()
        )

    # ------------------------------------------------------------ LLM

    async def _resolveModelAndClient(
        self,
        session: AsyncSession,
        modelId: int | None,
        *,
        llmClient: BaseLlmClient | None = None,
    ) -> tuple[LlmConfig, BaseLlmClient]:
        """按 id 升序取第一个**客户端可创建**的 active 配置（跳过无 key 者）。

        旧实现取 id 最小的 active 配置后直接创建——若它缺 API Key 就抛错、被
        守卫吞成 warning ⇒ 页面永远空。现在逐个尝试，只有全部不可用才报错。
        """
        statement = select(LlmConfig).where(LlmConfig.is_active.is_(True))
        if modelId is not None:
            statement = statement.where(LlmConfig.id == modelId)
        configs = (
            await session.execute(statement.order_by(LlmConfig.id))
        ).scalars().all()
        if not configs:
            raise NoAvailableModelError(MSG_NO_MODEL)
        if llmClient is not None:
            return configs[0], llmClient
        for config in configs:
            try:
                return config, self._createClient(config)
            except LlmClientError as exc:
                logger.warning(
                    "条款抽取模型配置不可用，尝试下一个（config=%s）：%s",
                    config.id,
                    exc,
                )
        raise LlmClientError(MSG_MODEL_UNAVAILABLE.format(model=modelId or "all"))

    def _createClient(self, config: LlmConfig) -> BaseLlmClient:
        client: Any = None
        try:
            client = self._llmFactory(config)
        except Exception as exc:  # noqa: BLE001 - 密文/配置异常统一翻译
            logger.error("条款抽取模型客户端创建失败（config=%s）: %s", config.id, exc)
            raise LlmClientError(MSG_CLIENT_UNAVAILABLE.format(model=config.model_name)) from exc
        if client is None:
            raise LlmClientError(MSG_CLIENT_UNAVAILABLE.format(model=config.model_name))
        return client

    async def _complete(
        self,
        client: BaseLlmClient,
        config: LlmConfig,
        facts: Sequence[Any],
    ) -> Any:
        messages = buildClauseMessages(facts)
        try:
            return await client.complete(
                messages,
                model=config.model_name,
                temperature=getattr(config, "temperature", None),
                maxTokens=EXTRACTION_MAX_TOKENS,
            )
        except LlmClientError:
            raise
        except Exception as exc:  # noqa: BLE001 - 外部服务异常统一翻译
            logger.error("条款抽取 LLM 调用失败（config=%s）: %s", config.id, exc, exc_info=True)
            raise LlmClientError(f"条款抽取调用模型失败：{config.model_name}") from exc

    def _parse(self, content: str, facts: Sequence[Any]) -> ParsedClauseBatch:
        try:
            return parseClauseResponse(content, blocks=facts)
        except ClauseFormatError as exc:
            raise ValidationError(MSG_BAD_RESPONSE.format(detail=str(exc))) from exc

    # ------------------------------------------------------------ 落表

    async def _persist(
        self,
        session: AsyncSession,
        target: _ExtractTarget,
        batch: ParsedClauseBatch,
        *,
        llmModel: str,
        extractedBy: str,
    ) -> tuple[int, int]:
        rows: list[ContractClauseCandidate] = []
        seen: set[tuple[str, str]] = set()
        duplicateRejected = 0
        for draft in batch.candidates:
            contentHash = _contentHash(draft.clauseNo, draft.content)
            key = (draft.clauseNo or "", contentHash)
            if key in seen:
                duplicateRejected += 1
                logger.warning("条款抽取批次内重复候选被丢弃：clause_no=%s", draft.clauseNo)
                continue
            seen.add(key)
            rows.append(
                _buildCandidate(
                    target,
                    draft,
                    contentHash=contentHash,
                    llmModel=llmModel,
                    extractedBy=extractedBy,
                )
            )
        session.add_all(rows)
        await session.commit()
        if batch.rejected or duplicateRejected:
            logger.warning(
                "条款抽取丢弃 %d 条（catalog=%s）：%s",
                len(batch.rejected) + duplicateRejected,
                target.catalogId,
                "；".join(list(batch.rejected)[:5]),
            )
        return len(rows), len(batch.rejected) + duplicateRejected


def _buildCandidate(
    target: _ExtractTarget,
    draft: Any,
    *,
    contentHash: str,
    llmModel: str,
    extractedBy: str,
) -> ContractClauseCandidate:
    """把已通过锚点校验的 draft 转成 ORM 行（证据来自后端校验过的锚点）。"""
    blockIds = list(draft.blockIds)
    return ContractClauseCandidate(
        catalog_id=target.catalogId,
        version_id=target.versionId,
        status=draft.status,
        clause_no=draft.clauseNo,
        clause_type=draft.clauseType,
        title=draft.title,
        content=draft.content,
        content_hash=contentHash,
        amount=draft.amount,
        effective_date=draft.effectiveDate,
        counterparty=draft.counterparty,
        contract_no=draft.contractNo,
        page_number=draft.pageNumber,
        block_ids=blockIds,
        confidence=draft.confidence,
        llm_model=llmModel,
        evidence_refs=[
            {
                "documentId": target.documentId,
                "versionId": target.versionId,
                "parseRunId": target.parseRunId,
                "pageNumber": draft.pageNumber,
                "blockIds": blockIds,
            }
        ],
        extracted_by=extractedBy,
    )


def _contentHash(clauseNo: str | None, content: str) -> str:
    """```sha256(clause_no + "\\n" + content)``（幂等唯一键成员）。"""
    return hashlib.sha256(f"{clauseNo or ''}\n{content}".encode()).hexdigest()


def _promptChars(facts: Sequence[Any]) -> int:
    """prompt 中块文本总字符数（有界性判定用；不含 system/包装开销）。"""
    return sum(len(str(fact.get("text") or "")) for fact in facts)


def _promptTooLarge(facts: Sequence[Any]) -> bool:
    """块数或总字符数超硬上限 ⇒ 跳过抽取（不调 LLM）。"""
    return len(facts) > MAX_PROMPT_BLOCKS or _promptChars(facts) > MAX_PROMPT_CHARS


def _estimatePromptTokens(facts: Sequence[Any]) -> int:
    """粗估 prompt token 数（chars/3；只用于与配置上限比较，非计量口径）。"""
    return _promptChars(facts) // PROMPT_CHARS_PER_TOKEN


def _costOf(config: LlmConfig, promptTokens: int, completionTokens: int) -> Decimal:
    inputPrice = Decimal(str(config.cost_per_1k_input or 0))
    outputPrice = Decimal(str(config.cost_per_1k_output or 0))
    return (
        Decimal(int(promptTokens or 0)) / _THOUSAND * inputPrice
        + Decimal(int(completionTokens or 0)) / _THOUSAND * outputPrice
    )


# ---------------------------------------------------------------------------
# 公共入口
# ---------------------------------------------------------------------------


async def extractContractClauses(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    llmClient: BaseLlmClient | None = None,
    modelId: int | None = None,
    extractedBy: str | None = None,
) -> dict[str, Any]:
    """模块级入口（等价于新建 ``ContractClauseService`` 后调用同名方法）。"""
    return await ContractClauseService().extractContractClauses(
        session_factory,
        catalogId=catalogId,
        llmClient=llmClient,
        modelId=modelId,
        extractedBy=extractedBy,
    )


async def runContractClauseExtractionGuarded(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    llmClient: BaseLlmClient | None = None,
    modelId: int | None = None,
    extractedBy: str | None = None,
) -> dict[str, Any] | None:
    """Worker 守卫包装器：吞**全部**异常记 warning 返回 None。

    发布管线是主流程，条款抽取是增值步骤 —— 抽取失败绝不能把成功发布的 job
    带成 FAILED。``CancelledError`` 继承 ``BaseException``，不会被这里吞掉。
    """
    try:
        return await extractContractClauses(
            session_factory,
            catalogId=catalogId,
            llmClient=llmClient,
            modelId=modelId,
            extractedBy=extractedBy,
        )
    except Exception as exc:  # noqa: BLE001 - 守卫边界：失败只观测不传播
        logger.warning(MSG_GUARDED_FAILURE, catalogId, exc, exc_info=True)
        return None


# ---------------------------------------------------------------------------
# 复核 + 发布入图（批 4a Task 5）
# ---------------------------------------------------------------------------


def _normalizeDecisionNote(note: str | None) -> str | None:
    if note is None:
        return None
    cleaned = note.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_DECISION_NOTE_LENGTH:
        raise ValidationError(
            MSG_NOTE_TOO_LONG.format(length=len(cleaned), limit=MAX_DECISION_NOTE_LENGTH)
        )
    return cleaned


def _assertFourEyes(candidate: ContractClauseCandidate, reviewerId: str) -> None:
    """四眼：抽取触发人缺失或与复核人相同 ⇒ 422（NULL 会让 SQL 比较失效）。"""
    if not candidate.extracted_by:
        raise ValidationError(MSG_FOUR_EYES_MISSING_EXTRACTOR)
    if candidate.extracted_by == reviewerId:
        raise ValidationError(MSG_FOUR_EYES_SAME_ACTOR)


def _assertDecidable(candidate: ContractClauseCandidate, decision: str) -> None:
    """终态不可逆：REJECTED/MERGED 任何决策 409；ACCEPTED 仅允许重复 ACCEPT。"""
    status = candidate.status
    if status == CANDIDATE_STATUS_ACCEPTED and decision == REVIEW_DECISION_ACCEPT:
        return  # 幂等重发布
    if status not in (CANDIDATE_STATUS_CANDIDATE, CANDIDATE_STATUS_NEEDS_EVIDENCE):
        raise ConflictError(MSG_TERMINAL_STATE.format(status=status))


async def _publishCandidate(
    session: AsyncSession, candidate: ContractClauseCandidate
) -> FactGraphWriteResult:
    """先写图（fail-closed）：图写失败 ⇒ 回滚并抛出，DB 保持未决策。

    返回写入快照（factKey + wasPreExisting），供 commit 失败时精确补偿。
    """
    catalog = await session.get(DocumentCatalog, candidate.catalog_id)
    if catalog is None:
        raise NotFoundError(MSG_CATALOG_NOT_FOUND.format(catalogId=candidate.catalog_id))
    payload = buildFactGraphPayload(
        candidate,
        documentId=catalog.document_id,
        documentName=catalog.document_name,
        documentType=catalog.document_type,
    )
    try:
        return await publishFactToGraph(payload)
    except Exception:
        await session.rollback()
        raise


async def _compensatePublishedFact(writeResult: FactGraphWriteResult) -> None:
    """commit 失败后的精确补偿：只撤本次新增的证据边 / 事实，预存在的一概不动。

    - 证据边本次新增 ⇒ 删该边（计数 −1）；
    - 事实也是本次新建 ⇒ 删事实节点（连带证据边）。
    """
    if not writeResult.evidenceWasPreExisting:
        try:
            await removeFactEvidenceFromGraph(
                writeResult.factKey,
                documentId=writeResult.documentId,
                versionId=writeResult.versionId,
            )
        except Exception as exc:  # noqa: BLE001 - 补偿边界：不覆盖原始 commit 异常
            logger.warning(
                MSG_COMPENSATION_FAILED, writeResult.factKey, exc, exc_info=True
            )
    if not writeResult.wasPreExisting:
        try:
            await removeFactFromGraph(writeResult.factKey)
        except Exception as exc:  # noqa: BLE001 - 补偿边界：不覆盖原始 commit 异常
            logger.warning(
                MSG_COMPENSATION_FAILED, writeResult.factKey, exc, exc_info=True
            )


async def _commitReviewedCandidate(session: AsyncSession) -> None:
    """复核事务提交点（抽成函数：测试可注入 commit 失败以覆盖补偿路径）。"""
    await session.commit()


async def _commitReviewOrCompensate(
    session: AsyncSession, writeResult: FactGraphWriteResult | None
) -> None:
    """commit 复核事务；失败 ⇒ rollback DB + 仅补偿**本次新建**的事实。

    ``writeResult.evidenceWasPreExisting / wasPreExisting`` 为 True 的部分绝不
    删除（上次已成功发布）——只精确回滚本次新增的证据边/事实。
    """
    try:
        await _commitReviewedCandidate(session)
    except Exception:
        try:
            await session.rollback()
        except Exception as exc:  # noqa: BLE001 - 回滚失败不得覆盖原始 commit 异常
            logger.warning("条款复核 rollback 失败：%s", exc, exc_info=True)
        if writeResult is not None:
            await _compensatePublishedFact(writeResult)
        raise


async def reviewContractClauseCandidate(
    session: AsyncSession,
    *,
    candidateId: int,
    decision: str,
    reviewerId: str,
    note: str | None = None,
    reviewerDepartments: Sequence[str] | None = None,
) -> ContractClauseCandidate:
    """复核候选：ACCEPT ⇒ 先入图再落状态；REJECT ⇒ 只更 DB。

    事务边界由调用方 session 持有；本函数 commit 且 refresh 后返回。
    """
    if decision not in AUDIT_ACTION_BY_DECISION:
        raise ValidationError(MSG_DECISION_INVALID.format(decision=decision))
    candidate = (
        await session.execute(
            select(ContractClauseCandidate)
            .where(ContractClauseCandidate.id == candidateId)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if candidate is None:
        raise NotFoundError(MSG_CANDIDATE_NOT_FOUND.format(candidateId=candidateId))

    _assertFourEyes(candidate, reviewerId)
    _assertDecidable(candidate, decision)
    cleanedNote = _normalizeDecisionNote(note)
    beforeStatus = candidate.status
    newStatus = (
        CANDIDATE_STATUS_ACCEPTED
        if decision == REVIEW_DECISION_ACCEPT
        else CANDIDATE_STATUS_REJECTED
    )

    # 审计放在**图写之前**：图写之后的任何异常只需处理 commit（已带补偿），
    # 不会出现「图里有事实、审计/DB 未提交」的孤儿。
    await _audit.record(
        session,
        entity_type=AUDIT_ENTITY_CANDIDATE,
        entity_id=candidate.id,
        action=AUDIT_ACTION_BY_DECISION[decision],
        actor=reviewerId,
        actor_departments=reviewerDepartments,
        before={"status": beforeStatus},
        after={
            "status": newStatus,
            "reviewedBy": reviewerId,
            "decisionNote": cleanedNote,
        },
    )
    candidate.status = newStatus
    candidate.reviewed_by = reviewerId
    candidate.reviewed_time = datetime.now(UTC)

    writeResult: FactGraphWriteResult | None = None
    if decision == REVIEW_DECISION_ACCEPT:
        writeResult = await _publishCandidate(session, candidate)
    await _commitReviewOrCompensate(session, writeResult)
    await session.refresh(candidate)
    return candidate
