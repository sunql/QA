"""批 6 T10：默认首页（工作台）端到端集成测试（真实 PostgreSQL + 完整 HTTP 链路）。

本文件是**整批收口**的端到端验证（T1–T9 已分模块测过），只覆盖跨模块的
真实行为，不重复各模块的单元 / 集成细节：

1. **收藏端到端**：``PUT /home/favorites`` → ``GET /home/overview`` 的
   ``favorites`` 字段同步；``PUT []``（显式清空）⇒ overview ``favorites == []``
   （哨兵语义）；再次 PUT 非空 ⇒ 恢复。
2. **资产计数对拍**：造 1 个数据源 + ``schema_cache`` + 2 个本体类（一个命中表、
   一个不命中）⇒ overview 的 ``ontologyAssets.rows[].classCount == 1``、
   ``unbound.classCount`` 与**直接 SQL** 相等、``metrics.ontologyAssetTotal ==
   totals.classCount``（**全库口径**，不是各行相加）。
3. **近期提问隔离**：他人 ``session_message`` 不进 overview；``user_id IS NULL``
   的存量行进 overview（设计的「公共区」口径）。
4. **三端点齐活**：``/home/overview`` + ``/home/copilot-cards`` +
   ``/home/favorites`` 各 200 且结构齐（非 admin ⇒ copilot 卡 scope =
   ``MY_ORDERS``、``buyerCodes=(username,)``；admin ⇒ ``ALL``。本用例用非 admin）。
   ⚠️ 到货跟踪 loader 用桩（测试库无 THBI 绑定，真调会降级为 error）。

⚠️ 夹具链（``app/tests/integration/conftest.py``）：``client`` = 真实 PG +
每测试 TRUNCATE 全库 + 完整 ASGI 链路；``dbSession`` = 同一引擎的造数会话。
⚠️ 必须带 ``TEST_NEO4J_URI=bolt://localhost:7688`` 跑（两套 conftest 都会
TRUNCATE，unit / integration **分开跑**、串行单进程、禁 sqlite）。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DataSource,
    OntologyClass,
    SchemaCache,
    SessionMessage,
)
from app.infrastructure import database as dbModule
from app.models.home_favorite import UserMenuFavorite
from app.models.menu_config import MenuConfig
from app.services.home_dashboard_aggregate import clearHomeDashboardCache

pytestmark = pytest.mark.integration

#: stub 头（测试环境默认 ``AUTH_MODE=stub`` ⇒ stub 头可解析身份）。
#: 用户名查无 DB 账号 ⇒ ``dbUserId=None``；``roles=("user",)`` ⇒ 非 admin。
USER = {"X-User-Id": "home-e2e-user", "X-User-Roles": "user"}
#: 每个用户各自独立的首页缓存（30s TTL）⇒ 用例内先清，避免读到旧快照。
USER_ID = USER["X-User-Id"]

#: 直接 SQL 对拍「未归属桶 = 全部有效类 − ∪(所有**存在**数据源的 C(ds))」。
#: 实现见 ``app.services.home_dashboard_assets_service.collectOntologyAssets``；
#: 本测试用受限数据（裸表名）⇒ 直接 SQL 用裸名 / owner 限定名的第二段匹配。
_DIRECT_UNBOUND_SQL = text(
    """
    SELECT count(*)
    FROM ontology_class AS oc
    WHERE oc.valid_to IS NULL
      AND NOT EXISTS (
          SELECT 1
          FROM data_source AS ds
          JOIN schema_cache AS sc ON sc.datasource_id = ds.id
          CROSS JOIN LATERAL jsonb_array_elements(
              CASE
                  WHEN jsonb_typeof(sc.schema_data) = 'array' THEN sc.schema_data
                  ELSE '[]'::jsonb
              END
          ) AS elem
          WHERE jsonb_typeof(elem) = 'object'
            AND (
                upper(btrim(oc.source_table)) = upper(btrim(elem->>'table_name'))
                OR split_part(upper(btrim(oc.source_table)), '.', 2)
                   = upper(btrim(elem->>'table_name'))
            )
      )
    """
)

#: 直接 SQL 对拍「合计行 = 全库有效类数」（全局口径）。
_DIRECT_TOTAL_SQL = text(
    "SELECT count(*) FROM ontology_class WHERE valid_to IS NULL"
)

#: 匹配表的本体类（``source_table`` 命中 ``schema_cache`` 的表名集合）。
_MATCHED_TABLE = "HOME_E2E_MATCH"
#: 不匹配表的本体类（进未归属桶）。
_UNBOUND_TABLE = "HOME_E2E_NOT_IN_SCHEMA"


@pytest.fixture(autouse=True)
def _clearHomeCache() -> None:
    """30s 缓存跨用例共享 ⇒ 每个用例前后清零，避免读到别的用例的旧快照。"""
    clearHomeDashboardCache()
    yield
    clearHomeDashboardCache()


async def _seedMenu(dbSession: AsyncSession) -> None:
    """重建菜单种子（收藏写入前校验「菜单码对当前用户可见」依赖菜单表）。"""
    await dbSession.execute(delete(UserMenuFavorite))
    await dbSession.execute(delete(MenuConfig))
    await dbSession.commit()
    from scripts.seed_menu_config import seed_menu_config

    await seed_menu_config(dbModule.getSessionFactory())


# ---------------------------------------------------------------------------
# 用例 1：收藏端到端（PUT ↔ overview.favorites 同步 + 哨兵清空 + 恢复）
# ---------------------------------------------------------------------------


async def test_favorites_put_clear_restore_reflects_in_overview(client, dbSession) -> None:
    """收藏写入 / 显式清空 / 恢复，均经完整 HTTP 链路反映到首页 overview。"""
    await _seedMenu(dbSession)

    put = await client.put(
        "/api/v1/home/favorites",
        headers=USER,
        json={"codes": ["item.chat", "item.documents"]},
    )
    assert put.status_code == 200, put.text
    assert put.json()["codes"] == ["item.chat", "item.documents"]

    overview = await client.get("/api/v1/home/overview", headers=USER)
    assert overview.status_code == 200, overview.text
    assert overview.json()["favorites"] == ["item.chat", "item.documents"]

    # PUT [] ⇒ 用户显式清空（写哨兵行）⇒ overview 收藏块同步为空列表。
    cleared = await client.put(
        "/api/v1/home/favorites", headers=USER, json={"codes": []}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["codes"] == []

    overviewEmpty = await client.get("/api/v1/home/overview", headers=USER)
    assert overviewEmpty.status_code == 200, overviewEmpty.text
    assert overviewEmpty.json()["favorites"] == []

    # PUT 非空 ⇒ 哨兵被替换，overview 恢复为真实收藏。
    restored = await client.put(
        "/api/v1/home/favorites", headers=USER, json={"codes": ["item.chat"]}
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["codes"] == ["item.chat"]

    overviewRestored = await client.get("/api/v1/home/overview", headers=USER)
    assert overviewRestored.status_code == 200, overviewRestored.text
    assert overviewRestored.json()["favorites"] == ["item.chat"]


# ---------------------------------------------------------------------------
# 用例 2：资产计数对拍（直查 SQL + 三者不可相加的口径）
# ---------------------------------------------------------------------------


async def test_ontology_asset_counts_match_direct_sql(client, dbSession) -> None:
    """overview 的本体资产计数逐项与直接 SQL 对拍，且合计取全库口径。"""
    datasource = DataSource(
        name="home-e2e-datasource",
        type="mysql",
        host="h",
        port=3306,
        database_name="d",
        username="u",
        password_encrypted="x",
        is_active=True,
        visible_roles=None,  # NULL ⇒ 全员可见
    )
    dbSession.add(datasource)
    await dbSession.flush()
    dbSession.add(
        SchemaCache(
            datasource_id=datasource.id,
            schema_name="",
            schema_data=[
                {
                    "table_name": _MATCHED_TABLE,
                    "owner": "",
                    "columns": [{"column_name": "ID"}],
                }
            ],
            schema_version="v1",
        )
    )
    # 一个命中表（归属该数据源）、一个不命中（进未归属桶）。
    dbSession.add(
        OntologyClass(
            class_name="HomeE2EMatched",
            source_table=_MATCHED_TABLE.lower(),
            created_by="home-e2e",
        )
    )
    dbSession.add(
        OntologyClass(
            class_name="HomeE2EUnbound",
            source_table=_UNBOUND_TABLE.lower(),
            created_by="home-e2e",
        )
    )
    await dbSession.commit()

    response = await client.get("/api/v1/home/overview", headers=USER)
    assert response.status_code == 200, response.text
    body = response.json()
    assets = body["ontologyAssets"]

    # ① 命中表的类归属到该数据源；不命中的类不出现在该行。
    row = next(r for r in assets["rows"] if r["datasourceId"] == datasource.id)
    assert row["classCount"] == 1
    assert row["datasourceName"] == "home-e2e-datasource"

    # ② 未归属桶与直接 SQL 对拍。
    expectedUnbound = (await dbSession.execute(_DIRECT_UNBOUND_SQL)).scalar_one()
    assert assets["unbound"]["classCount"] == expectedUnbound

    # ③ 合计行 = 全库口径（含不可见 / 停用源的实体），与直接 SQL 对拍。
    expectedTotal = (await dbSession.execute(_DIRECT_TOTAL_SQL)).scalar_one()
    assert assets["totals"]["classCount"] == expectedTotal

    # ④ 指标卡取 totals（**不是**各行相加；三档不可相加当合计）。
    assert body["metrics"]["ontologyAssetTotal"] == assets["totals"]["classCount"]
    assert body["metrics"]["ontologyAssetTotal"] == expectedTotal


# ---------------------------------------------------------------------------
# 用例 3：近期提问隔离（他人与历史无主行都不进来）
# ---------------------------------------------------------------------------


async def test_recent_questions_isolate_other_users_and_unowned(
    client, dbSession
) -> None:
    """``session_message`` 归属过滤：他人提问不可见；历史 NULL 归属同样隔离。"""
    now = datetime.now(UTC)
    dbSession.add_all(
        [
            SessionMessage(
                session_id="home-e2e-other",
                role="user",
                content="别人的隐私提问",
                channel="chat",
                user_id="someone-else",
                created_time=now,
            ),
            SessionMessage(
                session_id="home-e2e-public",
                role="user",
                content="公共区提问",
                channel="chat",
                user_id=None,
                created_time=now - timedelta(minutes=1),
            ),
            SessionMessage(
                session_id="home-e2e-mine",
                role="user",
                content="我自己的提问",
                channel="chat",
                user_id=USER_ID,
                created_time=now - timedelta(minutes=2),
            ),
        ]
    )
    await dbSession.commit()

    response = await client.get("/api/v1/home/overview", headers=USER)
    assert response.status_code == 200, response.text
    questions = {item["question"] for item in response.json()["recentQuestions"]}

    assert "我自己的提问" in questions
    # P0-08：历史无主（NULL 归属）不自动认领给当前用户
    assert "公共区提问" not in questions
    assert "别人的隐私提问" not in questions


# ---------------------------------------------------------------------------
# 用例 4：三端点齐活（overview / copilot-cards / favorites）
# ---------------------------------------------------------------------------


async def test_three_home_endpoints_are_registered_and_shaped(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """三个首页端点均 200 且结构齐；非 admin ⇒ copilot 卡 scope = MY_ORDERS。"""
    calls: dict[str, object] = {}

    async def _fakeOverview(session, **kwargs):
        calls.update(kwargs)
        return {
            "summary": {"totalOrders": 2, "notArrivedOrders": 1, "orderArrivalRate": 50.0},
            "bySupplier": [],
        }

    monkeypatch.setattr(
        "app.services.home_copilot_cards_service.loadDeliveryTrackingOverview",
        _fakeOverview,
    )
    overview = await client.get("/api/v1/home/overview", headers=USER)
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert set(body) >= {
        "greeting",
        "metrics",
        "approvals",
        "recentQuestions",
        "ontologyAssets",
        "favorites",
    }
    assert isinstance(body["recentQuestions"], list)
    assert isinstance(body["favorites"], list)
    assert set(body["ontologyAssets"]) >= {"rows", "unbound", "totals", "datasourceCount"}

    cards = await client.get("/api/v1/home/copilot-cards", headers=USER)
    assert cards.status_code == 200, cards.text
    cardList = cards.json()["cards"]
    assert len(cardList) == 1
    card = cardList[0]
    assert card["type"] == "DELIVERY_TRACKING"
    # 非 admin ⇒ MY_ORDERS，buyerCodes = (username,)（username 即采购员工号）。
    assert card["scope"] == "MY_ORDERS"
    assert card["scopeLabel"] == "我的采购订单范围"
    assert calls["buyerCodes"] == (USER_ID,)
    assert card["scopeLabel"]
    assert isinstance(card["summary"], list)
    assert set(card["total"]) == {"overdueCount", "arrivalRate"}
    assert card["asOf"]
    assert card["error"] is None

    favorites = await client.get("/api/v1/home/favorites", headers=USER)
    assert favorites.status_code == 200, favorites.text
    assert isinstance(favorites.json()["codes"], list)
