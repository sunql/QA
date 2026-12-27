"""V1.5 B 线 · RULE-01 · 规则集**生命周期**服务（草稿 → 审批 → 发布 → 回退）。

生命周期
--------
::

    DRAFT ──approve(四眼)──► APPROVED ──publish(冲突闸门)──► PUBLISHED
      ▲                          │                                  │
      └── 重新编辑(摘要变更) ◄────┘                       retire / rollback
                                                                    │
                                                                     ▼
                                                                 ARCHIVED

不变量
------
1. **草稿不写生效版**：编辑草稿只改 ``DRAFT`` 行；``PUBLISHED`` 行**不可变**；
2. **审批绑定摘要**：``approved_digest`` 记下审批时的定义摘要 ⇒ 审批后再改 ⇒
   摘要不符 ⇒ **旧批准失效**（409，���须重新确认）；
3. **发布前过闸门**：重复行 / 同级冲突 / 区间重叠 / 无权字段 / 脚本表达式
   一律**阻止发布**；
4. **发布按版本失效缓存**：写事务内 ``pg_notify``（提交才广播）⇒ 跨实例重载；
5. **回退恢复原结论**：回退把新版本归档、把前版恢复为 ``PUBLISHED``
   （定义不变 ⇒ 结论回到原样）。

⚠️ **规则只判定不执行**：本服务只读写规则元数据与试算留痕表，
**不触碰任何业务表**，**不发起任何外部动作**。
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.business_rule_models import (
    OPEN_STATUSES,
    STATUS_APPROVED,
    STATUS_ARCHIVED,
    STATUS_DRAFT,
    STATUS_PUBLISHED,
    BusinessRuleSet,
    BusinessRuleTrialRun,
)
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.services.business_rule.rule_evaluator import (
    RuleEvaluation,
    diffTables,
    evaluate,
)
from app.services.business_rule.rule_model import (
    RuleTable,
    parseTable,
    validityOverlaps,
)
from app.services.business_rule.rule_registry import (
    business_rule_registry,
    notifyRuleChanged,
)
from app.services.outbox_service import OutboxService

logger = logging.getLogger(__name__)

#: 审计实体类型。
ENTITY_TYPE = "business_rule_set"


def digestOf(payload: Any) -> str:
    """定义的**稳定摘要**（规范化 JSON 的 SHA-256；与 INT-02 同算法）。"""
    raw = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


class BusinessRuleService:
    """规则集的读写、审批、发布、回退与试算。"""

    def __init__(self, outbox: OutboxService | None = None) -> None:
        self._outbox = outbox or OutboxService()

    # -- 读取 ---------------------------------------------------------------

    async def listRuleSets(
        self, session: AsyncSession, *, code: str | None = None
    ) -> list[BusinessRuleSet]:
        stmt = select(BusinessRuleSet).order_by(
            BusinessRuleSet.code, BusinessRuleSet.version.desc()
        )
        if code:
            stmt = stmt.where(BusinessRuleSet.code == code)
        rows = (await session.execute(stmt)).scalars().all()
        return list(rows)

    async def getVersion(
        self, session: AsyncSession, *, code: str, version: int
    ) -> BusinessRuleSet:
        row = (
            await session.execute(
                select(BusinessRuleSet).where(
                    BusinessRuleSet.code == code,
                    BusinessRuleSet.version == int(version),
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError(
                f"规则集版本不存在：{code}@{version}",
                details={"code": code, "version": version},
            )
        return row

    async def openDraft(
        self, session: AsyncSession, *, code: str
    ) -> BusinessRuleSet | None:
        row = (
            await session.execute(
                select(BusinessRuleSet)
                .where(
                    BusinessRuleSet.code == code,
                    BusinessRuleSet.status.in_(OPEN_STATUSES),
                )
                .order_by(BusinessRuleSet.version.desc())
            )
        ).scalar_one_or_none()
        return row

    async def lockCode(self, session: AsyncSession, *, code: str) -> None:
        """事务级 advisory lock：同一规则编码的并发建草稿**串行化**。

        ⚠️ 为什么不能只靠唯一约束 ``(code, version)``：两个并发事务都可能先
        ``openDraft`` 未命中（快照里都没有在途草稿），随后一个提交 version=1，
        另一个的 ``nextVersion`` 查询看到 version=1 ⇒ 算成 version=2 并成功插入
        ⇒ **同一 code 出现两个在途草稿**（唯一约束只挡同版本号）。
        ⇒ 在「检查在途草稿 + 算 nextVersion + 插入」之前取同一把事务级锁
        （PG 事务级 advisory lock 可重入，随事务结束自动释放）。
        """
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"business_rule_set:{code}"},
        )

    # -- 草稿 ---------------------------------------------------------------

    async def createDraft(
        self,
        session: AsyncSession,
        *,
        definition: Mapping[str, Any],
        actor: str,
        code: str | None = None,
    ) -> BusinessRuleSet:
        """新建草稿（**不写生效版**）。"""
        row = await self.stageDraft(
            session, definition=definition, actor=actor, code=code
        )
        await session.commit()
        await session.refresh(row)
        return row

    async def stageDraft(
        self,
        session: AsyncSession,
        *,
        definition: Mapping[str, Any],
        actor: str,
        code: str | None = None,
        note: str | None = None,
    ) -> BusinessRuleSet:
        """校验并写入 DRAFT 规则行（**不提交**；调用方负责提交）。

        ⚠️ 用于「AI 规则候选 → 规则版本」**同一事务**：规则行 + 候选状态 + 事件
        一次提交（避免「有规则无追踪」的孤儿版本）。
        """
        table, report = parseTable(definition)
        if table is None or report.hasHardError:
            raise ValidationError(
                "规则集定义不合法",
                details=report.toDict(),
            )
        ruleCode = code or table.code
        if ruleCode != table.code:
            raise ValidationError(
                "请求的 code 与定义内的 code 不一致",
                details={"code": ruleCode, "definitionCode": table.code},
            )
        # 并发同 code ⇒ 串行化（否则 openDraft 竞态后 nextVersion 可能跳到 2，
        # 同一 code 出现两个在途草稿）。锁随事务结束释放。
        await self.lockCode(session, code=ruleCode)
        existing = await self.openDraft(session, code=ruleCode)
        if existing is not None:
            raise ConflictError(
                "该规则集已有未发布的草稿，请先发布或撤回",
                details={"code": ruleCode, "version": existing.version},
            )
        rows = (
            await session.execute(
                select(BusinessRuleSet).where(BusinessRuleSet.code == ruleCode)
            )
        ).scalars().all()
        nextVersion = max((int(row.version) for row in rows), default=0) + 1
        row = BusinessRuleSet(
            code=ruleCode,
            version=nextVersion,
            name=table.name,
            domain=table.domain,
            status=STATUS_DRAFT,
            definition=dict(definition),
            digest=digestOf(definition),
            created_by=actor,
            note=note,
        )
        session.add(row)
        await session.flush()
        await self._outbox.enqueue(
            session,
            event_type="business_rule_set_created",
            entity_type=ENTITY_TYPE,
            entity_id=row.id,
            actor=actor,
            payload={"after": _rowPayload(row), "transition": "DRAFT"},
        )
        return row

    async def updateDraft(
        self,
        session: AsyncSession,
        *,
        code: str,
        definition: Mapping[str, Any],
        actor: str,
    ) -> BusinessRuleSet:
        """编辑草稿（**仅 DRAFT 可编辑**；已审批须重新确认）。"""
        row = await self.openDraft(session, code=code)
        if row is None:
            raise NotFoundError(f"没有可编辑的草稿：{code}", details={"code": code})
        if row.status != STATUS_DRAFT:
            raise ConflictError(
                "草稿已审批，修改后需重新确认",
                details={"code": code, "status": row.status},
            )
        table, report = parseTable(definition)
        if table is None or report.hasHardError:
            raise ValidationError(
                "规则集定义不合法", details=report.toDict()
            )
        if table.code != code:
            raise ValidationError(
                "定义的 code 与路径不一致",
                details={"code": code, "definitionCode": table.code},
            )
        before = _rowPayload(row)
        row.name = table.name
        row.domain = table.domain
        row.definition = dict(definition)
        row.digest = digestOf(definition)
        row.updated_time = _now()
        await self._outbox.enqueue(
            session,
            event_type="business_rule_set_updated",
            entity_type=ENTITY_TYPE,
            entity_id=row.id,
            actor=actor,
            payload={"after": _rowPayload(row), "before": before, "transition": "DRAFT_EDIT"},
        )
        await session.commit()
        await session.refresh(row)
        return row

    # -- 审批 ---------------------------------------------------------------

    async def approve(
        self, session: AsyncSession, *, code: str, actor: str
    ) -> BusinessRuleSet:
        """审批（**四眼**：审批人 ≠ 创建人）。"""
        row = await self.openDraft(session, code=code)
        if row is None:
            raise NotFoundError(f"没有待审批的草稿：{code}", details={"code": code})
        if row.status != STATUS_DRAFT:
            raise ConflictError(
                "草稿不处于待审批状态",
                details={"code": code, "status": row.status},
            )
        if row.created_by == actor:
            raise ConflictError(
                "审批人不得与创建人相同（四眼原则）",
                details={"code": code},
            )
        _table, report = parseTable(row.definition)
        if report.hasHardError:
            raise ValidationError(
                "规则集存在未解决的校验问题，不能审批",
                details=report.toDict(),
            )
        before = _rowPayload(row)
        row.status = STATUS_APPROVED
        row.approved_digest = row.digest
        row.approved_by = actor
        row.approved_at = _now()
        row.updated_time = _now()
        await self._outbox.enqueue(
            session,
            event_type="business_rule_set_updated",
            entity_type=ENTITY_TYPE,
            entity_id=row.id,
            actor=actor,
            payload={"after": _rowPayload(row), "before": before, "transition": "APPROVED"},
        )
        await session.commit()
        await session.refresh(row)
        return row

    # -- 发布 ---------------------------------------------------------------

    async def publish(
        self,
        session: AsyncSession,
        *,
        code: str,
        actor: str,
        effectiveFrom: date | None = None,
        effectiveTo: date | None = None,
    ) -> BusinessRuleSet:
        """发布（**冲突闸门**通过后才写 PUBLISHED，并按版本失效缓存）。"""
        row = await self.openDraft(session, code=code)
        if row is None:
            raise NotFoundError(f"没有待发布的草稿：{code}", details={"code": code})
        if row.status != STATUS_APPROVED:
            raise ConflictError(
                "草稿尚未审批，不能发布",
                details={"code": code, "status": row.status},
            )
        if row.approved_digest != row.digest:
            raise ConflictError(
                "审批后定义已变更，旧批准失效，请重新审批",
                details={"code": code, "version": row.version},
            )
        table, report = parseTable(
            row.definition,
            version=int(row.version),
            effectiveFrom=effectiveFrom,
            effectiveTo=effectiveTo,
        )
        if table is None or report.hasBlocking:
            raise ValidationError(
                "规则集存在未解决的校验问题，不能发布",
                details=report.toDict(),
            )
        await self._assertNoValidityOverlap(
            session,
            code=code,
            version=int(row.version),
            effectiveFrom=effectiveFrom,
            effectiveTo=effectiveTo,
        )
        before = _rowPayload(row)
        row.status = STATUS_PUBLISHED
        row.effective_from = effectiveFrom
        row.effective_to = effectiveTo
        row.published_by = actor
        row.published_at = _now()
        row.updated_time = _now()
        await self._outbox.enqueue(
            session,
            event_type="business_rule_set_updated",
            entity_type=ENTITY_TYPE,
            entity_id=row.id,
            actor=actor,
            payload={"after": _rowPayload(row), "before": before, "transition": "PUBLISHED"},
        )
        # 写事务内广播（提交才送达；回滚不广播）。
        await notifyRuleChanged(
            session, code=code, version=int(row.version), reason="publish"
        )
        await session.commit()
        await session.refresh(row)
        business_rule_registry.invalidate(code)
        await business_rule_registry.reloadCode(session, code)
        return row

    async def _assertNoValidityOverlap(
        self,
        session: AsyncSession,
        *,
        code: str,
        version: int,
        effectiveFrom: date | None,
        effectiveTo: date | None,
    ) -> None:
        """区间重叠校验：同一 code 的**已发布**版本区间不得相交（左闭右开）。"""
        rows = (
            await session.execute(
                select(BusinessRuleSet).where(
                    BusinessRuleSet.code == code,
                    BusinessRuleSet.status == STATUS_PUBLISHED,
                    BusinessRuleSet.version != int(version),
                )
            )
        ).scalars().all()
        conflicts = [
            row
            for row in rows
            if validityOverlaps(
                effectiveFrom,
                effectiveTo,
                row.effective_from,
                row.effective_to,
            )
        ]
        if conflicts:
            raise ConflictError(
                "有效期区间与已发布版本重叠，不能发布",
                details={
                    "code": code,
                    "conflicts": [
                        {
                            "version": int(row.version),
                            "effectiveFrom": _iso(row.effective_from),
                            "effectiveTo": _iso(row.effective_to),
                        }
                        for row in conflicts
                    ],
                },
            )

    async def retire(
        self, session: AsyncSession, *, code: str, actor: str, at: date | None = None
    ) -> BusinessRuleSet:
        """下线当前已发布版本（归档）。"""
        row = await self._currentPublished(session, code=code)
        before = _rowPayload(row)
        row.status = STATUS_ARCHIVED
        row.effective_to = row.effective_to or (at or date.today())
        row.updated_time = _now()
        await self._outbox.enqueue(
            session,
            event_type="business_rule_set_updated",
            entity_type=ENTITY_TYPE,
            entity_id=row.id,
            actor=actor,
            payload={"after": _rowPayload(row), "before": before, "transition": "ARCHIVED"},
        )
        await notifyRuleChanged(
            session, code=code, version=int(row.version), reason="retire"
        )
        await session.commit()
        await session.refresh(row)
        business_rule_registry.invalidate(code)
        await business_rule_registry.reloadCode(session, code)
        return row

    async def rollback(
        self, session: AsyncSession, *, code: str, actor: str
    ) -> BusinessRuleSet:
        """撤销新版本激活、恢复前版（**原结论复原**）。"""
        current = await self._currentPublished(session, code=code)
        previous = (
            await session.execute(
                select(BusinessRuleSet)
                .where(
                    BusinessRuleSet.code == code,
                    BusinessRuleSet.status == STATUS_ARCHIVED,
                    BusinessRuleSet.version < int(current.version),
                )
                .order_by(BusinessRuleSet.version.desc())
            )
        ).scalar_one_or_none()
        if previous is None:
            raise ConflictError(
                "没有可恢复的前一版本",
                details={"code": code, "currentVersion": int(current.version)},
            )
        before = _rowPayload(current)
        current.status = STATUS_ARCHIVED
        current.effective_to = current.effective_to or date.today()
        current.updated_time = _now()
        previous.status = STATUS_PUBLISHED
        previous.effective_to = None
        previous.published_by = actor
        previous.published_at = _now()
        previous.updated_time = _now()
        await self._outbox.enqueue(
            session,
            event_type="business_rule_set_updated",
            entity_type=ENTITY_TYPE,
            entity_id=previous.id,
            actor=actor,
            payload={
                "after": _rowPayload(previous),
                "before": before,
                "transition": "ROLLBACK",
            },
        )
        await notifyRuleChanged(
            session, code=code, version=int(previous.version), reason="rollback"
        )
        await session.commit()
        await session.refresh(previous)
        business_rule_registry.invalidate(code)
        await business_rule_registry.reloadCode(session, code)
        return previous

    async def _currentPublished(
        self, session: AsyncSession, *, code: str
    ) -> BusinessRuleSet:
        row = (
            await session.execute(
                select(BusinessRuleSet)
                .where(
                    BusinessRuleSet.code == code,
                    BusinessRuleSet.status == STATUS_PUBLISHED,
                )
                .order_by(BusinessRuleSet.version.desc())
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError(
                f"没有已发布的规则集：{code}", details={"code": code}
            )
        return row

    # -- 求值 / 试算 ---------------------------------------------------------

    async def loadTable(
        self,
        session: AsyncSession,
        *,
        code: str,
        version: int | None = None,
    ) -> RuleTable:
        """载入决策表（指定版本 ⇒ 从库读；未指定 ⇒ 取当前生效版本）。"""
        if version is not None:
            row = await self.getVersion(session, code=code, version=version)
        else:
            row = await self._currentPublished(session, code=code)
        table, report = parseTable(
            row.definition,
            version=int(row.version),
            effectiveFrom=row.effective_from,
            effectiveTo=row.effective_to,
        )
        if table is None or report.hasBlocking:
            raise ValidationError(
                "规则集定义不合法", details=report.toDict()
            )
        return table

    async def evaluateFacts(
        self,
        session: AsyncSession,
        *,
        code: str,
        version: int | None,
        facts: Sequence[Mapping[str, Any]],
    ) -> list[RuleEvaluation]:
        """对一批事实求值。"""
        table = await self.loadTable(session, code=code, version=version)
        return [evaluate(table, item) for item in facts]

    async def trial(
        self,
        session: AsyncSession,
        *,
        code: str,
        version: int | None,
        snapshot: Mapping[str, Any],
        actor: str,
        compareVersion: int | None = None,
    ) -> dict[str, Any]:
        """**试算 / 历史回放**：对给定快照求值，并可与另一版本对比。

        ⚠️ **无业务副作用**：只读规则集 + 只写 ``business_rule_trial_run``。
        """
        factList = _snapshotFacts(snapshot)
        table = await self.loadTable(session, code=code, version=version)
        evaluations = [evaluate(table, item) for item in factList]
        diff: dict[str, Any] | None = None
        if compareVersion is not None:
            other = await self.loadTable(session, code=code, version=compareVersion)
            otherEvaluations = [evaluate(other, item) for item in factList]
            diff = _conclusionDiff(evaluations, otherEvaluations)
        result = {
            "ruleCode": code,
            "ruleVersion": table.version,
            "snapshotDigest": digestOf(snapshot),
            "results": [item.toDict() for item in evaluations],
            "diff": diff,
        }
        run = BusinessRuleTrialRun(
            run_id=uuid.uuid4().hex,
            rule_code=code,
            rule_version=int(table.version),
            snapshot_digest=result["snapshotDigest"],
            result=result,
            created_by=actor,
        )
        session.add(run)
        await session.commit()
        logger.info(
            "event=BUSINESS_RULE_TRIAL run_id=%s code=%s version=%s facts=%d",
            run.run_id,
            code,
            table.version,
            len(factList),
        )
        return result

    async def versionDiff(
        self, session: AsyncSession, *, code: str, fromVersion: int, toVersion: int
    ) -> dict[str, Any]:
        """两个版本的**结构差异**。"""
        left = await self.loadTable(session, code=code, version=fromVersion)
        right = await self.loadTable(session, code=code, version=toVersion)
        return {
            "code": code,
            "fromVersion": int(fromVersion),
            "toVersion": int(toVersion),
            "table": diffTables(left, right).toDict(),
        }


def _iso(value: date | None) -> str | None:
    """日期 → ISO 字符串（审计载荷必须**纯 JSON**，``json.dumps`` 不认 date）。"""
    return value.isoformat() if value is not None else None


def _rowPayload(row: BusinessRuleSet) -> dict[str, Any]:
    """规则的**纯 JSON** 快照（审计载荷；日期一律转 ISO 字符串）。"""
    return {
        "approvedBy": row.approved_by,
        "code": row.code,
        "definition": row.definition,
        "digest": row.digest,
        "domain": row.domain,
        "effectiveFrom": _iso(row.effective_from),
        "effectiveTo": _iso(row.effective_to),
        "name": row.name,
        "status": row.status,
        "version": int(row.version),
    }


def _snapshotFacts(snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
    """从快照取出事实列表（``facts`` 数组，每项 ``{"factId","fields"}``）。"""
    raw = snapshot.get("facts") or []
    facts: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        fields = item.get("fields")
        if not isinstance(fields, Mapping):
            fields = {
                key: value
                for key, value in item.items()
                if key != "factId"
            }
        facts.append(dict(fields))
    return facts


def _conclusionDiff(
    current: Sequence[RuleEvaluation], other: Sequence[RuleEvaluation]
) -> dict[str, Any]:
    """两个版本的**逐事实结论差异**。"""
    changed: list[dict[str, Any]] = []
    for left, right in zip(current, other, strict=True):
        if left.conclusion == right.conclusion:
            continue
        changed.append(
            {
                "from": right.conclusion,
                "fromRowId": right.hit.rowId if right.hit else None,
                "to": left.conclusion,
                "toRowId": left.hit.rowId if left.hit else None,
            }
        )
    return {"changed": changed, "changedCount": len(changed)}


#: 进程级单例。
business_rule_service = BusinessRuleService()
