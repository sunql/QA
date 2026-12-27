# OPS-01 · V1.5.2 同权限导出与取件前撤权（export-auth）

- **协议**：`ops01-export-auth/v1`
- **端点**：`GET /api/v1/ops-metrics/export`
- **开关**：`ENABLE_OPS_METRICS`（默认关；关闭时端点 404，与页面同面）
- **权限来源**：与页面 `/ops-metrics/summary`、`/ops-metrics/executions` **同一个** `OpsScope.forUser(user)`
- **原始回执**：同目录 `export-auth-evidence.json`（由真实 PostgreSQL + 完整 API 链路用例落盘）

## 1. 契约

| 项 | 规则 |
|---|---|
| 认证 | `getCurrentUser`（登录即可；无 admin 门禁） |
| 范围解析 | 每次请求重新解析当前身份并构造 `OpsScope.forUser`（下载时重验） |
| admin | 全量执行（`scope` 行为 `scope,admin`） |
| 非 admin | 仅本人名下执行（`scope` 行为 `scope,self`，`user_ids=(userId,)`；空身份 fail-closed） |
| 查询参数 | `periodFrom/periodTo/applicationIds/versionNos/models` **只能收窄**；没有扩大用户范围的参数 |
| 输出 | `text/csv; charset=utf-8`，`Content-Disposition: attachment; filename="ops-metrics-export.csv"`，`Cache-Control: no-store` |
| 列与页面一致 | 与 `/executions` 同一 `executionDetail`（服务端脱敏，**不含任何正文/原文**；含 `degraded / degradationKnown / degradationReasons` 显式降级列） |
| 撤权 | 角色撤销 / 会话吊销后，**下一次下载**立即按当前 DB 身份重算范围或被拒（不沿用页面已加载范围） |

## 2. 实测证据（真实 PG `qa_metadata_test_v152_d3` + 完整 API 链路）

用例节点：`backend/app/tests/integration/test_v15_ops_01_ai_ops.py::test_导出同权限_受限仅本人_管理员全量_取件前撤权`

| 身份 | 操作 | 预期 | 实际（退出码 0） |
|---|---|---|---|
| 受限 stub（`analyst`） | 打开页面同端点 `/summary`、`/executions`、`/export` | 仅本人执行；无跨组织行 / 无正文 | `200`，`scope,self`；本人 executionId 出现；跨组织 executionId **不出现**；正文标记 **不出现** |
| 管理员 stub | `GET /export` | 全量 | `200`，`scope,admin`；两名用户的 executionId 均出现 |
| 真实 Bearer admin（撤角色前） | `GET /export` | 全量 | `200`，`scope,admin`；受限用户执行 **出现** |
| 真实 Bearer admin（**取件前撤角色**） | 同一 Bearer 再 `GET /export` | 下载时重验 ⇒ 范围收窄为本人 | `200`，`scope,self`；受限用户执行 **不出现** |
| 真实 Bearer 受限用户（撤会话前） | `GET /export` | 仅本人 | `200`，`scope,self`；本人执行出现；他人执行不出现 |
| 真实 Bearer 受限用户（**取件前吊销会话**） | 同一 Bearer 再 `GET /export` | 拒绝，不交付旧字节 | `401`；响应体不含任何 executionId |

开关回退面（`test_关闭入口后数据与审批历史保留` / `test_ops_endpoints_404_when_disabled`）：
关闭 `ENABLE_OPS_METRICS` 后 `/export` 与 `/summary`、`/ops-feedback/**` 一样返回 **404**；重新开启后案件、审批历史与执行明细仍在。

## 3. 与页面的关系

- 页面（`/ops-dashboard` 的 `OpsMetricsPanel`）与导出按钮共用同一 `OpsScope` 语义；
  前端只调用 `/ops-metrics/export`（blob），**不接受客户端上报范围**。
- 导出是**读**操作：不写任何业务表、不写台账；越权 / 泄露时可按 `rollback.md` 关开关停止。

## 4. 受限与未覆盖

- **跨组织真实浏览器用例**：已登记为待验（本环境共享 `localhost:5173` 为既有容器，非本 worktree 构建；
  需隔离前后端栈后按 `verification.md` §未执行项复跑）。服务端同权限断言已由真实 PG 集成用例覆盖。
- 导出行数上限沿用事实扫描上限（`MAX_EXECUTION_SCAN=5000` 条执行 / `MAX_ATTEMPT_SCAN=20000` 次调用）；
  超出时与页面 `/executions` 口径一致（同源截断，不另造口径）。
