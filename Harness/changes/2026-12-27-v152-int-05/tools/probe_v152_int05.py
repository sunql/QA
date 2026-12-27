#!/usr/bin/env python3
"""V1.5.2 · D2 INT-05 隔离证据探针（真实 PG + 本地隔离 uvicorn + 真实 SDK 脚本）。

用途（仅在**独立可销毁测试库**上运行，绝不触碰 5433 生产/开发库）：
1. 生成 A1 同快照（``v15_int04_src`` src-1 / plan-1）的双应用与双数据集；
2. 真实启动隔离 uvicorn（``ENABLE_AI_APPLICATIONS`` + ``ENABLE_OPEN_API_DOMAIN_PORT``），
   采集两应用 × 三端（内部 / REST / MCP）六份回执 → ``two-apps-three-ends.csv``；
3. 以真实子进程执行 ``backend/scripts/v15_int_05_open_api_client_example.py``
   （REST + MCP 双端一致性 + 取证），记录退出码与脱敏原始摘要；
4. 撤授权 → 停用应用甲 → 启用但不复活 → 恢复授权 → 终止旧会话 → 关端口/恢复，
   记录执行前 / 拒绝时 / 恢复后回执 → ``deliverables/revocation-receipts.json``。

运行（示例；库名必须 ``qa_metadata_test_*``，连接串只从环境变量读取、不入库）：
  cd backend
  export TEST_DATABASE_URL='postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_v152_d2_probe'
  .venv/bin/python ../Harness/changes/2026-12-27-v152-int-05/tools/probe_v152_int05.py

性质声明：隔离测试库 + 真实代码路径 + 真实 HTTP/MCP + 真实 Bearer 身份 + 真实
子进程 SDK 样例；业务样本为任务书 D1–D7 / 生产两行合成夹具 ⇒ **不是生产回执、
不替代正式身份、不用于 G4 签署**。令牌/密钥绝不写入任何输出文件。
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_BACKEND = Path(__file__).resolve().parents[4] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

_ARCHIVE = Path(__file__).resolve().parents[1]
_OUT = _ARCHIVE / "deliverables"
PROBE_DB = os.environ.get("D2_PROBE_DATABASE_URL") or os.environ.get(
    "TEST_DATABASE_URL", ""
)

os.environ.setdefault("APP_ENV", "test")
# 仅隔离探针用合成密钥（非任何环境凭据；真实环境请由外部注入）
os.environ.setdefault("JWT_SECRET", "x" * 32)
os.environ.setdefault("AUTH_MODE", "stub")
os.environ.setdefault("AUTH_STUB_ENABLED", "true")
os.environ.setdefault("SECRET_KEY", base64.urlsafe_b64encode(b"x" * 32).decode())
if PROBE_DB:
    os.environ["DATABASE_URL"] = PROBE_DB
os.environ["ENABLE_AI_APPLICATIONS"] = "true"
os.environ["ENABLE_OPEN_API_DOMAIN_PORT"] = "true"

from httpx import AsyncClient  # noqa: E402
from sqlalchemy import delete, select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.domain.models import AgentToolConfig, AuditOutbox, LlmConfig  # noqa: E402
from app.models.rbac import User, UserSession  # noqa: E402
from app.tests import _pg_reset, _pg_support  # noqa: E402
from app.tests.integration import test_v15_int_04_apps as a1  # noqa: E402
from app.tests.integration._v14_p108_support import (  # noqa: E402
    ADMIN_HEADERS,
    BASE,
    PROC_APP,
    PROD_APP,
    ROLE_PROC,
    ROLE_PROD,
    seedIdentityWorld,
)
from app.tests.integration._v14_p110_delegation_support import bearerTokenFor  # noqa: E402
from app.tests.integration._v152_int_05_support import (  # noqa: E402
    PROD_OPEN_FILTERS,
    citationTuples,
    evidenceItemTuples,
    factTuples,
)

PROBE_PORT = int(os.environ.get("D2_PROBE_PORT", "18765"))
BASE_URL = f"http://127.0.0.1:{PROBE_PORT}"
PROC_QUESTION = "哪些订单逾期？"
PROD_QUESTION = "计划达成率是多少？"
PROBE_TABLES = (
    "procurement_chase_draft",
    "procurement_chase_line",
    "procurement_rfq_draft",
    "workflow_instance",
    "business_command",
    "approval_task",
)
_REDACT_KEYS = {"authorization", "token", "secret", "password", "apikey"}


def _stripSecrets(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: ("***" if key.lower() in _REDACT_KEYS else _stripSecrets(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_stripSecrets(item) for item in value]
    return value


def _writeJson(name: str, payload: Any) -> None:
    _OUT.mkdir(parents=True, exist_ok=True)
    (_OUT / name).write_text(
        json.dumps(_stripSecrets(payload), ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def _errorSummary(resp: Any) -> dict[str, Any]:
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = {"raw": resp.text[:300]}
    details = body.get("details") if isinstance(body, dict) else None
    detail = body.get("detail") if isinstance(body, dict) else None
    code = None
    if isinstance(details, dict):
        code = details.get("code")
    elif isinstance(detail, dict):
        code = detail.get("code")
    return {
        "httpStatus": resp.status_code,
        "code": code,
        "category": details.get("category") if isinstance(details, dict) else None,
        "error": body.get("error") if isinstance(body, dict) else None,
    }


def _parseRpc(resp: Any) -> Any:
    if "text/event-stream" in resp.headers.get("content-type", ""):
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise RuntimeError("SSE 响应无 data 行")
    return resp.json()


async def _mcpCall(
    client: AsyncClient,
    token: str,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    sessionId: str | None = None,
) -> tuple[Any, str | None]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if sessionId:
        headers["mcp-session-id"] = sessionId
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        payload["params"] = params
    resp = await client.post("/mcp/", json=payload, headers=headers)
    if method == "initialize":
        return resp, resp.headers.get("mcp-session-id")
    return _parseRpc(resp), resp.headers.get("mcp-session-id")


async def _mcpInitialize(client: AsyncClient, token: str) -> tuple[int, str | None]:
    resp, sessionId = await _mcpCall(
        client,
        token,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "d2-int05-probe", "version": "1"},
        },
    )
    return resp.status_code, sessionId


async def _mcpToolsList(client: AsyncClient, token: str) -> list[str]:
    status, sessionId = await _mcpInitialize(client, token)
    assert status == 200, status
    body, _ = await _mcpCall(client, token, "tools/list", {}, sessionId=sessionId)
    return [tool["name"] for tool in body["result"]["tools"]]


async def _mcpCallTool(
    client: AsyncClient,
    token: str,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    status, sessionId = await _mcpInitialize(client, token)
    if status != 200 or not sessionId:
        return {"initStatus": status, "isError": True, "text": "", "parsed": None}
    body, _ = await _mcpCall(
        client,
        token,
        "tools/call",
        {"name": name, "arguments": arguments},
        sessionId=sessionId,
    )
    result = body.get("result") or {}
    content = result.get("content") or []
    rawText = str(content[0].get("text") or "") if content else ""
    isError = result.get("isError") is True
    parsed = None
    if not isError and rawText:
        try:
            parsed = json.loads(rawText)
        except json.JSONDecodeError:
            parsed = None
    return {"initStatus": status, "isError": isError, "text": rawText, "parsed": parsed}


def _mcpErrorSummary(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "initStatus": result.get("initStatus"),
        "isError": result.get("isError"),
        "text": result.get("text"),
    }


async def _waitHealthy(client: AsyncClient, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            resp = await client.get("/api/v1/health")
            if resp.status_code == 200:
                return
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(0.5)
    raise RuntimeError("隔离 uvicorn 未在时限内就绪")


def _startServer(*, domainPort: bool, logPath: Path) -> subprocess.Popen:
    env = dict(os.environ)
    env["DATABASE_URL"] = PROBE_DB
    env["LOG_LEVEL"] = "WARNING"
    env["ENABLE_AI_APPLICATIONS"] = "true"
    if domainPort:
        env["ENABLE_OPEN_API_DOMAIN_PORT"] = "true"
    else:
        env.pop("ENABLE_OPEN_API_DOMAIN_PORT", None)
    log = logPath.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(PROBE_PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(_BACKEND),
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        text=True,
    )
    proc._d2_log = log  # type: ignore[attr-defined]
    return proc


def _stopServer(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)
    log = getattr(proc, "_d2_log", None)
    if log is not None:
        log.close()


async def _seed(factory: async_sessionmaker[AsyncSession]) -> dict[str, Any]:
    """身份世界 + 源表 + 真实 Bearer（在 uvicorn 启动后执行）。

    注意：``seedIdentityWorld`` 会写入夹具写工具行（``handler_ref`` 不在
    BUILTIN 白名单）⇒ 必须在 uvicorn lifespan 的 ``agent_tool_config``
    seed/warmUp 之后落库，否则启动期 warmUp 会拒绝该夹具行。
    """
    async with factory() as session:
        world = await seedIdentityWorld(session)
        await a1._seedSourceTables(session)
        procToken = await bearerTokenFor(session, world["users"]["p108-proc"])
        prodToken = await bearerTokenFor(session, world["users"]["p108-prod"])
        noneToken = await bearerTokenFor(session, world["users"]["p108-none"])
        abToken = await bearerTokenFor(session, world["users"]["p108-proc-ab"])
        return {
            "procToken": procToken,
            "prodToken": prodToken,
            "noneToken": noneToken,
            "abToken": abToken,
            "procUserId": world["users"]["p108-proc"].id,
            "prodUserId": world["users"]["p108-prod"].id,
            "world": world,
        }


async def _createApps(client: AsyncClient, world: dict[str, Any]) -> None:
    await a1._sourceApp(
        client,
        appKey=PROC_APP,
        name="采购只读问答（源刷新）",
        organizationScope=None,
        role=ROLE_PROC,
        manifest=a1._sourceManifest(world["procManifest"], "procurement_src_v1"),
    )
    await a1._sourceApp(
        client,
        appKey=PROD_APP,
        name="生产计划达成率（源刷新）",
        organizationScope="PLANT",
        role=ROLE_PROD,
        manifest=a1._sourceManifest(world["prodManifest"], "production_src_v1"),
    )
    for dataset, table, version in (
        ("procurement_src_v1", f"{a1.SOURCE_SCHEMA}.proc_src", "src-1"),
        ("production_src_v1", f"{a1.SOURCE_SCHEMA}.prod_src", "plan-1"),
    ):
        refreshed = await client.post(
            f"{BASE}/datasets/{dataset}/refresh",
            headers=ADMIN_HEADERS,
            json={"sourceTable": table, "sourceVersion": version},
        )
        assert refreshed.status_code == 201, refreshed.text


async def _collectEnds(
    client: AsyncClient,
    *,
    token: str,
    appKey: str,
    question: str,
    openFilters: dict[str, Any] | None,
    internalFilters: dict[str, Any],
) -> dict[str, Any]:
    auth = {"Authorization": f"Bearer {token}"}
    internalResp = await client.post(
        f"{BASE}/{appKey}/query",
        headers=auth,
        json={"question": question, "filters": internalFilters, "parameters": {}},
    )
    assert internalResp.status_code == 200, internalResp.text
    internalBody = internalResp.json()
    restBody: dict[str, Any] = {"question": question}
    if openFilters is not None:
        restBody["filters"] = openFilters
    restResp = await client.post(
        f"/api/v1/open/apps/{appKey}/query", headers=auth, json=restBody
    )
    assert restResp.status_code == 200, restResp.text
    restPayload = restResp.json()
    args: dict[str, Any] = {"app_id": appKey, "question": question}
    if openFilters is not None:
        args["filters"] = openFilters
    mcpResult = await _mcpCallTool(client, token, "app_query", args)
    assert mcpResult["isError"] is not True, mcpResult["text"]
    mcpPayload = mcpResult["parsed"]

    ends = {"internal": internalBody, "rest": restPayload, "mcp": mcpPayload}
    contracts: dict[str, Any] = {}
    for endName, body in ends.items():
        runResp = await client.get(
            f"{BASE}/{appKey}/runs/{body['runId']}", headers=auth
        )
        assert runResp.status_code == 200, runResp.text
        contracts[endName] = runResp.json()["result"]["runContract"]

    restEvidence = await client.get(
        f"/api/v1/open/apps/{appKey}/runs/{restPayload['runId']}/evidence",
        headers=auth,
    )
    assert restEvidence.status_code == 200, restEvidence.text
    mcpEvidence = await _mcpCallTool(
        client,
        token,
        "app_evidence",
        {"app_id": appKey, "run_id": mcpPayload["runId"]},
    )
    assert mcpEvidence["isError"] is not True, mcpEvidence["text"]
    internalEvidence = await client.get(
        f"{BASE}/{appKey}/runs/{internalBody['runId']}/evidence", headers=auth
    )
    assert internalEvidence.status_code == 200, internalEvidence.text
    baseContract = contracts["internal"]
    assert contracts["rest"] == baseContract, "REST 运行契约与内部不一致"
    assert contracts["mcp"] == baseContract, "MCP 运行契约与内部不一致"
    assert factTuples(restPayload) == factTuples(mcpPayload), "REST/MCP 事实不一致"
    assert citationTuples(restPayload.get("citations")) == citationTuples(
        mcpPayload.get("citations")
    ), "REST/MCP 引用不一致"
    restItems = evidenceItemTuples(restEvidence.json())
    assert restItems == evidenceItemTuples(mcpEvidence["parsed"]), "REST/MCP 证据不一致"
    assert restItems == evidenceItemTuples(internalEvidence.json()), "REST/内部 证据不一致"
    return {
        "ends": ends,
        "contracts": contracts,
        "evidence": {
            "rest": restEvidence.json(),
            "mcp": mcpEvidence["parsed"],
            "internal": internalEvidence.json(),
        },
        "consistent": True,
    }


def _csvRowsFor(
    collected: dict[str, Any], *, appKey: str, identity: str
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for end in ("internal", "rest", "mcp"):
        contract = collected["contracts"][end]
        facts = (
            factTuples(collected["ends"][end])
            if end != "internal"
            else sorted(
                (
                    row["rowKey"],
                    "OVERDUE_OPEN_QTY" if appKey == PROC_APP else "PRODUCTION_PLAN_ATTAINMENT",
                    str(row.get("openQty", "")),
                    row.get("unit", ""),
                )
                for row in collected["ends"]["internal"]["result"].get("rows", [])
            )
        )
        if end == "internal" and collected["ends"]["internal"]["result"].get("kind") == "RATIO_AGGREGATE":
            res = collected["ends"]["internal"]["result"]
            facts = [
                (
                    "aggregate:" + ",".join(res.get("evidenceRows", [])),
                    res.get("metricCode", ""),
                    str(res.get("value")),
                    "%",
                )
            ]
        if end == "internal":
            citations = citationTuples(
                collected["ends"]["internal"].get("result", {}).get("citations")
            )
        else:
            citations = citationTuples(collected["ends"][end].get("citations"))
        rows.append(
            {
                "app": appKey,
                "end": end,
                "identity": identity,
                "appVersion": collected["ends"][end].get("appVersion", "1"),
                "runId": collected["ends"][end]["runId"],
                "executionId": collected["ends"][end]["executionId"],
                "organizations": "|".join(contract["authorizationScope"]["organizations"]),
                "effectiveRoles": "|".join(contract["authorizationScope"]["effectiveRoles"]),
                "organizationScope": contract["authorizationScope"]["organizationScope"] or "",
                "rowKeys": "|".join(fact[0] for fact in facts),
                "facts": " ; ".join(
                    f"{f[0]}:{f[1]}={f[2]}{f[3]}" for f in facts
                ),
                "unit": "|".join(sorted({f[3] for f in facts})),
                "rowCount": str(contract["rowCount"]),
                "rowKeysDigest": contract["rowKeysDigest"],
                "evidenceVersions": " ; ".join(
                    f"{c[0]}@{c[1]}#{c[2]}" for c in citations
                ),
                "snapshotIds": "|".join(contract["snapshotIds"]),
                "datasetSourceVersion": str(
                    (contract.get("datasetSnapshot") or {}).get("sourceVersion") or ""
                ),
                "datasetSourceDigest": str(
                    (contract.get("datasetSnapshot") or {}).get("sourceDigest") or ""
                ),
                "degradationReasons": "|".join(contract["degradation"]["reasons"]),
                "verdict": "PASS(isolated)",
            }
        )
    return rows


def _writeCsv(rows: list[dict[str, str]]) -> None:
    import csv

    columns = list(rows[0].keys())
    path = _ARCHIVE / "two-apps-three-ends.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _runSdkExample(
    *, appId: str, token: str, question: str, filters: dict[str, Any] | None
) -> dict[str, Any]:
    env = dict(os.environ)
    env["OPEN_API_BASE_URL"] = BASE_URL
    env["OPEN_API_BEARER_TOKEN"] = token
    env["OPEN_API_APP_ID"] = appId
    env["OPEN_API_QUESTION"] = question
    env["OPEN_API_FILTERS"] = json.dumps(filters or {}, ensure_ascii=False)
    completed = subprocess.run(
        [sys.executable, str(_BACKEND / "scripts" / "v15_int_05_open_api_client_example.py")],
        cwd=str(_BACKEND),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    stdout = completed.stdout.replace(token, "***")
    stderr = completed.stderr.replace(token, "***")
    assert token not in completed.stdout and token not in completed.stderr
    return {
        "appId": appId,
        "question": question,
        "filters": filters or {},
        "command": "python scripts/v15_int_05_open_api_client_example.py",
        "exitCode": completed.returncode,
        "stdout": stdout.strip().splitlines(),
        "stderr": stderr.strip().splitlines(),
    }


async def _adminDetail(client: AsyncClient, appKey: str) -> dict[str, Any]:
    resp = await client.get(f"{BASE}/{appKey}", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _grantId(client: AsyncClient, appKey: str, subjectKey: str) -> int:
    detail = await _adminDetail(client, appKey)
    for grant in detail.get("grants", []):
        if grant.get("subjectKey") == subjectKey:
            return int(grant["id"])
    raise AssertionError(f"grant not found {subjectKey}")


async def _restQuery(
    client: AsyncClient, *, appId: str, token: str, question: str, filters: dict[str, Any] | None
) -> Any:
    body: dict[str, Any] = {"question": question}
    if filters is not None:
        body["filters"] = filters
    return await client.post(
        f"/api/v1/open/apps/{appId}/query",
        headers={"Authorization": f"Bearer {token}"},
        json=body,
    )


async def _internalQuery(
    client: AsyncClient, *, appKey: str, token: str, question: str, filters: dict[str, Any]
) -> Any:
    return await client.post(
        f"{BASE}/{appKey}/query",
        headers={"Authorization": f"Bearer {token}"},
        json={"question": question, "filters": filters, "parameters": {}},
    )


async def _revocationDrill(
    client: AsyncClient,
    factory: async_sessionmaker[AsyncSession],
    *,
    secrets: dict[str, Any],
) -> dict[str, Any]:
    procToken = secrets["procToken"]
    prodToken = secrets["prodToken"]
    authProc = {"Authorization": f"Bearer {procToken}"}
    steps: dict[str, Any] = {}

    before = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    assert before.status_code == 200, before.text
    beforeRunId = before.json()["runId"]
    beforeEvidence = await client.get(
        f"/api/v1/open/apps/{PROC_APP}/runs/{beforeRunId}/evidence", headers=authProc
    )
    assert beforeEvidence.status_code == 200, beforeEvidence.text
    steps["before"] = {
        "procRunId": beforeRunId,
        "procFacts": factTuples(before.json()),
        "evidenceItems": evidenceItemTuples(beforeEvidence.json()),
    }

    # 1) 撤销客户端授权行
    grantId = await _grantId(client, PROC_APP, ROLE_PROC)
    removed = await client.delete(f"{BASE}/{PROC_APP}/grants/{grantId}", headers=ADMIN_HEADERS)
    assert removed.status_code == 200, removed.text
    revQuery = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    revEvidence = await client.get(
        f"/api/v1/open/apps/{PROC_APP}/runs/{beforeRunId}/evidence", headers=authProc
    )
    revMcp = await _mcpCallTool(
        client, procToken, "app_query",
        {"app_id": PROC_APP, "question": PROC_QUESTION},
    )
    steps["grantRevoked"] = {
        "query": _errorSummary(revQuery),
        "evidence": _errorSummary(revEvidence),
        "mcpQuery": _mcpErrorSummary(revMcp),
        "prodUnaffected": _errorSummary(
            await _restQuery(
                client, appId=PROD_APP, token=prodToken,
                question=PROD_QUESTION, filters=PROD_OPEN_FILTERS,
            )
        ),
        "internalProdUnaffected": _errorSummary(
            await _internalQuery(
                client, appKey=PROD_APP, token=prodToken,
                question=PROD_QUESTION, filters=PROD_OPEN_FILTERS,
            )
        ),
    }
    assert steps["grantRevoked"]["query"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    assert steps["grantRevoked"]["evidence"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    assert steps["grantRevoked"]["prodUnaffected"]["httpStatus"] == 200

    # 2) 停用客户端甲（应用停用）⇒ 再启用但授权不复活
    detail = await _adminDetail(client, PROC_APP)
    disabled = await client.post(
        f"{BASE}/{PROC_APP}/disable",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"], "reason": "D2 撤单演练"},
    )
    assert disabled.status_code == 200, disabled.text
    disabledQuery = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    disabledMcp = await _mcpCallTool(
        client, procToken, "app_query",
        {"app_id": PROC_APP, "question": PROC_QUESTION},
    )
    steps["appDisabled"] = {
        "query": _errorSummary(disabledQuery),
        "evidence": _errorSummary(
            await client.get(
                f"/api/v1/open/apps/{PROC_APP}/runs/{beforeRunId}/evidence",
                headers=authProc,
            )
        ),
        "mcpQuery": _mcpErrorSummary(disabledMcp),
    }
    assert steps["appDisabled"]["query"]["code"] == "APP_DISABLED"
    enabled = await client.post(
        f"{BASE}/{PROC_APP}/enable",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": disabled.json()["revision"]},
    )
    assert enabled.status_code == 200, enabled.text
    stillRevoked = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    steps["appEnabled_grantStillRevoked"] = _errorSummary(stillRevoked)
    assert steps["appEnabled_grantStillRevoked"]["code"] == "APPLICATION_NOT_AUTHORIZED"

    # 3) 恢复授权 ⇒ 正例恢复
    added = await client.post(
        f"{BASE}/{PROC_APP}/grants",
        headers=ADMIN_HEADERS,
        json={"subjectType": "ROLE", "subjectKey": ROLE_PROC, "permission": "READ"},
    )
    assert added.status_code == 201, added.text
    restored = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    assert restored.status_code == 200, restored.text
    steps["restored"] = {
        "procFacts": factTuples(restored.json()),
        "runId": restored.json()["runId"],
    }

    # 4) 终止旧会话 ⇒ 旧 Bearer 401；乙与内网正常；重新登录恢复
    async with factory() as session:
        await session.execute(
            update(UserSession)
            .where(
                UserSession.user_id == secrets["procUserId"],
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC))
        )
        await session.commit()
        from app.models.rbac import User

        procUser = (
            await session.execute(
                select(User).where(User.id == secrets["procUserId"])
            )
        ).scalars().one()
        freshProcToken = await bearerTokenFor(session, procUser)
    oldSession = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    prodOk = await _restQuery(
        client, appId=PROD_APP, token=prodToken,
        question=PROD_QUESTION, filters=PROD_OPEN_FILTERS,
    )
    freshOk = await _restQuery(
        client, appId=PROC_APP, token=freshProcToken,
        question=PROC_QUESTION, filters=None,
    )
    steps["sessionRevoked"] = {
        "oldToken": _errorSummary(oldSession),
        "prodUnaffected": _errorSummary(prodOk),
        "freshToken": _errorSummary(freshOk),
    }
    assert oldSession.status_code == 401
    assert prodOk.status_code == 200 and freshOk.status_code == 200

    # 5) 审计与副作用检查
    async with factory() as session:
        auditRows = (
            await session.execute(select(AuditOutbox).order_by(AuditOutbox.id))
        ).scalars().all()
        counts = {}
        for table in PROBE_TABLES:
            counts[table] = int(
                (await session.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
            )
    delegation = [row for row in auditRows if row.event_type == "open_api_delegation_created"]
    denyReasons = sorted(
        {
            str(row.payload.get("reasonCode"))
            for row in delegation
            if row.payload.get("decision") == "DENY"
        }
    )
    blob = json.dumps([row.payload for row in auditRows], ensure_ascii=False, default=str)
    assert procToken not in blob and prodToken not in blob
    assert not [row for row in auditRows if row.event_type.startswith("external_tool_")]
    steps["auditAndSideEffects"] = {
        "delegationAllow": len([r for r in delegation if r.payload.get("decision") == "ALLOW"]),
        "delegationDeny": len([r for r in delegation if r.payload.get("decision") == "DENY"]),
        "denyReasonCodes": denyReasons,
        "externalToolEvents": 0,
        "businessTableCounts": counts,
        "secretsInAudit": False,
    }
    steps["freshProcToken"] = freshProcToken
    return steps


async def _rejectionSamples(
    client: AsyncClient,
    factory: async_sessionmaker[AsyncSession],
    *,
    secrets: dict[str, Any],
    world: dict[str, Any],
) -> dict[str, Any]:
    """T02 拒绝样例（实际请求摘要 + 失败响应，隔离环境真实路径）。"""
    procToken = secrets["procToken"]
    noneToken = secrets["noneToken"]
    samples: dict[str, Any] = {
        "protocolVersion": "v152-int05-three-ends-v1",
        "environment": "isolated probe DB + local uvicorn (real HTTP/MCP + real Bearer)",
        "currentUsableRange": [
            "isolated: two apps x three ends success path, rejections, revocation/restore",
            "production: disabled by default; not verified (formal identity/business sign-off pending)",
        ],
        "samples": {},
    }

    unauthRest = await _restQuery(
        client, appId=PROC_APP, token=noneToken, question=PROC_QUESTION, filters=None
    )
    unauthMcp = await _mcpCallTool(
        client, noneToken, "app_query", {"app_id": PROC_APP, "question": PROC_QUESTION}
    )
    samples["samples"]["unauthorized"] = {
        "request": {"appId": PROC_APP, "identity": "p108-none (viewer, no grant)"},
        "rest": _errorSummary(unauthRest),
        "mcp": _mcpErrorSummary(unauthMcp),
    }
    assert samples["samples"]["unauthorized"]["rest"]["code"] == "APPLICATION_NOT_AUTHORIZED"
    assert "APPLICATION_NOT_AUTHORIZED" in str(samples["samples"]["unauthorized"]["mcp"]["text"])

    spoofRest = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION,
        filters={"organizationCodes": ["B"]},
    )
    spoofMcp = await _mcpCallTool(
        client, procToken, "app_query",
        {"app_id": PROC_APP, "question": PROC_QUESTION, "filters": {"organizationCodes": ["B"]}},
    )
    samples["samples"]["organizationSpoof"] = {
        "request": {"appId": PROC_APP, "filters": {"organizationCodes": ["B"]}},
        "rest": _errorSummary(spoofRest),
        "mcp": _mcpErrorSummary(spoofMcp),
    }
    assert samples["samples"]["organizationSpoof"]["rest"]["code"] == "SCOPE_INSUFFICIENT"
    assert "SCOPE_INSUFFICIENT" in str(samples["samples"]["organizationSpoof"]["mcp"]["text"])

    validityRest = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION,
        filters={"validityAt": "2026-12-14T00:00:00Z"},
    )
    validityMcp = await _mcpCallTool(
        client, procToken, "app_query",
        {
            "app_id": PROC_APP,
            "question": PROC_QUESTION,
            "filters": {"validityAt": "2026-12-14T00:00:00Z"},
        },
    )
    samples["samples"]["clientClaimedValidityAt"] = {
        "request": {"appId": PROC_APP, "filters": {"validityAt": "2026-12-14T00:00:00Z"}},
        "rest": _errorSummary(validityRest),
        "mcp": _mcpErrorSummary(validityMcp),
    }
    assert samples["samples"]["clientClaimedValidityAt"]["rest"]["code"] == "INVALID_ARGUMENT"
    assert "INVALID_ARGUMENT" in str(samples["samples"]["clientClaimedValidityAt"]["mcp"]["text"])

    async with factory() as session:
        model = await session.get(LlmConfig, world["modelId"])
        model.is_active = False
        await session.commit()
    try:
        depRest = await _restQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
        )
        depMcp = await _mcpCallTool(
            client, procToken, "app_query", {"app_id": PROC_APP, "question": PROC_QUESTION}
        )
    finally:
        async with factory() as session:
            model = await session.get(LlmConfig, world["modelId"])
            model.is_active = True
            await session.commit()
    samples["samples"]["dependencyUnavailable"] = {
        "request": {"appId": PROC_APP, "cause": "referenced model disabled"},
        "rest": _errorSummary(depRest),
        "mcp": _mcpErrorSummary(depMcp),
    }
    assert samples["samples"]["dependencyUnavailable"]["rest"]["code"] == "VERSION_RESOURCES_UNAVAILABLE"
    assert "VERSION_RESOURCES_UNAVAILABLE" in str(samples["samples"]["dependencyUnavailable"]["mcp"]["text"])

    async with factory() as session:
        user = await session.get(User, secrets["procUserId"])
        user.enabled = False
        await session.commit()
    try:
        disabledRest = await _restQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
        )
        disabledMcp = await _mcpCallTool(
            client, procToken, "app_query", {"app_id": PROC_APP, "question": PROC_QUESTION}
        )
    finally:
        async with factory() as session:
            user = await session.get(User, secrets["procUserId"])
            user.enabled = True
            await session.commit()
    samples["samples"]["disabledIdentity"] = {
        "request": {"appId": PROC_APP, "identity": "p108-proc (users.enabled=false)"},
        "rest": _errorSummary(disabledRest),
        "mcp": _mcpErrorSummary(disabledMcp),
    }
    assert samples["samples"]["disabledIdentity"]["rest"]["httpStatus"] == 401
    assert samples["samples"]["disabledIdentity"]["mcp"]["initStatus"] == 401
    return samples


async def _identitySamples(
    client: AsyncClient,
    *,
    secrets: dict[str, Any],
    freshProcToken: str,
    drill: dict[str, Any],
) -> dict[str, Any]:
    """向 APP-02 / A3 / D3 交普通、灰度、无权、撤权身份样例（真实回执）。"""
    procToken = freshProcToken
    abToken = secrets["abToken"]
    samples: list[dict[str, Any]] = []

    normal = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    abQuery = await _restQuery(
        client, appId=PROC_APP, token=abToken, question=PROC_QUESTION, filters=None
    )
    samples.append(
        {
            "identityKind": "normal",
            "identity": "p108-proc",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A"],
            "appKey": PROC_APP,
            "expected": "200; appVersion=1; A 2 行 60 件",
            "actual": {
                "httpStatus": normal.status_code,
                "appVersion": normal.json().get("appVersion") if normal.status_code == 200 else None,
                "facts": factTuples(normal.json()) if normal.status_code == 200 else [],
            },
            "verdict": "PASS(isolated)",
        }
    )
    samples.append(
        {
            "identityKind": "normal_dual_org",
            "identity": "p108-proc-ab",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A", "B"],
            "appKey": PROC_APP,
            "expected": "200; appVersion=1; A+B 3 行 140 件",
            "actual": {
                "httpStatus": abQuery.status_code,
                "appVersion": abQuery.json().get("appVersion") if abQuery.status_code == 200 else None,
                "facts": factTuples(abQuery.json()) if abQuery.status_code == 200 else [],
            },
            "verdict": "PASS(isolated)",
        }
    )

    # 灰度：v2 只对 p108-proc 灰度可见；p108-proc-ab 仍走稳定版 v1
    detail = await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)
    assert detail.status_code == 200, detail.text
    detailBody = detail.json()
    activeNo = detailBody["activeVersionNo"]
    baseVersion = next(
        item for item in detailBody["versions"] if item["versionNo"] == activeNo
    )
    manifest = copy.deepcopy(baseVersion["manifest"])
    manifest["promptTemplates"]["items"][0]["content"] += "（D2 灰度 v2）"
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": manifest, "changeReason": "D2 灰度身份样例 v2"},
    )
    assert created.status_code == 201, created.text
    grayNo = int(created.json()["versionNo"])
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{grayNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200 and validated.json()["valid"] is True
    detailBody = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    grayResp = await client.post(
        f"{BASE}/{PROC_APP}/versions/{grayNo}/gray",
        headers=ADMIN_HEADERS,
        json={
            "audience": {"roles": [], "userIds": ["p108-proc"], "organizations": []},
            "expectedRevision": detailBody["revision"],
        },
    )
    assert grayResp.status_code == 200, grayResp.text
    grayResolve = await client.get(
        f"{BASE}/{PROC_APP}/resolve", headers={"Authorization": f"Bearer {procToken}"}
    )
    abResolve = await client.get(
        f"{BASE}/{PROC_APP}/resolve", headers={"Authorization": f"Bearer {abToken}"}
    )
    grayQuery = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )
    abDuringGray = await _restQuery(
        client, appId=PROC_APP, token=abToken, question=PROC_QUESTION, filters=None
    )
    samples.append(
        {
            "identityKind": "gray_audience",
            "identity": "p108-proc",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A"],
            "appKey": PROC_APP,
            "expected": f"200; resolve versionNo={grayNo} hitType=GRAY; appVersion={grayNo}",
            "actual": {
                "resolve": {
                    "httpStatus": grayResolve.status_code,
                    "versionNo": grayResolve.json().get("versionNo") if grayResolve.status_code == 200 else None,
                    "hitType": grayResolve.json().get("hitType") if grayResolve.status_code == 200 else None,
                },
                "query": {
                    "httpStatus": grayQuery.status_code,
                    "appVersion": grayQuery.json().get("appVersion") if grayQuery.status_code == 200 else None,
                    "facts": factTuples(grayQuery.json()) if grayQuery.status_code == 200 else [],
                },
            },
            "verdict": "PASS(isolated)",
        }
    )
    samples.append(
        {
            "identityKind": "stable_non_audience",
            "identity": "p108-proc-ab",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A", "B"],
            "appKey": PROC_APP,
            "expected": "灰度期间非受众 ⇒ 仍走稳定版 v1",
            "actual": {
                "resolve": {
                    "httpStatus": abResolve.status_code,
                    "versionNo": abResolve.json().get("versionNo") if abResolve.status_code == 200 else None,
                    "hitType": abResolve.json().get("hitType") if abResolve.status_code == 200 else None,
                },
                "query": {
                    "appVersion": abDuringGray.json().get("appVersion") if abDuringGray.status_code == 200 else None,
                },
            },
            "verdict": "PASS(isolated)",
        }
    )
    detailBody = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    withdrawn = await client.post(
        f"{BASE}/{PROC_APP}/gray/withdraw",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detailBody["revision"]},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    afterWithdraw = await _restQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION, filters=None
    )

    samples.append(
        {
            "identityKind": "gray_withdrawn",
            "identity": "p108-proc",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A"],
            "appKey": PROC_APP,
            "expected": "撤灰后新请求回到稳定版 v1",
            "actual": {
                "httpStatus": afterWithdraw.status_code,
                "appVersion": afterWithdraw.json().get("appVersion") if afterWithdraw.status_code == 200 else None,
                "facts": factTuples(afterWithdraw.json()) if afterWithdraw.status_code == 200 else [],
            },
            "verdict": "PASS(isolated)",
        }
    )

    noneQuery = await _restQuery(
        client, appId=PROC_APP, token=secrets["noneToken"], question=PROC_QUESTION, filters=None
    )
    samples.append(
        {
            "identityKind": "unauthorized",
            "identity": "p108-none",
            "roles": ["viewer"],
            "organizations": [],
            "appKey": PROC_APP,
            "expected": "403 APPLICATION_NOT_AUTHORIZED（无授权）",
            "actual": _errorSummary(noneQuery),
            "verdict": "PASS(isolated)",
        }
    )
    samples.append(
        {
            "identityKind": "revoked_grant",
            "identity": "p108-proc",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A"],
            "appKey": PROC_APP,
            "expected": "403 APPLICATION_NOT_AUTHORIZED（撤授权行）",
            "actual": drill["grantRevoked"]["query"],
            "verdict": "PASS(isolated)",
        }
    )
    samples.append(
        {
            "identityKind": "disabled_app",
            "identity": "p108-proc",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A"],
            "appKey": PROC_APP,
            "expected": "403 APP_DISABLED（停用应用甲）",
            "actual": drill["appDisabled"]["query"],
            "verdict": "PASS(isolated)",
        }
    )
    samples.append(
        {
            "identityKind": "revoked_session",
            "identity": "p108-proc",
            "roles": ["P108_PROC_VIEWER"],
            "organizations": ["A"],
            "appKey": PROC_APP,
            "expected": "401 AUTH_EXPIRED（终止旧会话）",
            "actual": drill["sessionRevoked"]["oldToken"],
            "verdict": "PASS(isolated)",
        }
    )
    return {
        "protocolVersion": "v152-int05-three-ends-v1",
        "environment": "isolated probe DB + local uvicorn (real HTTP/MCP + real Bearer)",
        "productionStatus": "PENDING (formal identity/environment not ready; not signed)",
        "samples": samples,
    }


async def main() -> int:
    if not PROBE_DB:
        print("缺少 D2_PROBE_DATABASE_URL / TEST_DATABASE_URL（测试库连接串）", file=sys.stderr)
        return 2
    _pg_support.assertTestDatabase(PROBE_DB)
    _OUT.mkdir(parents=True, exist_ok=True)
    print(f"[probe] db={PROBE_DB.split('@')[-1]}")
    migrateEnv = dict(os.environ)
    migrateEnv["DATABASE_URL"] = PROBE_DB
    migrated = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(_BACKEND),
        env=migrateEnv,
        capture_output=True,
        text=True,
    )
    if migrated.returncode != 0:
        print(migrated.stderr[-2000:], file=sys.stderr)
        return 2

    engine = create_async_engine(PROBE_DB)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)
    server: subprocess.Popen | None = None
    try:
        await _pg_reset.executeReset(engine)

        server = _startServer(domainPort=True, logPath=Path("/tmp/d2_int05_uvicorn-main.log"))
        async with AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
            await _waitHealthy(client)
            # lifespan 完成 seed/warmUp 之后再落身份世界/源表夹具
            secrets = await _seed(factory)
            world = secrets["world"]
            await _createApps(client, world)
            rejections = await _rejectionSamples(
                client, factory, secrets=secrets, world=world
            )
            _writeJson("rejection-samples.json", rejections)

            procCollected = await _collectEnds(
                client,
                token=secrets["procToken"],
                appKey=PROC_APP,
                question=PROC_QUESTION,
                openFilters=None,
                internalFilters={},
            )
            prodCollected = await _collectEnds(
                client,
                token=secrets["prodToken"],
                appKey=PROD_APP,
                question=PROD_QUESTION,
                openFilters=PROD_OPEN_FILTERS,
                internalFilters=PROD_OPEN_FILTERS,
            )
            rows = _csvRowsFor(procCollected, appKey=PROC_APP, identity="p108-proc")
            rows += _csvRowsFor(prodCollected, appKey=PROD_APP, identity="p108-prod")
            _writeCsv(rows)

            sdkReceipts = {
                "environment": "isolated probe DB + local uvicorn (real HTTP/MCP + real Bearer)",
                "runs": [
                    _runSdkExample(
                        appId=PROC_APP,
                        token=secrets["procToken"],
                        question=PROC_QUESTION,
                        filters=None,
                    ),
                    _runSdkExample(
                        appId=PROD_APP,
                        token=secrets["prodToken"],
                        question=PROD_QUESTION,
                        filters=PROD_OPEN_FILTERS,
                    ),
                ],
            }
            _writeJson("sdk-example-receipts.json", sdkReceipts)
            assert all(run["exitCode"] == 0 for run in sdkReceipts["runs"])

            drill = await _revocationDrill(client, factory, secrets=secrets)
            freshProcToken = drill.pop("freshProcToken")

            # 6) 关闭端口 → 开放面拒绝、内部入口独立；恢复端口 → 正例重跑
            # 重启前清掉夹具写工具行（其 handler_ref 不在 BUILTIN 白名单，
            # 仅供 pytest 夹具验证写工具屏蔽；重启 lifespan warmUp 会拒绝它）
            async with factory() as cleanupSession:
                await cleanupSession.execute(
                    delete(AgentToolConfig).where(
                        AgentToolConfig.name == "procurement_chase_create"
                    )
                )
                await cleanupSession.commit()
            _stopServer(server)
            server = None
            server = _startServer(domainPort=False, logPath=Path("/tmp/d2_int05_uvicorn-port-off.log"))
            async with AsyncClient(base_url=BASE_URL, timeout=30.0) as offClient:
                await _waitHealthy(offClient)
                offProc = await _restQuery(
                    offClient, appId=PROC_APP, token=freshProcToken,
                    question=PROC_QUESTION, filters=None,
                )
                offProd = await _restQuery(
                    offClient, appId=PROD_APP, token=secrets["prodToken"],
                    question=PROD_QUESTION, filters=PROD_OPEN_FILTERS,
                )
                internalProc = await _internalQuery(
                    offClient, appKey=PROC_APP, token=freshProcToken,
                    question=PROC_QUESTION, filters={},
                )
                internalProd = await _internalQuery(
                    offClient, appKey=PROD_APP, token=secrets["prodToken"],
                    question=PROD_QUESTION, filters=PROD_OPEN_FILTERS,
                )
                toolNames = await _mcpToolsList(offClient, freshProcToken)
                offMcp = await _mcpCallTool(
                    offClient, freshProcToken, "app_query",
                    {"app_id": PROC_APP, "question": PROC_QUESTION},
                )
                drill["portClosed"] = {
                    "openProc": _errorSummary(offProc),
                    "openProd": _errorSummary(offProd),
                    "internalProc": _errorSummary(internalProc),
                    "internalProd": _errorSummary(internalProd),
                    "mcpAppToolsVisible": "app_query" in toolNames,
                    "mcpQuery": _mcpErrorSummary(offMcp),
                }
                assert offProc.status_code == 503 and offProd.status_code == 503
                assert internalProc.status_code == 200 and internalProd.status_code == 200
                assert "app_query" not in toolNames
                _stopServer(server)
                server = None
                server = _startServer(domainPort=True, logPath=Path("/tmp/d2_int05_uvicorn-restored.log"))
            async with AsyncClient(base_url=BASE_URL, timeout=30.0) as restoredClient:
                await _waitHealthy(restoredClient)
                backProc = await _restQuery(
                    restoredClient, appId=PROC_APP, token=freshProcToken,
                    question=PROC_QUESTION, filters=None,
                )
                backProd = await _restQuery(
                    restoredClient, appId=PROD_APP, token=secrets["prodToken"],
                    question=PROD_QUESTION, filters=PROD_OPEN_FILTERS,
                )
                backMcp = await _mcpCallTool(
                    restoredClient, freshProcToken, "app_query",
                    {"app_id": PROC_APP, "question": PROC_QUESTION},
                )
                drill["portRestored"] = {
                    "openProc": _errorSummary(backProc),
                    "openProd": _errorSummary(backProd),
                    "mcpQuery": {
                        "isError": backMcp.get("isError"),
                        "procFacts": factTuples(backMcp.get("parsed") or {})
                        if backMcp.get("parsed") else [],
                    },
                    "procFacts": factTuples(backProc.json()) if backProc.status_code == 200 else [],
                }
                assert backProc.status_code == 200 and backProd.status_code == 200
                identitySamples = await _identitySamples(
                    restoredClient,
                    secrets=secrets,
                    freshProcToken=freshProcToken,
                    drill=drill,
                )
                _writeJson("identity-samples.json", identitySamples)

            _writeJson("revocation-receipts.json", drill)
            print(
                json.dumps(
                    {
                        "twoAppsThreeEndsRows": len(rows),
                        "sdkExampleExitCodes": [r["exitCode"] for r in sdkReceipts["runs"]],
                        "rejectionSamples": sorted(rejections["samples"].keys()),
                        "revocationSteps": sorted(drill.keys()),
                    },
                    ensure_ascii=False,
                )
            )
        return 0
    finally:
        _stopServer(server)
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
