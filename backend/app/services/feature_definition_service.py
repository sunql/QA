"""AI 特征定义服务（Phase 4.3 + Phase 4.5 治理加固）。

Phase 4.3：feature_definition 表 CRUD + 特征值列表查询。
Phase 4.5：接入 AuditService（通用审计）+ HistoryService（历史快照）。

owner-based ACL：owner 由 actor.departments[0] 派生，update/delete 走
AclService.assertCanModify；create 不接受 client body 声明 owner（DTO 无 owner 字段）。

calculation_logic 只读校验：创建/更新时经 _assert_read_only（SqlSafetyError → 400），
计算时 execute_read_only 二次校验，双重护栏防 SQL 注入。

feat-audit-outbox：审计走 outbox（与 KpiCatalogService 同模式）。
- create/update/deleteFeature 只入队 audit_outbox（同事务）；
  audit_log / feature_definition_history 由独立 worker 进程消费写入
  （审计失败不回滚业务）
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.models import DataSource, FeatureDefinition, FeatureRule, FeatureValue
from app.domain.schemas import FeatureDefinitionCreate, FeatureDefinitionUpdate
from app.infrastructure.business_db_pool import _assert_read_only
from app.services.acl_service import AclService
from app.services.outbox_service import OutboxService
from app.services.messages_zh import (
    MSG_FEATURE_DATASOURCE_NOT_FOUND,
    MSG_FEATURE_DUPLICATE_NAME,
    MSG_FEATURE_NOT_FOUND,
)

# update 中不允许置 NULL 的列（None 语义为「不动」）；可空列允许置 None 清除。
_NON_NULL_UPDATE_FIELDS = frozenset(
    {
        "feature_name",
        "entity_type",
        "calculation_logic",
        "refresh_frequency",
        "version",
        "status",
        "is_enabled",
        "datasource_id",
    }
)


def _duplicateError(name: str) -> ConflictError:
    """唯一冲突错误：查重命中与并发 commit 失败共用同一消息。"""
    return ConflictError(MSG_FEATURE_DUPLICATE_NAME.format(name=name))


class FeatureDefinitionService:
    """AI 特征定义 CRUD + 特征值列表查询（含 audit + history，Phase 4.5）。"""

    def __init__(
        self,
        acl: AclService | None = None,
        outbox: OutboxService | None = None,
    ) -> None:
        self._acl = acl or AclService()
        self._outbox = outbox or OutboxService()

    async def listFeatures(self, session: AsyncSession) -> list[FeatureDefinition]:
        """按 feature_name 升序列出全部特征定义。"""
        stmt = select(FeatureDefinition).order_by(FeatureDefinition.feature_name)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def getFeature(self, session: AsyncSession, id: int) -> FeatureDefinition:
        """按 id 取特征定义；不存在抛 NotFoundError。"""
        entity = await session.get(FeatureDefinition, id)
        if entity is None:
            raise NotFoundError(MSG_FEATURE_NOT_FOUND.format(id=id))
        return entity

    async def createFeature(
        self,
        session: AsyncSession,
        dto: FeatureDefinitionCreate,
        actor: CurrentUser,
    ) -> FeatureDefinition:
        """创建特征定义。

        - calculation_logic 先过 _assert_read_only（写操作 → SqlSafetyError 400）
        - datasource_id 存在性校验（不存在 → ValidationError 422）
        - feature_name 查重（重复 → ConflictError 409，DB 唯一索引兜底 race）
        - owner = actor.departments[0]（为空则 None → 仅 admin 可改）
        Phase 4.5：audit.record(CREATE) + history.snapshotFeature(revision=0)
        """
        _assert_read_only(dto.calculation_logic)
        await self._assertDatasourceExists(session, dto.datasource_id)

        existing = await session.execute(
            select(FeatureDefinition).where(
                FeatureDefinition.feature_name == dto.feature_name
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise _duplicateError(dto.feature_name)

        derivedOwner = actor.departments[0] if actor.departments else None
        entity = FeatureDefinition(
            feature_name=dto.feature_name,
            feature_alias=dto.feature_alias,
            feature_definition=dto.feature_definition,
            entity_type=dto.entity_type,
            calculation_logic=dto.calculation_logic,
            window_size=dto.window_size,
            refresh_frequency=dto.refresh_frequency,
            unit=dto.unit,
            version=dto.version or "v1.0",
            status=dto.status,
            is_enabled=dto.is_enabled,
            datasource_id=dto.datasource_id,
            created_by=actor.userId,
            owner=derivedOwner,
        )
        session.add(entity)
        await session.flush()  # 获取 id，audit/history 需要

        # feat-audit-outbox：入队（同一事务，flush 后写入），worker 消费写 audit/history
        await self._outbox.enqueue(
            session,
            event_type="feature_created",
            entity_type="feature_definition",
            entity_id=entity.id,
            actor=actor.userId,
            actor_departments=actor.departments,
            payload={"after": _entityToDict(entity)},
        )

        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise _duplicateError(dto.feature_name) from exc
        await session.refresh(entity)
        return entity

    async def updateFeature(
        self,
        session: AsyncSession,
        id: int,
        dto: FeatureDefinitionUpdate,
        actor: CurrentUser,
    ) -> FeatureDefinition:
        """局部更新特征定义；非空列 None 视为不动，可空列 None 清空。

        先 ACL 检查（owner 不匹配 + 非 admin → PermissionDeniedError），再校验
        calculation_logic 只读 / datasource 存在性，最后 apply + audit + history + commit。
        Phase 4.5：audit.record(UPDATE, before+after) + history.snapshotFeature
        """
        entity = await self.getFeature(session, id)
        self._acl.assertCanModify(
            actor,
            entity_owner=entity.owner,
            entity_label="FEATURE",
            entity_code=str(entity.id),
        )
        before = _entityToDict(entity)
        changes = dto.model_dump(exclude_unset=True, by_alias=False)
        if changes.get("calculation_logic") is not None:
            _assert_read_only(changes["calculation_logic"])
        if changes.get("datasource_id") is not None:
            await self._assertDatasourceExists(session, changes["datasource_id"])
        for field, value in changes.items():
            if value is None and field in _NON_NULL_UPDATE_FIELDS:
                continue
            setattr(entity, field, value)

        # feat-audit-outbox：入队（commit 前），worker 消费写 audit/history
        await self._outbox.enqueue(
            session,
            event_type="feature_updated",
            entity_type="feature_definition",
            entity_id=entity.id,
            actor=actor.userId,
            actor_departments=actor.departments,
            payload={"before": before, "after": _entityToDict(entity)},
        )

        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise _duplicateError(str(changes.get("feature_name", entity.feature_name))) from exc
        await session.refresh(entity)
        return entity

    async def deleteFeature(
        self,
        session: AsyncSession,
        id: int,
        actor: CurrentUser,
    ) -> None:
        """删除特征定义（级联删 feature_value，ondelete CASCADE）。

        先 ACL 检查（owner 不匹配 + 非 admin → 403）。
        Phase 4.5：audit.record(DELETE, before)。不写 history（删了就删了，同 KPI 模式）。
        """
        entity = await self.getFeature(session, id)
        self._acl.assertCanModify(
            actor,
            entity_owner=entity.owner,
            entity_label="FEATURE",
            entity_code=str(entity.id),
        )
        before = _entityToDict(entity)
        # feat-audit-outbox：入队先于 session.delete（保持 entity 属性可访问）
        await self._outbox.enqueue(
            session,
            event_type="feature_deleted",
            entity_type="feature_definition",
            entity_id=id,
            actor=actor.userId,
            actor_departments=actor.departments,
            payload={"before": before},
        )
        await session.delete(entity)
        await session.commit()

    async def listValues(
        self,
        session: AsyncSession,
        feature_id: int,
        *,
        limit: int = 200,
        offset: int = 0,
    ) -> list[FeatureValue]:
        """列出某特征的特征值（先校验特征存在），按 entity_key + valid_at 倒序分页。"""
        await self.getFeature(session, feature_id)
        stmt = (
            select(FeatureValue)
            .where(FeatureValue.feature_id == feature_id)
            .order_by(FeatureValue.entity_key, FeatureValue.valid_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def listRuleReferences(self, session: AsyncSession, id: int) -> list[dict]:
        """列出引用某特征的**全部** FeatureRule（含禁用，附 enabled/version）。

        FIX-02 V17 / B04.05（删除/改名前影响清单）：
        FeatureRule.feature_name 是字符串引用（无 DB 外键）—— 删除或改名
        FeatureDefinition 会让引用它的规则变成「悬空 feature_name」（永不命中，
        无报错）。V17 引用删除策略属业务确认事项（00_总控 §4）：本方法只提供
        **只读影响清单**，不阻止、不级联 —— 未获业务批准前删除行为保持现状。
        消费方：scripts/feature_rule_impact.py（feature-impact.csv → D07）。
        """
        entity = await self.getFeature(session, id)
        rows = (
            await session.execute(
                select(FeatureRule)
                .where(FeatureRule.feature_name == entity.feature_name)
                .order_by(FeatureRule.code)
            )
        ).scalars().all()
        return [
            {
                "feature_id": entity.id,
                "feature_name": entity.feature_name,
                "rule_id": r.id,
                "rule_code": r.code,
                "rule_enabled": bool(r.enabled),
                "rule_version": int(r.version or 0),
            }
            for r in rows
        ]

    async def _assertDatasourceExists(
        self, session: AsyncSession, datasource_id: int
    ) -> None:
        """校验 datasource_id 存在；不存在抛 ValidationError（→ 422）。"""
        ds = await session.get(DataSource, datasource_id)
        if ds is None:
            raise ValidationError(
                MSG_FEATURE_DATASOURCE_NOT_FOUND.format(id=datasource_id)
            )


# ---------------------------------------------------------------------------
# Dict 构造工具（JSON 序列化安全，用于 audit_log JSONB 列）
# ---------------------------------------------------------------------------

def _entityToDict(entity: FeatureDefinition) -> dict[str, Any]:
    """FeatureDefinition 实体 → JSON 可序列化 dict（用于 audit_log JSONB 列）。

    datetime → ISO 字符串；Decimal → float；其余原样保留。
    PG JSONB 写入要求 Python json 编码成功；datetime/Decimal 原样放入会抛
    `Object of type datetime is not JSON serializable`。
    """
    out: dict[str, Any] = {}
    for col in entity.__table__.columns.keys():
        v = getattr(entity, col)
        if isinstance(v, datetime):
            out[col] = v.isoformat()
        elif isinstance(v, Decimal):
            out[col] = float(v)
        else:
            out[col] = v
    return out
