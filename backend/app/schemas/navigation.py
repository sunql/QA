"""新导航 DTO（NAV-02 · GET /api/v1/menu-config/navigation，version="nav-v1"）。

字段名保持 snake_case（与 ORM/Pydantic 约定一致），CamelModel 输出驼峰 JSON。
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_serializer

from app.domain.schemas import CamelModel


class NavWarning(CamelModel):
    code: str
    reason: str


class NavFocusTarget(CamelModel):
    path: str
    query: dict[str, Any] | None = None
    allowed_query: dict[str, Any] | None = None

    @model_serializer(mode="wrap")
    def _omitNoneFields(self, handler):
        data = handler(self)
        if isinstance(data, dict):
            return {key: value for key, value in data.items() if value is not None}
        return data


def _omitFocusTargetWhenNone(data: Any) -> Any:
    if isinstance(data, dict):
        for key in ("focusTarget", "focus_target"):
            if key in data and data[key] is None:
                return {k: v for k, v in data.items() if k != key}
    return data


class NavPresentation(CamelModel):
    id: str
    perspective: str | None = None
    canonical: bool
    label_key: str
    focus_target: NavFocusTarget | None = None

    @model_serializer(mode="wrap")
    def _omitFocus(self, handler):
        return _omitFocusTargetWhenNone(handler(self))


class NavPage(CamelModel):
    code: str
    kind: Literal["page"] = "page"
    label_key: str
    icon_code: str | None = None
    sort_order: int
    path: str
    placement: Literal["global", "workspace", "utility"]
    flag: str | None = None
    presentation_id: str
    canonical: bool
    alias_of: str | None = None
    focus_target: NavFocusTarget | None = None
    presentations: list[NavPresentation] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def _omitFocus(self, handler):
        return _omitFocusTargetWhenNone(handler(self))


class NavGroup(CamelModel):
    code: str
    kind: Literal["group"] = "group"
    label_key: str
    sort_order: int
    perspectives: list[str] = Field(default_factory=list)
    children: list[NavPage] = Field(default_factory=list)


NavTreeChild = Annotated[NavGroup | NavPage, Field(discriminator="kind")]


class NavCenter(CamelModel):
    code: str
    kind: Literal["center"] = "center"
    label_key: str
    short_label_key: str
    icon_code: str | None = None
    sort_order: int
    perspectives: list[str] = Field(default_factory=list)
    default_perspective: str | None = None
    children: list[NavTreeChild] = Field(default_factory=list)


class NavigationRead(CamelModel):
    version: str = "nav-v1"
    config_version: str
    centers: list[NavCenter] = Field(default_factory=list)
    utilities: list[NavPage] = Field(default_factory=list)
    warnings: list[NavWarning] = Field(default_factory=list)
