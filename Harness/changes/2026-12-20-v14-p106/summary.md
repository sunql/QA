# P1-06 · Agent Runtime｜V1.4 摘要（summary）

- **日期**：2026-12-20　｜　**包号**：P1-06（V1.4 第四批）　｜　**分支**：`feat/v14-p1-06` @ `.worktrees/v14-p106`
- **基线**：`e8a82983`（origin/main，第四次重算 CI 基线）　｜　**提交**：`b2104301`（T01–T05 实现/契约/盘点）+ `ae93e558`（T06 归档）+ 评审修复提交（见 `git log`）
- **状态**：实现 + 自验完成；**未 push / 未开 PR / 未合并 / 未部署**；不代签 G1/G2/G3

## 1. 一句话

冻结**统一工具协议（ToolDefinition/Result）、执行上下文（A02 执行号）、租约/取消/恢复（C03 对齐）与 C6 消费面**，并只修 7 个已复现缺口（协议字段、参数尺寸边界、prepare 权限前置、单工具超时、租约 NULL 口径、工具上下文执行标识、MCP 写工具角色门禁）；P1 只读边界与全部既有状态机/停用/计量能力复用未放宽；**零迁移**。

## 2. 分列结论

| 分类 | 内容 |
|---|---|
| **已复用（未改）** | D08 工具停用三层 + `reload_one(populate_existing)` + 工具版本证据；A02 `ExecutionContext`/`currentOrNewExecution`/执行号/幂等/attemptKey；P1-07/D04 模型网关与统一计量；C03 租约范式（持有者/租约/续租/失主拒写/条件回收）；编排 Runner 状态机（检查点/崩溃重放/暂停码/四类预算/取消）；`agent_tool_config_registry`；`agent_tools.AgentToolAssembly`；`_assert_read_only`/业务库只读执行层；MCP Bearer 鉴权中间件与 10 工具注册 |
| **仅补测（无生产改动）** | C05 活跃租约不被回收（新增独立断言用例 + 既有续租/守卫）；C06 过期并发只回收一次 / 终态不反转（新增）；C07 恢复执行号/step 上下文与取消收尾（新增）；C03 客户端伪造角色/组织忽略（新增 API 用例）；C02 既有未知/类型/值不回声回归；C04 预算既有 runner/guard 用例；C09 既有白名单/非 BUILTIN 拒绝回归 |
| **实际修改** | ① `agent_tool_types.py`：`AgentTool` + `read_only/timeout_seconds/max_cost_usd`、`ToolResult.error_code`、`ToolErrorCode`、`ToolDefinition`/`toolDefinitionOf`、`AgentToolContext` + `execution_id/run_id/step_id/attempt/organization`；② `agent_orchestration_validation.py`：参数全局尺寸边界（8000/32000）；③ `agent_orchestration_tool_executor.py`：权限/只读判定前置 + 拒绝 `read_only=False` + 超时守卫接入；④ 新增 `agent_tool_guard.py`：`executeToolHandler` 超时边界；⑤ `agent_orchestration_store.py`：`_recoverOneExpired` 补 `lease_until IS NULL` 过期（对齐 C03）；⑥ `agent_runtime_service.py` / `agent_orchestration_runner.py`：填充工具上下文执行号/step/attempt/组织、拒绝非只读直调；⑦ `mcp_server.py`：`READ_ONLY_MCP_TOOL_NAMES`/`WRITE_MCP_TOOL_NAMES` + 写工具 admin 门禁（身份缺失 fail-closed；stdio 显式本机身份）；`agent_tools.py` 装配按只读白名单派生 `read_only`；`api/v1/agent_runtime.py` 传入服务端组织上下文。测试：新增 1 unit 文件、扩展 3 unit + 5 integration；归档 9 文件（六件套+契约+核查 md/csv）+ handoff 2 文件 |
| **真实阻塞** | 正式联验（G3 300 题/联合场景）依赖 **G1/G2 签署**与 **ONT-05（C6 动作绑定/审批/幂等）、P1-08（应用版本运行）** 交付；标准任务成功率 ≥90% **unknown（未测，不写 0）**；真实多副本部署验证需部署环境（本包禁止部署）；多副本 SSE 事件总线未解决（C03 登记） |
| **后续负责包** | ONT-05（消费 C6 契约/审批/幂等，通用动作仅隔离沙箱）；P1-08（消费版本/禁用原因/执行标识样例）；P1-09（G3 样本与评测）；发布负责人（G1/G2 签署与生产启用）；后续批次（多副本 SSE 事件路由） |

## 3. 实测结果

- 起始回归（任务书 §5 12 套件 + 本包新增/扩展 3 套件）：**264 passed，exit 0**（133.21s，0 failed / 0 skipped）
- 相邻旧套件回归（编排/运行 API/工具 ACL/停用矩阵/D10/L4/P1-03 版本/装配等 27 文件）：**264 passed，exit 0**（166.18s）
- `git diff --check` exit 0；新增文件 ruff 全过；`alembic heads` = `0220`（零迁移）
- 详细命令、RED 证据、C01–C10 节点绑定见 `verification.md`

## 3.1 评审处置（自审，非代签验收）

- `code-reviewer` / `security-reviewer` 均 **APPROVE**（0 CRITICAL / 0 HIGH）；
- 已修复 MEDIUM/LOW：装配 `read_only` 从只读白名单派生（NL2SQL/未审 fail-closed）；直调 HTTP 组织上下文取服务端 `_user.departments`；`read_only=False` 直调 409 `tool_not_readonly`；MCP 写工具身份缺失 fail-closed + HTTP 越权端到端测试（两写工具 + admin 放行）+ stdio 显式本机身份；只读顺序测试改非法参数；超时落 FAILED 步骤写 `TIMEOUT`；参数递归保护；断言去空洞；CSV LF。
- 明细与残留项见 `verification.md` §6。

## 4. 验收矩阵

**C01–C10 全部 PASS（本包范围）**，逐项节点见 `tasks.md` §2 与 `verification.md` §2。**不代签 G1/G2/G3**。

## 5. 三项结论

| 判定 | 结论 | 依据 / 条件 |
|---|---|---|
| **可交接** | ✅ **是** | 六件套（baseline/design/tasks/verification/rollback/summary）+ `contract.md` + `monkey-patch-audit.md/.csv` + `handoff/ont05-c6-samples.jsonl` + `handoff/p108-version-disable-execution-samples.json`；接口冻结且下游可直接消费；无明文凭据/个人信息/未脱敏业务正文 |
| **可验收** | ✅ **本包范围可交 D07/G1 复核（不代签）** | C01–C10 均有真实节点与 rc=0；起始 + 相邻回归全绿；零迁移；真实阻塞与 unknown 如实登记（不写 0） |
| **可启用** | ⚠️ **代码可合入（默认只读不变、零迁移）**；生产启用须批次合入 + 发布负责人放行 + G1/G2 通过 | 本包未部署、未 push、未开 PR；未新增集成文件 ⇒ 无需重算 CI 基线（仅新增 unit 文件）；生产启用后须按 `rollback.md` 核对 |

## 6. 归档物

```
Harness/changes/2026-12-20-v14-p106/
├── baseline.md                    T01 现状核查（路径/符号/调用者/测试/复用结论）
├── contract.md                    T02 契约冻结（工具协议/执行上下文/租约/取消恢复/C6/P1-08）
├── design.md                      缺口判定、决策与回退设计
├── tasks.md                       T01–T06 / C01–C10 对照与真实阻塞
├── verification.md                命令、退出码、通过数、节点绑定、静态检查、未执行项
├── rollback.md                    回退与恢复前后对账
├── summary.md                     本文件
├── monkey-patch-audit.md          monkey patch 核查结论（生产侧 3 处保留理由）
├── monkey-patch-audit.csv         108 行逐条清单（105 测试侧 + 3 生产侧）
└── handoff/
    ├── ont05-c6-samples.jsonl         C6 输入/输出样例（交 ONT-05）
    └── p108-version-disable-execution-samples.json 版本/禁用原因/执行标识样例（交 P1-08）
```

## 7. 合规自检

- 无明文凭据 / 个人信息 / 未脱敏业务正文；未触碰 `raw/` 原始素材
- 无生产变更 / 生产流量 / 共享库清理；测试仅用隔离库 `qa_metadata_test_v14p106`（5434）与死端口 Milvus，未连 5433/7687
- 无采购实际催交 / 发送 / ERP 写回；`READ_ONLY_HANDLER_REFS` 与 `_assertReadOnlyBuiltin` 未放宽；业务写入 0
- 未擅自 push / 合并 / 开 PR；未代签验收；仅本地 commit
