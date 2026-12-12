# P0-01 统一数据权限 — 基线

## 分支与提交

| 项 | 值 |
|---|---|
| 工作分支 | `feat/p001-phase-a`（**未 push**） |
| 初始基线（任务书） | `05042c6` |
| 实际开发基线（main） | `0c367bcc`（`test(p008): 修 unit shard 0 的 2 条回归`） |
| 收尾前分支 HEAD | `bcca55ba` |
| rebase 到 main 后 | `3fbf2f32`（`feat(p001): 授权矩阵 + 资产键迁移/调度身份核对 CLI`） |
| 收尾新增提交 | 见 `git log --oneline 0c367bcc..feat/p001-phase-a` |
| 工作区差异 | 仅本包新增/修改；历史 `raw/`、`.env`、生产配置未改 |

## 环境别名

| 项 | 值 |
|---|---|
| 元数据库（专用） | `qa_metadata_test_p001` @ `localhost:5433` |
| `TEST_DATABASE_URL` | `postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_p001`（凭据不落档） |
| `TEST_NEO4J_URI` | `bolt://localhost:7688`（独立测试实例） |
| Alembic | `0206`（本包新增迁移；down_revision `0205`） |
| 业务库 | T06 收尾已用真实 PostgreSQL 业务表执行对照（见 `verification.md` §9）；Oracle 业务库未连接 |

## 旧行为（改造前）

1. 表级 ACL 的授权身份是**裸大写表名**（`data_permission_grant.table_name`）；`normalizeTableName` 抹掉 owner。
2. 执行层守卫 `data_access_guard.assertTablesAllowed` 是唯一安全边界，接在业务库 `execute_read_only` 两个适配器首行（69 个调用点零改动被覆盖）。
3. `RequestScope` 只带 `user_id` / `role_codes` / `datasource_id`，判定结果只有「允许/拒绝」，无行谓词、允许列、脱敏与策略版本。
4. 定时调度 0202 起以 `agent_schedule.user_id` 执行；身份不可还原 ⇒ 跳过（fail-closed）。
5. 已知缺口：同一数据源内 `PURCHASE.ORDER_DETAIL` 与 `FINANCE.ORDER_DETAIL` 归一后同为 `ORDER_DETAIL`，只授权其一会被连带放行（越权）。

## 可复用范围

- `data_access_guard` 的守卫漏斗、`RequestScope` ContextVar、L0 `assertDatasourceVisible`、`data_table_keys` 的 CTE 作用域遍历 —— 全部复用，未重写。
- 0201（表级 ACL 表）/ 0202（调度执行身份）迁移与既有回归（`test_table_acl_end_to_end` 9、`test_data_access_guard` 13、`test_data_permission_api` 26、`test_agent_scheduler_identity` 4，见前序 commit message）作为存量基线。
- 红线：本包**未修改** `business_db_pool`、`data_permission_grant_service`、`session_ownership`、`session_guard`。

## 真实库核对

- 专用库在收尾开始时为空（`data_source=0` 等），alembic 实测 `0206`。
- 收尾证据所需的 `schema_cache` / `data_permission_grant` / `agent_*` 数据均在本包专用库内用脱敏结构夹具临时种入，未触碰生产库、向量集合或对象前缀。
- 同库串行执行：每次只跑一个 pytest 文件。
