# D2 · INT-05 验证记录（verification）

- **worktree**：`.worktrees/v152-d2`（分支 `feat/v152-d2`）
- **基线**：`a625768c`（`origin/main`，已含 A1/B1/D1/A2/B5）｜**迁移 head**：`0233`（唯一）
- **环境**：pytest 库 `qa_metadata_test_v152_d2@localhost:5434`；探针库
  `qa_metadata_test_v152_d2_probe@localhost:5434`；`TEST_NEO4J_URI=bolt://localhost:7688`；
  **未触碰生产 5433**
- **命令纪律**：pytest 经 `/tmp/qa_pytest_lock.py` 串行；探针使用独立库 + 本地隔离 uvicorn
- **性质**：隔离环境实测；**不替代正式生产身份**；未代签 G4/G1

## 1. 探针实跑（真实 uvicorn + 真实 HTTP/MCP + 真实子进程 SDK 样例）

```bash
cd backend
export TEST_DATABASE_URL='postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_v152_d2_probe'
.venv/bin/python ../Harness/changes/2026-12-27-v152-int-05/tools/probe_v152_int05.py
```

| 项 | 结果 |
|---|---|
| 退出码 | **0** |
| 六份回执 | `two-apps-three-ends.csv`（2 应用 × internal/rest/mcp；含 runId/executionId/授权交集/行键摘要/单位/证据版本/源版本/降级） |
| SDK 子进程 | `deliverables/sdk-example-receipts.json`：采购退出码 **0**、生产退出码 **0**；`factsEqual/citationsEqual/appVersionEqual=true` |
| 拒绝样例 | `deliverables/rejection-samples.json`：unauthorized / organizationSpoof / clientClaimedValidityAt / dependencyUnavailable / disabledIdentity |
| 撤销演练 | `deliverables/revocation-receipts.json` + `revocation.md`：撤授权 / 停用 / 不复活 / 恢复 / 终止会话 / 关端口与恢复 |
| 身份样例 | `identity-samples.csv` + `deliverables/identity-samples.json`（普通 / 双组织 / 灰度 / 非受众 / 撤灰 / 无权 / 撤授权 / 停用 / 会话终止） |
| 审计与副作用 | delegationAllow=16 / delegationDeny=7 / denyReasonCodes=`[APPLICATION_NOT_AUTHORIZED, APP_DISABLED, VERSION_RESOURCES_UNAVAILABLE]` / externalToolEvents=0 / 业务表计数全 0 / 审计无明文令牌 |
| 脱敏扫描 | `grep -rn "Bearer \\|eyJ" deliverables two-apps-three-ends.csv` 无命中 |

### 1.1 三端同快照对照（CSV 摘要）

| 应用 | 端 | appVersion | 授权交集 | 行键/事实 | 单位 | 证据版本（文档@版本#定位） | 源版本/摘要 | 降级原因 |
|---|---|---|---|---|---|---|---|---|
| procurement-readonly | internal/rest/mcp（三端一致） | 1 | A / P108_PROC_VIEWER / scope=null | `A:PO01:10`=30、`A:PO04:10`=30（rowCount=2；digest `b35a2c79…`） | 件 | `ont06_appendix_v1.xlsx@v1#sheet:逾期明细;cell:B2`、`ont06_policy_v1.pdf@v1#page:1;section:第二条` | src-1 / `21f647ae…` | `UNIFIED_QUERY_NOT_BOUND\|ANSWER_LLM_UNAVAILABLE` |
| production-plan-attainment | internal/rest/mcp（三端一致） | 1 | PLANT / P108_PROD_VIEWER / scope=PLANT | `aggregate:line1,line2` = 73.33（rowCount=2；digest `3da08364…`） | % | `production_plan_definition.md@v1#section:计划达成率` | plan-1 / `fbfad0d4…` | `UNIFIED_QUERY_NOT_BOUND\|ANSWER_LLM_UNAVAILABLE` |

（探针未配置本地模型 key ⇒ 答案留空且标 `ANSWER_LLM_UNAVAILABLE`；事实照给、不编造；
`UNIFIED_QUERY_NOT_BOUND` 为 A1/B1 已知上游降级，非本包缺陷。完整 runId/executionId 见 CSV。）

## 2. 判据差异 RED → 最小修复 GREEN

| 阶段 | 证据 |
|---|---|
| **RED（修复前）** | 直接调用 `toMcpToolError`：`APPLICATION_NOT_AUTHORIZED` → `'[SCOPE_INSUFFICIENT] 应用不存在或无权访问'`（`contains_code=False`）；`APP_DISABLED` / `VERSION_RESOURCES_UNAVAILABLE` / `DOMAIN_PORT_UNBOUND` 同样缺失 reason code；三端拒绝语义无法逐码对照 |
| **修复** | `backend/app/services/open_api_errors.py::toMcpToolError`：`code != category` 时输出 `[CATEGORY] CODE: message`；`code == category` 逐字不变 |
| **GREEN（修复后）** | `[SCOPE_INSUFFICIENT] APPLICATION_NOT_AUTHORIZED: 应用不存在或无权访问`、`[DEPENDENCY_UNAVAILABLE] VERSION_RESOURCES_UNAVAILABLE: 应用版本引用的资源当前不可用`、`[DEPENDENCY_UNAVAILABLE] DOMAIN_PORT_UNBOUND: 领域执行端口未就绪`；`RESOURCE_NOT_VISIBLE` 保持 `[RESOURCE_NOT_VISIBLE] 资源不存在或无权访问`；单测 `test_v14_p110_open_api_contract.py::test_mcpToolErrorCarriesReasonCode_whenDifferentFromCategory` |

## 3. pytest 定向与回归（真实 PostgreSQL + 完整 API 链路）

### 3.1 本包新增（9 节点）

| 文件 | 节点 |
|---|---|
| `backend/app/tests/integration/test_v152_int_05_three_ends.py` | `test_v152_t02_rejectionSamples_discoveryAndExecution`；`test_v152_c01_c07_unbound503_vs_dependencyUnavailable_andValidityAt`；`test_v152_c02_crossAppRunIdAndOrgSpoof_realPort_noLeak`；`test_v152_c03_procurement_threeEnds_sameSnapshot_contractAndEvidence`；`test_v152_c03_production_threeEnds_sameSnapshot_contractAndEvidence` |
| `backend/app/tests/integration/test_v152_int_05_revocation.py` | `test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore`；`test_v152_c08_appVersionRollback_realPort_oldVersionNotResolved`；`test_v152_r10_grayPublishWithdraw_openApiAudienceAndStable`；`test_v152_r5_crossUserSameApp_runSessionEvidenceRejected` |
| `backend/app/tests/unit/test_v14_p110_open_api_contract.py` | 新增 `test_mcpToolErrorCarriesReasonCode_whenDifferentFromCategory` |

### 3.2 结果（两次串行锁定运行，退出码均 0）

- 运行 A（D2 定向 + 既有开放面/委托/MCP 回归）：`/tmp/d2_tests.log`
- 运行 B（Batch2 §5 指定补充套件 + R5 撤权/无主/未知依赖重放）：`/tmp/d2_r5_tests.log`

| 批次 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| A | 见下（D2 新增 9 节点 + 既有开放面/委托/MCP/单元回归，经 `/tmp/qa_pytest_lock.py`） | **0** | **93 passed, 1 warning in 148.45s**（含新增 9 条 + 新增 1 条 unit；无失败/无跳过） |
| B | 见下（11 个 R5/§5 套件，经 `/tmp/qa_pytest_lock.py`） | **0** | **109 passed, 1 warning in 372.84s**（R5 核心重放 + `run_visibility` / `wiki_audit`；详表见 `permission-replay.csv`） |

运行命令（两批均经锁并显式导出隔离库；探针/测试不共享库）：

```bash
cd backend
export APP_ENV=test
export TEST_DATABASE_URL='postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_v152_d2'
export TEST_NEO4J_URI='bolt://localhost:7688'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <文件清单>
```

运行 A 文件清单：
```
app/tests/integration/test_v152_int_05_three_ends.py
app/tests/integration/test_v152_int_05_revocation.py
app/tests/integration/test_v15_int_05_open_api_mcp.py
app/tests/integration/test_v15_int_07_int05_rejection.py
app/tests/integration/test_v14_p110_delegation.py
app/tests/integration/test_v14_p110_external_tools.py
app/tests/integration/test_mcp_server.py
app/tests/integration/test_v14_p110_open_api_mcp.py
app/tests/unit/test_v15_int_05_open_api_domain_port.py
app/tests/unit/test_v14_p110_open_api_contract.py
```

运行 B 文件清单：
```
app/tests/integration/test_v15_int_07_run_visibility.py
app/tests/integration/test_v15_int_07_wiki_audit.py
app/tests/integration/test_p0_09_v13_d07_doc.py
app/tests/integration/test_p0_09_v13_d07_scope.py
app/tests/integration/test_v14_d06_history_ownership.py
app/tests/integration/test_v14_ont06_cache_revocation.py
app/tests/integration/test_p0_07_v13_d05.py
app/tests/integration/test_p0_09_batch1_recheck.py
app/tests/integration/test_session_guard_api.py
app/tests/integration/test_p0_09_t03_public_example.py
app/tests/integration/test_p103_dependency_contract.py
```

**累计**：运行 A（93 passed）+ 运行 B（109 passed）= **202 passed**，**0 failed / 0 skipped**；
唯一 warning 为既有 `pymilvus` / `pkg_resources` 弃用提示，非本包引入。

### 3.3 静态检查

- `ruff check`：新增/修改文件全通过
- `git diff --check`：退出码 0
- `alembic heads`：`0233 (head)`（唯一）
- 无 sqlite / 无 mock 业务服务；测试文件行数 < 800（`three_ends` 608 / `revocation` 592 / `_support` 420）

## 4. 断言要点（与 C01–C09 对应）

| 编号 | 断言要点 |
|---|---|
| C01 | 端口未配置 REST 503 `DOMAIN_PORT_UNBOUND`（success=false、零运行）；MCP 隐藏 app 工具 + `MCP_TOOL_NOT_ALLOWED`；委托未启用 403 `CLIENT_NOT_AUTHORIZED` |
| C02 | 跨应用 evidence 403 `APPLICATION_NOT_AUTHORIZED`；跨应用 runId 与不存在同形 404（REST 同 error/message、MCP 同文本）；冒用组织 403 `SCOPE_INSUFFICIENT`；真实 admin Bearer 不兜底；自报 admin 头无效；stub 头拒绝 |
| C03 | 两应用 × 三端 `runContract` 全字段相等（授权交集/行键摘要/快照/源版本/降级）；事实/单位/证据版本一致；运行号独立；审计 ALLOW 的角色/组织与契约一致；拒绝码 REST↔MCP 一致 |
| C04 | 默认关隐藏；开关开可见；Wiki 写工具不可见且点名 `isError`；存量 MCP 会话内撤权下一次即拒（既有测试复跑） |
| C05 | 未批准目标/跨应用/禁用连接器零调用、审计 `credentialRefHash` 无明文；演练断言零 `external_tool_*` 事件 |
| C06 | SDK 样例子进程退出码 0（两应用）；停用甲后甲 403、乙/内部/Wiki 正常；重新启用不复活已撤授权 |
| C07 | 未绑定 503 vs `VERSION_RESOURCES_UNAVAILABLE` 逐码区分；LLM 不可用答案留空 + 降级原因 `ANSWER_LLM_UNAVAILABLE`；客户端自报 `validityAt` 422；重复拒绝不扩权 |
| C08 | 撤权→停用→不复活→恢复→终止会话→关端口/恢复；审计 DENY 原因码保留；零外发；业务表计数 0；运行 `writeToolCalls=0`/`toolCalls=[]`；版本回退与工具停用 503 |
| C09 | 无权 403 / 已授权未绑定 503 / 已绑定与内部真值一致 / 撤权后查询与取证均拒（既有 + 新增复核） |

## 5. R5/R10 增补验证（详表见 `permission-replay.csv`）

- R5 策略 × 角色 × 入口 × 回执 → `permission-replay.csv`（38 行；含待验未决项，不签 G1）
- 身份样例 → `identity-samples.csv` / `deliverables/identity-samples.json`（9 类）
- 撤灰/停用/跨用户/取件前撤权：`test_v152_r10_grayPublishWithdraw_openApiAudienceAndStable`、
  `test_v152_r5_crossUserSameApp_runSessionEvidenceRejected`、`test_p0_07_v13_d05.py::test_d05_03c/03d`、
  `test_p0_09_batch1_recheck.py::test_x02_*`、`revocation.md`
- R5 生产模块自 D1 基线 `31f910ee` 零差异（`git diff --name-only` 核对；见 `baseline.md`）；
  本包运行 B 重放 11 个核心套件；`permission-replay.csv` 中引用 `test_v15_int_07_permission_matrix.py`、
  `test_p103_t02_legacy_baseline.py`、`test_agent_orchestration_worker_claim.py` 与
  `test_p0_09_t01/t02` 等行沿用 D1 同代码证据（同版生产代码零差异），其余行为本包复跑节点。

## 6. 跳过 / 未跑 / 真实阻塞

| 项 | 说明 | 责任方 / 复跑条件 |
|---|---|---|
| 正式生产/外部授权客户端与真实运维撤权 | 隔离环境通过；正式环境待验 | 发布负责人/管理员；就绪后重跑 |
| A3 R1 统一成功（无 `UNIFIED_QUERY_NOT_BOUND`）/ A3 R2 证据回查 | 未交付 ⇒ 等待 | A3；交付后以同快照重跑三端契约用例 |
| 界面端浏览器走查 | 本包 `end=internal` 为应用内入口契约回执；浏览器走查归 APP-02 | APP-02（A6） |
| 真实浏览器走查（界面端） | 本包无前端改动、不建用户目录；`end=internal` 为应用内入口契约回执；浏览器走查归 APP-02 | APP-02（A6） |
| B5 三轮 / 独立门禁 / CI 基线重算 | 未运行（阻塞） | B5；合并后统一重算（+2 integration 文件/9 节点 +1 unit 节点） |
| J04 策略裁决 / J07 治理角色 / J08 存量口径 | 未决，保持待签（未代签 G1） | 业务+安全 / 签署人 |
| 真实 Oracle/MES 业务源与正式业务口径 | 当前为合成样本 | 采购/生产负责人 + DBA |

**重试记录**：D2 定向首轮因与本地干跑脚本并发访问同一测试库被主动取消（不计结果），
重跑（经锁、本包独占测试库）结果见 §3.2 运行 A。探针首轮因 uvicorn lifespan 在种子夹具写工具行上 warmUp 失败（`procurement_chase_create`
不在 BUILTIN 白名单）⇒ 调整为先启动服务再落夹具行；第二轮因重启时同夹具行阻塞关端口阶段 ⇒
重启前清理夹具写工具行后重跑通过（退出码 0）。pytest 重试记录见 §3.2 回填。
