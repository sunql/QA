"""业务对象注册表 CRUD service（Phase 4.4；feat-data-domain-layer 增域绑定）.

SSOT = business_object 表；Neo4j label 与 ontology_class.class_name 对齐。
守卫：
  - create / update: graph_label 必须 = header_class.class_name（或两者皆 NULL）
  - create / update: 附域 ≠ 主域；域存在性与 enabled 由 DTO 层
    DataDomainCodeType 经 dataDomainRegistry 校验
  - delete: 三表引用检查 (entity_mapping / feature_definition / document_entity_relation)
"""
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete as sa_delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import (
    BusinessObjectGraphLabelMismatchError,
    ConflictError,
    NotFoundError,
)
from app.domain.models import (
    BusinessObject,
    BusinessObjectDomain,
    DocumentEntityRelation,
    EntityMapping,
    FeatureDefinition,
    OntologyClass,
)
from app.domain.schemas import (
    BusinessObjectCreate,
    BusinessObjectRead,
    BusinessObjectUpdate,
)
from app.services.business_object_registry import businessObjectRegistry
from app.services.business_object_publish import PublishInfo, resolvePublishInfos
from app.services.business_object_responsibility import (
    ResponsibilityInfo,
    businessObjectResponsibilityResolver,
)
from app.services.messages_zh import (
    MSG_BUSINESS_OBJECT_CODE_EXISTS,
    MSG_BUSINESS_OBJECT_DOMAIN_NOT_FOUND,
    MSG_BUSINESS_OBJECT_HEADER_CLASS_NOT_FOUND,
    MSG_BUSINESS_OBJECT_HEADER_CLASS_OCCUPIED,
    MSG_BUSINESS_OBJECT_DOMAIN_CONFLICT,
    MSG_BUSINESS_OBJECT_IN_USE,
    MSG_BUSINESS_OBJECT_NOT_FOUND,
)

_REFERENCING_TABLES = (
    ("entity_mapping", EntityMapping),
    ("feature_definition", FeatureDefinition),
    ("document_entity_relation", DocumentEntityRelation),
)


class BusinessObjectService:
    """业务对象 CRUD + 守卫."""

    async def listObjects(self, session: AsyncSession) -> list[BusinessObject]:
        rows = (
            await session.execute(
                select(BusinessObject).order_by(BusinessObject.code)
            )
        ).scalars().all()
        return list(rows)

    async def getObject(
        self, session: AsyncSession, code: str
    ) -> BusinessObject:
        row = await session.get(BusinessObject, code)
        if row is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        return row

    async def _assertGraphLabelMatches(
        self,
        session: AsyncSession,
        code: str,
        header_class_id: int | None,
        graph_label: str | None,
    ) -> None:
        """graph_label 必须 = header_class.class_name; 二者皆 NULL 也合法."""
        if header_class_id is None and graph_label is None:
            return
        if header_class_id is None or graph_label is None:
            raise BusinessObjectGraphLabelMismatchError(code, graph_label or "", "")
        row = (
            await session.execute(
                select(OntologyClass.class_name).where(
                    OntologyClass.id == header_class_id
                )
            )
        ).first()
        if row is None:
            raise ConflictError(
                f"本体类 id={header_class_id} 不存在"
            )
        class_name = str(row[0])
        if class_name != graph_label:
            raise BusinessObjectGraphLabelMismatchError(code, graph_label, class_name)

    async def _translateIntegrityError(
        self,
        session: AsyncSession,
        exc: IntegrityError,
        dto: BusinessObjectCreate,
    ) -> ConflictError:
        """把 IntegrityError 翻译成**真实原因**（不一律说「代码已存在」）。

        迁移 0133 的「规则②」= ``uq_business_object_header_class``（一个本体类只能挂
        一个业务对象）⇒ 新建时选了已被占用的头表类就会撞它。此前统一报「代码已存在」
        ⇒ 用户新建**任意**代码都被告知「已存在」（本次线上反馈的根因）。
        """
        constraint = _integrityConstraintName(exc)
        if constraint == "uq_business_object_header_class":
            owner = (
                await session.execute(
                    select(BusinessObject.code).where(
                        BusinessObject.header_class_id == dto.header_class_id
                    )
                )
            ).scalar_one_or_none()
            return ConflictError(
                MSG_BUSINESS_OBJECT_HEADER_CLASS_OCCUPIED.format(
                    header_class_id=dto.header_class_id,
                    owner_code=owner or "?",
                )
            )
        if constraint == "fk_business_object_primary_domain":
            return ConflictError(
                MSG_BUSINESS_OBJECT_DOMAIN_NOT_FOUND.format(
                    domain=dto.primary_domain_id
                )
            )
        if constraint == "business_object_header_class_id_fkey":
            return ConflictError(
                MSG_BUSINESS_OBJECT_HEADER_CLASS_NOT_FOUND.format(
                    header_class_id=dto.header_class_id
                )
            )
        # 其余（PK 冲突等）⇒ 维持既有文案
        return ConflictError(MSG_BUSINESS_OBJECT_CODE_EXISTS.format(code=dto.code))

    async def createObject(
        self,
        session: AsyncSession,
        dto: BusinessObjectCreate,
        actor: str,
    ) -> BusinessObject:
        # 1) 重复检查
        existing = await session.get(BusinessObject, dto.code)
        if existing is not None:
            raise ConflictError(
                MSG_BUSINESS_OBJECT_CODE_EXISTS.format(code=dto.code)
            )
        # 2) graph_label 一致性
        await self._assertGraphLabelMatches(
            session, dto.code, dto.header_class_id, dto.graph_label
        )
        # 3) 附域 ≠ 主域（域存在性/enabled 已由 DataDomainCodeType 校验）
        self._assertAttachedNotPrimary(
            dto.code, dto.primary_domain_id, dto.attached_domain_ids
        )
        # 4) 构造新 ORM 对象（不可变）
        obj = BusinessObject(
            code=dto.code,
            name=dto.name,
            header_class_id=dto.header_class_id,
            primary_domain_id=dto.primary_domain_id,
            graph_label=dto.graph_label,
            description=dto.description,
            created_by=actor,
        )
        session.add(obj)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise await self._translateIntegrityError(session, exc, dto) from exc
        await session.refresh(obj)
        # 5) 附域落库（主域在列上；与主域互斥已过守卫）
        if dto.attached_domain_ids:
            await self._replaceAttachedDomains(
                session, dto.code, dto.attached_domain_ids
            )
            await session.commit()
        await businessObjectRegistry.reloadOne(session, dto.code)
        return obj

    async def updateObject(
        self,
        session: AsyncSession,
        code: str,
        dto: BusinessObjectUpdate,
    ) -> BusinessObject:
        row = await self.getObject(session, code)
        updates = dto.model_dump(exclude_unset=True)
        new_label = updates.get("graph_label", row.graph_label)
        new_class_id = updates.get("header_class_id", row.header_class_id)
        await self._assertGraphLabelMatches(session, code, new_class_id, new_label)
        new_primary = updates.get("primary_domain_id", row.primary_domain_id)
        if updates.get("attached_domain_ids") is not None:
            self._assertAttachedNotPrimary(
                code, new_primary, updates["attached_domain_ids"]
            )
        elif new_primary != row.primary_domain_id:
            # 主域变更时，存量附域与新主域重复同样违规
            attached = await self._loadAttachedDomainIds(session, code)
            self._assertAttachedNotPrimary(code, new_primary, attached)
        # Construct a new instance instead of mutating the existing row (immutability rule)
        updated = BusinessObject(
            code=row.code,
            name=updates.get("name", row.name),
            header_class_id=new_class_id,
            primary_domain_id=new_primary,
            graph_label=new_label,
            description=updates.get("description", row.description),
            created_by=row.created_by,
        )
        updated = await session.merge(updated)
        await session.commit()
        await session.refresh(updated)
        if updates.get("attached_domain_ids") is not None:
            await self._replaceAttachedDomains(
                session, code, updates["attached_domain_ids"]
            )
            await session.commit()
        await businessObjectRegistry.reloadOne(session, code)
        return updated

    async def _loadAttachedDomainIds(
        self, session: AsyncSession, code: str
    ) -> list[str]:
        rows = (
            await session.execute(
                select(BusinessObjectDomain.domain_id)
                .where(BusinessObjectDomain.bo_code == code)
                .order_by(BusinessObjectDomain.domain_id)
            )
        ).scalars().all()
        return list(rows)

    async def _replaceAttachedDomains(
        self, session: AsyncSession, code: str, domainIds: list[str]
    ) -> None:
        """整组替换附域（去重保序；与主域互斥由调用方守卫）。"""
        await session.execute(
            sa_delete(BusinessObjectDomain).where(
                BusinessObjectDomain.bo_code == code
            )
        )
        seen: set[str] = set()
        for domainId in domainIds:
            if domainId in seen:
                continue
            seen.add(domainId)
            session.add(BusinessObjectDomain(bo_code=code, domain_id=domainId))

    @staticmethod
    def _assertAttachedNotPrimary(
        code: str, primaryDomainId: str, attachedIds: list[str] | None
    ) -> None:
        for domainId in attachedIds or []:
            if domainId == primaryDomainId:
                raise ConflictError(
                    MSG_BUSINESS_OBJECT_DOMAIN_CONFLICT.format(
                        code=code, domain=domainId
                    )
                )

    @staticmethod
    def _toRead(
        row: BusinessObject,
        attachedDomainIds: list[str],
        responsibility: ResponsibilityInfo | None = None,
        publish: PublishInfo | None = None,
    ) -> BusinessObjectRead:
        """ORM 行 + 已装配附域 + 责任归属 + 发布信息 → DTO（纯函数）。"""
        info = responsibility or ResponsibilityInfo()
        publishInfo = publish or PublishInfo()
        return BusinessObjectRead(
            code=row.code,
            name=row.name,
            headerClassId=row.header_class_id,
            primaryDomainId=row.primary_domain_id,
            attachedDomainIds=attachedDomainIds,
            graphLabel=row.graph_label,
            description=row.description,
            createdTime=row.created_time,
            updatedTime=row.updated_time,
            responsibleDepartment=info.department,
            responsibleDepartmentName=info.departmentName,
            responsibleUser=info.user,
            responsibleUserName=info.userName,
            publishStatus=publishInfo.status,
            publishedReleaseId=publishInfo.releaseId,
            publishedReleaseVersion=publishInfo.releaseVersion,
        )

    async def buildRead(
        self, session: AsyncSession, row: BusinessObject
    ) -> BusinessObjectRead:
        """单行 ORM → DTO（get/create/update 用；附域 + 责任 + 发布信息装配）。"""
        responsibility = (
            await businessObjectResponsibilityResolver.resolveAll(session, [row])
        ).get(row.code)
        publish = (await resolvePublishInfos(session, [row])).get(row.code)
        return self._toRead(
            row,
            await self._loadAttachedDomainIds(session, row.code),
            responsibility,
            publish,
        )

    async def listObjectReads(
        self,
        session: AsyncSession,
        *,
        rows: Sequence[BusinessObject] | None = None,
    ) -> list[BusinessObjectRead]:
        """列表批量装配（ONT-01.T05）：对象 1 条查询 + 附域 1 条批量查询。

        旧实现逐行 ``buildRead`` ⇒ N+1（N=对象数）；此处按 code 集合一次性
        取附域再分组 ⇒ 同页 10 / 30 对象的 SQL 数相同（固定 2 条）。

        责任归属（UI-B03）同口径批量装配：头表类 / 组织 / 用户各**至多 1 条**
        ⇒ 整页 SQL 数与对象数无关（不逐条取数）。

        ``rows`` 可由调用方传入（D02 目录授权先过滤可见 code 集再装配），
        避免重复查询 ``business_object``。
        """
        if rows is None:
            rows = await self.listObjects(session)
        if not rows:
            return []
        codes = [r.code for r in rows]
        domainRows = (
            await session.execute(
                select(
                    BusinessObjectDomain.bo_code,
                    BusinessObjectDomain.domain_id,
                )
                .where(BusinessObjectDomain.bo_code.in_(codes))
                .order_by(BusinessObjectDomain.bo_code, BusinessObjectDomain.domain_id)
            )
        ).all()
        attachedByCode: dict[str, list[str]] = {code: [] for code in codes}
        for boCode, domainId in domainRows:
            attachedByCode.setdefault(boCode, []).append(domainId)
        responsibilityByCode = (
            await businessObjectResponsibilityResolver.resolveAll(session, rows)
        )
        publishByCode = await resolvePublishInfos(session, rows)
        return [
            self._toRead(
                r,
                attachedByCode.get(r.code, []),
                responsibilityByCode.get(r.code),
                publishByCode.get(r.code),
            )
            for r in rows
        ]

    async def deleteObject(
        self, session: AsyncSession, code: str
    ) -> None:
        row = await self.getObject(session, code)
        # 引用检查：三个表任一有引用 → 409
        referenced: list[str] = []
        for table_name, model in _REFERENCING_TABLES:
            count = (
                await session.execute(
                    select(func.count())
                    .select_from(model)
                    .where(getattr(model, "entity_type") == code)
                )
            ).scalar()
            if count:
                referenced.append(table_name)
        if referenced:
            raise ConflictError(
                MSG_BUSINESS_OBJECT_IN_USE.format(
                    code=code, tables=", ".join(referenced)
                )
            )
        await session.delete(row)
        await session.commit()
        await businessObjectRegistry.reloadOne(session, code)


def _integrityConstraintName(exc: IntegrityError) -> str | None:
    """从 IntegrityError 里取出触发它的约束名（PG 的 constraint name）。

    asyncpg 的原始异常（UniqueViolationError / ForeignKeyViolationError）带
    ``constraint_name``；SQLAlchemy 的包装层不直接暴露 ⇒ 逐层取。
    """
    seen: list[object] = []
    current: object | None = exc
    for _ in range(5):
        if current is None or current in seen:
            break
        seen.append(current)
        name = getattr(current, "constraint_name", None)
        if name:
            return str(name)
        current = (
            getattr(current, "orig", None)
            or getattr(current, "__cause__", None)
            or getattr(current, "pgcode", None)
            and getattr(current, "args", None)
            and current.args[0]
        ) or None
    # 兜底：从 PG 的报错文本里找约束名
    text = " ".join(str(arg) for arg in getattr(exc, "args", ()) or ())
    marker = 'violates unique constraint "'
    if marker in text:
        return text.split(marker, 1)[1].split('"', 1)[0]
    marker = 'violates foreign key constraint "'
    if marker in text:
        return text.split(marker, 1)[1].split('"', 1)[0]
    return None
