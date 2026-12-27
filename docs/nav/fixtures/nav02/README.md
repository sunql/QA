# NAV-02 响应样本（合成）

> 全部由测试库（`qa_metadata_test_nav02`）中的**合成迁移后菜单树**（与 NAV-01
> `navigation.business.json` 同一组 6 叶 + 1 utility）通过完整 HTTP 链路生成，
> 不含任何生产数据、真实用户或真实授权。**不覆盖 NAV-01 既有样本**。

| 文件 | 接口 | 说明 |
|---|---|---|
| `navigation.business.v1.response.json` | `GET /api/v1/menu-config/navigation`（`ENABLE_NAV_CENTERS=true`） | 新导航 v1 响应（`version:"nav-v1"`, `configVersion:"nav-config-v1"`）；与 NAV-01 `navigation.business.json` 字段一致（去掉 `_synthetic/_note`） |
| `menu-config.legacy.v2.response.json` | `GET /api/v1/menu-config`（迁移后旧父级投影） | 旧两层 DTO（`version:"2026-09-01"`）：由 `legacyParents` + 实时 `E(user)` 重建；叶子字段取 DB 当前值 |

生成方式：`backend` 下以 `pgApiClient` + `seedBusinessMigratedTree`（`app/tests/_nav_menu_support.py`）
发起真实 `httpx` 请求并落盘；同源断言见
`backend/app/tests/integration/test_menu_config_api.py`（业务/技术样本逐字段比对 NAV-01 fixtures）
与 `test_old_menu_config_post_migration_uses_legacy_projection`。
