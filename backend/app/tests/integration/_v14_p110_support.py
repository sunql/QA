"""P1-10 集成测试共享支撑（非测试文件，不参与 CI 分片轮转）。

提供：
- 真实 PG 用户 + session + Bearer 造数；
- 过期 JWT 构造（按既有协议应 401）；
- 真实 ``app.main.app`` 的 MCP HTTP 客户端（带 fastmcp 子 app lifespan）；
- JSON-RPC / SSE 解析 helper。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt as pyjwt
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.models.rbac import Role, User, UserRole, UserSession
from app.services.jwt_codec import sign_jwt

MCP_PATH = "/mcp/"
JSON_HEADERS: dict[str, str] = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}
INITIALIZE_PARAMS: dict[str, Any] = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "test-v14-p110", "version": "0"},
}


def _innerLifespanApp(mountedApp: Any) -> Any:
    while not hasattr(mountedApp, "lifespan"):
        mountedApp = mountedApp.app
    return mountedApp


@asynccontextmanager
async def mcpHttpClient() -> AsyncIterator[AsyncClient]:
    """指向真实 ``app.main.app`` 的客户端 + fastmcp 子 app lifespan。"""
    from starlette.routing import Mount

    from app.main import app as realApp

    mount = next(route for route in realApp.router.routes if isinstance(route, Mount))
    innerApp = _innerLifespanApp(mount.app)
    async with innerApp.lifespan(innerApp):
        transport = ASGITransport(app=realApp)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


def parseRpc(response: Response) -> Any:
    if "text/event-stream" in response.headers.get("content-type", ""):
        for line in response.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise AssertionError(f"SSE 响应里没有 data 行: {response.text[:200]!r}")
    return response.json()


async def rpc(
    ac: AsyncClient,
    method: str,
    *,
    rpcId: int | None = None,
    params: dict[str, Any] | None = None,
    authHeader: str | None = None,
    sessionId: str | None = None,
) -> Response:
    headers = dict(JSON_HEADERS)
    if authHeader is not None:
        headers["Authorization"] = authHeader
    if sessionId is not None:
        headers["mcp-session-id"] = sessionId
    payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if rpcId is not None:
        payload["id"] = rpcId
    if params is not None:
        payload["params"] = params
    return await ac.post(MCP_PATH, json=payload, headers=headers)


async def initializeSession(
    ac: AsyncClient, *, authHeader: str
) -> tuple[Response, str | None]:
    response = await rpc(
        ac,
        "initialize",
        rpcId=1,
        params=INITIALIZE_PARAMS,
        authHeader=authHeader,
    )
    return response, response.headers.get("mcp-session-id")


async def seedUserWithSession(
    session: AsyncSession,
    *,
    username: str,
    roleCode: str = "analyst",
) -> tuple[User, str]:
    user = User(
        username=username,
        display_name=username.title(),
        email=None,
        enabled=True,
        password_hash=bcrypt.hashpw(b"Abcd1234", bcrypt.gensalt(rounds=4)).decode(),
    )
    session.add(user)
    await session.flush()

    role = (
        await session.execute(select(Role).where(Role.code == roleCode))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code=roleCode, name=roleCode, description="test")
        session.add(role)
        await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))

    token, jti, expiresAt = sign_jwt(user_id=user.id, username=username)
    session.add(
        UserSession(
            jti=jti,
            user_id=user.id,
            issued_at=datetime.now(UTC),
            expires_at=expiresAt,
        )
    )
    await session.commit()
    await session.refresh(user)
    return user, token


def makeExpiredToken(*, userId: int, username: str) -> str:
    settings = getSettings()
    now = datetime.now(UTC) - timedelta(hours=2)
    payload = {
        "iss": settings.jwtIssuer,
        "aud": settings.jwtAudience,
        "sub": str(userId),
        "username": username,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=1)).timestamp()),
    }
    return pyjwt.encode(
        payload, settings.jwtSecret, algorithm=settings.jwtAlgorithm
    )


async def revokeAllSessions(session: AsyncSession, *, userId: int) -> None:
    from sqlalchemy import update

    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == userId, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await session.commit()
