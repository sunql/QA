# INT-05 验证记录（verification）

- **worktree**：`.worktrees/v152-d`（分支 `feat/v15-int05`）
- **基线**：`8d4cd0bd`（`origin/main`）
- **迁移头**：`0226`（唯一；本包零迁移）
- **环境**：专用测试库 `qa_metadata_test_v152d`（`localhost:5434`）、Neo4j `7688`、
  Milvus `qa_v152d`（`127.0.0.1:19531`）；**未触碰生产**
- **测试命令模板**

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152d"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v152d"
export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly <files>
```

## 1. 本包新增用例（必跑）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest -q -p no:randomly app/tests/integration/test_v15_int_05_open_api_mcp.py app/tests/unit/test_v15_int_05_open_api_domain_port.py` | **0** | **24 passed**（13 integration + 11 unit） |

### 1.1 逐条验收断言（INT-05.C01–C05、C09）

| 用例 | 断言要点 |
|---|---|
| `test_c01_domainPortNotConfigured_defaultDenied_notTreatedAsSuccess` | 授权通过但端口未配置 ⇒ **503** `DOMAIN_PORT_UNBOUND`；`ai_application_run` **零行** ⇒ 零业务执行（**不**把 503 记为联调成功） |
| `test_c01_delegationNotEnabled_defaultDenied` | 委托未启用 ⇒ **403** `CLIENT_NOT_AUTHORIZED` |
| `test_c09_threeIdentities_denied503andBoundMatchesInternalTruth` | 无权 ⇒ 403 `APPLICATION_NOT_AUTHORIZED`；已授权未绑定 ⇒ 503；已授权已绑定 ⇒ 与**内部入口**真值一致（行键 `A:PO01:10` / `A:PO04:10`、各 30 件、单位「件」、应用版本一致） |
| `test_c09_afterGrantRevoked_cannotFetchEvidence` | 撤销授权 ⇒ 下一次**查询**与**取证**均 403 |
| `test_c02_crossAppAndOrgSpoofRejected_withoutLeakingExistence` | 跨应用 403；冒用组织 B 403 `SCOPE_INSUFFICIENT`；不存在的应用与无权**同形状**（不泄露存在性） |
| `test_c03_procurement_threeEnds_agree_onRowsMetricsAndCitations` | 采购：内部 / REST / MCP **三端**行键、指标、数值、单位、引用版本、应用版本全一致 |
| `test_c03_production_threeEnds_agree_onRatioAndUnit` | 生产：`numerator=110` / `denominator=150` / `value=73.33` / `displayText="73.33%"`；三端一致；比率单位 `%` |
| `test_c04_externalMcpDiscovery_excludesWriteTools_andHidesAppToolsByDefault` | 默认关 ⇒ `app_query`/`app_evidence` **外部不可见**；Wiki 写工具始终不可见 |
| `test_c04_externalMcp_whenEnabled_appToolsVisibleWriteToolsStillHidden` | 开关开 ⇒ 开放面工具可见；**点名 Wiki 写工具 ⇒ `isError`**（不进 handler、零写入） |
| `test_c04_existingMcpSession_afterClientRevoked_nextCallRejected` | **同一存量 MCP 会话**内撤销客户端 ⇒ 下一次 `tools/call` 即业务拒绝 |
| `test_c05_outboundConnectors_zeroExternalCalls_noSecretInAudit` | 未批准目标 / 跨应用凭据 / 已禁用连接器 ⇒ **三次拒绝、零外部调用**；审计含 `credentialRefHash`、**无明文秘密** |
| `test_c05_inboundAndOutboundTypesAreNotInterchangeable` | 入站客户端与出站连接器类型隔离（非只读连接器登记直接 `ValueError`） |
| `test_int05_delegationResolver_intersectionIsServerSide` | 自报 `roles=("admin",)` / 组织 B **不生效**：有效角色 `(P108_PROC_VIEWER,)`、受托组织 `{A}` |
| `unit::test_buildDomainPort_defaultsToUnboundDenyPort` | 默认（两个开关任一关）⇒ `UnboundOpenApiDomainPort`（**默认拒绝**） |
| `unit::test_domainPortEnabled_requiresBothSwitches` | 两个开关**同时**成立才启用 |
| `unit::test_ratioResult_mapsToSingleAggregateFact_andUnitIsPercent` | 比率单位是 `%`，不是聚合单位「件」 |
| `unit::test_answerText_neverFabricatesWhenModelUnavailable` | 模型不可用 ⇒ 答案留空，**不编造** |

## 2. 回归（相邻能力）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest -q -p no:randomly`（本包 2 文件 + P1-10/MCP/委托/INT-07/INT-04/P1-08 共 14 个文件） | **0** | **122 passed**（无失败、无跳过） |

覆盖文件：

```
app/tests/integration/test_v15_int_05_open_api_mcp.py        （新增 13）
app/tests/unit/test_v15_int_05_open_api_domain_port.py       （新增 11）
app/tests/integration/test_mcp_auth.py
app/tests/integration/test_v14_p110_external_tools.py
app/tests/integration/test_v14_p110_open_api_mcp.py          （仅改 1 条断言 10→12）
app/tests/integration/test_v14_p110_delegation.py
app/tests/integration/test_v15_int_07_int05_rejection.py
app/tests/unit/test_v14_p110_external_tools.py
app/tests/unit/test_v14_p110_open_api_contract.py
app/tests/unit/test_v14_p110_open_api_adapter.py
app/tests/integration/test_v14_p108_runtime.py
app/tests/integration/test_v15_int_04_apps.py
app/tests/integration/test_v14_p108_management.py
app/tests/integration/test_v14_p108_procurement_migration.py
```

**未跑 / 跳过**：全量 `app/tests` 未跑（单库不可并发、耗时超预算；执行体纪律只跑定向）。
**依赖不齐**：Milvus / Neo4j / LLM 不参与本包用例（只读链路不依赖）。

## 3. 映射表对账（注册表 vs 实际发现 vs 开放路由）

```bash
cd backend && python -m scripts.v14_p110_open_api_inventory --out-dir /tmp/int05_inventory
```

- 退出码 **0**；`violations: []`
- `mcpToolsRegistered: 12`（Wiki 10 + 开放面 2）
- `externalMcpAllowedTools: [wiki_graph_communities, wiki_graph_insights, wiki_read, wiki_search, wiki_status]`
  ⇒ **开放面工具默认不在外部白名单**（`exposure=gated-readonly`、`external_allowed=gated`）
- 开放 REST 行仍是**两个只读操作**：
  `POST /api/v1/open/apps/{appId}/query`、`GET /api/v1/open/apps/{appId}/runs/{runId}/evidence`
- 其余既有内部 REST 行全部 `external_allowed == "false"`

## 4. 脱敏回执（隔离夹具实测）

产物：`deliverables/int05-two-apps-two-ends-receipt.json`

**性质声明（重要）**：以下回执来自**隔离测试库 + 真实代码路径 + 真实数据库对象**
（P1-08 D1–D7 采购夹具 + 生产两行夹具），**不是**桩服务输出；
但**未在真实授权环境（真实受限测试身份 + 可信委托）验收** ⇒
**不构成 G4 签署依据**，也**不得**当作生产回执引用。

采购应用（`procurement-readonly`，应用版本 `1`）：

| 端 | 行键 | 指标 | 数值 | 单位 | 引用版本 |
|---|---|---|---|---|---|
| 内部 / REST / MCP（三端一致） | `A:PO01:10` | `OVERDUE_OPEN_QTY` | 30 | 件 | `ont06_policy_v1.pdf@v1`、`ont06_appendix_v1.xlsx@v1` |
| 内部 / REST / MCP（三端一致） | `A:PO04:10` | `OVERDUE_OPEN_QTY` | 30 | 件 | 同上 |

⇒ 与任务书公共真值一致：「A 共 2 行 60 件」（D1 逾期 30 + D6 逾期 30；
D2 当日到期不计、D3 结清、D4 缺日期单列、D7 已关闭排除、B 组不可见）。

生产应用（`production-plan-attainment`，应用版本 `1`）：

| 端 | 行键 | 指标 | 数值 | 单位 | 引用版本 |
|---|---|---|---|---|---|
| 内部 / REST / MCP（三端一致） | `aggregate:line1,line2` | `PRODUCTION_PLAN_ATTAINMENT` | 73.33 | % | `production_plan_definition.md@v1` |

⇒ 与任务书公共真值一致：合计完成 110 ÷ 合计计划 150 = **73.33%**
（**不是**行比例平均 76%）。

一致性判定（同一凭据、同一应用、REST 与 MCP 两端）：

```
factsEqual = true      citationsEqual = true      appVersionEqual = true
```

## 5. 审计索引

| 事件 | 来源 | 载荷关键字段 |
|---|---|---|
| `open_api_delegation_created` | 委托决策（REST 与 MCP **共用**） | `decision`(ALLOW/DENY)、`reasonCode`、`actorKind=final_user`、`clientKind=ai_application`、`clientId`、`userId`、`appKey`、`appVersion`、`manifestDigest`、`effectiveRoles`、`authorizedOrganizations`、`requiredScope`、`requestId` |
| `external_tool_invocation_created` / `_denial_` / `_timeout_` / `_error_` / `external_tool_connector_updated` | 出站连接器 | `decision`、`outcome`、`reason`、`category`、`connectorDirection=outbound_connector`、`credentialRefHash`（**无明文**）、`latencyMs`、`correlationId` |

**审计无明文令牌/秘密**（`test_c05_*` 与既有 `test_v14_p110_external_tools.py` 双重断言）。

## 6. 真实阻塞（未验收项 + 责任人 + 复跑条件）

| 阻塞 | 责任人 | 复跑条件 | 影响 |
|---|---|---|---|
| **真实受限测试身份**（受控 Bearer、用户角色/组织、真实委托行） | 平台管理员（D 线）/ DBA | 发放真实测试账号 + 真实委托授权行后，重跑 `test_v15_int_05_open_api_mcp.py` 的 C03/C06/C08 场景 | C06、C08 **待验** |
| **真实授权测试环境**（隔离环境 + 已发布双应用 + 授权客户端） | A 线（INT-04 发布真实应用）+ 平台管理员 | 应用正式发布且授权客户端可用后，用 `backend/scripts/v15_int_05_open_api_client_example.py` 重跑 | 真实回执 **缺失**；G4 **未签** |
| **客户端停用 / 撤单 / 终止会话 / 版本回退的运维动作** | 平台管理员 | 具备运维操作权后按 `rollback.md` §3 演练并留存审计 | C06/C08 **待验** |
| **CI 基线重算**（新增 1 integration + 1 unit 文件） | INT-08 / P0-06 | 按 `summary.md` §5 文件清单重算分片基线 | 分片归属 **待重算**（本包不改 `baseline.csv`） |
| **三库对照（Oracle/MySQL）** | B 线（INT-06） | 本包只读链路不依赖方言；由 B 线交付 | 不阻塞本包 |

## 7. 数字口径声明

- 本包**未产生**任何生产数字；文中所有数量（2 行 / 60 件 / 110 / 150 / 73.33%）
  均为**隔离夹具**内 P1-08 既有 D1–D7 与生产两行夹具的**实测**结果。
- 生产侧真实值一律为 **unknown**（本包未连接生产、未连接现场数据库）。
- **未代签** G1–G5；G4 由 A、D 共同交付，本包只交 D 侧证据。

## CI 修复（2026-12-23 · PR #294 unit shard 0 红）

- `test_feature_flags_two_state.py::test_开关清单与config一致`：新增开关 `ENABLE_OPEN_API_DOMAIN_PORT`
  未登记两态表 ⇒ 加入 `_SERVICE_GATES`。
- 该开关的**装配条件**是 `openApiDomainPortEnabled()`（本开关 **且** `ENABLE_AI_APPLICATIONS`），
  而两态表要求「开关开 ⇒ 闸门读到 True」⇒ 另加 `openApiDomainPortFlagEnabled()`
  （**只读本开关自身**）作为取证入口；两函数职责与关系已在 docstring 写明
  （避免出现第二份开关口径）。
- 复跑：`test_feature_flags_two_state.py` ⇒ **25 passed**。

## CI 修复 2（2026-12-23 · PR #294 integration shard 0 红）

- `test_mcp_server.py::test_all_ten_tools_registered` 与
  `test_readonly_mcp_tool_inventory_is_explicit` 断言的是**进程内**工具集合（10 个 Wiki 工具），
  而 INT-05 新增的开放面只读工具 `app_query` / `app_evidence` **始终注册**（工具注册是事实）⇒ 集合变为 12 个。
  - `READ_ONLY_MCP_TOOL_NAMES` 增补这两个只读工具，并注明**本清单 ≠ 外部可见清单**
    （外部放行由 `mcp_external_guard.isAllowedForExternal` 独立判定 ⇒ 不扩大外部暴露面）；
  - 用例改名为 `test_all_registered_tools_present`（不再含 "ten"）并更新期望集合（**集合相等**保护保留）。
- ⚠️ `test_mcp_server.py` **不在** 51 个核心集成套件内 ⇒ 改名不影响基线节点名。
- 复跑：`test_mcp_server.py` + `test_mcp_auth.py` + `test_feature_flags_two_state.py` ⇒ **51 passed**。
