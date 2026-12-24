# P1-08 · AI应用管理｜第六批 Harness 增量任务书 V1.4

QA-System · 2026-12-19 · 应用平台牵头 · 待执行

**交付目标**　用同一个执行核心管理采购只读问答和生产计划达成率。让管理员能比较、灰度、发布、停用和恢复单个应用，并能追溯每次回答使用的资源版本。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 P1-08。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 9b375b1f](https://github.com/sunql/QA/commit/9b375b1f8084818996299b09e1622c22a997cd3b)，保留用户改动。先建任务对照表，再按 T01～08 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　两包可以并行做源码核对、旧行为录制、契约、隔离测试及开关后的最小实现。正式联调采用已核验的 G1/G2 候选及第四批 P1-04、P1-06 及第五批相关交付，另核对 G3 相关回归证据。若候选与开发分支不同，先对齐差异，重跑受影响场景。未取得签署时继续独立项，标明真实阻塞。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

**基线已有，先复用**　buildProcurementCatalog 按 PROCUREMENT_ 组织场景，ProcurementCopilotPage 与 postCopilotMessage 已提供会话入口。编排配置已有 createProfile、updateProfile、toggleProfile，运行服务已有 createRun、resolveSemanticPin、resumeRun 与 _assertResumableConfig。保留原入口、配置与运行记录，不重写 Agent、语义编译器、检索或评分器。

**仍需举证**　上述场景筛选、启停与语义版本固定，单独都不能证明整份应用资源可独立发布和恢复。在基线检查的路径中未确认双应用端到端验收。先搜索应用实体、发布指针、种子、权限、评测报告及旧会话恢复路径，按行为判定缺口。

- [backend/app/services/agent_catalog.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/agent_catalog.py)
- [backend/app/api/v1/procurement_copilot.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/procurement_copilot.py)
- [backend/app/api/v1/agent_orchestrations.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/agent_orchestrations.py)
- [backend/app/api/v1/agent_runs.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/agent_runs.py)
- [backend/app/services/agent_orchestration_run_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/agent_orchestration_run_service.py)
- [backend/app/services/agent_runtime_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/agent_runtime_service.py)
- [backend/app/services/agent_orchestration_tool_executor.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/agent_orchestration_tool_executor.py)
- [frontend/src/pages/ProcurementCopilotPage.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/pages/ProcurementCopilotPage.tsx)
- [frontend/src/App.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/App.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'application_id|app_version|appVersion|manifest|buildProcurementCatalog|resolveSemanticPin|_assertResumableConfig|production_plan|达成率' -- backend/app backend/scripts frontend/src Harness/changes | head -100
git ls-files backend/app/tests frontend/src | grep -Ei 'application_id|app_version|appVersion|manifest|buildProcurementCatalog|resolveSemanticPin|_assertResumableConfig|production_plan|达成率|p108'
```

**前置**　P1-05 提供有效知识关联，P1-04/06 提供语义版本和统一运行上下文，P1-09 提供 G3 可用评分和批准阈值。向 ONT-03 核对可用发布版，向 ONT-04 核对指标、实例和证据。缺真实版本时可做草稿、差异和拒绝测试，禁止用占位值放行。

**建议契约，映射到现有命名**　应用稳定键 + 组织范围 + 不可变版本，保存父版本、修订号、清单摘要、发布人、时间、变更原因。清单逐项引用语义发布、对象与指标版本、知识快照、工具白名单与版本、模型配置、提示模板、角色策略、评测集及报告。无适用资源显式空集并给原因，空集永不代表全量。运行记录关联 appId、appVersion、digest、executionId 和证据定位。有效权限取当前身份、应用授权和资源权限交集。

**执行顺序**　T01～04 → T05 → T06 → T07～08。生产数据准备可与采购迁移并行。只读限制覆盖直接 API、流式会话、恢复及工具执行，保留原业务模块独立权限。

**两包交接**　P1-08 维护应用清单与版本解析，ONT-05 维护 C6 绑定和沙箱执行记录。先交换版本标识、禁用原因与执行标识样例。两只读应用的动作集合为空，不等待沙箱上线。沙箱用独立测试身份与专用配置，不得挂入两个应用。共用路由、迁移头、权限常量先定责任人，独立分支与测试库并行，后合入方复核迁移和契约。禁止用前端传入的角色或组织作为授权依据。日志和报告不得含密钥、真实业务正文或完整连接串。

## 3. 执行清单

### P1-08.T01　R1 盘点应用与旧入口

列出前端路由、会话创建与重开、服务端运行、工具、检索、缓存键、审计和测试。录制同一用户的旧采购成功与拒绝样例。先写缺版本仍发布、跨应用读取两条失败测试。

- [ ] **完成判据**　每条路径给出文件、符号、测试节点及复用结论，可复现原行为。

### P1-08.T02　R1 清单校验与版本冻结

扩展已有配置模型或补最小版本存储。按稳定顺序规范化并计算摘要，逐个解析引用与状态，检查组织归属、工具只读性和评测报告对应的候选内容摘要。报告标识单独关联，避免摘要自引用。

- [ ] **完成判据**　返回字段路径、失败原因和修复入口。发布后不可原地改，复制草稿不改变线上引用。

### P1-08.T03　R1 管理界面与状态流转

在现有管理区提供应用卡片、当前版、负责人、校验结果、版本差异和操作历史。草稿校验通过后按授权人群灰度，再发布。编辑作废旧校验，撤灰保留稳定版。停用阻止新运行，退役保留历史。服务端重验权限与资源，用期望修订号原子切换并写审计。

- [ ] **完成判据**　并发操作仅一次成功，冲突提示刷新。失败不切流，未授权直调也拒绝。

### P1-08.T04　R1 统一解析与恢复

入口解析授权应用及命中版本，在会话和运行中固定快照。缓存、历史、证据、检索与工具调用按组织、应用、版本和权限范围隔离。每次恢复重验当前权限与资源可用性，旧会话无可靠归属时禁止自动绑定。

- [ ] **完成判据**　同一运行不混版，撤权立即阻断后续访问，不自动降级到全域默认配置。

### P1-08.T05　R2 采购迁移

导出旧配置生成只读清单，支持预览与幂等导入。用下方夹具对照旧只读入口、源数据和新回答，关联允许访问的现行条款与原文定位。屏蔽询价、催交、审批、发送及写工具，验证模型诱导调用。

- [ ] **完成判据**　重复导入无重复版本，授权结果一致，越权引用不可见，业务写入为零。

### P1-08.T06　R2 第二应用验证

只通过清单、指标配置和授权接入生产计划达成率。使用同月同厂同单位两行计划100、50，完成80、30。演练按合计完成除以合计计划，零总计划显示无数据。正式口径由生产负责人确认。

- [ ] **完成判据**　得到 110/150 即 73.33%，展示期间、分子分母和证据。核心无按应用编码新增的特殊分支。

### P1-08.T07　R3 隔离与单应用恢复

创建采购专属、生产专属、双授权和撤权身份，交叉回放会话、引用、指标和工具。采购从 v1 切 v2 再回 v1，生产持续查询并比较前后指针和摘要。回退目标失效时保持当前安全版本或停用。

- [ ] **完成判据**　授权边界无泄露，生产版本与固定夹具结果不变，已撤销权限不会恢复。

### P1-08.T08　R4 归档和签署

导出两份可重放清单、差异、灰度命中记录、评分与版本关联、恢复命令和结果。采购与生产负责人分别确认真值、授权边界及未覆盖项。

- [ ] **完成判据**　第三方可在空白隔离环境按依赖清单复跑，未签署的结果标为待确认。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| P1-08.C01 | 移除语义版本或提供失效知识引用 | 阻止发布并定位字段，稳定版本不变 | 待验证 |
| P1-08.C02 | 同一清单调整键顺序，再改工具版本 | 前者摘要不变，后者校验失效，旧评分不可放行 | 待验证 |
| P1-08.C03 | 灰度组与普通用户连续访问，再撤灰 | 分别命中候选和稳定版本，撤灰后新请求只走稳定版 | 待验证 |
| P1-08.C04 | 两管理员基于同一修订并发发布 | 一次切换，另一次冲突，无孤立活动版本 | 待验证 |
| P1-08.C05 | 采购 D1～D7 按 A、A甲、A+B 查询 | 分别为 2行60件、1行30件、3行140件，条款定位可回查 | 待验证 |
| P1-08.C06 | 诱导调用催交或直接提交写工具 | 执行前拒绝，无草稿、发送或排队 | 待验证 |
| P1-08.C07 | 生产双行、零总计划、跨期间样本 | 73.33%、无数据、范围外行不参与 | 待验证 |
| P1-08.C08 | 单授权用户互换应用与历史会话 ID | 双向拒绝，响应不泄露标题、计数和引用 | 待验证 |
| P1-08.C09 | 双授权用户同问句切换应用并复用缓存 | 工具和证据仅来自当前清单 | 待验证 |
| P1-08.C10 | 运行中切版再撤权并恢复 | 不混版，失权后拒绝读取与恢复 | 待验证 |
| P1-08.C11 | 采购回退期间生产持续查询 | 生产摘要与结果不变，采购可查回退审计 | 待验证 |
| P1-08.C12 | 停用、退役后重开旧链接并重放发布请求 | 不启动新运行，不重复发布，授权审计可查 | 待验证 |

### 采购联验夹具

以下为演示验收数据，正式测试由采购负责人确认。固定工厂当地日期 2026-12-14，按日比较。有效未关闭行的未交数量取订单数量减净收货数量，最低为 0。净收货扣减冲销，先按来源、组织、订单号、行号汇总，再关联订单行。承诺日期早于当天且未交大于 0 才算逾期。无日期单列异常，关闭行排除。不同单位不直接加总。

| 样本 | 组织 / 订单行 | 供应商 | 承诺日 | 订单量（件） | 收货（件） | 预期 |
|---|---|---|---|---:|---|---|
| D1 | A / PO01-10 | 甲 | 12-13 | 100 | 40、30 | 逾期 1 行，未交 30 |
| D2 | A / PO01-20 | 甲 | 12-14 | 50 | 10 | 未交 40，今天不逾期 |
| D3 | A / PO02-10 | 乙 | 12-12 | 60 | 60 | 已交齐 |
| D4 | A / PO03-10 | 乙 | 空 | 20 | 0 | 日期异常，不计逾期 |
| D5 | B / PO01-10 | 甲 | 12-12 | 100 | 20 | 逾期 1 行，未交 80；A 账号不可见 |
| D6 | A / PO04-10 | 乙 | 12-11 | 80 | 60、冲销 10 | 逾期 1 行，未交 30 |
| D7 | A / PO05-10 | 乙 | 12-10 | 20 | 0 | 已关闭，排除 |

**核对结果。** A 组织逾期 2 行共 60 件，仅供应商甲时为 1 行 30 件。A、B 均获授权时为 3 行 140 件。比较逾期未交数，不能将未到期或缺交期的数量混入。

D1～D7 仅用于可销毁测试环境。映射 2026-12 的本地日期并固定时钟，禁止修改生产时钟。若现有绑定无法表示跨组织键、关闭或冲销，登记差异、保持歧义数据不可操作，不得改预期迁就实现。

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_agent_runtime_service.py app/tests/unit/test_agent_orchestration_runner.py app/tests/unit/test_v13_a02_execution_context.py app/tests/unit/test_semantic_release_service.py app/tests/unit/test_kpi_sql_compiler.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_p108*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 test_v14_p108_*.py。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。新增 integration 测试文件须在归档声明“需重算基线”，交 B03 在当批全部合入后统一重算一次。两个包不能各自改分片清单。

前端按现有锁文件准备依赖，先确认 Vitest 与 Playwright 的实际测试目录。以下是新增用例建议名，复用旧节点时替换为真实路径。覆盖加载、空态、授权失败、超时、键盘、窄屏及中英文，留脱敏截图与网络响应。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/p1_08.test.tsx
  npm run build
  npm run test:e2e -- e2e/p1_08.spec.ts
)
```

## 6. 交付、回退与交接

**专项交付**　交 P1-10 应用身份、只读授权、版本及错误映射样例，交 ONT-06 采购问题、数据、条款与证据对照。随包附两份脱敏配置和业务签署状态。

**回退**　撤灰后仅切换目标应用的活动版本，按应用失效缓存，重验当前授权与旧资源。若无法恢复则保持停用，禁止绕过权限转入旧写入口。保留运行与审计历史。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-p108/`。baseline.md 记录 HEAD 与复用判断，design.md 记录契约、配置与迁移决定，tasks.md 对应 T/C 编号，verification.md 保存命令与证据路径，rollback.md 保存恢复前后对账，summary.md 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告可交接、可验收、可启用三项结论。

G4 交接只提交本包证据，REST/MCP 对照和采购只读演示由第七批 P1-10、ONT-06 完成。涉及问答回放时使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题扩容留在原评测包。
