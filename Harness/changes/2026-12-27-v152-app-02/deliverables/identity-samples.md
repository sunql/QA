# APP-02 身份样例（交接 D2 · R6/R9 权限与拒绝回执）

来源：隔离夹具 `backend/app/tests/integration/_v14_p108_support.py`（真实 PG 身份表：`users` / `user_roles` /
`user_organizations` / `ai_application_grant`）。**脱敏**：仅保留别名与角色 / 组织码，无令牌、无真实账号信息。

| 别名 | roles | organizations | 采购应用授权 | 生产应用授权 | 目录 `GET /api/v1/me/ai-applications` | 运行面 |
|---|---|---|---|---|---|---|
| `p108-admin` | `admin` | `A` | 管理面 | 管理面 | 可发布/授权/灰度/撤灰/回退/停用/撤权（管理 API） | 按身份解析（admin 管理面） |
| `p108-proc` | `P108_PROC_VIEWER` | `A` | ROLE `P108_PROC_VIEWER` | 无 | 仅 `procurement-readonly`（v1 / 灰度受众命中 v2）；`total=1` | resolve 200；sessions/query/run/evidence 200；撤权后 403/404 |
| `p108-proc-ab` | `P108_PROC_VIEWER` | `A`,`B` | ROLE `P108_PROC_VIEWER` | 无 | 仅 `procurement-readonly`；`total=1` | 可解析；**看不到** `p108-proc` 的会话（sessions 索引 `total=0`；他人 session/run 404） |
| `p108-prod` | `P108_PROD_VIEWER` | `PLANT` | 无 | ROLE `P108_PROD_VIEWER`（组织范围 `PLANT`） | 仅 `production-plan-attainment`；`total=1` | 访问采购应用 resolve 403；跨应用会话索引 403 |
| `p108-dual` | `P108_PROC_VIEWER` + `P108_PROD_VIEWER` | `A`,`PLANT` | ROLE `P108_PROC_VIEWER` | ROLE `P108_PROD_VIEWER` | 采购 v1（非灰度受众）+ 生产 v1；`total=2` | 两类历史按 appKey 分区；切换应用清旧结果 |
| `p108-none` | `viewer` | 无 | 无 | 无 | `200 {items:[], total:0, limit:20, offset:0}`（不泄露其他应用数量） | resolve/sessions/query/run/evidence 403；跨用户 session 404 |

## 关键拒绝 / 回执口径（已由 `test_v152_app02_entry.py` 验证）

- **未授权 / 撤权**：`resolve` 403 `details.code=APPLICATION_NOT_AUTHORIZED`；目录 `total=0`；
  `GET /{appKey}/sessions` 403；`GET /{appKey}/runs/{runId}` / `/evidence` / `POST /runs/{runId}/resume` 403。
- **跨用户**：他人会话/运行/证据 ⇒ `404`（不泄露存在性）；同角色他人会话索引 `total=0`。
- **跨应用**：用采购 appKey 读生产会话 ⇒ `404`；访问未授权应用的会话索引 ⇒ `403`。
- **灰度**：受众命中 `hitType=GRAY`、`versionNo=2`；非受众 `STABLE` v1；撤灰后新解析/新会话 `STABLE` v1。
- **停用 / 退役**：停用应用不出现在目录（`total=0`），运行面 `409 APP_DISABLED`；
  版本退役后旧会话/旧运行 `409 VERSION_RETIRED`（前端显式「原版本已失效，请新建会话」）。
- **单应用异常隔离**：某个应用发布后资源失效（知识快照缺失）⇒ 目录跳过该应用、其余应用照常返回（`total` 只计获准且可用结果）。
- **管理面不放宽**：普通用户 `GET /api/v1/ai-applications` 仍 `403 APPLICATION_ADMIN_REQUIRED`。
- **目录查询次数**：`users` / `user_roles` / `user_organizations` 各 1 次；`ai_application` 1 次；`ai_application_grant` 1 次（不随卡片数线性增长）。

## 待 D2 补验（未代签）

- 真实 JWT / 三端（界面、开放 API、MCP）同一发布号六份回执、撤灰与取件前撤权（D2 负责）；
- 真实浏览器现场抓取（未就绪，标记待验）。
