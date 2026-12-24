# ONT-05 · 规则函数与动作绑定｜第六批 Harness 增量任务书 V1.4

QA-System · 2026-12-19 · 本体与运行平台牵头 · 待执行

**交付目标**　在本体工作台配置已注册的规则、只读函数和受控动作，用隔离沙箱证明试算、授权、撤销、幂等及恢复。采购演示只读。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 ONT-05。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 9b375b1f](https://github.com/sunql/QA/commit/9b375b1f8084818996299b09e1622c22a997cd3b)，保留用户改动。先建任务对照表，再按 T01～08 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　两包可以并行做源码核对、旧行为录制、契约、隔离测试及开关后的最小实现。正式联调采用已核验的 G1/G2 候选及第四批 P1-04、P1-06 及第五批相关交付，另核对 G3 相关回归证据。若候选与开发分支不同，先对齐差异，重跑受影响场景。未取得签署时继续独立项，标明真实阻塞。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

**已有实现**　ObjectWorkbenchService 已有对象修订和指标挂接。AgentToolContext、ToolResult、AgentTool 已定义工具边界。编排工具执行器的 prepare、invoke、_assertSnapshotBinding、_assertReadOnlyBuiltin 和 _validateArgs 已有检查。工具配置有启停和 reload_one，运行 API 有步骤、恢复与取消。优先沿用。

**需单独验证**　workflow 中已有 requestApproval，ProcurementChaseService 已有 computeChasePayloadHash、chaseIdempotencyKey 和 createDraftFromPending。对照其校验和并发处理，禁止调用真实业务提交链。采购草稿去重不足以证明跨入口的通用动作幂等。基线所查路径尚不能证明 C6 全链已通过。

- [backend/app/services/object_workbench_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/object_workbench_service.py)
- [backend/app/api/v1/object_workbench.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/object_workbench.py)
- [backend/app/services/agent_tool_types.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/agent_tool_types.py)
- [backend/app/services/agent_orchestration_tool_executor.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/agent_orchestration_tool_executor.py)
- [backend/app/services/agent_tool_config_registry.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/agent_tool_config_registry.py)
- [backend/app/api/v1/agent_tools.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/agent_tools.py)
- [backend/app/api/v1/agent_runs.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/agent_runs.py)
- [backend/app/api/v1/workflow.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/workflow.py)
- [backend/app/services/procurement_chase_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/procurement_chase_service.py)
- [frontend/src/App.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/App.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'actionId|action_id|dry_run|dryRun|_assertReadOnlyBuiltin|_assertSnapshotBinding|requestApproval|chaseIdempotencyKey|reload_one' -- backend/app backend/scripts frontend/src Harness/changes | head -100
git ls-files backend/app/tests frontend/src | grep -Ei 'actionId|action_id|dry_run|dryRun|_assertReadOnlyBuiltin|_assertSnapshotBinding|requestApproval|chaseIdempotencyKey|reload_one|ont05'
```

**版本裁决**　沿用 ONT-05 原 A01～A04，按 V1.4 将真实内部任务改为隔离模拟结果，业务审批改为沙箱授权凭据。不创建采购草稿、真实工作流、催交单、消息、履约任务或 ERP/SRM 请求。不得放宽通用只读执行器。只允许测试环境内的模拟处理器写隔离测试账本与审计，默认关闭，非沙箱即使误开开关也须拒绝。

**依赖与顺序**　T01～02 先行。T03 等 ONT-02 对象入口、P1-04 语义版本、P1-06 执行上下文。T04～05 接 ONT-03 生效状态、ONT-04 授权实例与最新权限。T06～08 接运行审计与禁用机制。上游未就绪时可跑契约测试，不给真实联调通过结论。

**C6 契约**　输入对象 code、授权实例句柄集合、actionId、绑定与工具版本、候选参数、requestId、模式。服务端解析身份、组织、环境及执行上下文。输出 executionId、runId、决策、原因码、意图摘要、有效期、可选 grantId 和 simulationId。标识各自独立，兼容字段 draftId、businessTaskId 始终为空。授权凭据只在服务端验证，禁止下发可重放秘密。

**可复现夹具**　测试对象 SIM_ITEM，组织 A 和 B 都有 X-01。A 行开放、数量 3、修订 7，B 行数量 9；A 的 X-02 数量 0 已关闭。注册正数且开放规则、读取可用量函数和模拟登记动作。准备 A 操作员、独立授权员、只读者、B 操作员。使用可控时钟、并发屏障、隔离 PG、模拟处理器调用计数及禁止外连的测试探针。

**两包交接**　P1-08 维护应用清单与版本解析，ONT-05 维护 C6 绑定和沙箱执行记录。先交换版本标识、禁用原因与执行标识样例。两只读应用的动作集合为空，不等待沙箱上线。沙箱用独立测试身份与专用配置，不得挂入两个应用。共用路由、迁移头、权限常量先定责任人，独立分支与测试库并行，后合入方复核迁移和契约。禁止用前端传入的角色或组织作为授权依据。日志和报告不得含密钥、真实业务正文或完整连接串。

## 3. 执行清单

### ONT-05.T01　A01 盘点与隔离

从工作台、Agent、工具注册、审批、队列与发送链列出每个入口的权限、事务和副作用。探针覆盖真实业务表、工作流、outbox、队列和网络，保存执行前计数。

- [ ] **完成判据**　开关关闭和非沙箱两种条件均不能进入处理器。探针自身用本地替身验证可检测违规调用。

### ONT-05.T02　A01 先建失败测试

按 C01～12 准备参数化测试，先固定未授权、跨组织、旧版本、重复执行和丢响应。构造两个独立数据库会话并同步到抢占前，禁止串行冒充并发。

- [ ] **完成判据**　留存失败节点或已有通过证据。每例都断言真实业务增量和外发尝试为零。

### ONT-05.T03　A01 对象能力配置

扩展现有对象能力页，分规则、函数、动作三类展示版本、参数来源、角色、状态和禁用原因。仅选注册项，限制输入类型、长度和允许字段。保存时检查修订号与权限，拒绝任意脚本、URL 或动态导入。

- [ ] **完成判据**　未授权者不能改绑定，版本冲突提示刷新。已失效能力不进入可用列表，历史可追溯。

### ONT-05.T04　A01 只读试算

先解析组织和实例，再调用只读函数与规则。按权威值生成预览，展示目标数量、规则结论、失败原因和版本。拒绝歧义、无权与伪造参数，修改目标立即作废旧预览。

- [ ] **完成判据**　多次试算无授权、无模拟登记，不暴露 B 组织数据。试算与执行共用规范化逻辑。

### ONT-05.T05　A02 授权与撤销

规范排序去重目标，按类型统一单位、数值和缺省值。摘要绑定组织、操作者、对象修订、目标、参数、规则、语义、工具和策略版本。独立授权员可批准、拒绝或撤销。执行前在事务内重查身份、权限、有效期、禁用状态和实例。

- [ ] **完成判据**　任何关键变化要求重新试算和授权。撤销先提交则执行失败，已完成的模拟结果保留审计，撤销阻断后续执行。

### ONT-05.T06　A03 幂等与异常恢复

网页与 Agent 共用服务端意图键，以沙箱、组织、主体、动作、规范摘要及同一逻辑意图标识建立唯一约束。逻辑标识由服务端签发并跨入口复用，不依赖 requestId。原子抢占、核验授权、登记模拟结果并关联运行。冲突取已有状态，提交后丢响应按原键授权查询。

- [ ] **完成判据**　两个请求只产生一条成功记录，正常并发处理器仅调用一次。相同意图替换参数拒绝。未知状态先查账，禁止盲重试或生成新键。

### ONT-05.T07　A04 运行追踪与停用

在现有运行详情显示试算、授权、执行或阻断时间线、版本、原因和脱敏标识。禁用后刷新配置并在最终执行点复查。模拟中断后按已提交记录恢复，未决请求重新核验授权，无法证明状态则冻结待核查。

- [ ] **完成判据**　按 runId 可追踪到唯一结果或失败原因。旧缓存、旧链接和恢复均不能绕过撤销。

### ONT-05.T08　A04 联验与恢复

先单测再跑真实 PG 事务测试与工作台、Agent 双入口联验。记录禁用前后、重复请求及中断恢复的账本差异，核查两只读应用均无沙箱动作。

- [ ] **完成判据**　交付 C6 样例、探针报告、执行时间线与回退记录，明确仅验证沙箱。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| ONT-05.C01 | 连续试算 A 的 X-01，再试 X-02 | 前者显示 3，后者规则拒绝，处理器调用 0 | 待验证 |
| ONT-05.C02 | 未授权、自批、驳回和过期分别执行 | 全部拒绝，模拟结果 0 | 待验证 |
| ONT-05.C03 | 授权后撤权或撤销凭据，再恢复运行 | 执行点重验失败，记录原因 | 待验证 |
| ONT-05.C04 | 仅传同号 X-01 或将 A 数量改成 9 | 歧义或篡改拒绝，不返回 B 数据 | 待验证 |
| ONT-05.C05 | 授权后修订变 8、关闭对象或切工具版本 | 旧授权失效，必须重新试算 | 待验证 |
| ONT-05.C06 | 绑定未知函数、脚本或用旧修订保存 | 拒绝且有效绑定保持原样 | 待验证 |
| ONT-05.C07 | 两会话模拟网页和 Agent 同意图并发 | 一条模拟结果，一次处理，重复方查回同一结果 | 待验证 |
| ONT-05.C08 | 提交后注入丢响应，换 requestId 再查 | 重获原 simulationId，处理计数不增加 | 待验证 |
| ONT-05.C09 | 同一意图改目标或参数再请求 | 冲突或授权不匹配，无新增结果 | 待验证 |
| ONT-05.C10 | 抢占后中断，再禁用动作并恢复 | 无新执行，状态可核查，旧缓存不得绕过 | 待验证 |
| ONT-05.C11 | 合法沙箱执行再由 B 查询 runId | A 可见脱敏时间线，B 不可见，真实业务及外发均 0 | 待验证 |
| ONT-05.C12 | 非沙箱误开、关闭总开关、采购入口直调 | 全部在处理前拒绝，不影响既有只读功能 | 待验证 |

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_agent_orchestration_runner.py app/tests/unit/test_agent_runtime_service.py app/tests/unit/test_v13_a02_execution_context.py app/tests/integration/test_ont_02_acceptance.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_ont05*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 test_v14_ont05_*.py。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。新增 integration 测试文件须在归档声明“需重算基线”，交 B03 在当批全部合入后统一重算一次。两个包不能各自改分片清单。

前端按现有锁文件准备依赖，先确认 Vitest 与 Playwright 的实际测试目录。以下是新增用例建议名，复用旧节点时替换为真实路径。覆盖加载、空态、授权失败、超时、键盘、窄屏及中英文，留脱敏截图与网络响应。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/ont_05.test.tsx
  npm run build
  npm run test:e2e -- e2e/ont_05.spec.ts
)
```

## 6. 交付、回退与交接

**专项交付**　提交绑定样例、C6 请求与响应、状态转换表、并发与故障注入脚本、授权及撤销记录和零外发证据。向 P1-08 提供禁用样例，向 ONT-06 提供采购入口拒绝证明。不得据此开放写工具。

**回退**　先关闭沙箱入口，撤销未决授权并禁用测试绑定，刷新缓存，核对未决记录及模拟结果。保留脱敏审计后仅清理本次隔离夹具。验证原工作台、采购只读问答和既有工具权限未改变。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-ont05/`。baseline.md 记录 HEAD 与复用判断，design.md 记录契约、配置与迁移决定，tasks.md 对应 T/C 编号，verification.md 保存命令与证据路径，rollback.md 保存恢复前后对账，summary.md 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告可交接、可验收、可启用三项结论。

G4 交接只提交本包证据，REST/MCP 对照和采购只读演示由第七批 P1-10、ONT-06 完成。涉及问答回放时使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题扩容留在原评测包。
