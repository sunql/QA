"""NL2SQL 术语字典服务。

用户在对答中发现 LLM 误解某术语（如"实际到货""订的数量""占比"）时，将术语的
真实含义、映射的本体类/属性、以及结构性提示（如占比公式）录入；计划阶段把全部
术语渲染进 prompt，帮助 LLM 正确理解业务习惯用语。

**候选 / 待审状态机**（V1.4 缺口修复线 2 · 迁移 0224）
----------------------------------------------------
ONT-06 登记的缺口 C11：此前只有「admin 直接建 / 删」一条路 ⇒ **写入即发布**
（未经确认就进 prompt），也没有版本 / 生效日 / 回滚 / 评测编号绑定。

本模块补**技术底座**（不代签、不代发布）：

- ``submitCandidate``：提交候选 ⇒ 状态 ``PENDING_REVIEW``，**不进 prompt**；
- ``confirmCandidate`` / ``rejectCandidate`` / ``rollbackTerm``：**授权确认**动作，
  默认**关闭**（``ENABLE_TERM_DICTIONARY_REVIEW``）⇒ 「谁能确认」由业务裁决；
- ``buildDictionaryText``：**只渲染已确认且在生效窗口内的词条** ⇒ 确认前
  候选绝不进 prompt（候选隔离是结构性的，不靠开关）。

⚠️ **既有 admin 直写路径语义不变**（``createTerm`` 仍然「建了就生效」）——
把它降级为「建了也要审」属于治理裁决，登记为**待裁决项**（见本包归档），
本包**不擅自改变**既有写入口的行为。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.domain.models import OntologyClass, OntologyProperty, TermDictionary
from app.domain.schemas import TermDictionaryCreate
from app.services.messages_zh import (
    MSG_TERM_DICT_CLASS_EXPIRED,
    MSG_TERM_DICT_CLASS_NOT_FOUND,
    MSG_TERM_DICT_NOT_FOUND,
    MSG_TERM_DICT_PROPERTY_NOT_FOUND,
    MSG_TERM_DICT_PROPERTY_REQUIRES_CLASS,
    MSG_TERM_DICT_TERM_EXISTS,
    MSG_TERM_REVIEW_DISABLED,
    MSG_TERM_REVIEW_EVAL_REF_REQUIRED,
    MSG_TERM_REVIEW_HISTORY_NOT_PUBLISHED,
    MSG_TERM_REVIEW_NO_HISTORY,
    MSG_TERM_REVIEW_NOT_PENDING,
    MSG_TERM_REVIEW_PENDING_EXISTS,
)
from app.services.nl2sql_service import _sanitizeSchemaField

#: 术语状态（迁移 0224 的 CHECK 口径）。
TERM_STATUS_APPROVED = "APPROVED"
TERM_STATUS_PENDING_REVIEW = "PENDING_REVIEW"
TERM_STATUS_REJECTED = "REJECTED"
TERM_STATUS_SUPERSEDED = "SUPERSEDED"


def renderDictionaryText(terms: list[TermDictionary]) -> str | None:
    """把术语列表渲染为计划 prompt 的术语词典段；空列表返回 None。

    每个字段经 _sanitizeSchemaField 转义尖括号并折叠换行，与本体 schema
    字段同等待遇，防止词典内容被用于构造标签逃逸或注入裸行指令。
    """
    if not terms:
        return None
    lines: list[str] = []
    for t in terms:
        parts = [f"- 「{_sanitizeSchemaField(t.term)}」：{_sanitizeSchemaField(t.definition)}"]
        extra: list[str] = []
        if t.mapped_class_name:
            extra.append(f"类 {_sanitizeSchemaField(t.mapped_class_name)}")
        if t.mapped_property_name:
            extra.append(f"属性 {_sanitizeSchemaField(t.mapped_property_name)}")
        if t.formula_hint:
            extra.append(_sanitizeSchemaField(t.formula_hint))
        if extra:
            parts.append("（" + "、".join(extra) + "）")
        lines.append("".join(parts))
    return "\n".join(lines)


class TermDictionaryService:
    """术语字典 CRUD + 计划 prompt 文本渲染。"""

    async def listTerms(self, session: AsyncSession) -> list[TermDictionary]:
        """**已发布**词条（= 进了 prompt 的那些）。

        ⚠️ 候选 / 被拒 / 被顶替 / 已过生效期的词条**不在这里** ⇒ 既有读入口
        （``GET /term-dictionary``）对所有登录用户的语义**不变**（看到的就是
        生效中的词条），未确认内容只能从 admin 限定的候选队列看到。
        """
        return await self.listPublishedTerms(session)

    async def _validateMappings(
        self, session: AsyncSession, dto: TermDictionaryCreate
    ) -> None:
        """写入前校验映射指向的类/属性存活。

        类名/属性名是裸字符串（无 FK），本体 tombstone 不会带着词条走 ⇒ 只能在写入时
        把关。规则：
        - 两个映射都为空：放行（自由文本词条，只解释业务习惯用语）；
        - 只给属性不给类：拒绝（属性挂在类上，脱离类无法校验）；
        - 类必须存在且 `valid_to IS NULL`（已下线的类与拼错类名给不同文案）；
        - 给了属性则必须在**该类的存活行**之间有同名属性（属性名或物理列名任一命中）。
        """
        className = dto.mapped_class_name
        propertyName = dto.mapped_property_name
        if not className:
            if propertyName:
                raise ValidationError(MSG_TERM_DICT_PROPERTY_REQUIRES_CLASS)
            return
        liveIds = await self._resolveLiveClassIds(session, className)
        if propertyName:
            await self._assertPropertyOnClass(
                session, liveIds, className=className, propertyName=propertyName
            )

    async def _resolveLiveClassIds(self, session: AsyncSession, className: str) -> list[int]:
        """解析类名 → 存活类 id 列表；不存在/已下线分别给不同文案。"""
        liveIds = list(
            (
                await session.execute(
                    select(OntologyClass.id).where(
                        OntologyClass.class_name == className,
                        OntologyClass.valid_to.is_(None),
                    )
                )
            ).scalars()
        )
        if liveIds:
            return liveIds
        anyRow = (
            await session.execute(
                select(OntologyClass.id).where(OntologyClass.class_name == className)
            )
        ).first()
        raise ValidationError(
            (MSG_TERM_DICT_CLASS_EXPIRED if anyRow else MSG_TERM_DICT_CLASS_NOT_FOUND).format(
                className=className
            )
        )

    async def _assertPropertyOnClass(
        self,
        session: AsyncSession,
        liveIds: list[int],
        *,
        className: str,
        propertyName: str,
    ) -> None:
        """属性必须属于该类的存活行。属性名或物理列名任一命中即可：词条的消费方
        （report_semantic_context）按物理列匹配列名，计划 prompt 里 LLM 也写物理列，
        所以既有数据普遍写 source_column（如「供货量」→ DWD_GOODS_RECEIPT_DTL /
        RCV_QTY_PUU）；也允许写中文属性名。
        """
        matched = (
            await session.execute(
                select(OntologyProperty.id).where(
                    OntologyProperty.class_id.in_(liveIds),
                    or_(
                        OntologyProperty.property_name == propertyName,
                        OntologyProperty.source_column == propertyName,
                    ),
                )
            )
        ).first()
        if matched is None:
            raise ValidationError(
                MSG_TERM_DICT_PROPERTY_NOT_FOUND.format(
                    propertyName=propertyName, className=className
                )
            )

    async def createTerm(
        self, session: AsyncSession, dto: TermDictionaryCreate, *, createdBy: str | None = None
    ) -> TermDictionary:
        # 重名先判：术语唯一是表级事实，与映射指向是否存活无关；先报重名可避免
        # 用户按映射错误改了一圈才发现术语本身已存在。
        existing = await session.execute(
            select(TermDictionary).where(TermDictionary.term == dto.term)
        )
        if existing.scalar_one_or_none() is not None:
            raise ValidationError(MSG_TERM_DICT_TERM_EXISTS.format(term=dto.term))
        await self._validateMappings(session, dto)
        entity = TermDictionary(
            term=dto.term,
            definition=dto.definition,
            mapped_class_name=dto.mapped_class_name,
            mapped_property_name=dto.mapped_property_name,
            formula_hint=dto.formula_hint,
            created_by=createdBy,
            # 既有 admin 直写语义**不变**：建了就生效（状态 APPROVED）。
            status=TERM_STATUS_APPROVED,
            version=1,
        )
        session.add(entity)
        await session.commit()
        await session.refresh(entity)
        return entity

    async def deleteTerm(self, session: AsyncSession, id: int) -> None:
        entity = await session.get(TermDictionary, id)
        if entity is None:
            raise NotFoundError(MSG_TERM_DICT_NOT_FOUND.format(id=id))
        await session.delete(entity)
        await session.commit()

    async def buildDictionaryText(self, session: AsyncSession) -> str | None:
        """加载并渲染**已确认且在生效窗口内**的术语为计划 prompt 的术语词典段。

        ⚠️ 候选（``PENDING_REVIEW``）、被拒、被顶替、已过生效期的词条
        **一律不进 prompt** ⇒ 「确认前 prompt 不含该候选」是**结构性**保证。
        """
        return renderDictionaryText(await self.listPublishedTerms(session))

    # ------------------------------------------------------------ 候选 / 待审

    async def listPublishedTerms(self, session: AsyncSession) -> list[TermDictionary]:
        """已确认 + 在生效窗口内的术语（prompt 的唯一来源）。"""
        now = datetime.now(UTC)
        rows = (
            await session.execute(
                select(TermDictionary)
                .where(
                    TermDictionary.status == TERM_STATUS_APPROVED,
                    or_(
                        TermDictionary.effective_from.is_(None),
                        TermDictionary.effective_from <= now,
                    ),
                    or_(
                        TermDictionary.effective_to.is_(None),
                        TermDictionary.effective_to > now,
                    ),
                )
                .order_by(TermDictionary.id)
            )
        ).scalars().all()
        return list(rows)

    async def listByStatus(
        self, session: AsyncSession, *, status: str | None = None
    ) -> list[TermDictionary]:
        """按状态列词条（待审队列用；``status=None`` ⇒ 全部）。"""
        statement = select(TermDictionary).order_by(TermDictionary.id)
        if status:
            statement = statement.where(TermDictionary.status == status)
        rows = (await session.execute(statement)).scalars().all()
        return list(rows)

    async def _nextVersion(self, session: AsyncSession, term: str) -> int:
        """同一术语的下一个版本号（历史版本并存 ⇒ 取最大版本 +1）。"""
        current = await session.execute(
            select(TermDictionary.version)
            .where(TermDictionary.term == term)
            .order_by(TermDictionary.version.desc())
            .limit(1)
        )
        top = current.scalar_one_or_none()
        return int(top or 0) + 1

    async def submitCandidate(
        self,
        session: AsyncSession,
        dto: TermDictionaryCreate,
        *,
        submittedBy: str | None = None,
        evaluationRef: str | None = None,
    ) -> TermDictionary:
        """提交**候选**（状态 ``PENDING_REVIEW``）⇒ 确认前不进 prompt。

        同一术语已有待审候选时**拒绝**（避免待审队列堆积同一术语的多个版本）。
        """
        pending = await session.execute(
            select(TermDictionary.id).where(
                TermDictionary.term == dto.term,
                TermDictionary.status == TERM_STATUS_PENDING_REVIEW,
            )
        )
        if pending.scalar_one_or_none() is not None:
            raise ConflictError(MSG_TERM_REVIEW_PENDING_EXISTS.format(term=dto.term))
        await self._validateMappings(session, dto)
        entity = TermDictionary(
            term=dto.term,
            definition=dto.definition,
            mapped_class_name=dto.mapped_class_name,
            mapped_property_name=dto.mapped_property_name,
            formula_hint=dto.formula_hint,
            created_by=submittedBy,
            status=TERM_STATUS_PENDING_REVIEW,
            version=await self._nextVersion(session, dto.term),
            submitted_by=submittedBy,
            submitted_at=datetime.now(UTC),
            evaluation_ref=evaluationRef,
        )
        session.add(entity)
        await session.commit()
        await session.refresh(entity)
        return entity

    @staticmethod
    def reviewEnabled() -> bool:
        """评审（确认 / 拒绝 / 回滚）入口是否开放（**默认关闭**）。

        开关 = 环境变量 ``ENABLE_TERM_DICTIONARY_REVIEW``（``config.Settings`` 的
        ``enableTermDictionaryReview``，默认 ``False``）。
        关闭时「谁能确认」这个治理问题就没有被绕过：没有开关就没有确认动作。
        """
        from app.config import getSettings

        return bool(getSettings().enableTermDictionaryReview)

    def _assertReviewEnabled(self) -> None:
        if not self.reviewEnabled():
            raise ValidationError(MSG_TERM_REVIEW_DISABLED)

    async def _loadTerm(self, session: AsyncSession, id: int) -> TermDictionary:
        entity = await session.get(TermDictionary, id)
        if entity is None:
            raise NotFoundError(MSG_TERM_DICT_NOT_FOUND.format(id=id))
        return entity

    @staticmethod
    def _effectiveTo(now: datetime, previousFrom: datetime | None) -> datetime:
        """生效截止时刻：必须**严格晚于**原生效起点（CHECK 约束要求）。

        同一次请求里「确认 + 顶替」可能落在同一时刻 ⇒ 直接用 ``now`` 会撞
        ``effective_to > effective_from`` ⇒ 这里保证严格递增（不静默改语义）。
        """
        if previousFrom is not None and now <= previousFrom:
            return previousFrom + timedelta(microseconds=1)
        return now

    async def confirmCandidate(
        self,
        session: AsyncSession,
        id: int,
        *,
        reviewedBy: str,
        evaluationRef: str,
        note: str | None = None,
    ) -> TermDictionary:
        """授权确认候选 ⇒ 生效（**必须**绑定评测编号）。

        评审开关关闭时**拒绝**（入口留好但默认不开放）；「谁能确认」由业务裁决，
        本方法只提供机制（当前实现：开关 + admin 角色，见 API 层）。
        """
        self._assertReviewEnabled()
        if not evaluationRef or not evaluationRef.strip():
            raise ValidationError(MSG_TERM_REVIEW_EVAL_REF_REQUIRED)
        entity = await self._loadTerm(session, id)
        if entity.status != TERM_STATUS_PENDING_REVIEW:
            raise ConflictError(
                MSG_TERM_REVIEW_NOT_PENDING.format(id=id, status=entity.status)
            )
        now = datetime.now(UTC)
        previous = await self._currentPublishedVersion(session, entity.term)
        if previous is not None and previous.id != entity.id:
            previous.status = TERM_STATUS_SUPERSEDED
            previous.effective_to = self._effectiveTo(now, previous.effective_from)
            previous.superseded_by_id = entity.id
        entity.status = TERM_STATUS_APPROVED
        entity.reviewed_by = reviewedBy
        entity.reviewed_at = now
        entity.review_note = note
        entity.evaluation_ref = evaluationRef.strip()
        entity.effective_from = now
        entity.effective_to = None
        await session.commit()
        await session.refresh(entity)
        return entity

    async def rejectCandidate(
        self,
        session: AsyncSession,
        id: int,
        *,
        reviewedBy: str,
        note: str | None = None,
    ) -> TermDictionary:
        """拒绝候选 ⇒ 状态 ``REJECTED``（**永不进 prompt**）。"""
        self._assertReviewEnabled()
        entity = await self._loadTerm(session, id)
        if entity.status != TERM_STATUS_PENDING_REVIEW:
            raise ConflictError(
                MSG_TERM_REVIEW_NOT_PENDING.format(id=id, status=entity.status)
            )
        entity.status = TERM_STATUS_REJECTED
        entity.reviewed_by = reviewedBy
        entity.reviewed_at = datetime.now(UTC)
        entity.review_note = note
        await session.commit()
        await session.refresh(entity)
        return entity

    async def _currentPublishedVersion(
        self, session: AsyncSession, term: str
    ) -> TermDictionary | None:
        """当前生效版本（状态 APPROVED；按版本号最大取）。"""
        row = (
            await session.execute(
                select(TermDictionary)
                .where(
                    TermDictionary.term == term,
                    TermDictionary.status == TERM_STATUS_APPROVED,
                )
                .order_by(TermDictionary.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        return row

    async def rollbackTerm(
        self,
        session: AsyncSession,
        term: str,
        *,
        reviewedBy: str,
        note: str | None = None,
    ) -> TermDictionary:
        """回滚到上一已发布版本（当前版本置 ``SUPERSEDED``，上一版恢复生效）。

        上一版本必须**曾经发布过**（状态 ``SUPERSEDED``）⇒ 未发布 / 被拒的
        版本不能被回滚顶上（否则等于让未确认内容生效）。
        """
        self._assertReviewEnabled()
        current = await self._currentPublishedVersion(session, term)
        if current is None:
            raise ValidationError(MSG_TERM_REVIEW_NO_HISTORY.format(term=term))
        previous = (
            await session.execute(
                select(TermDictionary)
                .where(
                    TermDictionary.term == term,
                    TermDictionary.version < current.version,
                )
                .order_by(TermDictionary.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if previous is None:
            raise ValidationError(MSG_TERM_REVIEW_NO_HISTORY.format(term=term))
        if previous.status != TERM_STATUS_SUPERSEDED:
            raise ValidationError(
                MSG_TERM_REVIEW_HISTORY_NOT_PUBLISHED.format(
                    term=term, status=previous.status
                )
            )
        now = datetime.now(UTC)
        current.status = TERM_STATUS_SUPERSEDED
        current.effective_to = self._effectiveTo(now, current.effective_from)
        current.superseded_by_id = None
        previous.status = TERM_STATUS_APPROVED
        previous.effective_to = None
        previous.reviewed_by = reviewedBy
        previous.reviewed_at = now
        previous.review_note = note
        await session.commit()
        await session.refresh(previous)
        return previous
