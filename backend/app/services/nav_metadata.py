"""NAV-02 展示元数据加载（backend/app/nav/nav_config_v1.json）。

版本化文件随代码发布（无 alembic 迁移）；加载结果缓存在进程内且只读。
同时向 NAV-07 提供旧父级投影读取契约：

- ``loadNavConfig()``：完整元数据（configVersion/centers/groups/leaves/legacyParents/legacySections）；
- ``legacyProjectionMissingCodes(codes)``：返回缺少旧父级投影的叶码（迁移切换前必须为空，
  否则禁止切换；运行时旧接口对缺口 fail-closed 跳过，不猜归属）；
- ``readLegacyProjection()``：仅旧父级投影的只读快照（legacyParents + legacySections）。
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

__all__ = [
    "FLAG_SETTING_ATTRS",
    "LegacySectionMeta",
    "NavCenterMeta",
    "NavConfig",
    "NavGroupMeta",
    "NavLeafMeta",
    "NavPresentationMeta",
    "clearNavConfigCache",
    "flagPolicy",
    "legacyProjectionMissingCodes",
    "loadNavConfig",
    "missingLegacyProjectionCodes",
    "readLegacyProjection",
]


FLAG_SETTING_ATTRS: Mapping[str, str] = MappingProxyType(
    {
        "ENABLE_AI_APPLICATIONS": "enableAiApplications",
        "ENABLE_AGENT_ORCHESTRATION": "enableAgentOrchestration",
    }
)

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "nav" / "nav_config_v1.json"


@dataclass(frozen=True)
class NavPresentationMeta:
    id: str
    perspective: str | None
    canonical: bool
    group_code: str | None
    label_key: str | None
    focus_target: Mapping | None
    order: int | None


@dataclass(frozen=True)
class NavLeafMeta:
    code: str
    presentations: tuple[NavPresentationMeta, ...]
    placement: str
    flag: str | None
    old_parent: str | None
    sort_order: int
    order: int | None


@dataclass(frozen=True)
class NavCenterMeta:
    code: str
    label_key: str
    short_label_key: str
    icon_code: str | None
    sort_order: int
    perspectives: tuple[str, ...]


@dataclass(frozen=True)
class NavGroupMeta:
    code: str
    center_code: str
    label_key: str
    sort_order: int
    perspective: str | None


@dataclass(frozen=True)
class LegacySectionMeta:
    code: str
    label_key: str
    icon_code: str | None
    sort_order: int
    permission_code: str | None
    roles: tuple[str, ...]


@dataclass(frozen=True)
class NavConfig:
    config_version: str
    centers: Mapping[str, NavCenterMeta]
    groups: Mapping[str, NavGroupMeta]
    leaves: Mapping[str, NavLeafMeta]
    legacy_parents: Mapping[str, str]
    legacy_sections: Mapping[str, LegacySectionMeta]


def _parsePresentation(raw: Mapping) -> NavPresentationMeta:
    return NavPresentationMeta(
        id=str(raw["id"]),
        perspective=raw.get("perspective"),
        canonical=bool(raw.get("canonical", False)),
        group_code=raw.get("groupCode"),
        label_key=raw.get("labelKey"),
        focus_target=raw.get("focusTarget"),
        order=raw.get("order"),
    )


def _parseLeaf(code: str, raw: Mapping) -> NavLeafMeta:
    return NavLeafMeta(
        code=code,
        presentations=tuple(_parsePresentation(item) for item in raw.get("presentations", ())),
        placement=str(raw.get("navPlacement") or "global"),
        flag=raw.get("flag"),
        old_parent=raw.get("oldParent"),
        sort_order=int(raw.get("sortOrder", 0)),
        order=raw.get("order"),
    )


def _parseConfig(raw: Mapping) -> NavConfig:
    centers = {
        code: NavCenterMeta(
            code=code,
            label_key=meta["labelKey"],
            short_label_key=meta["shortLabelKey"],
            icon_code=meta.get("iconCode"),
            sort_order=int(meta.get("sortOrder", 0)),
            perspectives=tuple(meta.get("perspectives", ())),
        )
        for code, meta in raw.get("centers", {}).items()
    }
    groups = {
        code: NavGroupMeta(
            code=code,
            center_code=meta["centerCode"],
            label_key=meta["labelKey"],
            sort_order=int(meta.get("sortOrder", 0)),
            perspective=meta.get("perspective"),
        )
        for code, meta in raw.get("groups", {}).items()
    }
    leaves = {
        code: _parseLeaf(code, meta) for code, meta in raw.get("leaves", {}).items()
    }
    legacy_sections = {
        code: LegacySectionMeta(
            code=code,
            label_key=meta["labelKey"],
            icon_code=meta.get("iconCode"),
            sort_order=int(meta.get("sortOrder", 0)),
            permission_code=meta.get("permissionCode"),
            roles=tuple(meta.get("roles", ())),
        )
        for code, meta in raw.get("legacySections", {}).items()
    }
    return NavConfig(
        config_version=str(raw.get("configVersion", "nav-config-v1")),
        centers=MappingProxyType(centers),
        groups=MappingProxyType(groups),
        leaves=MappingProxyType(leaves),
        legacy_parents=MappingProxyType(dict(raw.get("legacyParents", {}))),
        legacy_sections=MappingProxyType(legacy_sections),
    )


@lru_cache(maxsize=1)
def loadNavConfig() -> NavConfig:
    raw = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    return _parseConfig(raw)


def clearNavConfigCache() -> None:
    loadNavConfig.cache_clear()


def flagPolicy(flag: str | None, settings: object) -> str:
    """返回 ``allowed`` / ``disabled`` / ``unknown``（未知 flag fail-closed）。"""
    if flag is None:
        return "allowed"
    attr = FLAG_SETTING_ATTRS.get(flag)
    if attr is None:
        return "unknown"
    return "allowed" if bool(getattr(settings, attr, False)) else "disabled"


def navCentersEnabled() -> bool:
    """``ENABLE_NAV_CENTERS`` 当前值（请求期读取，不在 import 期固化）。"""
    from app.config import getSettings

    return bool(getSettings().enableNavCenters)


def missingLegacyProjectionCodes(codes: Iterable[str]) -> tuple[str, ...]:
    """缺少旧父级投影的叶码（升序）；供 NAV-07 切换前检查与运行时 fail-closed。"""
    config = loadNavConfig()
    missing = []
    for code in sorted(set(codes)):
        old_parent = config.legacy_parents.get(code)
        if old_parent is None or old_parent not in config.legacy_sections:
            missing.append(code)
    return tuple(missing)


legacyProjectionMissingCodes = missingLegacyProjectionCodes


def readLegacyProjection() -> dict:
    """旧父级投影只读快照（NAV-07 读取契约：legacyParents + legacySections）。"""
    config = loadNavConfig()
    return {
        "configVersion": config.config_version,
        "legacyParents": dict(config.legacy_parents),
        "legacySections": {
            code: {
                "labelKey": meta.label_key,
                "iconCode": meta.icon_code,
                "sortOrder": meta.sort_order,
                "permissionCode": meta.permission_code,
                "roles": list(meta.roles),
            }
            for code, meta in config.legacy_sections.items()
        },
    }
