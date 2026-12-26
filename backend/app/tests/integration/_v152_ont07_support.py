"""V1.5.2 ONT-07 画布集成测试共享夹具（非 test 文件 ⇒ 不进 CI 分片收集）。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import OntologyClass

pytestmark = pytest.mark.asyncio

_READER = {
    "X-User-Id": "ont07-reader",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}
#: ⚠️ **admin 侧不带自定义 header**：P0-01 目录范围的 admin 旁路要求
#: 「身份可核验」（``dbUserId`` 命中或**本地默认桩** ``anonymous``）⇒ 伪造
#: ``X-User-Id`` + ``X-User-Roles: admin`` 反而**不授** admin（查无 DB 账号）。


async def _class(
    session: AsyncSession,
    code: str,
    *,
    alias: str = "同名对象",
    parent: OntologyClass | None = None,
) -> OntologyClass:
    row = OntologyClass(
        class_name=code,
        class_alias=alias,
        source_table=f"T_{code}",
        object_type="Transaction",
        responsible_department="dept-a",
        responsible_user="owner1",
        parent_class_id=parent.id if parent else None,
        version=1,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


def _edit(**overrides: object) -> dict[str, object]:
    """一次编辑（方向语义见 ``CanvasEditCreate``）。"""
    return {
        "kind": "SET_PARENT",
        "sourceCode": "A",
        "targetCode": "B",
        **overrides,
    }


def _buildApp() -> Any:
    from app.infrastructure import database as dbModule
    from app.tests._testapp import buildTestApp

    return buildTestApp(dbModule.getSessionFactory())


def _enableDraftFlag(monkeypatch: pytest.MonkeyPatch) -> None:
    """打开 INT-02 草稿层（**产品默认仍关**；这里只为测草稿入口）。"""
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    getSettings.cache_clear()


@asynccontextmanager
async def openDraftClient(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    """草稿层**打开**的测试客户端（路由注册在建 app 时判定 ⇒ 必须重建 app）。"""
    _enableDraftFlag(monkeypatch)
    app = _buildApp()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        getSettings.cache_clear()
