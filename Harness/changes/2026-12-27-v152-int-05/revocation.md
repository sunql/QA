# D2 · INT-05 撤销与恢复记录（revocation）

- **协议版本**：`v152-int05-three-ends-v1`
- **基线**：`a625768c`（`origin/main`，已含 A1/B1/D1）｜**迁移**：`0233`（零迁移）
- **环境**：隔离探针库 `qa_metadata_test_v152_d2_probe@localhost:5434` + 本地隔离
  uvicorn（真实 HTTP/MCP + 真实 Bearer + 真实子进程 SDK 样例）；pytest 侧隔离库
  `qa_metadata_test_v152_d2@localhost:5434`（真实 PG + 完整 API 链路）
- **身份**：`p108-proc`（`P108_PROC_VIEWER`/组织 A，客户端甲 = `procurement-readonly`）、
  `p108-prod`（`P108_PROD_VIEWER`/`PLANT`，客户端乙 = `production-plan-attainment`）
- **原始回执**：`deliverables/revocation-receipts.json`、`deliverables/sdk-example-receipts.json`、
  `deliverables/rejection-samples.json`、`two-apps-three-ends.csv`
- **性质**：隔离环境真实代码路径回执；**不是生产回执、不替代正式身份、不代签 G4**。
  令牌/密钥不落任何文件（回执已脱敏并扫描确认）。

## 1. 执行 SDK 示例（C06 前置）

真实子进程执行 `backend/scripts/v15_int_05_open_api_client_example.py`（服务端 =
本地隔离 uvicorn，真实 REST + 真实 `/mcp/`）：

| 应用 | 问题 / 筛选 | 退出码 | 结论 |
|---|---|---|---|
| `procurement-readonly` | 哪些订单逾期？ | **0** | REST/MCP `factsEqual=true`、`citationsEqual=true`、`appVersionEqual=true`（2 行 30/30 件，引用 `ont06_appendix_v1.xlsx@v1` / `ont06_policy_v1.pdf@v1`），取证 200 |
| `production-plan-attainment` | 计划达成率是多少？ / `{period:2026-12, siteCode:PLANT1, unit:件}` | **0** | 同上；`aggregate:line1,line2` = 73.33%（单位 `%`），取证 200 |

原始脱敏 stdout/stderr 见 `deliverables/sdk-example-receipts.json`。

## 2. 撤销演练时序（执行前 / 拒绝时 / 恢复后）

| # | 动作 | 甲（采购）结果 | 乙（生产） | 内部 / Wiki | 回执字段 |
|---|---|---|---|---|---|
| 0 | **执行前**（同快照 6 份回执已采集） | 200：`A:PO01:10`=30 件、`A:PO04:10`=30 件；runId `778ebbff-0457-45fe-8937-61f532b4ca23`；取证 2 条 | 200：73.33% | 200 | `before` |
| 1 | **撤销客户端甲授权行**（`DELETE /grants/{grantId}`） | 查询 403 `APPLICATION_NOT_AUTHORIZED`；**历史运行取证 403 `APPLICATION_NOT_AUTHORIZED`（不取旧证据）** | 200 | 内部生产 200 | `grantRevoked` |
| 2 | **停用客户端甲**（`POST /{app}/disable`） | 查询 403 `APP_DISABLED`；历史取证 403 `APP_DISABLED` | 200 | — | `appDisabled` |
| 3 | **重新启用但不补授权** | 仍 403 `APPLICATION_NOT_AUTHORIZED`（**已撤授权不复活**） | — | — | `appEnabled_grantStillRevoked` |
| 4 | **恢复授权**（`POST /grants` ROLE READ） | 200：真值不变（2 行 30+30 件）；runId `40d15a1e-184c-45c0-9fe8-202af1798164` | — | — | `restored` |
| 5 | **终止旧会话**（`user_sessions.revoked_at`） | 旧 Bearer 401 `AUTH_EXPIRED` | 200（不受影响） | 内部生产 200；重新签发会话后甲 200 | `sessionRevoked` |
| 6 | **关闭端口**（去掉 `ENABLE_OPEN_API_DOMAIN_PORT` 并重启隔离服务） | 开放面 503 `DOMAIN_PORT_UNBOUND`；外部 MCP `app_query` 不可见 | 开放面 503 `DOMAIN_PORT_UNBOUND` | **内部采购 200、内部生产 200**（内网独立） | `portClosed` |
| 7 | **恢复端口**（重新开启并重启） | 开放面 200，真值不变 | 开放面 200 | — | `portRestored` |

**拒绝语义（REST → MCP）**：步骤 1/2 的 MCP 工具拒绝文本携带与 REST `details.code`
一致的 reason code（`APPLICATION_NOT_AUTHORIZED` / `APP_DISABLED`，见
`backend/app/services/open_api_errors.py::toMcpToolError` 的最小修复与单测
`test_mcpToolErrorCarriesReasonCode_whenDifferentFromCategory`）。

## 3. 审计与副作用核对（回执 `auditAndSideEffects`）

| 项 | 实测 |
|---|---|
| 委托审计 `open_api_delegation_created` | ALLOW 16 / DENY 7 |
| DENY 原因码集合 | `{APPLICATION_NOT_AUTHORIZED, APP_DISABLED, VERSION_RESOURCES_UNAVAILABLE}`（最新撤权记录保留；含拒绝样例的依赖不可用拒绝） |
| 出站外部工具事件 `external_tool_*` | **0**（零外发；未批准目标保持关闭） |
| 业务表计数（`procurement_chase_draft` / `procurement_chase_line` / `procurement_rfq_draft` / `workflow_instance` / `business_command` / `approval_task`） | 全部 **0**（零业务写入） |
| 运行写工具计数 | 全部 `writeToolCalls=0`、`toolCalls=[]`（pytest 断言） |
| 审计含明文令牌/密钥 | **否**（回执扫描 `Bearer `/`eyJ` 零命中；`secretsInAudit=false`） |
| 凭据与未授权目标外发 | **无**（`externalToolEvents=0` 且无 `external_tool_invocation_created`） |

## 4. 自动化对照（pytest，真实 PG + 完整 API 链路）

- `backend/app/tests/integration/test_v152_int_05_revocation.py::
  test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore`：
  撤授权 → 停用 → 不复活 → 恢复授权 → 终止会话 → 关端口/恢复 → B/内网独立 →
  审计保留/零业务写入/零外发。
- 既有复用：`test_v15_int_05_open_api_mcp.py::test_c04_existingMcpSession_afterClientRevoked_nextCallRejected`
  （存量 MCP 会话内撤权下一次即拒）、`test_v14_p110_delegation.py::test_c09_clientCredentialRevoked_bothEndsRejected_auditQueryable`
  （终止会话 REST/MCP 两端 401）、`test_v15_int_05_open_api_mcp.py::test_c09_afterGrantRevoked_cannotFetchEvidence`。

## 5. 复跑条件与未覆盖

- **可复跑**：隔离环境（上述命令/探针）已有确定回执；
- **待验（正式环境）**：真实生产/外部授权客户端凭据、真实运维撤权动作、正式
  业务源与业务负责人签署；真实环境未就绪 ⇒ 保留「待验」，不降级验收标准；
- **回退**：关 `ENABLE_OPEN_API_DOMAIN_PORT`（L0）即回到默认拒绝且内网不受影响；
  详见 `rollback.md`。


## 6. R10 发布及撤权补充（灰度 / 撤灰 / 跨用户）

- **灰度发布与受众**：采购应用发布 v2 灰度（audience `userIds=["p108-proc"]`）后，
  `p108-proc` resolve 命中 `versionNo=2 / hitType=GRAY`，REST/MCP 查询 `appVersion=2`
  且真值不变（2 行 30+30 件）；同角色非受众 `p108-proc-ab` 仍走稳定版 v1（STABLE）。
  证据：`test_v152_int_05_revocation.py::test_v152_r10_grayPublishWithdraw_openApiAudienceAndStable`、
  `deliverables/identity-samples.json`（`gray_audience` / `stable_non_audience`）。
- **撤灰**：`POST /api/v1/ai-applications/{appKey}/gray/withdraw` 后新请求回到稳定版 v1
  （`appVersion=1`），真值不变；旧灰度运行按钉住版本仍可重验（200，非 RETIRED）。
  证据：同上用例 + `deliverables/identity-samples.json`（`gray_withdrawn`）。
- **跨用户会话 / 运行 / 证据**：同应用同角色另一用户（`p108-proc-ab`，授权 A+B）可正常
  查询本应用（3 行 140 件），但访问 `p108-proc` 的 run / session / evidence 一律 404
  `RESOURCE_NOT_VISIBLE`（与不存在同形，REST 同 error、MCP 同文本；内部入口同样 404），
  本人取证不受影响。证据：`test_v152_int_05_revocation.py::test_v152_r5_crossUserSameApp_runSessionEvidenceRejected`。
- **取件前撤权**：见 §2 与 R5 行（`test_p0_07_v13_d05.py::test_d05_03c/03d`、
  `test_p0_09_batch1_recheck.py::test_x02_*`；`permission-replay.csv`）。
- **界面端口径**：`two-apps-three-ends.csv` 的 `end=internal` 为应用内入口/界面共用的
  运行服务回执（同发布号 v1、同快照 src-1/plan-1）；浏览器走查由 APP-02（A6）交付，
  本包不另造用户应用目录、不改问答入口。
