"""敏感数据 → 模型路由约束（P1-07.T03）。

## 判定口径（与数据表权限**同源**）

「受控数据」= 该次请求依赖的数据源**开启了表级数据权限**
（``data_source.table_acl_enabled``）。这正是既有数据权限体系的灰度开关
（迁移 0201，默认 **false** ⇒ 上线零行为变化）：开了它就意味着该源的数据
「受控」，其内容不得随意外发。

**不另建一套敏感判定**：本模块只读同一个 ``table_acl_enabled`` 位，
不引入第二套敏感标记体系（任务书 §T03 明令）。

## 「未授权外部模型」的定义

仓内此前**没有**「内部模型 / 外部模型」的概念（见 baseline.md 缺口登记）。
本模块给出可判定的口径：

- **内部模型**：provider 为本地部署（``ollama``），或 endpoint 指向回环 /
  私有网段 / 单标签内网主机名 ⇒ 数据不出内网。
- **外部模型**：其余（公网 endpoint 的 OpenAI 兼容代理 / 云厂商 API）。
- **授权名单**：``system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS``
  （逗号分隔的 ``model_name``）。为空 ⇒ **没有任何外部模型**被授权处理受控
  数据（默认拒绝，符合 C04「敏感 + 仅外部模型可用 ⇒ 拒绝」）。

名单走 ``system_config``（运行时 KV，不需发版），与仓内既有开关
（``Think_Hide`` / ``LLM_CACHE_HIT_MULTIPLIER`` / ``FULL_DATA_THRESHOLD``）同款。

## 失败形态

拒绝时抛 ``ControlledDataModelDenied``（403），文案走 passthrough 直达用户
（``classifyError`` → PERMISSION），**不是 500 空体**。
"""

from __future__ import annotations

import ipaddress
import logging
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ProviderType
from app.domain.exceptions import ControlledDataModelDenied
from app.models.system_config import SystemConfig
from app.services.messages_zh import (
    MSG_CONTROLLED_DATA_MODEL_DENIED,
    MSG_CONTROLLED_DATA_NO_AUTHORIZED_MODEL,
)

logger = logging.getLogger(__name__)

#: 受控数据可用的外部模型授权名单（``system_config`` key，逗号分隔 model_name）。
CONTROLLED_MODEL_ALLOWLIST_KEY = "LLM_CONTROLLED_DATA_ALLOWED_MODELS"

#: 视为「内部」的 provider（本地部署，数据不出内网）。
_INTERNAL_PROVIDERS: frozenset[str] = frozenset({ProviderType.OLLAMA.value})

#: 内部主机名后缀（内网 DNS 短名）。
_INTERNAL_HOST_SUFFIXES: tuple[str, ...] = (".local", ".internal", ".lan")


def isControlledDatasource(datasource: Any) -> bool:
    """该数据源是否为受控数据源。

    判据 = ``data_source.table_acl_enabled``（与数据表权限同源）。
    ``None``（无数据源 / 非数据请求）⇒ 不受控。
    """
    if datasource is None:
        return False
    return bool(getattr(datasource, "table_acl_enabled", False))


def isInternalEndpoint(endpoint: str | None) -> bool:
    """endpoint 是否指向内网（回环 / 私有网段 / 内网主机名）。"""
    if not endpoint:
        return False
    parts = urlsplit(endpoint if "://" in endpoint else f"http://{endpoint}")
    host = (parts.hostname or "").strip().lower()
    if not host:
        return False
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        return True
    if host.endswith(_INTERNAL_HOST_SUFFIXES):
        return True
    # 单标签主机名（如 "ollama"、"llm-gateway"）= 内网短名
    if "." not in host and ":" not in host:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


def isInternalModel(config: Any) -> bool:
    """该模型是否为内部模型（数据不出内网）。"""
    provider = str(getattr(config, "provider", "") or "")
    if provider in _INTERNAL_PROVIDERS:
        return True
    return isInternalEndpoint(getattr(config, "api_endpoint", None))


async def resolveControlledModelAllowlist(session: AsyncSession) -> frozenset[str]:
    """读取受控数据的外部模型授权名单（``system_config``）。

    读不到 / 未配置 ⇒ 空集合（= 没有外部模型被授权）。**不抛异常**：
    名单缺失属于"未授权"，由调用方按"拒绝"路径处理，而不是 500。
    """
    try:
        stmt = select(SystemConfig.value).where(
            SystemConfig.key == CONTROLLED_MODEL_ALLOWLIST_KEY
        )
        raw = (await session.execute(stmt)).scalar_one_or_none()
    except Exception as exc:  # noqa: BLE001 - 名单读不到 ⇒ 视为未授权
        logger.warning("读取受控数据模型授权名单失败，按未授权处理: %s", exc)
        return frozenset()
    if not raw:
        return frozenset()
    return frozenset(
        part.strip() for part in str(raw).split(",") if part.strip()
    )


def isAuthorizedForControlledData(
    config: Any,
    *,
    allowlist: frozenset[str],
) -> bool:
    """该模型是否被授权处理受控数据。

    - 内部模型 ⇒ 恒授权（数据不出内网）。
    - 外部模型 ⇒ 仅当 ``model_name`` 在授权名单内。
    """
    if isInternalModel(config):
        return True
    return str(getattr(config, "model_name", "") or "") in allowlist


def filterAuthorizedForControlledData(
    configs: list[Any],
    *,
    allowlist: frozenset[str],
) -> list[Any]:
    """过滤出被授权处理受控数据的候选。**返回新列表，不改入参**。"""
    return [
        c for c in configs if isAuthorizedForControlledData(c, allowlist=allowlist)
    ]


def assertAuthorizedForControlledData(
    config: Any,
    *,
    allowlist: frozenset[str],
    datasourceId: int | None = None,
) -> None:
    """受控数据 + 未授权模型 ⇒ 抛 403（文案明确，不含密钥与业务数据）。

    Raises:
        ControlledDataModelDenied: 模型未被授权处理受控数据。
    """
    if isAuthorizedForControlledData(config, allowlist=allowlist):
        return
    modelName = str(getattr(config, "model_name", "") or "")
    raise ControlledDataModelDenied(
        MSG_CONTROLLED_DATA_MODEL_DENIED.format(model=modelName),
        modelName=modelName,
        datasourceId=datasourceId,
    )


def assertAnyAuthorizedForControlledData(
    configs: list[Any],
    *,
    allowlist: frozenset[str],
    datasourceId: int | None = None,
) -> None:
    """候选池为空时给出**明确**提示（而不是让上层报 500 空体）。

    Raises:
        ControlledDataModelDenied: 候选池里没有任何被授权的模型。
    """
    if configs:
        return
    raise ControlledDataModelDenied(
        MSG_CONTROLLED_DATA_NO_AUTHORIZED_MODEL,
        modelName="",
        datasourceId=datasourceId,
    )
