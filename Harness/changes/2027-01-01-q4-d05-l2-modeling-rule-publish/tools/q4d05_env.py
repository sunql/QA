"""Q4-D05 · 隔离实测环境（真实 PG 5434 + 完整 ASGI API 链路 + 身份头注入）。

- 目标库：``localhost:5434 / qa_metadata_test_q4d05``（本包专用，5433 只读克隆）；
- 身份：真实 DB 用户（admin / sunql / platuser / demo_procurement / l2_reader），
  经 stub 头 ``X-User-Id`` 注入（依赖层解析，role 以 DB 为准）；
- 所有请求/响应写入 ``logs/requests.jsonl``（脱敏：不写口令/密钥）。
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
BACKEND = REPO / "backend"
PKG = Path(__file__).resolve().parents[1]
LOGS = PKG / "logs"
EVIDENCE = PKG / "evidence"
ARTIFACTS = PKG / "artifacts"
for _d in (LOGS, EVIDENCE, ARTIFACTS):
    _d.mkdir(parents=True, exist_ok=True)

EXPECTED_DB_SUFFIX = "/qa_metadata_test_q4d05"

#: 开关（与 main.py / _testapp.py 同一组 env；只影响本进程）
FLAGS = {
    "ENABLE_ONTOLOGY_MODELING": "true",
    "ENABLE_KNOWLEDGE_DRAFT": "true",
    "ENABLE_SEMANTIC_RELEASE": "true",
    "ENABLE_AI_APPLICATIONS": "true",
    "ENABLE_AI_APP_DESIGNER": "true",
    "AUTH_MODE": "stub",
    "LOG_LEVEL": "WARNING",
    "RATE_LIMIT_ENABLED": "false",
    "KPI_SYNC_ENABLED": "false",
    "WIKI_VECTOR_SYNC_ENABLED": "false",
    "KNOWLEDGE_VECTOR_SYNC_ENABLED": "false",
    "DOCS_EMBEDDING_ENABLED": "false",
    "MILVUS_DB_NAME": "qa_metadata_test_q4d05",
}

IDENTITIES: dict[str, dict[str, str]] = {
    "admin": {"X-User-Id": "admin"},
    "approver": {"X-User-Id": "sunql"},
    "publisher": {"X-User-Id": "platuser"},
    "ordinary": {"X-User-Id": "demo_procurement"},
    "ordinary2": {"X-User-Id": "CG004"},
    "l2_reader": {"X-User-Id": "l2_reader"},
    "admin2": {"X-User-Id": "smoke4a_admin"},
    "admin3": {"X-User-Id": "smoke4a_reviewer"},
}

_REQUEST_LOG = LOGS / "requests.jsonl"


def _loadEnv() -> None:
    import dotenv

    dotenv.load_dotenv(BACKEND / ".env", override=False)
    dbUrl = os.environ.get("DATABASE_URL", "")
    if not dbUrl.endswith(EXPECTED_DB_SUFFIX):
        raise SystemExit(
            f"拒绝运行：DATABASE_URL 未指向本包隔离库 {EXPECTED_DB_SUFFIX}（host={dbUrl.split('@')[-1]}）"
        )
    os.environ.update(FLAGS)
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))


_loadEnv()

from app.config import getSettings

getSettings.cache_clear()

from httpx import ASGITransport, AsyncClient


def _clearCaches() -> None:
    getSettings.cache_clear()
    try:
        from app.services.business_rule.rule_registry import business_rule_registry

        business_rule_registry.invalidate(None)
    except Exception:  # noqa: BLE001, S110
        pass
    try:
        from app.services.semantic_registry_service import semanticRegistry

        semanticRegistry.invalidate()
    except Exception:  # noqa: BLE001, S110
        pass


@asynccontextmanager
async def apiClient() -> AsyncIterator[AsyncClient]:
    """构建与本包隔离库相连的完整 ASGI app 客户端。"""
    _clearCaches()
    from app.infrastructure import database as dbModule
    from app.tests._testapp import buildTestApp

    app = buildTestApp(dbModule.getSessionFactory())
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        _clearCaches()


async def req(
    ac: AsyncClient,
    method: str,
    path: str,
    *,
    identity: str | None = None,
    label: str = "",
    headers: dict[str, str] | None = None,
    **kwargs: Any,
) -> Any:
    """发一次请求并写脱敏日志。identity 为 ``IDENTITIES`` 的键。"""
    hdrs: dict[str, str] = {}
    if identity is not None:
        hdrs.update(IDENTITIES[identity])
    if headers:
        hdrs.update(headers)
    resp = await ac.request(method, path, headers=hdrs, **kwargs)
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = resp.text
    entry = {
        "ts": __import__("datetime").datetime.now().astimezone().isoformat(),
        "label": label,
        "identity": identity,
        "method": method,
        "path": path,
        "status": resp.status_code,
        "request": kwargs.get("json") if "json" in kwargs else kwargs.get("params"),
        "response": _truncate(body),
    }
    with _REQUEST_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    return resp


def _truncate(value: Any, limit: int = 4000) -> Any:
    raw = json.dumps(value, ensure_ascii=False, default=str)
    if len(raw) <= limit:
        return value
    return raw[:limit] + "…（截断）"


def writeEvidence(name: str, payload: Any) -> Path:
    path = EVIDENCE / name
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return path
