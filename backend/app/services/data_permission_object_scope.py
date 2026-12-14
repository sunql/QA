"""业务对象目录 → 数据资产授权映射（P0-01 T03 契约；ONT-01 消费）。

## 口径（冻结于 ``p0-01-scope-v1``，见
``Harness/changes/2026-12-15-p0-01-batch1/scope-fixtures.json``）

- **对象授权 = 对象头类源表对应资产键的授权**：``BusinessObject.header_class_id``
  → ``OntologyClass.source_table`` → 结构化资产键（完整键：数据源/库/owner/类型/名）。
  授权集以**完整资产键**逐字匹配（不按裸表名兜底，避免同名异 owner 误放）。
- **未绑类的维护权限与可查询权限分开**：
  - 对象无头类（``header_class_id IS NULL``）或头类未绑源表 ⇒ **不可查询**
    （无数据资产可对应），但具备维护权限的主体可在目录中看到并维护它
    （``maintenanceOnly``）；没有维护权限的主体看不到。
- **附属域不自动授权**：``attachedDomainIds`` / 主域只表归属，不产生任何资产
  或域级查询授权；不能因为挂在某域下就扩大可见范围。
- 结果按 ``code`` 稳定排序；目录分页/去重/计数必须在本次过滤之后进行。

本模块是纯函数（零 DB 依赖），供 ONT-01 目录接口与 P0-01 契约测试共用。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class DirectoryObject:
    """目录对象的最小输入（主附域仅用于展示/归属，不参与授权）。"""

    code: str
    headerClassId: int | None = None
    primaryDomainId: str = ""
    attachedDomainIds: tuple[str, ...] = ()


@dataclass(frozen=True)
class ObjectScopeResult:
    """目录可见范围判定结果（全部按 code 升序）。"""

    visibleCodes: tuple[str, ...]
    queryableCodes: tuple[str, ...]
    maintenanceCodes: tuple[str, ...]


def deriveObjectScope(
    objects: Sequence[DirectoryObject],
    *,
    objectAssetKeys: Mapping[str, frozenset[str]],
    grantedAssetKeys: frozenset[str],
    fullAccess: bool,
    canMaintain: bool,
) -> ObjectScopeResult:
    """按有效资产授权计算目录对象的可见/可查询/可维护集合。

    Args:
        objects: 目录对象列表。
        objectAssetKeys: 对象 code → 其头类源表对应的**完整资产键**集合。
            未绑类对象映射为空集合（不可查询）。
        grantedAssetKeys: 当前主体在该数据源上的有效完整资产键集合。
        fullAccess: 是否全表授权（admin 旁路或全表授权行）。
        canMaintain: 当前主体是否具备对象维护权限（未绑类对象可维护的前提）。
    """
    queryable: list[str] = []
    maintenance: list[str] = []
    visible: list[str] = []
    for obj in sorted(objects, key=lambda item: item.code):
        required = frozenset(objectAssetKeys.get(obj.code, frozenset()))
        isQueryable = bool(required) and (
            fullAccess or required.issubset(grantedAssetKeys)
        )
        if isQueryable:
            queryable.append(obj.code)
        if canMaintain:
            maintenance.append(obj.code)
        if isQueryable or canMaintain:
            visible.append(obj.code)
    return ObjectScopeResult(
        visibleCodes=tuple(visible),
        queryableCodes=tuple(queryable),
        maintenanceCodes=tuple(maintenance),
    )
