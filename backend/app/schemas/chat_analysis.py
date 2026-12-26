"""CHAT-02（V1.5.1 A 线）DTO：明细下钻 / 收藏 / 分析报告。

契约要点
--------
- **筛选定义**（:class:`ChatFilterDefinition`）是**唯一**被收藏的载荷：
  收藏只存「问题 + 筛选定义」，**不存任何结果值** ⇒ 重新打开时服务端按
  **当前权限**重新查询，旧汇总（旧 140 件 / 旧标题里的敏感值）无处可取。
- **响应不回落**：口径不可用时 ``state="UNAVAILABLE"`` + 稳定原因码，
  ``total`` 为 ``null``（**不返回零值**，任务书 C07）。
- **快照诚实**：语义版本 / 发布号取不到就是 ``null``（前端显示 unknown），
  不编造版本号（任务书 C05 / 总控 §9.1）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import ConfigDict, Field

from app.domain.schemas import CamelModel


class _StrictCamel(CamelModel):
    """请求体基类：``extra="forbid"`` ⇒ 客户端多传字段直接 422。"""

    model_config = ConfigDict(
        **{
            **CamelModel.model_config,
            "extra": "forbid",
        }
    )


class ChatFilterDefinition(_StrictCamel):
    """筛选定义（收藏存它；重新打开按当前权限重查）。

    字段与 ONT-04 受控实例查询的过滤口径**逐项同名**（不同单位不直接加总、
    缺日期单列等规则由统一语义查询服务负责，本 DTO 不复制口径）。
    """

    org_codes: list[str] = Field(default_factory=list)
    supplier_keys: list[str] = Field(default_factory=list)
    material_keys: list[str] = Field(default_factory=list)
    date_from: str | None = None
    date_to: str | None = None
    months_back: int = Field(default=12, ge=1, le=36)
    min_overdue_days: int | None = Field(default=None, ge=0)
    overdue_only: bool = False


class ChatDrilldownRequest(_StrictCamel):
    """下钻请求（指标 ⇒ 授权订单行 / 生产计划行）。

    ``object_code`` 可省略：此时服务端**由指标键反查**挂载该指标的业务对象
    （``business_object_kpi``）⇒ 回答卡片只要给出指标键即可下钻。
    """

    object_code: str | None = Field(default=None, max_length=64)
    metric_code: str | None = Field(default=None, max_length=100)
    question: str | None = Field(default=None, max_length=2000)
    #: 回答的执行号（CHAT-01 透传）：把下钻绑定到「哪一次回答」。
    execution_id: str | None = Field(default=None, max_length=64)
    #: V1.5.2：A1 运行号 —— 服务端据此重建对象 / 指标 / 筛选 / 授权快照，
    #: 客户端自报目标与快照冲突 ⇒ 409（拒绝改写）。
    run_id: str | None = Field(default=None, max_length=64)
    filters: ChatFilterDefinition = Field(default_factory=ChatFilterDefinition)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=200)
    semantic_version: str | None = Field(default=None, max_length=64)
    release_id: int | None = Field(default=None, ge=1)


class ChatDrilldownRead(CamelModel):
    """下钻结果（**保留原筛选**；无权时不含任何行 / 合计）。"""

    state: str
    reason: str | None = None
    detail: str | None = None
    object_code: str
    metric_code: str | None = None
    execution_id: str | None = None
    total: int | None = None
    offset: int = 0
    limit: int = 20
    next_offset: int | None = None
    rows: list[dict[str, Any]] = Field(default_factory=list)
    summary: dict[str, Any] | None = None
    excluded_rows: list[dict[str, Any]] = Field(default_factory=list)
    filters: ChatFilterDefinition | None = None
    unit: str | None = None
    mixed_units: bool = False
    semantic_version: str | None = None
    semantic_release_id: int | None = None
    query_hash: str | None = None
    warnings: list[str] = Field(default_factory=list)
    #: V1.5.2：本次下钻实际绑定的分析目标（`chat02-target/v1`；含来源与协议版本）。
    analysis_target: dict[str, Any] | None = None


class ChatFavoriteCreate(_StrictCamel):
    """收藏：**只**存问题与筛选定义（不存结果）。

    ``object_code`` 可省略（服务端由指标键反查挂载对象后再落库 ⇒ 收藏里
    永远是一个**确定**的对象码，重新打开时口径稳定）。
    """

    title: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=2000)
    object_code: str | None = Field(default=None, max_length=64)
    metric_code: str | None = Field(default=None, max_length=100)
    run_id: str | None = Field(default=None, max_length=64)
    execution_id: str | None = Field(default=None, max_length=64)
    filters: ChatFilterDefinition = Field(default_factory=ChatFilterDefinition)


class ChatFavoriteRead(CamelModel):
    """收藏条目（回显定义；**没有**任何结果字段）。"""

    id: int
    title: str
    question: str
    object_code: str
    metric_code: str | None = None
    filters: ChatFilterDefinition
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ChatFavoriteOpenRead(CamelModel):
    """重新打开收藏：**按当前权限重查**后的结果。"""

    favorite: ChatFavoriteRead
    drilldown: ChatDrilldownRead


class ChatExportCreate(_StrictCamel):
    """生成分析件（Excel 明细 / 带口径的报告）。"""

    title: str | None = Field(default=None, max_length=200)
    question: str = Field(min_length=1, max_length=2000)
    #: V1.5.2：带 runId 时 objectCode 可由服务端从运行快照重建（字段仍可省略）。
    object_code: str | None = Field(default=None, max_length=64)
    metric_code: str | None = Field(default=None, max_length=100)
    run_id: str | None = Field(default=None, max_length=64)
    execution_id: str | None = Field(default=None, max_length=64)
    filters: ChatFilterDefinition = Field(default_factory=ChatFilterDefinition)
    format: Literal["excel", "report"] = "excel"


class ChatExportSnapshot(CamelModel):
    """生成时的**口径 / 版本 / 来源 / 缺口**（快照诚实：取不到写 unknown）。"""

    generated_at: str
    object_code: str
    metric_code: str | None = None
    caliber: str
    source: str
    semantic_version: str | None = None
    semantic_release_id: int | None = None
    query_hash: str | None = None
    unit: str | None = None
    mixed_units: bool = False
    total_rows: int | None = None
    exported_rows: int = 0
    truncated: bool = False
    gaps: list[str] = Field(default_factory=list)


class ChatExportRead(CamelModel):
    """分析件元信息（**不含字节**；字节在下载时按当前权限重新生成）。"""

    id: int
    title: str
    question: str
    format: str
    download_path: str
    share_path: str | None = None
    revoked: bool = False
    snapshot: ChatExportSnapshot
    created_at: datetime | None = None


class ChatExportShareRead(CamelModel):
    """分享令牌（**不是**公开地址：接收人仍须带自己的身份重新判权）。"""

    export_id: int
    share_path: str
    expires_at: str | None = None


__all__ = [
    "ChatDrilldownRead",
    "ChatDrilldownRequest",
    "ChatExportCreate",
    "ChatExportRead",
    "ChatExportShareRead",
    "ChatExportSnapshot",
    "ChatFavoriteCreate",
    "ChatFavoriteOpenRead",
    "ChatFavoriteRead",
    "ChatFilterDefinition",
]
