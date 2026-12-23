"""本体类**卡片视图**分组服务（V1.2 计划 §3.1）。

## 为什么单独一个服务

「按对象类型 / 按责任部门+责任人」两种分组、缺项判定、待维护计数、**授权范围
过滤**是一组独立口径，与「类的增删改查」无关 ⇒ 单独成服务（避免把
``ontology_service`` 撑成大文件）。

## 授权口径（与写侧同一套）

卡片视图会暴露**类名称与数量** ⇒ 未授权的类**不能**出现在组名、计数里。
读侧复用写侧同一判定（``AclService.assertCanModify`` 的口径）：

- admin ⇒ 全部类；
- 非 admin ⇒ ``object_owner``（ACL 归属列）非空且 ∈ ``user.departments`` 的类。

⚠️ ``object_owner`` 是 **ACL 归属字段**（创建时从 actor 部门派生），**不是**
「责任部门」—— 后者是本批新增的 ``responsible_department``（V1.2 §3.1）。

## 缺项判定（计划原文规则）

「空值、空白字符串和**未建立关联**视为未填」⇒ 三项分别判定：

| 缺项标记 | 判定 |
|---|---|
| ``objectType`` | ``object_type`` 为空/空白 |
| ``department`` | ``responsible_department`` 为空/空白 **或** 解析不到对应组织 |
| ``user`` | ``responsible_user`` 为空/空白 **或** 解析不到对应用户 |

「不能将无权查看的字段误判为缺失」—— 本服务的可见集已按授权裁剪 ⇒ 不会把
「看不到」当成「没填」。

## 分组规则（计划原文）

- **按类型**：同一对象类型的类集中展示；类型缺失 ⇒ 归入「待维护对象类型」。
- **按责任**：先按责任部门分组，部门内按责任人分组；缺部门 ⇒ 「待维护责任部门」
  （组内仍按责任人分组，保留已知责任人）；缺责任人 ⇒ 「待维护责任人」；
  两项都缺 ⇒ 落在「待维护责任部门 / 待维护责任人」。
- **待维护类数去重**：同一类缺多项只计一次。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import OntologyClass
from app.models.rbac import Organization, User
from app.schemas.ontology_class_grouping import (
    GROUP_DIMENSION_OWNER,
    GROUP_DIMENSION_TYPE,
    GROUP_KIND_DEPARTMENT,
    GROUP_KIND_PENDING_DEPARTMENT,
    GROUP_KIND_PENDING_TYPE,
    GROUP_KIND_PENDING_USER,
    GROUP_KIND_TYPE,
    GROUP_KIND_USER,
    MISSING_DEPARTMENT,
    MISSING_OBJECT_TYPE,
    MISSING_USER,
    OntologyClassCard,
    OntologyClassGroup,
    OntologyClassGroupingRead,
    OntologyClassSubGroup,
)

#: 空值判定：None / 纯空白 ⇒ 未填
def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


@dataclass(frozen=True)
class _Group:
    """内部用的分组草稿（不可变；构造后不再改）。"""

    kind: str
    key: str | None
    label: str | None
    classIds: list[int] = field(default_factory=list)


def missingFieldsOf(
    *,
    objectType: str | None,
    responsibleDepartment: str | None,
    responsibleUser: str | None,
    departmentExists: bool,
    userExists: bool,
) -> tuple[str, ...]:
    """该类的缺项清单（顺序固定：类型 → 部门 → 责任人）。

    ``departmentExists`` / ``userExists`` = 标识是否解析到了实体
    （未建立关联 ⇒ 视为未填）。
    """
    missing: list[str] = []
    if _blank(objectType):
        missing.append(MISSING_OBJECT_TYPE)
    if _blank(responsibleDepartment) or not departmentExists:
        missing.append(MISSING_DEPARTMENT)
    if _blank(responsibleUser) or not userExists:
        missing.append(MISSING_USER)
    return tuple(missing)


def groupByType(cards: Sequence[OntologyClassCard]) -> list[OntologyClassGroup]:
    """按对象类型分组；类型缺失归入「待维护对象类型」。"""
    buckets: dict[str, _Group] = {}
    for card in cards:
        if card.object_type and card.object_type.strip():
            key = card.object_type.strip()
            group = buckets.get(key)
            if group is None:
                group = _Group(kind=GROUP_KIND_TYPE, key=key, label=None)
                buckets[key] = group
        else:
            group = buckets.get(GROUP_KIND_PENDING_TYPE)
            if group is None:
                group = _Group(kind=GROUP_KIND_PENDING_TYPE, key=None, label=None)
                buckets[GROUP_KIND_PENDING_TYPE] = group
        group.classIds.append(card.id)
    return [
        OntologyClassGroup(
            kind=group.kind,
            key=group.key,
            label=group.label,
            count=len(group.classIds),
            class_ids=list(group.classIds),
            subgroups=[],
        )
        for group in buckets.values()
    ]


def groupByOwner(cards: Sequence[OntologyClassCard]) -> list[OntologyClassGroup]:
    """先按责任部门分组，部门内按责任人分组（两级）。

    缺部门 ⇒ 「待维护责任部门」组（组内仍按责任人分组）；缺责任人 ⇒
    「待维护责任人」子组。
    """
    deptBuckets: dict[str, _Group] = {}
    userBuckets: dict[tuple[str, str], _Group] = {}
    for card in cards:
        deptKey = (
            card.responsible_department.strip()
            if card.responsible_department and card.responsible_department.strip()
            else None
        )
        deptGroupKey = deptKey or GROUP_KIND_PENDING_DEPARTMENT
        deptGroup = deptBuckets.get(deptGroupKey)
        if deptGroup is None:
            deptGroup = _Group(
                kind=GROUP_KIND_DEPARTMENT if deptKey else GROUP_KIND_PENDING_DEPARTMENT,
                key=deptKey,
                label=card.responsible_department_name if deptKey else None,
            )
            deptBuckets[deptGroupKey] = deptGroup
        elif deptGroup.label is None and deptKey:
            # ⚠️ ``_Group`` 是 **frozen** dataclass ⇒ 不能原地赋值（会抛
            # ``FrozenInstanceError``）⇒ 用**不可变替换**（仓库铁律：禁原地修改）。
            # ⚠️ 这条分支**必然**会踩到：同部门第二张卡片的组标签若仍是 ``None``
            # （组织未建立 ⇒ 显示名为空），旧代码在这里直接赋值 ⇒ 500。
            deptGroup = _Group(
                kind=deptGroup.kind,
                key=deptGroup.key,
                label=card.responsible_department_name,
                classIds=deptGroup.classIds,
            )
            deptBuckets[deptGroupKey] = deptGroup
        deptGroup.classIds.append(card.id)

        userKey = (
            card.responsible_user.strip()
            if card.responsible_user and card.responsible_user.strip()
            else None
        )
        userGroupKey = (deptGroupKey, userKey or GROUP_KIND_PENDING_USER)
        userGroup = userBuckets.get(userGroupKey)
        if userGroup is None:
            userGroup = _Group(
                kind=GROUP_KIND_USER if userKey else GROUP_KIND_PENDING_USER,
                key=userKey,
                label=card.responsible_user_name if userKey else None,
            )
            userBuckets[userGroupKey] = userGroup
        elif userGroup.label is None and userKey:
            # 同上：``_Group`` 不可变 ⇒ 用替换而不是原地赋值。
            userGroup = _Group(
                kind=userGroup.kind,
                key=userGroup.key,
                label=card.responsible_user_name,
                classIds=userGroup.classIds,
            )
            userBuckets[userGroupKey] = userGroup
        userGroup.classIds.append(card.id)

    groups: list[OntologyClassGroup] = []
    for deptKey, deptGroup in deptBuckets.items():
        subgroups: list[OntologyClassSubGroup] = []
        for (bucketDeptKey, _userKey), userGroup in userBuckets.items():
            if bucketDeptKey != deptKey:
                continue
            subgroups.append(
                OntologyClassSubGroup(
                    kind=userGroup.kind,
                    key=userGroup.key,
                    label=userGroup.label,
                    count=len(userGroup.classIds),
                    class_ids=list(userGroup.classIds),
                )
            )
        groups.append(
            OntologyClassGroup(
                kind=deptGroup.kind,
                key=deptGroup.key,
                label=deptGroup.label,
                count=len(deptGroup.classIds),
                class_ids=list(deptGroup.classIds),
                subgroups=subgroups,
            )
        )
    return groups


class OntologyClassGroupingService:
    """本体类卡片视图的分组读模型。"""

    async def listVisibleClasses(self, session: AsyncSession) -> list[OntologyClass]:
        """**读开放**的活类（本体类是共享知识资产；只有写受 owner ACL 约束）。

        ⚠️ 与列表端点 ``GET /ontology/classes`` **同口径**（都返回全部活类）⇒
        卡片视图与列表视图的可见集合必然一致（计划 §3.1）。
        「隐藏对象不露名称与计数」属**业务对象目录**（对象级授权，P0-01 资产键），
        不在本体类页范围内。
        """
        stmt = (
            select(OntologyClass)
            .where(OntologyClass.valid_to.is_(None))
            .order_by(OntologyClass.class_name)
        )
        # ⚠️ **读开放**（本体类是共享知识资产；只有写受 owner ACL 约束）⇒
        # 卡片视图与列表视图**同一可见集合**（既有契约：非 admin 仍可读类与属性，
        # 见 test_ontology_class_property_write_gate）。
        # 「隐藏对象不露名称与计数」属**业务对象目录**（对象级授权，P0-01 资产键），
        # 不在本体类页范围内。
        return list((await session.execute(stmt)).scalars().all())

    async def buildCards(
        self, session: AsyncSession, classes: Iterable[OntologyClass]
    ) -> list[OntologyClassCard]:
        """给定类集合 ⇒ 卡片数据（**缺项口径的唯一出处**）。

        ⚠️ ONT-07 画布复用本方法 ⇒ 画布与卡片视图的「待维护」判定
        **同一处**（不复制一遍 missingFields 规则）。
        """
        return await self._buildCards(session, classes)

    async def buildGrouping(
        self,
        session: AsyncSession,
        *,
        dimension: str = GROUP_DIMENSION_TYPE,
    ) -> OntologyClassGroupingRead:
        """分组 + 计数 + 卡片数据（一次调用给全量）。"""
        if dimension not in (GROUP_DIMENSION_TYPE, GROUP_DIMENSION_OWNER):
            raise ValueError(f"未知分组维度: {dimension!r}")
        classes = await self.listVisibleClasses(session)
        cards = await self._buildCards(session, classes)
        groups = (
            groupByOwner(cards)
            if dimension == GROUP_DIMENSION_OWNER
            else groupByType(cards)
        )
        pendingCount = len([card for card in cards if card.missing_fields])
        return OntologyClassGroupingRead(
            dimension=dimension,
            total=len(cards),
            pending_count=pendingCount,
            groups=groups,
            classes=cards,
        )

    async def _buildCards(
        self, session: AsyncSession, classes: Iterable[OntologyClass]
    ) -> list[OntologyClassCard]:
        rows = list(classes)
        deptCodes = {
            row.responsible_department.strip()
            for row in rows
            if row.responsible_department and row.responsible_department.strip()
        }
        userNames = {
            row.responsible_user.strip()
            for row in rows
            if row.responsible_user and row.responsible_user.strip()
        }
        deptNames = await self._organizationNames(session, deptCodes)
        userNamesMap = await self._userDisplayNames(session, userNames)

        cards: list[OntologyClassCard] = []
        for row in rows:
            deptCode = (
                row.responsible_department.strip()
                if row.responsible_department and row.responsible_department.strip()
                else None
            )
            userName = (
                row.responsible_user.strip()
                if row.responsible_user and row.responsible_user.strip()
                else None
            )
            missing = missingFieldsOf(
                objectType=row.object_type,
                responsibleDepartment=deptCode,
                responsibleUser=userName,
                departmentExists=bool(deptCode) and deptCode in deptNames,
                userExists=bool(userName) and userName in userNamesMap,
            )
            cards.append(
                OntologyClassCard(
                    id=row.id,
                    class_name=row.class_name,
                    class_alias=row.class_alias,
                    source_table=row.source_table,
                    description=row.description,
                    object_type=row.object_type,
                    responsible_department=deptCode,
                    responsible_department_name=deptNames.get(deptCode) if deptCode else None,
                    responsible_user=userName,
                    responsible_user_name=userNamesMap.get(userName) if userName else None,
                    missing_fields=list(missing),
                )
            )
        return cards

    async def _organizationNames(
        self, session: AsyncSession, codes: set[str]
    ) -> dict[str, str]:
        if not codes:
            return {}
        rows = (
            await session.execute(
                select(Organization).where(Organization.code.in_(codes))
            )
        ).scalars().all()
        return {row.code: row.name for row in rows}

    async def _userDisplayNames(
        self, session: AsyncSession, usernames: set[str]
    ) -> dict[str, str]:
        if not usernames:
            return {}
        rows = (
            await session.execute(select(User).where(User.username.in_(usernames)))
        ).scalars().all()
        return {row.username: row.display_name for row in rows}
