"""Q4-D07 · L3 反馈、复测与问题双向追踪 · 隔离环境（真实 PG 5434 + ASGI 完整 API 链路）。

- 目标库：``localhost:5434 / qa_metadata_test_q4d07``（本包专用；5433 只读克隆 + 本包实测写入）；
- **共享 5433 零写入**：本模块所有连接/写入只走 ``DATABASE_URL``（断言库名后缀）；
- 身份：真实 DB 用户（stub 头 + 真实 Bearer 两套路径），角色/组织以 DB 为准；
- 请求/响应脱敏写 ``logs/requests.jsonl``（不写 Authorization / 口令 / 密钥）。
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
BACKEND = REPO / "backend"
PKG = Path(__file__).resolve().parents[1]
LOGS = PKG / "logs"
EVIDENCE = PKG / "evidence"
ARTIFACTS = PKG / "artifacts"
DELIVERABLES = PKG / "deliverables"
for _d in (LOGS, EVIDENCE, ARTIFACTS, DELIVERABLES):
    _d.mkdir(parents=True, exist_ok=True)

EXPECTED_DB_SUFFIX = "/qa_metadata_test_q4d07"

#: 进程级开关注入（只影响本进程；与 main.py / _testapp.py 同一组 env）。
FLAGS: dict[str, str] = {
    "ENABLE_AI_APPLICATIONS": "true",
    "ENABLE_AI_APP_DESIGNER": "true",
    "ENABLE_CHAT_ANALYSIS": "true",
    "ENABLE_SEMANTIC_RELEASE": "true",
    "ENABLE_OPEN_API_DOMAIN_PORT": "true",
    "ENABLE_OPS_METRICS": "true",
    "ENABLE_GOV_QUALITY_SCAN": "true",
    "AUTH_MODE": "stub",
    "AUTH_STUB_ENABLED": "1",
    "LOG_LEVEL": "WARNING",
    "RATE_LIMIT_ENABLED": "false",
    "KPI_SYNC_ENABLED": "false",
    "WIKI_VECTOR_SYNC_ENABLED": "false",
    "KNOWLEDGE_VECTOR_SYNC_ENABLED": "false",
    "DOCS_EMBEDDING_ENABLED": "false",
    "MILVUS_DB_NAME": "qa_metadata_test_q4d07",
    "UNIFIED_SEMANTIC_QUERY_ENTRIES": "",
}

_REQUEST_LOG = LOGS / "requests.jsonl"


def _loadEnv() -> None:
    import dotenv

    dotenv.load_dotenv(BACKEND / ".env", override=False)
    dbUrl = os.environ.get("DATABASE_URL", "")
    if not dbUrl.endswith(EXPECTED_DB_SUFFIX):
        raise SystemExit(
            f"拒绝运行：DATABASE_URL 未指向本包隔离库 {EXPECTED_DB_SUFFIX}"
            f"（host={dbUrl.split('@')[-1]}）"
        )
    os.environ.update(FLAGS)
    if not os.environ.get("JWT_SECRET"):
        os.environ["JWT_SECRET"] = "q4d07-isolated-jwt-secret-key-0123456789abcdef"
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))


_loadEnv()

import logging  # noqa: E402

logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)
#: 隔离库连接 `echo=not isProduction` ⇒ SQLAlchemy 在 INFO 级打全部 SQL；脚本输出用
#: print（DEBUG/INFO 以外通道），这里全局屏蔽 INFO 级日志（保留 WARNING 以上）。
logging.disable(logging.INFO)

from app.config import getSettings  # noqa: E402

getSettings.cache_clear()


def clearCaches() -> None:
    """清掉进程级配置/结果/规则/语义缓存（切换环境开关后必须调用）。"""
    getSettings.cache_clear()
    try:
        from app.services.ai_application_runtime import clearApplicationResultCache

        clearApplicationResultCache()
    except Exception:  # noqa: BLE001, S110
        pass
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
    try:
        from app.services.unified_semantic_query import clearUnifiedQueryCache

        clearUnifiedQueryCache()
    except Exception:  # noqa: BLE001, S110
        pass


@asynccontextmanager
async def apiClient() -> AsyncIterator[Any]:
    """构建与本包隔离库相连的完整 ASGI app 客户端（_testapp.buildTestApp）。"""
    clearCaches()
    from app.infrastructure import database as dbModule
    from app.tests._testapp import buildTestApp

    app = buildTestApp(dbModule.getSessionFactory())
    _quietSqlLogs()
    from httpx import ASGITransport, AsyncClient

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        clearCaches()


def _quietSqlLogs() -> None:
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)


def dbSessionFactory() -> Any:
    from app.infrastructure import database as dbModule

    factory = dbModule.getSessionFactory()
    _quietSqlLogs()
    return factory


@asynccontextmanager
async def dbSession() -> AsyncIterator[Any]:
    factory = dbSessionFactory()
    async with factory() as session:
        yield session


_JWT_RE = __import__("re").compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                "<redacted>"
                if any(marker in str(key).lower() for marker in ("authorization", "password", "token", "secret"))
                else _redact(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _JWT_RE.sub("<redacted>", value)
    return value


def _truncate(value: Any, limit: int = 8000) -> Any:
    raw = json.dumps(value, ensure_ascii=False, default=str)
    if len(raw) <= limit:
        return _redact(value)
    return raw[:limit] + "…（截断）"


async def req(
    ac: Any,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    label: str = "",
    **kwargs: Any,
) -> Any:
    """发一次请求并写脱敏日志（不记录 Authorization 值）。"""
    hdrs: dict[str, str] = {}
    if headers:
        hdrs.update(headers)
    resp = await ac.request(method, path, headers=hdrs, **kwargs)
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = resp.text
    entry = {
        "ts": datetime.now(UTC).isoformat(),
        "label": label,
        "method": method,
        "path": path,
        "status": resp.status_code,
        "request": _truncate(kwargs.get("json") if "json" in kwargs else kwargs.get("params")),
        "response": _truncate(body),
    }
    with _REQUEST_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    return resp


def writeEvidence(name: str, payload: Any) -> Path:
    path = EVIDENCE / name
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return path


def writeLog(name: str, text: str) -> Path:
    path = LOGS / name
    path.write_text(text, encoding="utf-8")
    return path


async def signToken(session: Any, username: str) -> str:
    """为真实 DB 用户签发真实 Bearer（user_sessions 落行）。"""
    from sqlalchemy import select

    from app.models.rbac import User, UserSession
    from app.services.jwt_codec import sign_jwt

    user = (
        await session.execute(select(User).where(User.username == username))
    ).scalars().first()
    if user is None:
        raise AssertionError(f"用户不存在：{username}")
    token, jti, expiresAt = sign_jwt(user_id=user.id, username=user.username)
    session.add(
        UserSession(
            jti=jti,
            user_id=user.id,
            issued_at=datetime.now(UTC),
            expires_at=expiresAt,
        )
    )
    await session.commit()
    return token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def stub(user: str) -> dict[str, str]:
    return {"X-User-Id": user}
