"""P0-01 T03 契约夹具（scope-fixtures.json）与对象授权映射单测。

纯函数 + 静态夹具（无 IO），验证：
- 全权 6 / 两对象 2 / 无权 0；
- 附属域不自动授权（两对象账号即便与 QUALITY 域重合也看不到 SUPPLIER）；
- 未绑类对象（NCR）与可查询权限分开：仅维护可见、不可查询。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.services.data_permission_object_scope import (
    DirectoryObject,
    deriveObjectScope,
)

_FIXTURE = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-15-p0-01-batch1"
    / "scope-fixtures.json"
)


def _loadFixture() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _objects(fixture: dict) -> list[DirectoryObject]:
    return [
        DirectoryObject(
            code=item["code"],
            headerClassId=None if item["headerClass"] is None else idx,
            primaryDomainId=item["primaryDomainId"],
            attachedDomainIds=tuple(item.get("attachedDomainIds", [])),
        )
        for idx, item in enumerate(fixture["objects"], start=1)
    ]


def _assetKeys(fixture: dict) -> dict[str, frozenset[str]]:
    return {
        item["code"]: frozenset(item.get("assetKeys", []))
        for item in fixture["objects"]
    }


def test_scope_fixtures_three_roles() -> None:
    fixture = _loadFixture()
    objects = _objects(fixture)
    assetKeys = _assetKeys(fixture)

    for name, scope in fixture["scopes"].items():
        result = deriveObjectScope(
            objects,
            objectAssetKeys=assetKeys,
            grantedAssetKeys=frozenset(scope["grantedAssetKeys"]),
            fullAccess=scope["fullAccess"],
            canMaintain=scope["canMaintain"],
        )
        assert list(result.visibleCodes) == scope["expectedVisibleCodes"], name
        assert list(result.queryableCodes) == scope["expectedQueryableCodes"], name
        assert len(result.visibleCodes) == scope["expectedCount"], name


def test_two_role_cannot_see_attached_domain_supplier_without_asset() -> None:
    """附属域不自动授权：SUPPLIER 挂在 QUALITY 域下，但未授权资产 ⇒ 不可见。"""
    fixture = _loadFixture()
    two = fixture["scopes"]["two"]
    supplier = next(o for o in fixture["objects"] if o["code"] == "SUPPLIER")
    assert "QUALITY" in supplier["attachedDomainIds"]

    result = deriveObjectScope(
        _objects(fixture),
        objectAssetKeys=_assetKeys(fixture),
        grantedAssetKeys=frozenset(two["grantedAssetKeys"]),
        fullAccess=two["fullAccess"],
        canMaintain=two["canMaintain"],
    )
    assert "SUPPLIER" not in result.visibleCodes
    assert "MATERIAL" not in result.visibleCodes


def test_unbound_class_object_is_maintenance_only_not_queryable() -> None:
    """未绑类对象（NCR）：无头类 ⇒ 不可查询；仅具备维护权限时可见。"""
    fixture = _loadFixture()
    objects = _objects(fixture)
    assetKeys = _assetKeys(fixture)
    assert assetKeys["NCR"] == frozenset()

    maintainer = deriveObjectScope(
        objects,
        objectAssetKeys=assetKeys,
        grantedAssetKeys=frozenset(),
        fullAccess=False,
        canMaintain=True,
    )
    assert "NCR" in maintainer.visibleCodes
    assert "NCR" in maintainer.maintenanceCodes
    assert "NCR" not in maintainer.queryableCodes

    regular = deriveObjectScope(
        objects,
        objectAssetKeys=assetKeys,
        grantedAssetKeys=frozenset(assetKeys["PO"]),
        fullAccess=False,
        canMaintain=False,
    )
    assert "NCR" not in regular.visibleCodes
