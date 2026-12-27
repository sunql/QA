"""V1.5.2 · D2 INT-05 三端联验支撑（非测试文件，不参与 CI 分片）。

## 同快照口径

D2 的三端联验必须与 A1（INT-04）的 ``run-contract.json`` / ``source-map.csv``
落在**同一业务样本与同一来源快照**上 ⇒ 本模块直接复用 A1 的源表夹具
（``test_v15_int_04_apps`` 的 ``SOURCE_SCHEMA`` / 源表种子 / 源刷新清单），
**不另写一套样本**，避免两端漂移。

## 端面封装（真实 API 链路）

- 内部入口：``/api/v1/ai-applications/{appKey}/query``、``/runs/{runId}``、
  ``/runs/{runId}/evidence``（真实 Bearer）；
- REST 开放面：``/api/v1/open/apps/{appId}/query``、``/runs/{runId}/evidence``；
- MCP 面：真实 ``/mcp/`` JSON-RPC（``app_query`` / ``app_evidence`` /
  ``tools/list``）。
"""

from __future__ import annotations

import json
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import AuditOutbox
from app.tests.integration import test_v15_int_04_apps as a1Module
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    PROC_APP,
    PROD_APP,
    ROLE_PROC,
    ROLE_PROD,
    seedIdentityWorld,
)
from app.tests.integration._v14_p110_delegation_support import bearerTokenFor
from app.tests.integration._v14_p110_support import (
    initializeSession,
    mcpHttpClient,
    parseRpc,
    rpc,
)

OPEN_BASE = "/api/v1/open/apps"
PROC_DATASET = "procurement_src_v1"
PROD_DATASET = "production_src_v1"
PROD_OPEN_FILTERS: dict[str, Any] = {
    "period": "2026-12",
    "siteCode": "PLANT1",
    "unit": "件",
}
PROD_INTERNAL_FILTERS: dict[str, Any] = {
    "period": "2026-12",
    "siteCode": "PLANT1",
    "unit": "件",
}

#: A1 源表夹具（同一 schema / 同一 D1–D7 与生产两行样本）。
SOURCE_SCHEMA = a1Module.SOURCE_SCHEMA
FakeLlmClient = a1Module._FakeLlmClient


class portSwitch:
    """在测试体内显式切换 ``ENABLE_OPEN_API_DOMAIN_PORT``（含关闭端口）。

    ``getOpenApiDomainPort`` / MCP 外部发现守卫**每次请求**读当前设置 ⇒
    切换即生效；退出时按进入前的真实环境变量值精确还原并清缓存。
    """

    def __init__(self, enabled: bool = True) -> None:
        self._enabled = enabled
        self._previous: str | None = None

    def __enter__(self) -> portSwitch:
        import os

        self._previous = os.environ.get("ENABLE_OPEN_API_DOMAIN_PORT")
        if self._enabled:
            os.environ["ENABLE_OPEN_API_DOMAIN_PORT"] = "true"
        else:
            os.environ.pop("ENABLE_OPEN_API_DOMAIN_PORT", None)
        getSettings.cache_clear()
        return self

    def __exit__(self, *excInfo: Any) -> None:
        import os

        if self._previous is None:
            os.environ.pop("ENABLE_OPEN_API_DOMAIN_PORT", None)
        else:
            os.environ["ENABLE_OPEN_API_DOMAIN_PORT"] = self._previous
        getSettings.cache_clear()


class domainPortOn(portSwitch):
    """兼容旧写法：临时打开端口（``portSwitch(True)``）。"""

    def __init__(self) -> None:
        super().__init__(True)


async def seedStaticWorld(dbSession: AsyncSession) -> dict[str, Any]:
    """静态数据集双应用世界（P1-08 D1–D7 + 生产两行；真实表/授权行）。"""
    from app.tests.integration._v14_p110_delegation_support import seedDelegationWorld

    return await seedDelegationWorld(dbSession)


async def seedSourceWorld(client: AsyncClient, dbSession: AsyncSession) -> dict[str, Any]:
    """A1 同快照源表世界：身份世界 + 隔离源表 + 双应用 + 双数据集刷新。

    与 A1 ``source-map.csv`` 的 ``src-1`` / ``plan-1`` 同一来源版本与摘要。
    """
    world = await seedIdentityWorld(dbSession)
    await a1Module._seedSourceTables(dbSession)
    await a1Module._sourceApp(
        client,
        appKey=PROC_APP,
        name="采购只读问答（源刷新）",
        organizationScope=None,
        role=ROLE_PROC,
        manifest=a1Module._sourceManifest(world["procManifest"], PROC_DATASET),
    )
    await a1Module._sourceApp(
        client,
        appKey=PROD_APP,
        name="生产计划达成率（源刷新）",
        organizationScope="PLANT",
        role=ROLE_PROD,
        manifest=a1Module._sourceManifest(world["prodManifest"], PROD_DATASET),
    )
    procRefresh = await client.post(
        f"{BASE}/datasets/{PROC_DATASET}/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.proc_src", "sourceVersion": "src-1"},
    )
    assert procRefresh.status_code == 201, procRefresh.text
    prodRefresh = await client.post(
        f"{BASE}/datasets/{PROD_DATASET}/refresh",
        headers=ADMIN_HEADERS,
        json={"sourceTable": f"{SOURCE_SCHEMA}.prod_src", "sourceVersion": "plan-1"},
    )
    assert prodRefresh.status_code == 201, prodRefresh.text
    return world


async def loginToken(dbSession: AsyncSession, username: str) -> str:
    """为既有 DB 用户签发真实 Bearer 凭据（会话行落 ``user_sessions``）。"""
    from app.models.rbac import User

    user = (
        await dbSession.execute(select(User).where(User.username == username))
    ).scalars().first()
    assert user is not None, username
    return await bearerTokenFor(dbSession, user)


async def loginTokenFor(dbSession: AsyncSession, user: Any) -> str:
    return await bearerTokenFor(dbSession, user)


async def seedAdminBearer(dbSession: AsyncSession) -> str:
    """p108-admin 的真实 Bearer（管理面动作走真实鉴权而非 stub 头）。"""
    return await loginToken(dbSession, "p108-admin")


async def restOpenQuery(
    client: AsyncClient,
    *,
    appId: str,
    token: str,
    question: str,
    filters: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
):
    body: dict[str, Any] = {"question": question}
    if filters is not None:
        body["filters"] = filters
    if extra:
        body.update(extra)
    return await client.post(
        f"{OPEN_BASE}/{appId}/query",
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )


async def restOpenEvidence(
    client: AsyncClient, *, appId: str, token: str, runId: str
):
    return await client.get(
        f"{OPEN_BASE}/{appId}/runs/{runId}/evidence",
        headers={"Authorization": f"Bearer {token}"},
    )


async def internalQuery(
    client: AsyncClient,
    *,
    token: str,
    appKey: str,
    question: str,
    filters: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
):
    return await client.post(
        f"{BASE}/{appKey}/query",
        json={
            "question": question,
            "filters": filters or {},
            "parameters": parameters or {},
        },
        headers={"Authorization": f"Bearer {token}"},
    )


async def internalRun(
    client: AsyncClient, *, token: str, appKey: str, runId: str
):
    return await client.get(
        f"{BASE}/{appKey}/runs/{runId}",
        headers={"Authorization": f"Bearer {token}"},
    )


async def internalEvidence(
    client: AsyncClient, *, token: str, appKey: str, runId: str
):
    return await client.get(
        f"{BASE}/{appKey}/runs/{runId}/evidence",
        headers={"Authorization": f"Bearer {token}"},
    )


async def mcpListTools(token: str) -> tuple[int, set[str]]:
    """外部 MCP ``tools/list``（真实 JSON-RPC + Bearer）。"""
    async with mcpHttpClient() as mcpHttp:
        initResponse, sessionId = await initializeSession(
            mcpHttp, authHeader=f"Bearer {token}"
        )
        status = initResponse.status_code
        if status != 200 or not sessionId:
            return status, set()
        listed = await rpc(
            mcpHttp,
            "tools/list",
            rpcId=2,
            authHeader=f"Bearer {token}",
            sessionId=sessionId,
        )
    payload = parseRpc(listed)
    names = {tool["name"] for tool in payload["result"]["tools"]}
    return status, names


async def mcpToolCall(
    token: str, toolName: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    """外部 MCP ``tools/call``；返回统一摘要（握手/业务拒绝/成功）。"""
    async with mcpHttpClient() as mcpHttp:
        initResponse, sessionId = await initializeSession(
            mcpHttp, authHeader=f"Bearer {token}"
        )
        if initResponse.status_code != 200 or not sessionId:
            return {
                "initStatus": initResponse.status_code,
                "httpStatus": initResponse.status_code,
                "isError": True,
                "text": initResponse.text[:300],
                "payload": None,
                "parsed": None,
            }
        called = await rpc(
            mcpHttp,
            "tools/call",
            rpcId=3,
            params={"name": toolName, "arguments": arguments},
            authHeader=f"Bearer {token}",
            sessionId=sessionId,
        )
    body = parseRpc(called)
    result = body.get("result") or {}
    text = ""
    content = result.get("content") or []
    if content and isinstance(content[0], dict):
        text = str(content[0].get("text") or "")
    isError = result.get("isError") is True
    parsed = None
    if not isError and text:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
    return {
        "initStatus": initResponse.status_code,
        "httpStatus": called.status_code,
        "isError": isError,
        "text": text,
        "payload": body,
        "parsed": parsed,
    }


def mcpAppQuery(token: str, appId: str, question: str, filters: dict[str, Any] | None = None):
    args: dict[str, Any] = {"app_id": appId, "question": question}
    if filters is not None:
        args["filters"] = filters
    return mcpToolCall(token, "app_query", args)


def mcpAppEvidence(
    token: str,
    appId: str,
    runId: str,
    executionId: str | None = None,
) -> Any:
    args: dict[str, Any] = {"app_id": appId, "run_id": runId}
    if executionId is not None:
        args["execution_id"] = executionId
    return mcpToolCall(token, "app_evidence", args)


def factTuples(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    """开放面事实 → 可比较元组（行键 / 指标 / 数值 / 单位）。"""
    return sorted(
        (
            fact.get("rowKey"),
            fact.get("metric"),
            str(fact.get("value")),
            fact.get("unit"),
        )
        for fact in (payload.get("facts") or [])
    )


def citationTuples(citations: list[dict[str, Any]] | None) -> list[tuple[Any, ...]]:
    return sorted(
        (item.get("documentId"), item.get("versionId"), item.get("locator"))
        for item in (citations or [])
    )


def evidenceItemTuples(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    """开放面/内部证据条目 → 可比较元组（证据号 / 文档 / 版本 / 定位）。"""
    return sorted(
        (
            item.get("evidenceId") or item.get("citationId"),
            item.get("documentId"),
            item.get("versionId"),
            item.get("locator"),
        )
        for item in (payload.get("items") or payload.get("citations") or [])
    )


def errorCodeOf(response: Any) -> str | None:
    """REST 统一错误信封里的 ``details.code``。"""
    try:
        body = response.json()
    except Exception:  # noqa: BLE001
        return None
    details = body.get("details")
    if isinstance(details, dict) and isinstance(details.get("code"), str):
        return details["code"]
    detail = body.get("detail")
    if isinstance(detail, dict) and isinstance(detail.get("code"), str):
        return detail["code"]
    return None


def categoryOf(response: Any) -> str | None:
    try:
        body = response.json()
    except Exception:  # noqa: BLE001
        return None
    details = body.get("details")
    if isinstance(details, dict) and isinstance(details.get("category"), str):
        return details["category"]
    return None


PROC_QUESTION = "哪些订单逾期？"
PROD_QUESTION = "计划达成率是多少？"
DELEGATION_EVENT = "open_api_delegation_created"
PROBE_TABLES = (
    "procurement_chase_draft",
    "procurement_chase_line",
    "procurement_rfq_draft",
    "workflow_instance",
    "business_command",
    "approval_task",
)


def useFakeLlm(monkeypatch: Any) -> None:
    import app.services.ai_application_answer as answerModule

    monkeypatch.setattr(answerModule, "createClient", lambda config: FakeLlmClient())


async def adminApp(client: AsyncClient, adminToken: str, appKey: str) -> dict[str, Any]:
    resp = await client.get(
        f"{BASE}/{appKey}", headers={"Authorization": f"Bearer {adminToken}"}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def grantIdOf(detail: dict[str, Any], subjectKey: str) -> int:
    for grant in detail.get("grants", []):
        if grant.get("subjectKey") == subjectKey:
            return int(grant["id"])
    raise AssertionError(f"未找到授权行 {subjectKey}: {detail.get('grants')}")


async def adminPost(
    client: AsyncClient, adminToken: str, path: str, body: dict[str, Any]
):
    return await client.post(
        f"{BASE}/{path}",
        json=body,
        headers={"Authorization": f"Bearer {adminToken}"},
    )


async def runCount(dbSession: AsyncSession) -> int:
    from app.domain.ai_application_models import AiApplicationRun

    rows = (await dbSession.execute(select(AiApplicationRun))).scalars().all()
    return len(rows)


async def auditRows(
    dbSession: AsyncSession, eventType: str | None = None
) -> list[AuditOutbox]:
    stmt = select(AuditOutbox).order_by(AuditOutbox.id)
    if eventType is not None:
        stmt = stmt.where(AuditOutbox.event_type == eventType)
    return list((await dbSession.execute(stmt)).scalars().all())


async def tableCounts(dbSession: AsyncSession) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in PROBE_TABLES:
        value = (await dbSession.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
        counts[table] = int(value)
    return counts


def assertMcpCode(result: dict[str, Any], code: str) -> None:
    """MCP 工具业务拒绝必须携带与 REST 一致的 reason code。"""
    assert result["isError"] is True, result
    assert code in result["text"], result["text"]


def rowKeysDigest(rowKeys: list[str]) -> str:
    import hashlib

    canonical = json.dumps(
        sorted(rowKeys), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = [
    "ADMIN_HEADERS",
    "BASE",
    "DELEGATION_EVENT",
    "FakeLlmClient",
    "OPEN_BASE",
    "PROC_APP",
    "PROC_DATASET",
    "PROD_APP",
    "PROD_DATASET",
    "PROD_INTERNAL_FILTERS",
    "PROD_QUESTION",
    "PROC_QUESTION",
    "PROBE_TABLES",
    "PROD_OPEN_FILTERS",
    "ROLE_PROC",
    "ROLE_PROD",
    "SOURCE_SCHEMA",
    "adminApp",
    "adminPost",
    "assertMcpCode",
    "auditRows",
    "categoryOf",
    "citationTuples",
    "domainPortOn",
    "portSwitch",
    "errorCodeOf",
    "evidenceItemTuples",
    "factTuples",
    "grantIdOf",
    "internalEvidence",
    "internalQuery",
    "internalRun",
    "loginToken",
    "loginTokenFor",
    "mcpAppEvidence",
    "mcpAppQuery",
    "mcpListTools",
    "mcpToolCall",
    "restOpenEvidence",
    "restOpenQuery",
    "rowKeysDigest",
    "runCount",
    "seedAdminBearer",
    "seedSourceWorld",
    "seedStaticWorld",
    "tableCounts",
    "useFakeLlm",
]
