# P1-06 · Agent Runtime｜第四批 Harness 增量任务书 V1.4

QA-System · 2026-12-20 · 本体与运行平台牵头 · 待执行

**交付目标**　统一 Agent 运行时的工具协议与状态机（ToolDefinition/Result、参数校验、权限/超时/预算、检查点/租约/取消、只读 MCP），冻结**工具状态与租约契约**与执行上下文，为 ONT-05 的 C6 动作绑定与 P1-08 的应用版本运行提供稳定执行边界；**P1 不开放业务写入**。

> 派生说明：第四批此前没有独立的 V1.4 Harness 任务书；本文件由 `QA_Development_Plan_V1.4.md` §4.3/§6、`docs/1211/03_P1详细设计_V1.0.md` §P1-06、`docs/1211/04_WBS与Harness任务包_V1.0.md` §P1-06 与 `QA_ONT_Harness_V1.1/QA_Ontology_Upgrade_V1.0.md`（C6 契约）派生，口径与 ONT-04/ONT-05 任务书对齐。

---

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 P1-06。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 e8a82983](https://github.com/sunql/QA/commit/e8a82983)（2026-12-20 第四次重算 CI 基线），保留用户改动。先建任务对照表，再按 T01～T06 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　V1.4 计划 §6 给第四批的「可提前做」是**冻结租约及工具状态契约**。依赖 P0-01（✅）、P1-01 接口（A02 ✅）、P1-07 模型网关（✅，含 D04 V1.4 模型默认值与统一计量）已就绪。**T01 现状核查 + T02 契约冻结先行**；复用 D08 工具停用三层次、C03 研究任务租约与实例恢复、A02 执行上下文/执行号、D04 用量计量；T03–T05 只补已复现缺口；T06 联验等 G1/G2 候选与下游 ONT-05 / P1-08（未交付 ⇒ 标真实阻塞）。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

**已有实现（先复用，不重写）**

- `backend/app/services/agent_tool_types.py` —— `AgentToolContext` / `ToolResult` / `AgentTool`（工具边界）
- `backend/app/services/agent_orchestration_tool_executor.py` —— `prepare` / `invoke` / `_assertSnapshotBinding` / `_assertReadOnlyBuiltin` / `_validateArgs`
- `backend/app/services/agent_runtime_service.py` —— `AgentRuntimeService` / `run_agent_loop` / `_dispatchSingleTool` 等
- `backend/app/services/agent_orchestration_runner.py` —— `AgentOrchestrationRunner`；同族 `agent_orchestration_run_service.py` / `agent_orchestration_config_service.py` / `agent_orchestration_store.py`
- `backend/app/services/agent_tools.py` —— `AgentToolRegistry` / `AgentToolAssembly`；`agent_tool_config_registry.py` / `agent_tool_config_service.py`
- `backend/app/services/agent_catalog.py`、`backend/app/services/mcp_server.py`、`backend/app/api/mcp_auth.py`
- 既有成果：D08 工具停用三层次（`Harness/changes/2026-12-17-v14-d08/`）、C03 研究任务租约与实例恢复（`Harness/changes/2026-12-17-v14-c03/`）、A02 执行上下文/执行号（`Harness/changes/2026-12-17-v14-a02/`）、D04 模型默认值与统一计量（`Harness/changes/2026-12-17-v14-d04/`）

**边界与唯一主责**

- **P1 不开放业务写入**：工具白名单保持只读；不得放宽 `_assertReadOnlyBuiltin`。
- 与 D08 共用配置刷新与 `reload_one`；与 C03 共用租约约定（持有者、租约有效期、原子条件回收）；与 A02 共用执行号；与 ONT-05 共用 C6 契约（actionId、工具版本、目标键、参数摘要、授权凭据、幂等键、runId）；与 P1-08 先交换版本标识、禁用原因与执行标识样例。
- 禁止用前端传入的角色或组织作为授权依据；日志与报告不得含密钥、业务正文或完整连接串。
- MCP 只读：复用 `mcp_server.py` / `mcp_auth.py` 现有边界；不调用真实业务提交链。
- 采购只做脱敏只读演示；通用动作只在隔离沙箱验证（由 ONT-05 负责），本包不得放宽只读执行器。

**基线核对命令**（仓库根目录）

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'AgentToolContext|class ToolResult|class AgentTool|_assertSnapshotBinding|_assertReadOnlyBuiltin|_validateArgs|reload_one' -- backend/app | head -100
git ls-files backend/app/tests | grep -Ei 'agent_runtime|agent_tools|agent_orchestration_runner|tool_config|mcp_|p106'
```

**接口与交互（契约草案，T02 冻结）**

- **ToolDefinition / Result 统一体**：名称、版本、参数 schema、只读标记、超时/预算、错误码。
- **执行上下文**：executionId、runId、stepId、attempt、组织/主体；重试复用同号（A02 契约）。
- **租约**：持有者、租约有效期、续租、失主拒写、原子条件回收（与 C03 一致）。
- **取消 / 恢复**：检查点、resume、cancel、预算超限即停。
- **C6 消费面**：输入 actionId、工具版本、目标键、参数摘要、授权凭据、幂等键、runId；输出执行标识、决策、原因码、有效期（详见 ONT-05 任务书 §2 C6 契约）。

## 3. 执行清单

### P1-06.T01　现状核查、路径与契约盘点（WBS P1-06.01）

盘点 `agent_tool_types.py` / `agent_orchestration_tool_executor.py` / `agent_runtime_service.py` / `agent_orchestration_runner.py` / `agent_tools.py` / `mcp_server.py` 的真实调用者、接口、数据模型与测试；记录 commit SHA 与行号；逐项判定「已有 / 需适配 / 需扩展」；列出仓内 monkey patch 清单。

- [ ] **完成判据**　每条路径给出文件、符号、调用者、测试节点及复用结论；monkey patch 逐条有归属与结论。

### P1-06.T02　冻结工具 / 租约 / 执行上下文契约（WBS P1-06.02）

产出契约文档（ToolDefinition/Result、执行上下文、租约、取消/恢复、C6 消费面）；与 D08 工具停用、C03 租约、A02 执行号、ONT-05 C6 对齐；如需迁移，先核实唯一 head（当前 head = 0220，A03）与回滚。

- [ ] **完成判据**　契约文档 + 契约测试（含参数非法/越权拒绝、租约回收只一次、取消/恢复）；下游可消费且无第二份权威表。

### P1-06.T03　统一 ToolDefinition/Result + 参数校验 + 权限/超时/预算（WBS P1-06.03.01–03）

复用既有 `AgentToolContext` / `ToolResult` / `AgentTool` 与 `_validateArgs`；只补已复现缺口（参数 schema、超时、预算、权限在 `prepare()` 最早执行点核验）。

- [ ] **完成判据**　参数非法/未知字段/超长被拒；未授权与跨组织调用执行前拦截；超时/预算超限停止并记录。

### P1-06.T04　检查点、租约、取消（WBS P1-06.03.04）

复用 C03 租约约定与既有记录恢复/取消路径；核对活跃任务不被另一实例启动回收、过期任务只回收一次、已完成任务不反转、取消后不重复副作用。

- [ ] **完成判据**　恢复/取消/租约用例绑定验收矩阵编号；与 C03 证据一致，不回归。

### P1-06.T05　只读 MCP 与 monkey patch 核查（WBS P1-06.03.05–06）

核对 `mcp_server.py` / `mcp_auth.py` 的只读边界与 `agent_tools.py` 注册表；逐条核查 monkey patch，能去除的去重/收口，不能动的写明理由与测试。

- [ ] **完成判据**　MCP 工具清单仅含只读；越权拒绝；monkey patch 核查表完成。

### P1-06.T06　回归验收与交接归档（WBS P1-06.04–05）

起始回归 + 本包新增用例 + 受影响旧套件；标准任务成功率 ≥90% 与恢复/取消/预算/越权测试；正式联验等 G1/G2 候选与 ONT-05/P1-08（标真实阻塞）。

- [ ] **完成判据**　逐项记录命令、退出码、通过/失败/跳过数；归档六件套 + 契约；向 ONT-05 / P1-08 交样例。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| P1-06.C01 | 工具定义/结果按统一协议注册与返回 | 字段齐全（名称/版本/schema/只读/错误码）；旧 Run 适配不变 | 待验证 |
| P1-06.C02 | 参数非法/未知字段/超长/类型不符 | 执行前拒绝，不调用处理器 | 待验证 |
| P1-06.C03 | 未授权工具 / 跨组织调用 | `prepare()` 最早执行点拦截；不泄露数据 | 待验证 |
| P1-06.C04 | 超时 / 预算超限 | 停止并记录；不继续调用 | 待验证 |
| P1-06.C05 | 活跃任务遇另一实例启动 | 不被回收（与 C03 同口径） | 待验证 |
| P1-06.C06 | 过期任务回收 / 已完成任务 | 只回收一次；已完成不反转 | 待验证 |
| P1-06.C07 | 取消后恢复 / 重试 | 检查点可恢复、执行号复用 A02 口径、不重复副作用 | 待验证 |
| P1-06.C08 | 只读 MCP 工具清单 / 越权调用 | 仅只读工具；越权拒绝 | 待验证 |
| P1-06.C09 | 直接 API / 流式 / 恢复入口绕过只读限制 | 执行前拒绝，业务写入 0 | 待验证 |
| P1-06.C10 | monkey patch 核查 | 每处有归属、结论与测试/理由 | 待验证 |

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_agent_runtime_service.py \
          app/tests/unit/test_agent_orchestration_runner.py \
          app/tests/unit/test_agent_orchestration_runner_failures.py \
          app/tests/unit/test_agent_orchestration_runner_recovery.py \
          app/tests/unit/test_agent_tool_config_registry.py \
          app/tests/unit/test_v13_a02_execution_context.py \
          app/tests/integration/test_agent_runtime_api.py \
          app/tests/integration/test_agent_orchestration_runner_recovery.py \
          app/tests/integration/test_agent_orchestration_runner_recovery_pause.py \
          app/tests/integration/test_mcp_server.py \
          app/tests/integration/test_mcp_auth.py \
          app/tests/integration/test_ont_02_acceptance.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_p106*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 `test_v14_p106_*.py`。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。**新增 integration 测试文件须在归档声明「需重算基线」**，在当批全部合入后统一重算一次。

## 6. 交付、回退与交接

**专项交付**　工具协议与状态机契约（ToolDefinition/Result、执行上下文、租约、取消/恢复、C6 消费面）、现状映射、monkey patch 核查表、恢复/取消/预算/越权复跑证据。向 ONT-05 提供 C6 所需执行上下文与工具状态样例；向 P1-08 提供版本标识、禁用原因与执行标识样例。

**回退**　关闭新增契约开关/恢复旧 Run 适配；保留审计与历史运行；不动已发布语义与数据；验证原工作台、采购只读问答与既有工具权限未改变。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-p106/`。`baseline.md` 记录 HEAD 与复用判断，`design.md` 记录契约、配置与迁移决定，`tasks.md` 对应 T/C 编号，`verification.md` 保存命令与证据路径，`rollback.md` 保存恢复前后对账，`summary.md` 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告**可交接、可验收、可启用**三项结论。

G3 联合回放使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题扩容留在原评测包。

**合规自检**　无明文凭据 / 个人信息 / 未脱敏业务正文；无生产变更 / 生产流量；无采购实际催交 / 发送 / ERP 写回；未擅自推送 / 合并 / 开 PR；未代签验收。
