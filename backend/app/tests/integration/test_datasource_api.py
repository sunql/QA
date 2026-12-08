"""数据源管理 API 集成测试。

验证 HTTP 契约、camelCase JSON 输出、CRUD、默认排他性、
主机白名单、密码不外泄、连接测试端点。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

CREATE_PAYLOAD = {
    "name": "probe-oracle",
    "type": "oracle",
    "host": "192.0.2.70",
    "port": 1521,
    "databaseName": "X3V71ORA",
    "username": "PROBE_OWNER",
    "password": "secret",
    "description": "Sage X3 Oracle",
    "isActive": True,
    "isDefault": False,
}


def _make_payload(name: str = "ds", **overrides) -> dict:
    payload = {
        "name": name,
        "type": "postgresql",
        "host": "db.example.com",
        "port": 5432,
        "databaseName": "appdb",
        "username": "u",
        "password": "p",
        "description": None,
        "isActive": True,
        "isDefault": False,
    }
    payload.update(overrides)
    return payload


@pytest.fixture(autouse=True)
def _neverRealOracle(monkeypatch) -> None:
    """本文件的所有用例**一律不真连**任何 Oracle。

    2026-12-08 事故：create/update 的内部版本探测（`_probeServerVersion`）会真连
    一次数据源主机。测试 payload 若写了真实生产主机 + 假口令 ⇒ 每用例一次失败
    登录 ⇒ 连续 10 次把**生产账号**锁死（Oracle 默认策略）⇒ 业务全线 ORA-28000。

    这里用 autouse fixture 把 ``build_adapter`` 整体替换掉 ⇒ 即使将来有人再把
    payload 的主机改回真实地址，也**连不出去**（第二道保险；第一道是 AST 守卫
    ``test_no_production_host_in_tests.py`` 禁止测试引用生产主机）。
    """
    class _FakeAdapter:
        async def test(self) -> tuple[bool, str, object | None]:
            return True, "连接成功", ("19", "0", "0.0.0.0")

        async def execute_read_only(self, sql: str, **kwargs):
            return []

        async def dispose(self) -> None:
            pass

    monkeypatch.setattr(
        "app.services.datasource_service.build_adapter",
        lambda *a, **kw: _FakeAdapter(),
    )


class TestDataSourceCrud:
    async def test_create_returns_201_camel_case_no_password(self, client) -> None:
        resp = await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["name"] == "probe-oracle"
        assert body["type"] == "oracle"
        assert body["databaseName"] == "X3V71ORA"
        assert body["isActive"] is True
        assert body["isDefault"] is False
        # 测试客户端未携带 X-User-Id 头，getCurrentUser 返回默认值 anonymous
        assert body["createdBy"] == "anonymous"
        assert "password" not in body
        assert "passwordEncrypted" not in body

    async def test_create_duplicate_returns_422(self, client) -> None:
        await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        resp = await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        assert resp.status_code == 422
        assert "已存在" in resp.json()["error"]

    async def test_list_returns_created(self, client) -> None:
        await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        resp = await client.get("/api/v1/datasources")
        assert resp.status_code == 200
        items = resp.json()
        assert len(items) == 1
        assert items[0]["name"] == "probe-oracle"

    async def test_list_active_only_excludes_inactive(self, client) -> None:
        create = await client.post("/api/v1/datasources", json=_make_payload(isActive=False))
        dsId = create.json()["id"]
        resp = await client.get("/api/v1/datasources", params={"activeOnly": "true"})
        assert resp.status_code == 200
        assert resp.json() == []
        # 清理
        await client.delete(f"/api/v1/datasources/{dsId}")

    async def test_get_by_id(self, client) -> None:
        create = await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        dsId = create.json()["id"]
        resp = await client.get(f"/api/v1/datasources/{dsId}")
        assert resp.status_code == 200
        assert resp.json()["id"] == dsId

    async def test_get_nonexistent_returns_404(self, client) -> None:
        resp = await client.get("/api/v1/datasources/99999")
        assert resp.status_code == 404

    async def test_update_without_password_keeps_credentials(self, client) -> None:
        create = await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        dsId = create.json()["id"]
        resp = await client.put(
            f"/api/v1/datasources/{dsId}",
            json={"description": "updated desc"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["description"] == "updated desc"

    async def test_update_with_password(self, client) -> None:
        create = await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        dsId = create.json()["id"]
        resp = await client.put(
            f"/api/v1/datasources/{dsId}",
            json={"password": "new-secret"},
        )
        assert resp.status_code == 200, resp.text
        assert "password" not in resp.json()

    async def test_inactive_datasource_still_manageable(self, client) -> None:
        """C 方案防误伤守卫：停用源对**管理面**完全可见、可改回。

        getActive/fail-closed 只切**消费入口**（chat/research）；管理路由
        继续用裸 get() ⇒ 停用源仍可查看、仍可重新启用（设计 §2.2 非目标 2）。
        """
        create = await client.post(
            "/api/v1/datasources",
            json=_make_payload("ds-inactive-guard", isActive=False),
        )
        assert create.status_code == 201, create.text
        dsId = create.json()["id"]

        got = await client.get(f"/api/v1/datasources/{dsId}")
        assert got.status_code == 200, got.text
        assert got.json()["isActive"] is False

        reactivate = await client.put(
            f"/api/v1/datasources/{dsId}", json={"isActive": True},
        )
        assert reactivate.status_code == 200, reactivate.text
        assert reactivate.json()["isActive"] is True

    async def test_delete_returns_204_then_404(self, client) -> None:
        create = await client.post("/api/v1/datasources", json=CREATE_PAYLOAD)
        dsId = create.json()["id"]
        resp = await client.delete(f"/api/v1/datasources/{dsId}")
        assert resp.status_code == 204
        resp = await client.get(f"/api/v1/datasources/{dsId}")
        assert resp.status_code == 404


class TestDefaultExclusivity:
    async def test_new_default_clears_existing(self, client) -> None:
        ds1 = await client.post("/api/v1/datasources", json=_make_payload("ds1", isDefault=True))
        assert ds1.json()["isDefault"] is True

        ds2 = await client.post("/api/v1/datasources", json=_make_payload("ds2", isDefault=True))
        assert ds2.json()["isDefault"] is True

        resp = await client.get(f"/api/v1/datasources/{ds1.json()['id']}")
        assert resp.json()["isDefault"] is False

    async def test_update_default_clears_others(self, client) -> None:
        ds1 = await client.post("/api/v1/datasources", json=_make_payload("ds1", isDefault=True))
        ds2 = await client.post("/api/v1/datasources", json=_make_payload("ds2", isDefault=False))

        await client.put(
            f"/api/v1/datasources/{ds2.json()['id']}",
            json={"isDefault": True},
        )
        resp = await client.get(f"/api/v1/datasources/{ds1.json()['id']}")
        assert resp.json()["isDefault"] is False

    async def test_delete_default_promotes_next_active(self, client) -> None:
        ds1 = await client.post("/api/v1/datasources", json=_make_payload("ds1", isDefault=True))
        ds2 = await client.post("/api/v1/datasources", json=_make_payload("ds2", isDefault=False))

        await client.delete(f"/api/v1/datasources/{ds1.json()['id']}")

        resp = await client.get(f"/api/v1/datasources/{ds2.json()['id']}")
        assert resp.json()["isDefault"] is True


class TestHostAllowlist:
    async def test_create_host_not_in_allowlist_returns_422(self, client, monkeypatch) -> None:
        fakeSettings = SimpleNamespace(
            datasourceHosts=["10.0.0.1"],
            # 沿用 config.py 新默认（取消行数上限）；本测试只校验 host 白名单，不触达 fetchmany
            queryRowLimit=0,
            queryTimeoutSeconds=30,
        )
        monkeypatch.setattr(
            "app.services.datasource_service.getSettings", lambda: fakeSettings
        )
        resp = await client.post("/api/v1/datasources", json=_make_payload(host="evil.example.com"))
        assert resp.status_code == 422
        assert "不在允许列表" in resp.json()["error"]


class TestConnectionEndpoint:
    @staticmethod
    def _fakeAdapter(success: bool, message: str):
        class _Fake:
            async def test(self) -> tuple[bool, str, object | None]:
                # 2026-10-02 起 test() 第三元为服务端版本原文
                return success, message, ("19", "0", "0.0.0.0") if success else None

            async def dispose(self) -> None:
                pass

        return _Fake()

    async def test_test_endpoint_success(self, client, monkeypatch) -> None:
        monkeypatch.setattr(
            "app.services.datasource_service.build_adapter",
            lambda *a, **kw: self._fakeAdapter(True, "连接成功"),
        )
        resp = await client.post(
            "/api/v1/datasources/test",
            json={
                "type": "oracle",
                "host": "192.0.2.70",
                "port": 1521,
                "databaseName": "X3V71ORA",
                "username": "PROBE_OWNER",
                "password": "secret",
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["success"] is True
        assert "连接成功" in body["message"]

    async def test_test_endpoint_failure(self, client, monkeypatch) -> None:
        monkeypatch.setattr(
            "app.services.datasource_service.build_adapter",
            lambda *a, **kw: self._fakeAdapter(False, "connection refused"),
        )
        resp = await client.post(
            "/api/v1/datasources/test",
            json={
                "type": "postgresql",
                "host": "db.example.com",
                "port": 5432,
                "databaseName": "appdb",
                "username": "u",
                "password": "p",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is False
        assert "connection refused" in body["message"]
