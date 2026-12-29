"""业务对象**责任归属**装配（UI-B03 · V1.3 NAV）。

## 唯一来源

``business_object.header_class_id`` → ``ontology_class`` 的**维护元数据**两列：

| 本模块输出          | 来源列                                   | 语义                        |
|---------------------|------------------------------------------|-----------------------------|
| ``department``      | ``ontology_class.responsible_department`` | 责任部门（``organizations.code``） |
| ``departmentName``  | ``organizations.name``                    | 责任部门显示名              |
| ``user``            | ``ontology_class.responsible_user``       | 责任人（``users.username``）      |
| ``userName``        | ``users.display_name``                    | 责任人显示名                |

「责任归属挂在**头表类**上」与本体类卡片视图（V1.2 §3.1，
``ontology_class_grouping_service``）**同一口径**：业务对象的本体身份就是它的
头表类（``graph_label`` 必须 = 头表类名），责任元数据随类走。

## 三条禁止（与任务书硬要求对应）

1. **不得用 ``ontology_class.object_owner``**：它是 **ACL 归属**（创建时由服务端
   从 ``actor.departments[0]`` 派生，``AclService.assertCanModify`` 用它判定
   「owner ∈ user.departments ⇒ 可改」）。把它当「责任人」= 改一次责任人就是改了权限。
2. **不得推导发布状态**：本模块**不产出**任何发布状态字段。业务对象没有权威的
   对象级发布状态来源（``business_object`` 无状态列；``semantic_release`` 是
   **发布级**状态机，作用域为域/全局，不是对象级）⇒ 详见
   ``docs/nav/evidence/UI-B03.md`` 的 BLOCKED 结论。
3. **不得逐条取数**：整页一次解析 ⇒ SQL 数与对象数**无关**（固定 3 条：
   头表类 / 组织 / 用户）。

## 只取需要的列（不加载 ORM 实体）

``OntologyClass`` 的 ``parent`` / ``children`` / ``properties`` / ``metrics``
关系都是 ``lazy="selectin"`` ⇒ 用 ORM 实体查询会**顺带多发**几条关系查询。
本模块只关心两列 ⇒ 一律用**列查询**（Core select）⇒ 不加载实体、不触发关系加载。

## 空值口径

- 头表类缺失（``header_class_id`` 为 NULL）或类上没有责任元数据 ⇒ 四项皆空。
- 标识解析不到实体（组织/用户被删）⇒ **标识仍原样返回**（库里存的真值），
  **显示名为空** ⇒ 展示层按「未建立关联 = 未填」处理（与本体类卡片视图同口径）。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass
from app.models.rbac import Organization, User


@dataclass(frozen=True, slots=True)
class ResponsibilityInfo:
    """单个业务对象的责任归属（不可变快照）。

    标识（``department`` / ``user``）与显示名（``*Name``）分开返回：
    标识供机器用（分组、去重），显示名供界面直显。
    """

    department: str | None = None
    departmentName: str | None = None
    user: str | None = None
    userName: str | None = None

    @property
    def isEmpty(self) -> bool:
        return (
            self.department is None
            and self.departmentName is None
            and self.user is None
            and self.userName is None
        )


@dataclass(frozen=True, slots=True)
class _ClassResponsibility:
    """头表类上的责任元数据（只两列，不加载 ORM 实体）。"""

    department: str | None = None
    user: str | None = None


def _blank(value: str | None) -> bool:
    """None / 纯空白 ⇒ 未填。"""
    return value is None or not value.strip()


def _trimmed(value: str | None) -> str | None:
    if _blank(value):
        return None
    return str(value).strip()


class BusinessObjectResponsibilityResolver:
    """批量解析业务对象的责任归属（一次调用给全页）。"""

    async def resolveAll(
        self, session: AsyncSession, rows: Sequence[BusinessObject]
    ) -> dict[str, ResponsibilityInfo]:
        """给定业务对象集合 ⇒ ``{code: ResponsibilityInfo}``。

        固定最多 3 条 SQL（头表类 / 组织 / 用户），与对象数无关；
        没有可解析的输入时**一条 SQL 都不发**。
        """
        if not rows:
            return {}
        headerIds = {
            row.header_class_id for row in rows if row.header_class_id is not None
        }
        classById = await self._headerResponsibilities(session, headerIds)
        deptCodes, userNames = _responsibleKeys(classById)
        deptNames = await self._organizationNames(session, deptCodes)
        userNamesMap = await self._userDisplayNames(session, userNames)
        return {
            row.code: _infoFor(row, classById, deptNames, userNamesMap)
            for row in rows
        }

    @staticmethod
    async def _headerResponsibilities(
        session: AsyncSession, headerIds: set[int]
    ) -> dict[int, _ClassResponsibility]:
        """头表类的责任元数据（列查询 ⇒ 不加载 ORM 实体与 selectin 关系）。"""
        if not headerIds:
            return {}
        rows = (
            await session.execute(
                select(
                    OntologyClass.id,
                    OntologyClass.responsible_department,
                    OntologyClass.responsible_user,
                ).where(OntologyClass.id.in_(headerIds))
            )
        ).all()
        return {
            rowId: _ClassResponsibility(
                department=_trimmed(department), user=_trimmed(user)
            )
            for rowId, department, user in rows
        }

    @staticmethod
    async def _organizationNames(
        session: AsyncSession, codes: set[str]
    ) -> dict[str, str]:
        if not codes:
            return {}
        rows = (
            await session.execute(
                select(Organization.code, Organization.name).where(
                    Organization.code.in_(codes)
                )
            )
        ).all()
        return {code: name for code, name in rows}

    @staticmethod
    async def _userDisplayNames(
        session: AsyncSession, usernames: set[str]
    ) -> dict[str, str]:
        if not usernames:
            return {}
        rows = (
            await session.execute(
                select(User.username, User.display_name).where(
                    User.username.in_(usernames)
                )
            )
        ).all()
        return {username: displayName for username, displayName in rows}


def _responsibleKeys(
    classById: dict[int, _ClassResponsibility],
) -> tuple[set[str], set[str]]:
    deptCodes: set[str] = set()
    userNames: set[str] = set()
    for info in classById.values():
        department = _trimmed(info.department)
        if department is not None:
            deptCodes.add(department)
        user = _trimmed(info.user)
        if user is not None:
            userNames.add(user)
    return deptCodes, userNames


def _infoFor(
    row: BusinessObject,
    classById: dict[int, _ClassResponsibility],
    deptNames: dict[str, str],
    userNames: dict[str, str],
) -> ResponsibilityInfo:
    """纯函数：行 + 已解析的映射 ⇒ 责任归属快照。"""
    header = (
        classById.get(row.header_class_id)
        if row.header_class_id is not None
        else None
    )
    if header is None:
        return ResponsibilityInfo()
    department = _trimmed(header.department)
    user = _trimmed(header.user)
    return ResponsibilityInfo(
        department=department,
        departmentName=(
            deptNames.get(department) if department is not None else None
        ),
        user=user,
        userName=userNames.get(user) if user is not None else None,
    )


#: 模块级单例（无状态；便于复用与测试替换）
businessObjectResponsibilityResolver = BusinessObjectResponsibilityResolver()
