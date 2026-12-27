# D2 · INT-05 开放调用三端联验 —— 基线与差异表（T01）

- **包号**：D2 · INT-05（开放调用三端联验；P0，第 2 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/D_平台与运营/D2_INT-05_开放调用三端联验.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_18/00_总控与派单顺序.md`
- **分支 / worktree**：`feat/v152-d2` / `.worktrees/v152-d2`
- **基线 SHA**：`a625768c4a7218edf1218608d3e6e5e6c5c1f316`（`origin/main`，已含第 1 批
  A1 `7c16ff65`、B1 `2eeb3e91`、D1 `f7ad5317`、A2 `c136c622`、B5 `a625768c`）
- **沿用同主题归档**：`Harness/changes/2026-12-23-v15-int05/`（V1.5.1 #294）；
  V1.5.2 增量为本目录 `Harness/changes/2026-12-27-v152-int-05/`
- **迁移 head**：**0233**（唯一 head，`alembic heads` 实测；本包**零迁移**）
- **状态**：证据/联验包（含第二批 APP-02 增补：**R5 撤权、无主与未知依赖** + **R10 发布及撤权**）；未 push、未开 PR、未合并、未动生产
- **增补依据**：`docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md` §2.1/§2.2（D2 独占 R5 与 R10；先交普通/灰度/无权/撤权身份样例；同一发布号核对界面/开放 API/MCP 六份回执；`permission-replay.csv`）
- **主线提示**：增补版总控记录 main `fac5c55f`（含 D4 #316）；本 worktree 基线为其前一个 `a625768c`（不含 #316 监控改动，R5/R10 相关生产模块 `history_visibility`/`session_ownership_service`/`data_permission_service`/`sensitive_access_gate` 等自 D1 基线 `31f910ee` 零差异 ⇒ D1 R5 证据可按同代码引用；未 rebase/merge）

## 1. 环境与开关（实测）

| 项 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v152_d2` @ `localhost:5434`（容器 `qa-pg-a1`；空库 `DROP/CREATE` 后由 `alembic upgrade head` 到 0233） |
| 探针库 | `qa_metadata_test_v152_d2_probe` @ `localhost:5434`（与 pytest 库分离；仅 SDK 示例/撤销演练探针使用） |
| 隔离 | 库名均带包标识 `v152_d2*`；**绝不触碰 5433 `qa_metadata`**；Neo4j `TEST_NEO4J_URI=bolt://localhost:7688`（不用 7687） |
| 认证 | pytest 进程 `AUTH_MODE=stub`（既有约定）+ **真实 Bearer JWT**（验签 + `user_sessions` 未吊销 + DB 角色/组织权威）；探针 uvicorn 同样 Bearer |
| 开关（默认关） | `ENABLE_AI_APPLICATIONS`（P1-08 应用面/委托闸门，默认 `False`）、`ENABLE_OPEN_API_DOMAIN_PORT`（INT-05 只读执行端口，默认 `False`）；**两者同时成立**才装配真实端口 |
| 测试内开关 | 应用面 fixture 在构建 app 前置 `ENABLE_AI_APPLICATIONS=true`；端口用 `portSwitch(True/False)` 按请求切换（`getOpenApiDomainPort` 每次读 settings） |
| 串行纪律 | 同机仅跑一个 pytest（`/tmp/qa_pytest_lock.py` 串行锁） |
| 角色/身份（D1 同源） | `p108-proc`（`P108_PROC_VIEWER` / 组织 A）、`p108-prod`（`P108_PROD_VIEWER` / `PLANT`）、`p108-none`（`viewer` / 无授权）、`p108-admin`（`admin` / 组织 A）、`p108-proc-ab`（A+B） |
| 业务样本 | 采购 D1–D7（固定工厂当地日 2026-12-14，单位 件）；生产两行计划 100/50、完成 80/30（110/150=73.33%，单位 %） |

## 2. 上游状态实查（合并后实际契约）

| 上游 | 提交 | 状态 | D2 消费方式 |
|---|---|---|---|
| A1 · INT-04 双应用真实数据与统一响应 | `7c16ff65`（#310） | 已合并 | 复用其源表夹具（`v15_int04_src` src-1 / plan-1）与 `runContract`；三端回执与之同快照 |
| B1 · INT-01 统一查询与业务时点 | `2eeb3e91`（#312） | 已合并 | 消费 `query-contract.json`：`ai_application` 入口仍未接线 ⇒ 契约测试断言 `UNIFIED_QUERY_NOT_BOUND` 显式登记；客户端自报 `validityAt` 422 |
| D1 · INT-07 权限、证据与 G1 复验 | `f7ad5317`（#315） | 已合并 | 复用真实 Bearer 身份口径；`permission-matrix.csv` 的开放 API 拒绝行引用/复核 |
| C1 · INT-02 统一草稿/投影 | `a7791984`（#314） | 已合并（迁移 0233） | 本包不触碰；迁移 head 以 0233 为基线 |
| B5 · INT-08 | `a625768c`（#313） | 已合并 | 新增测试文件清单交 B5 重算基线（见 §5） |
| 旧 INT-05（V1.5.1） | `df3213de`（#294） | 已合并 | 复用其只读端口 `open_api_domain_port.py`、MCP 工具 `mcp_app_tools.py`、适配器/委托/注册表/守卫与既有测试；**不重写** |
| 旧归档待办核对 | — | 已查 | 旧归档 C06/C08 待验项在主线**无后续提交解除**（真实生产/外部授权环境仍未就绪）⇒ 本轮在**隔离环境**以真实 Bearer + 真实 uvicorn + 真实 SDK 子进程补测，并保留正式环境待验 |

## 3. T01 差异表（对照任务书 §4 C01–C09）

> 分类口径：**已满足复用** / **缺证据（补测）** / **缺能力（最小修复）** / **阻塞（待验）**。
> 处置标签（复/联/验）不代表结果。

| 编号 | 处置 | 输入与断言 | 开工判定 | 已有证据 / 缺口 | 责任人 | 本包动作 |
|---|---|---|---|---|---|---|
| INT-05.C01 | 复 | 未配委托或领域端口 ⇒ 默认拒绝，不能把 403/503 记为联调成功 | **已满足（复用）** | `test_v15_int_05_open_api_mcp.py::test_c01_*`（503 `DOMAIN_PORT_UNBOUND` + 零运行；403 `CLIENT_NOT_AUTHORIZED`）；`test_v15_int_07_int05_rejection.py`（端口零调用）；默认开关均 False | — | 同版复跑 + 新拒绝样例（含未配委托/端口发现面） |
| INT-05.C02 | 复 | 应用 A 访问生产运行号、冒用组织 ⇒ 拒绝且不泄露存在性，无管理员兜底 | **已满足（复用）**；补真实端口跨应用运行号证据 | `test_v15_int_05_open_api_mcp.py::test_c02_*`（跨应用/冒用组织/不存在同形）；旧用例的跨应用 runId 为端口替身；**缺**真实端口下生产 runId 的 REST/MCP 取证拒绝与 admin 不兜底 | — | 新增真实端口集成用例（`test_v152_int_05_three_ends.py` / `test_v152_int_05_revocation.py`） |
| INT-05.C03 | 验 | 采购和生产分别跑内部、REST、MCP；六组独立核对业务真值与版本，拒绝语义一致 | **缺证据（补测）+ 缺能力（MCP 拒绝码缺失）** | 旧 `test_c03_*` 覆盖两应用三端事实/引用/版本；**缺**合并 A1 后同快照 `runContract`（授权交集/运行号/源版本/降级原因）逐端对照；**确认差异**：MCP 业务拒绝文本只含 `[CATEGORY] message`，丢失与 REST `details.code` 对应的 reason code ⇒ 同 category 下不可逐码对照（`APPLICATION_NOT_AUTHORIZED` / `APP_DISABLED` / `VERSION_RESOURCES_UNAVAILABLE` 等） | 本包（最小修复 `toMcpToolError`） | 先写暴露差异的断言（RED）⇒ 最小修复（GREEN）；新增两应用三端同快照用例 + 六份回执 CSV |
| INT-05.C04 | 联 | 点名 Wiki 写工具、存量会话中撤销客户端 ⇒ 工具不可见不可调，下一次访问被拒绝 | **已满足（复用）** | `test_v15_int_05_open_api_mcp.py::test_c04_*`（默认隐藏/开关可见、写工具不可见不可调、同一 MCP 会话内撤授权下一次即拒）；`test_v15_int_07_int05_rejection.py::test_int05_wiki_write_surface_not_reachable_externally` | — | 同版复跑；撤销演练补充停用/会话终止路径 |
| INT-05.C05 | 联 | 未批准目标、跨应用凭据、已禁用连接器 ⇒ 外部调用为零，审计无秘密，未获准状态保持关闭 | **已满足（复用）** | `test_v15_int_05_open_api_mcp.py::test_c05_*`；`test_v14_p110_external_tools.py`（未登记/错版本/跨应用/禁用缓存失效/审计无明文）；默认 `ConnectorRegistry` 空 | — | 同版复跑；撤销演练断言零 `external_tool_*` 事件 |
| INT-05.C06 | 验 | 执行 SDK 示例后停用客户端甲 ⇒ 乙和内网正常，已撤凭据不复活，真实回执可查 | **缺证据（补测）** | 旧归档待验（缺真实授权环境）；现有 `test_v14_p110_delegation.py::test_c12_*` 为端口替身；SDK 样例脚本已存在但未实跑子进程 | 本包（隔离侧）；正式环境仍待验 | 新用例（停用应用 A 后 B/内网/Wiki 独立、授权不复活）+ **探针真实子进程执行 SDK 样例**（退出码 0 + 脱敏回执） |
| INT-05.C07 | 复 | 权限不足或依赖不可用时重复首个相关场景 ⇒ 拒绝或报告待验，不扩权，不把未知状态当作成功 | **已满足（复用）**；补未绑定 vs 依赖不可用区分 | `test_v15_int_07_int05_rejection.py`（拒绝码表 + 零执行）；`test_v15_int_05_open_api_mcp.py::test_c01_*`；**缺** 503 两种成因（`DOMAIN_PORT_UNBOUND` vs `VERSION_RESOURCES_UNAVAILABLE`）的同端区分与 LLM 不可用不编造/降级显式 | — | 新增 C07 用例（依赖不可用 503 区分、LLM 空答案不编造、重复拒绝不扩权） |
| INT-05.C08 | 验 | 撒单客户端及目标工具版本，终止相关会话，内网能力保持独立 ⇒ 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | **缺证据（补测）** | 旧归档待验；已有 `test_c12_*`（替身端口停应用 A/版本回退）、`test_v14_p110_external_tools.py`（连接器版本锁定/禁用）；**缺**真实端口下完整撤权-停用-恢复-会话终止-关端口序列与零业务副作用证据 | 本包（隔离侧）；正式环境仍待验 | 新增撤销演练用例 + 真实端口版本回退用例 + 探针 `revocation-receipts.json` / `revocation.md` |
| INT-05.C09 | 验 | 分别用无权、已授权未绑定、已授权已绑定身份调用同一应用 ⇒ 先鉴权，未绑定 503，已绑定与内部真值一致，撤权后不可取证 | **已满足（复用）** | `test_v15_int_05_open_api_mcp.py::test_c09_*`（403 / 503 / 与内部一致 / 撤权后查询与取证均拒）；本包新增三端同快照用例与撤销演练复核 | — | 同版复跑 + 引用；正式授权环境仍待验 |

## 3.1 APP-02 增补（R5 / R10）差异表

| 项 | 内容 | 开工判定 | 证据 / 缺什么 | 本包动作 |
|---|---|---|---|---|
| R5 | 撤权、无主与未知依赖：旧引用/摘要/缓存/链接不泄露，复制失败无残留，依赖补齐后按当前权限重验 | **证据在 D1 同代码（生产模块自 `31f910ee` 零差异）+ 需按 APP-02 口径收敛** | `Harness/changes/2026-12-27-v152-int-07/{J04-decision.md,G1.md,permission-matrix.csv}`；既有 J04/J07/J08/J03/X01/X02/X03/领取屏障/会话守卫测试；**缺**按「策略×角色×入口×回执」的 `permission-replay.csv`、身份样例、跨用户开放面证据 | 重放 11 个 R5 核心套件；交付 `permission-replay.csv`、`identity-samples.csv`、跨用户开放面用例；新增 0 生产代码 |
| R10 | 发布及撤权：灰度/撤灰/停用/跨用户会话/取件前撤权；同一发布号核对界面/开放 API/MCP 两应用六份回执 | **缺证据（补测）** | 已有 A1 灰度/回退（内部面）、D1 撤权/屏障；**缺**开放面灰度受众/撤灰、跨用户同应用取证、同发布号六份回执 | 新增灰度撤灰/跨用户用例；探针生成 `two-apps-three-ends.csv`、`identity-samples.*`、`revocation.md` |

## 4. 复用表（不重写既有功能）

| 能力 | 既有证据（节点） | 本包动作 |
|---|---|---|
| 只读业务执行端口 / 开关装配 | `open_api_domain_port.py`；`unit/test_v15_int_05_open_api_domain_port.py`（11 节点） | 同版复跑，不改实现 |
| 委托解析四要素交集 | `open_api_delegation.py`；`test_v14_p110_delegation.py`；`test_v15_int_05_open_api_mcp.py::test_int05_delegationResolver_intersectionIsServerSide` | 同版复跑 |
| 开放面工具发现/注册/对账 | `mcp_app_tools.py`、`mcp_external_guard.py`、`open_api_registry.py`、`scripts/v14_p110_open_api_inventory.py` | 同版复跑 |
| 出站连接器治理/审计 | `external_tool_governance.py`；`test_v14_p110_external_tools.py`（6 节点） | 同版复跑 |
| 拒绝码契约（REST） | `test_v15_int_07_int05_rejection.py`（2 节点） | 同版复跑 |
| A1 源表/runContract 契约 | `deliverables/run-contract.json`、`source-map.csv`；`test_v15_int_04_apps.py` 源表夹具 | 直接复用同一源表夹具与同快照 |
| SDK 样例脚本 | `backend/scripts/v15_int_05_open_api_client_example.py` | 真实子进程执行（探针） |

## 5. 本包新增/修改测试清单（交 B5 重算 CI 基线）

| # | 文件 | 变更 | 是否新文件 | 影响 |
|---|---|---|---|---|
| 1 | `backend/app/tests/integration/test_v152_int_05_three_ends.py` | 新建：5 条 V1.5.2 拒绝样例/三端同快照/C02 用例 | **是（需 B5 重算 integration 分片/基线）** | 排序后下标 mod 4 轮转 |
| 2 | `backend/app/tests/integration/test_v152_int_05_revocation.py` | 新建：4 条 V1.5.2 撤销恢复/版本回退/灰度撤灰/跨用户会话用例 | **是（需 B5 重算 integration 分片/基线）** | 排序后下标 mod 4 轮转 |
| 3 | `backend/app/tests/integration/_v152_int_05_support.py` | 新建：共享支撑（`_` 前缀，**不参与收集/分片**） | 否（非 `test_*.py`） | 无 |
| 4 | `backend/app/tests/unit/test_v14_p110_open_api_contract.py` | 追加 1 条 MCP reason code 契约单测 | 否（既有文件；unit 分片按路径哈希不轮转） | unit 基线节点 +1 |
| 5 | `backend/app/services/open_api_errors.py` | 最小修复：`toMcpToolError` 在 `code != category` 时携带 reason code | 生产代码 | 无分片影响 |

⚠️ 本包**未改** `.github/ci-core-test-set.json` / `baseline.csv`；新 integration 文件交 B5
在合并后统一重算；MCP 工具拒绝文本为加性（保留 `[CATEGORY]` 方括号前缀与既有文案），
既有消费者/断言不受影响。
