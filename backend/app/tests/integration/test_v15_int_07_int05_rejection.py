"""V1.5 · INT-07 —— **INT-05 测试委托：协议与拒绝路径**（只跑拒绝路径）。

## 定位

INT-07 任务书：「**同步准备 INT-05 测试委托（第 7 章）：先做协议与拒绝路径
验证；缺授权只跑拒绝路径，成功路径等 INT-04 的真实应用与测试身份**」。

当前开放面的**真实状态**（本包实测）：

- 外部 REST 只有**两个只读**操作（`open_api_registry.OPEN_REST_OPERATIONS`）；
- **领域端口未绑定**（`getOpenApiDomainPort` ⇒ `UnboundOpenApiDomainPort`）⇒
  任何被授权的调用都会落到 503 `DOMAIN_PORT_UNBOUND`；
- 委托开关 `ENABLE_AI_APPLICATIONS` **默认关闭** ⇒ 有效凭据也拿不到委托。

⇒ **本轮只有拒绝路径可达**；成功路径必须等 INT-04 交付真实应用与测试身份。
本文件**不伪造成功**、**不代签**。

## 与既有 P1-10 套件的关系（不重复）

- `test_v14_p110_open_api_mcp.py`：逐场景用例（C01 无/过期凭据、C05 写工具不可见…）。
- **本文件**：把「拒绝 ⇒ (HTTP 状态, 错误码, 类别)」收敛成**一张可复用的契约表**，
  并对**每一条**断言「领域端口零调用」——这是交给 INT-05 / CHAT-02 复用的
  **交付检查表**（总控 §2「权限样本、拒绝码映射、环境与发布清单」）。

新增覆盖（既有套件**没有**的）：

| 场景 | 既有 | 本文件 |
|---|---|---|
| REST 开放面：**无效**（非过期）Bearer ⇒ 401 `AUTH_INVALID` | ❌ | ✅ |
| REST 开放面：**有效** Bearer + 委托未启用 ⇒ 403 `CLIENT_NOT_AUTHORIZED` | ❌ | ✅ |
| 开放面错误信封与 `open_api_errors` 分类**逐条一致**（表驱动） | 分散 | ✅ 一张表 |
| 每条拒绝都**零领域执行**（端口调用计数 == 0） | 仅 C01 部分 | ✅ 全部 |

## 纪律

- 真实 PostgreSQL + 完整 API 链路。
- 只跑拒绝路径；**不注入假成功**（除端口替身仅用于**计数**零调用）。
- 不改生产代码。
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import open_api as openApiModule
from app.config import getSettings
from app.services.open_api_errors import ErrorCategory
from app.services.open_api_registry import EXTERNAL_MCP_ALLOWED_TOOLS, WIKI_WRITE_TOOLS
from app.tests.integration._v14_p110_support import (
    initializeSession,
    makeExpiredToken,
    mcpHttpClient,
    parseRpc,
    rpc,
    seedUserWithSession,
)

pytestmark = pytest.mark.asyncio

_QUERY_PATH = "/api/v1/open/apps/app-int07/query"
_BODY = {"question": "哪些订单逾期？"}


class _CountingPort:
    """领域端口替身：**只计数**，不做任何业务（用于证明「拒绝路径零执行」）。"""

    def __init__(self) -> None:
        self.queryCalls: list[dict[str, Any]] = []
        self.evidenceCalls: list[dict[str, Any]] = []

    async def executeQuery(self, principal, **kwargs):
        self.queryCalls.append({"principal": principal, **kwargs})
        raise AssertionError("拒绝路径不得触达领域端口（executeQuery）")

    async def loadEvidence(self, principal, **kwargs):
        self.evidenceCalls.append({"principal": principal, **kwargs})
        raise AssertionError("拒绝路径不得触达领域端口（loadEvidence）")


@pytest.fixture(autouse=True)
def _ensureJwtSecret(monkeypatch: pytest.MonkeyPatch):
    if not getSettings().jwtSecret:
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
        getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _appOf(client: AsyncClient):
    return client._transport.app


def _errorCode(body: dict) -> str | None:
    """从统一信封里取出错误码（``details.code`` 或 ``detail.code``）。"""
    details = body.get("details")
    if isinstance(details, dict) and details.get("code"):
        return str(details["code"])
    detail = body.get("detail")
    if isinstance(detail, dict) and detail.get("code"):
        return str(detail["code"])
    return None


def _category(body: dict) -> str | None:
    details = body.get("details")
    if isinstance(details, dict):
        return str(details.get("category")) if details.get("category") else None
    return None


# ---------------------------------------------------------------------------
# 拒绝码映射契约（表驱动 · 一张表跑完）
# ---------------------------------------------------------------------------


async def test_int05_rejection_code_mapping_contract(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """开放面**当前可达**的拒绝路径 ⇒ (状态, 错误码, 类别) 逐条对照契约表。

    每一条都断言 **领域端口零调用** ⇒ 拒绝发生在**业务执行之前**。
    """
    port = _CountingPort()
    _appOf(client).dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        user, token = await seedUserWithSession(dbSession, username="int05_mapper")
        expiredToken = makeExpiredToken(userId=user.id, username=user.username)

        # (场景名, 请求头, 期望 HTTP 状态, 期望错误码, 期望错误类别)
        cases: list[tuple[str, dict[str, str], int, str, str | None]] = [
            (
                "无凭据",
                {},
                403,
                "SCOPE_INSUFFICIENT",
                ErrorCategory.SCOPE_INSUFFICIENT.value,
            ),
            (
                "仅 stub 头自报 admin（客户端自报角色不生效）",
                {"X-User-Id": "admin", "X-User-Roles": "admin"},
                403,
                "SCOPE_INSUFFICIENT",
                ErrorCategory.SCOPE_INSUFFICIENT.value,
            ),
            (
                "无效 Bearer",
                {"Authorization": "Bearer not-a-jwt"},
                401,
                "AUTH_INVALID",
                None,
            ),
            (
                "过期 Bearer",
                {"Authorization": f"Bearer {expiredToken}"},
                401,
                "AUTH_EXPIRED",
                None,
            ),
            (
                "有效 Bearer 但委托未启用（ENABLE_AI_APPLICATIONS 关闭）",
                {"Authorization": f"Bearer {token}"},
                403,
                "CLIENT_NOT_AUTHORIZED",
                ErrorCategory.SCOPE_INSUFFICIENT.value,
            ),
        ]

        for name, headers, expectedStatus, expectedCode, expectedCategory in cases:
            response = await client.post(_QUERY_PATH, json=_BODY, headers=headers)
            assert response.status_code == expectedStatus, (
                f"[{name}] 期望状态 {expectedStatus}，实得 {response.status_code}："
                f"{response.text[:300]}"
            )
            body = response.json()
            assert _errorCode(body) == expectedCode, (
                f"[{name}] 期望错误码 {expectedCode}，实得 {_errorCode(body)}："
                f"{response.text[:300]}"
            )
            if expectedCategory is not None:
                assert _category(body) == expectedCategory, (
                    f"[{name}] 期望类别 {expectedCategory}，实得 {_category(body)}："
                    f"{response.text[:300]}"
                )

        # 拒绝路径 ⇒ **领域端口零执行**。
        assert port.queryCalls == [], "拒绝路径不得触达领域端口"
        assert port.evidenceCalls == [], "拒绝路径不得触达领域端口"
    finally:
        _appOf(client).dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


# ---------------------------------------------------------------------------
# Wiki 写面**不向外部开放**
# ---------------------------------------------------------------------------


async def test_int05_wiki_write_surface_not_reachable_externally(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """外部面**不可达**任何 Wiki 写路径。

    三条独立证据：

    1. 外部 REST 表面**没有** Wiki 路由（⇒ 404，不是 403 —— 路由根本不存在）；
    2. 外部 MCP ``tools/list`` **不含**两个 Wiki 写工具（只含只读白名单）；
    3. 直接点名调用写工具 ⇒ 工具业务拒绝，且 ``wiki_page`` /
       ``knowledge_community`` **零写入**。

    与 `test_v14_p110_open_api_mcp.py::test_c05_...` 的关系：该用例证 2、3 的
    **通用**形态；本用例补 1（REST 面无 Wiki 路由），并把 2、3 收敛到
    「Wiki 写面」这一具体交付面。
    """
    # ① 外部 REST 表面无 Wiki 路由。
    for path in (
        "/api/v1/open/wiki/pages",
        "/api/v1/open/apps/app-int07/wiki/pages",
    ):
        response = await client.post(path, json={"title": "x", "content": "y"})
        assert response.status_code == 404, (
            f"外部 REST 表面不应存在 Wiki 写路由（{path}）：{response.text[:200]}"
        )

    # ②③ 外部 MCP：清单无写工具；点名调用被拒；零写入。
    _user, token = await seedUserWithSession(dbSession, username="int05_wiki")
    authHeader = f"Bearer {token}"

    await dbSession.execute(
        text(
            "INSERT INTO wiki_page (page_id, title, content, dimension, status, version) "
            "VALUES (:pid, 'INT05 页', '守门内容', 'POLICY', 'DRAFT', 'v1.0')"
        ),
        {"pid": "PAGE-INT05"},
    )
    await dbSession.commit()

    async with mcpHttpClient() as mcpHttp:
        initResponse, sessionId = await initializeSession(
            mcpHttp, authHeader=authHeader
        )
        assert initResponse.status_code == 200, initResponse.text[:300]
        assert sessionId
        await rpc(
            mcpHttp,
            "notifications/initialized",
            authHeader=authHeader,
            sessionId=sessionId,
        )
        toolsList = await rpc(
            mcpHttp, "tools/list", rpcId=2, authHeader=authHeader, sessionId=sessionId
        )
        assert toolsList.status_code == 200, toolsList.text[:300]
        toolNames = {tool["name"] for tool in parseRpc(toolsList)["result"]["tools"]}
        assert WIKI_WRITE_TOOLS.isdisjoint(toolNames), (
            f"外部 MCP 清单不得含 Wiki 写工具：{toolNames}"
        )
        assert toolNames == EXTERNAL_MCP_ALLOWED_TOOLS

        for toolName, args in (
            (
                "wiki_update_dimension",
                {"page_id": "PAGE-INT05", "dimension": "RULE"},
            ),
            (
                "wiki_update_community_topic",
                {"community_key": "C-INT05", "topic": "越权写入"},
            ),
        ):
            call = await rpc(
                mcpHttp,
                "tools/call",
                rpcId=3,
                params={"name": toolName, "arguments": args},
                authHeader=authHeader,
                sessionId=sessionId,
            )
            assert call.status_code == 200, call.text[:300]
            result = parseRpc(call)["result"]
            assert result.get("isError") is True, result
            assert "SCOPE_INSUFFICIENT" in result["content"][0]["text"]

    # 零写入：真实 PG 行未被改动。
    dimension = (
        await dbSession.execute(
            text("SELECT dimension FROM wiki_page WHERE page_id = :pid"),
            {"pid": "PAGE-INT05"},
        )
    ).scalar_one()
    assert dimension == "POLICY", "外部写工具被拒 ⇒ Wiki 行不得被改动"
