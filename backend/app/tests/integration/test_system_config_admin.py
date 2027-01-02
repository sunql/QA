"""system_config admin API integration tests.

覆盖：
- GET 全量列表（任何登录用户）
- GET 按 key（admin-only，404 if not found）
- PUT 更新 value（admin-only，同事务 audit_log 写入）
- 403（非 admin）/ 404（未知 key）
- audit_log 断言

每个测试 arrange 通过直接 SQL INSERT 种子（_pg_support TRUNCATE 清库；conftest
自动 warmUp 业务缓存但不动 system_config，本测试自行负责该表数据）。
"""

from __future__ import annotations

import pytest
from fastapi import status
from sqlalchemy import select, text

ADMIN_HEADERS = {"X-User-Id": "sysconfig-admin", "X-User-Roles": "admin"}
NON_ADMIN_HEADERS = {"X-User-Id": "alice", "X-User-Roles": "viewer"}
SEED_KEY = "ENABLE_L4_AGENT_LOOP"
SEED_DESCRIPTION = "L4 LangGraph agent loop switch"


async def _seedSystemConfig(dbSession, key: str, value: str | None = "false") -> None:
    """每个测试 arrange 阶段向 system_config 表 INSERT 一行 seed。

    conftest TRUNCATE 后表为空；本测试需自行恢复 ENABLE_L4_AGENT_LOOP 行。
    """
    await dbSession.execute(
        text(
            "INSERT INTO system_config (key, value, description) "
            "VALUES (:k, :v, :d) ON CONFLICT (key) DO UPDATE "
            "SET value = EXCLUDED.value, description = EXCLUDED.description, "
            "updated_time = NOW()"
        ),
        {"k": key, "v": value, "d": SEED_DESCRIPTION},
    )
    await dbSession.commit()


@pytest.mark.asyncio
class TestSystemConfigAdmin:
    """system_config admin API — 8 cases (RBAC + CRUD + audit)。"""

    async def test_list_returns_at_least_one_row(self, client, dbSession) -> None:
        """GET /admin/system-config 至少含 ENABLE_L4_AGENT_LOOP。"""
        await _seedSystemConfig(dbSession, SEED_KEY)
        resp = await client.get(
            "/api/v1/admin/system-config",
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_200_OK
        rows = resp.json()
        assert isinstance(rows, list)
        keys = [r["key"] for r in rows]
        assert SEED_KEY in keys

    async def test_list_non_admin_allowed(self, client, dbSession) -> None:
        """GET 列表对非 admin 也开放（admin-only 限制走 menu grant 隐式约束）。"""
        await _seedSystemConfig(dbSession, SEED_KEY)
        resp = await client.get(
            "/api/v1/admin/system-config",
            headers=NON_ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_200_OK

    async def test_get_by_key_admin(self, client, dbSession) -> None:
        """GET /admin/system-config/{key} admin 返回 200。"""
        await _seedSystemConfig(dbSession, SEED_KEY)
        resp = await client.get(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["key"] == SEED_KEY
        assert "value" in body
        assert "description" in body
        assert "updatedTime" in body

    async def test_get_by_key_non_admin_forbidden(self, client, dbSession) -> None:
        """GET /admin/system-config/{key} 非 admin 返回 403。"""
        await _seedSystemConfig(dbSession, SEED_KEY)
        resp = await client.get(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            headers=NON_ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    async def test_get_unknown_key_returns_404(self, client, dbSession) -> None:
        """GET /admin/system-config/{unknown} → 404。"""
        resp = await client.get(
            "/api/v1/admin/system-config/NONEXISTENT_KEY_XYZ",
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    async def test_put_update_value_writes_audit(self, client, dbSession) -> None:
        """PUT 更新 value：admin 成功 + 同事务 audit_log 写入 + 二次 GET 确认新值。"""
        await _seedSystemConfig(dbSession, SEED_KEY, value="false")

        # 1) 读初始值
        before_resp = await client.get(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            headers=ADMIN_HEADERS,
        )
        original_value = before_resp.json()["value"]

        # 2) PUT 改 value（确保新值 ≠ 原值）
        new_value = "true" if original_value != "true" else "false"
        put_resp = await client.put(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            json={"value": new_value},
            headers=ADMIN_HEADERS,
        )
        assert put_resp.status_code == status.HTTP_200_OK
        updated = put_resp.json()
        assert updated["key"] == SEED_KEY
        assert updated["value"] == new_value

        # 3) 二次 GET 确认持久化
        after_resp = await client.get(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            headers=ADMIN_HEADERS,
        )
        assert after_resp.json()["value"] == new_value

        # 4) audit_log 断言：entity_type='system_config' / action='UPDATE'
        # 直接 SQL 查（绕开 outbox 异步；本测试用 record() 同事务直写路径）
        from app.domain.models import AuditLog

        stmt = (
            select(AuditLog)
            .where(
                AuditLog.entity_type == "system_config",
                AuditLog.action == "UPDATE",
            )
            .order_by(AuditLog.id.desc())
            .limit(5)
        )
        audits = (await dbSession.execute(stmt)).scalars().all()
        latest = audits[0]
        assert latest.actor == "sysconfig-admin"
        assert latest.before_json == {"value": original_value}
        assert latest.after_json == {"value": new_value}

    async def test_put_non_admin_forbidden(self, client, dbSession) -> None:
        """PUT 非 admin → 403。"""
        await _seedSystemConfig(dbSession, SEED_KEY)
        resp = await client.put(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            json={"value": "true"},
            headers=NON_ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    async def test_put_unknown_key_returns_404(self, client, dbSession) -> None:
        """PUT /admin/system-config/{unknown} → 404。"""
        resp = await client.put(
            "/api/v1/admin/system-config/NONEXISTENT_KEY_XYZ",
            json={"value": "true"},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    async def test_put_null_value_clears(self, client, dbSession) -> None:
        """PUT value=null 允许（业务表达"清空/未配置"）。"""
        await _seedSystemConfig(dbSession, SEED_KEY, value="false")
        put_resp = await client.put(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            json={"value": None},
            headers=ADMIN_HEADERS,
        )
        assert put_resp.status_code == status.HTTP_200_OK
        assert put_resp.json()["value"] is None


@pytest.mark.asyncio
class TestSystemConfigCreate:
    """POST /admin/system-config — 新增配置项（方案 A）。"""

    NEW_KEY = "LLM_CONTROLLED_DATA_ALLOWED_MODELS"
    NEW_DESC = "受控数据可用外部模型授权名单（逗号分隔 model_name）"

    async def test_post_create_row_returns_201_and_persists(
        self, client, dbSession
    ) -> None:
        """admin 新增：201 + 返回完整行 + GET 可读回。"""
        resp = await client.post(
            "/api/v1/admin/system-config",
            json={
                "key": self.NEW_KEY,
                "value": "deepseek-chat",
                "description": self.NEW_DESC,
            },
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_201_CREATED
        body = resp.json()
        assert body["key"] == self.NEW_KEY
        assert body["value"] == "deepseek-chat"
        assert body["description"] == self.NEW_DESC
        assert body["updatedTime"]

        get_resp = await client.get(
            f"/api/v1/admin/system-config/{self.NEW_KEY}",
            headers=ADMIN_HEADERS,
        )
        assert get_resp.status_code == status.HTTP_200_OK
        assert get_resp.json()["value"] == "deepseek-chat"

    async def test_post_create_writes_audit(self, client, dbSession) -> None:
        """新增成功：同事务 audit_log 写入 CREATE，含 after 快照。"""
        resp = await client.post(
            "/api/v1/admin/system-config",
            json={"key": self.NEW_KEY, "value": "deepseek-chat", "description": self.NEW_DESC},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_201_CREATED

        from app.domain.models import AuditLog

        stmt = (
            select(AuditLog)
            .where(
                AuditLog.entity_type == "system_config",
                AuditLog.action == "CREATE",
            )
            .order_by(AuditLog.id.desc())
            .limit(1)
        )
        latest = (await dbSession.execute(stmt)).scalars().first()
        assert latest is not None
        assert latest.actor == "sysconfig-admin"
        assert latest.before_json is None
        assert latest.after_json == {
            "key": self.NEW_KEY,
            "value": "deepseek-chat",
            "description": self.NEW_DESC,
        }

    async def test_post_omits_value_and_description(self, client, dbSession) -> None:
        """value / description 可省略：落库为 NULL。"""
        resp = await client.post(
            "/api/v1/admin/system-config",
            json={"key": "NEW_FLAG_WITHOUT_VALUE"},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_201_CREATED
        body = resp.json()
        assert body["value"] is None
        assert body["description"] is None

    async def test_post_duplicate_key_returns_409(self, client, dbSession) -> None:
        """key 已存在 ⇒ 409，不覆盖既有值。"""
        await _seedSystemConfig(dbSession, SEED_KEY, value="false")
        resp = await client.post(
            "/api/v1/admin/system-config",
            json={"key": SEED_KEY, "value": "true", "description": "dup"},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_409_CONFLICT
        check = await client.get(
            f"/api/v1/admin/system-config/{SEED_KEY}",
            headers=ADMIN_HEADERS,
        )
        assert check.json()["value"] == "false"

    async def test_post_non_admin_forbidden(self, client, dbSession) -> None:
        """非 admin ⇒ 403，且未写入。"""
        resp = await client.post(
            "/api/v1/admin/system-config",
            json={"key": self.NEW_KEY, "value": "deepseek-chat"},
            headers=NON_ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN
        check = await client.get(
            f"/api/v1/admin/system-config/{self.NEW_KEY}",
            headers=ADMIN_HEADERS,
        )
        assert check.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.parametrize(
        "bad_key",
        [
            "",
            "has space",
            "中文键",
            "9starts-with-digit",
            "k" * 65,
            "key/slash",
        ],
    )
    async def test_post_invalid_key_rejected(
        self, client, dbSession, bad_key: str
    ) -> None:
        """非法 key（空/空白/中文/数字开头/超长/含斜杠）⇒ 422，不落库。"""
        resp = await client.post(
            "/api/v1/admin/system-config",
            json={"key": bad_key, "value": "x"},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    async def test_post_value_too_long_rejected(self, client, dbSession) -> None:
        """value 超过 4096 字符 ⇒ 422。"""
        resp = await client.post(
            "/api/v1/admin/system-config",
            json={"key": "LONG_VALUE_KEY", "value": "x" * 4097},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY