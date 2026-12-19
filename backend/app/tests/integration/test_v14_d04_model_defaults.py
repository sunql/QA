"""V1.4 D04.03 · 模型默认值唯一来源（真实 PostgreSQL + 完整 API 链路）。

任务书 D04.03 / §4 验收矩阵：

- **D04-C01**　空白新建 ⇒ 权重 10、成本阈值 0.05，显式值不覆盖
- **V8**　　　模型新建页从后端取得默认值，保留管理员已配置值

覆盖：
1. ``GET /api/v1/models/defaults`` 返回后端唯一默认值（与 ``LlmConfigCreate`` 同源）；
2. 仅传身份字段的空白新建 ⇒ 落库 weight=10 / cost_threshold=0.05；
3. 显式传入 weight / costThreshold ⇒ 不被默认值覆盖；
4. 历史配置（管理员已配置值）读取与部分更新后保持不变。
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.domain.models import LlmConfig

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}

MINIMAL_PAYLOAD = {
    "modelName": "v14-d04-blank-model",
    "provider": "openai_compatible_proxy",
    "apiEndpoint": "https://api.openai.com/v1",
    "apiKey": "sk-test-key",
}


def _dec(value: object) -> Decimal:
    return Decimal(str(value))


class TestModelDefaultsEndpoint:
    async def test_get_defaults_returns_backend_single_source(self, client) -> None:
        resp = await client.get("/api/v1/models/defaults", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["weight"] == 10
        assert _dec(body["costThreshold"]) == Decimal("0.05")
        assert body["maxInputTokens"] == 8000
        assert _dec(body["costPer1KInput"]) == Decimal("0")
        assert _dec(body["costPer1KOutput"]) == Decimal("0")
        assert body["capabilityType"] == "chat"
        assert body["disableThinking"] is False

    async def test_defaults_are_declared_before_path_param_route(self, client) -> None:
        """字面量段 /defaults 不得被 /{configId} 路径参数吞掉（422）。"""
        resp = await client.get("/api/v1/models/defaults", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text


class TestBlankCreateUsesBackendDefaults:
    async def test_blank_create_applies_weight_10_and_threshold_005(
        self, client, dbSession
    ) -> None:
        resp = await client.post(
            "/api/v1/models", json=MINIMAL_PAYLOAD, headers=ADMIN_HEADERS
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["weight"] == 10
        assert _dec(body["costThreshold"]) == Decimal("0.05")
        assert body["maxInputTokens"] == 8000
        assert body["capabilityType"] == "chat"

        row = (
            await dbSession.execute(
                select(LlmConfig).where(
                    LlmConfig.model_name == MINIMAL_PAYLOAD["modelName"]
                )
            )
        ).scalar_one()
        assert row.weight == 10
        assert row.cost_threshold == Decimal("0.05")

    async def test_explicit_values_are_not_overridden(self, client) -> None:
        payload = {
            **MINIMAL_PAYLOAD,
            "modelName": "v14-d04-explicit-model",
            "weight": 7,
            "costThreshold": "0.25",
            "maxInputTokens": 1234,
            "costPer1KInput": "0.001",
            "costPer1KOutput": "0.002",
        }
        resp = await client.post(
            "/api/v1/models", json=payload, headers=ADMIN_HEADERS
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["weight"] == 7
        assert _dec(body["costThreshold"]) == Decimal("0.25")
        assert body["maxInputTokens"] == 1234
        assert _dec(body["costPer1KInput"]) == Decimal("0.001")
        assert _dec(body["costPer1KOutput"]) == Decimal("0.002")


class TestHistoricalAndAdminConfiguredValuesPreserved:
    async def test_partial_update_keeps_existing_weight_and_threshold(
        self, client, dbSession
    ) -> None:
        # Arrange：历史配置（模拟升级前管理员已配置的非默认值）
        row = LlmConfig(
            model_name="v14-d04-historical-model",
            provider="openai_compatible_proxy",
            api_endpoint="https://api.openai.com/v1",
            cost_per_1k_input=Decimal("0.002"),
            cost_per_1k_output=Decimal("0.004"),
            max_input_tokens=64000,
            weight=3,
            cost_threshold=Decimal("0.9"),
            is_active=True,
            capability_type="chat",
        )
        dbSession.add(row)
        await dbSession.commit()
        await dbSession.refresh(row)
        configId = row.id

        # Act：只改 temperature 的部分更新
        resp = await client.put(
            f"/api/v1/models/{configId}",
            json={"temperature": 0.2},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        # Assert：历史显式值未被默认值覆盖
        assert body["weight"] == 3
        assert _dec(body["costThreshold"]) == Decimal("0.9")
        assert body["maxInputTokens"] == 64000

        # 再读一次（持久化值）
        got = await client.get(f"/api/v1/models/{configId}", headers=ADMIN_HEADERS)
        assert got.status_code == 200, got.text
        assert got.json()["weight"] == 3
        assert _dec(got.json()["costThreshold"]) == Decimal("0.9")

    async def test_explicit_update_overrides_old_value(self, client, dbSession) -> None:
        resp = await client.post(
            "/api/v1/models", json=MINIMAL_PAYLOAD, headers=ADMIN_HEADERS
        )
        assert resp.status_code == 201, resp.text
        configId = resp.json()["id"]

        upd = await client.put(
            f"/api/v1/models/{configId}",
            json={"weight": 42, "costThreshold": "0.075"},
            headers=ADMIN_HEADERS,
        )
        assert upd.status_code == 200, upd.text
        assert upd.json()["weight"] == 42
        assert _dec(upd.json()["costThreshold"]) == Decimal("0.075")
