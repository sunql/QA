# P1-04 · 运行态语义编译｜第四批 Harness 增量任务书 V1.4

QA-System · 2026-12-20 · 数据与知识集成牵头 · 待执行

**交付目标**　在已发布本体与语义之上，核实现有语义编译链路，冻结并补齐**受控查询契约 C4**（对象 code、受控条件、粒度、时间、分页、实例引用）与**语义版本标识**，使 ONT-04 / ONT-05 / P1-08 / ONT-06 消费同一份权威编译结果。

> 派生说明：第四批此前没有独立的 V1.4 Harness 任务书；本文件由 `QA_Development_Plan_V1.4.md` §4.3/§6、`docs/1211/03_P1详细设计_V1.0.md` §P1-04、`docs/1211/04_WBS与Harness任务包_V1.0.md` §P1-04 与 `QA_ONT_Harness_V1.1/QA_Ontology_Upgrade_V1.0.md`（C4 契约）派生，口径与 ONT-04/ONT-05 任务书对齐。

---

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 P1-04。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 e8a82983](https://github.com/sunql/QA/commit/e8a82983)（2026-12-20 第四次重算 CI 基线），保留用户改动。先建任务对照表，再按 T01～T06 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　V1.4 计划 §6 给第四批的「可提前做」是**冻结语义查询输入输出（C4）与语义版本标识**。依赖 P1-01 接口（A02 ✅ 已合）与 P0-01（✅）已就绪。**T01（现状核查）与 T02（C4 契约冻结）先行**，下游（ONT-04 指标解释 / ONT-05 动作绑定 / P1-08 应用清单 / ONT-06 只读演示）按本包的 C4 契约消费；T03–T05 只针对已复现缺口最小修改；T06 正式验收（标准语义识别 ≥95%、Oracle/MySQL/PG 方言对照、非法关联及越权拒绝）以 **G1/G2 验证版本**为基线（当前未签署），本机无 Oracle/MySQL 实例时如实标待验，不写 0。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

**已有实现（先复用，不重写）**

- `backend/app/services/semantic_compiler.py` —— 语义清单编译：`compileFromRows`（纯核心，不碰 DB）与 `compileManifest(session)`（薄加载层）；同族 `semantic_compiler_sections.py`（指标两层 / 业务对象 / 数据域）与 `semantic_compiler_bindings.py`（源绑定分区，候选 ≠ 结论）；`discovery_diff_service.py` 已消费 `compileManifest`。
- `backend/app/services/kpi_sql_compiler.py` —— 确定性 KPI SQL 编译：`compileMetricSql` / `loadAndCompileMetricSql`；`chat_service.py` 已消费。
- `backend/app/services/nl2sql_semantic_guard.py` —— 语义守卫：`checkShareInvariants` / `shareAmbiguityWarning` / `findShareDenominatorIssues` / `extractSqlIdentifiers` / `measureColumnIdentifiers`；`chat_service.py` / `nl2sql_service.py` / `kpi_contract_reconcile.py` / `kpi_metric_reconcile.py` 等已消费。
- 发布语义基线：ONT-03（迁移 `0219_semantic_release_base_release.py`，`semantic_release.base_release_id`）；发布校验与影响分析见 `Harness/changes/2026-12-17-v14-ont03/`。
- 检索与执行上下文：A01 `entry_retrieval_port.py`、A02 `execution_context.py` / `retrieval_port_binding.py`；证据链：A03 `document_citation_evidence.py` / `claim_evidence_service.py` / `document_evidence_service.py`。
- 既有 SQL 安全：SQL Guard 只读校验（业务查询仅允许只读 SELECT）。

**边界与唯一主责**

- 语义编译与 **C4 契约**由本包维护；A02 管主编排、A01 管检索、A03 管引用与展示、ONT-03 管发布治理与影响分析、ONT-04 管实例与指标面板 —— 消费方不得自建第二份权威表/规则。
- **不新建第二套语义版本体系**：语义版本复用 ONT-03 的发布版本（`base_release_id` 口径）。
- 外部业务源只读；服务端确定主体、组织与允许来源；不得向前端暴露 SQL 文本、密钥或直接存储地址。
- 采购仅脱敏只读演示，不建设业务流程。

**基线核对命令**（仓库根目录）

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'compileManifest|compileFromRows|compileMetricSql|loadAndCompileMetricSql|checkShareInvariants|shareAmbiguityWarning|findShareDenominatorIssues' -- backend/app | head -100
git ls-files backend/app/tests | grep -Ei 'semantic_compiler|kpi_sql_compiler|nl2sql_semantic_guard|semantic_release|p104'
```

**接口与交互（C4 契约草案，T02 冻结）**

- 输入：对象 code、受控条件（维度/过滤）、粒度、时间、分页、实例引用；服务端确定主体、组织与允许来源（前端传入的角色/组织不作授权依据）。
- 输出：结果行、粒度、单位、过滤、时间窗、**语义版本标识**、可回查的实例引用；非法关联/越权 **fail-closed** 并给稳定原因码。
- 消费方：ONT-04（指标解释/实例列表）、ONT-05（动作绑定与试算的语义版本）、P1-08（应用清单引用语义发布版本）、ONT-06（只读演示）。

## 3. 执行清单

### P1-04.T01　现状核查、复现与路径登记（WBS P1-04.01）

核对 `semantic_compiler.py`、`kpi_sql_compiler.py`、`nl2sql_semantic_guard.py` 及其真实调用者、接口、数据模型与测试；记录 commit SHA 与行号；逐项判定「已有 / 需适配 / 需扩展」三种状态。

- [ ] **完成判据**　每条路径给出文件、符号、调用者、测试节点及复用结论；已有等价实现与有效证据直接引用，证据不足先复验，不重写。

### P1-04.T02　冻结 C4 受控查询契约与语义版本标识（WBS P1-04.02）

产出 C4 契约文档（输入输出、拒绝原因码、版本标识、分页/粒度/时间语义、与 C5 证据的边界）；如需迁移，先核实唯一 head（当前 head = 0220，A03）、旧数据兼容、升级与回滚。

- [ ] **完成判据**　契约文档 + 契约测试（含非法关联/越权拒绝、分页稳定、粒度/时间边界）；下游（ONT-04/ONT-05/P1-08/ONT-06）可按契约消费。

### P1-04.T03　对象/指标/维度/条件解析 + 发布语义校验（WBS P1-04.03.01–02）

复用 `compileManifest` / `compileFromRows` 与 ONT-03 发布校验；只补已复现缺口（解析失败可定位、非法关联拒绝、发布态与运行态一致）。

- [ ] **完成判据**　解析与校验用例绑定验收矩阵编号；非法关联/越权有稳定原因码；未发布/已失效语义不得进入运行态编译。

### P1-04.T04　确定性 KPI 编译 + 受控 NL2SQL + 方言适配（WBS P1-04.03.03–05）

复用 `kpi_sql_compiler` 与 `nl2sql_semantic_guard`；核对 SQL Guard 只读校验与口径/分母守卫（`checkShareInvariants` 等）；方言适配先核对现有方言注册表与 PostgreSQL 实测，Oracle/MySQL 无实例时如实标待验。

- [ ] **完成判据**　同一语义输入重复编译结果稳定（确定性）；非法/越权查询被拒；方言差异与缺环境项如实登记待验。

### P1-04.T05　多步骤计划（WBS P1-04.03.06）

核对既有计划/步骤路径（A02 的步骤号与执行上下文、`chat_multistep.py` / `chat_stream_multistep.py`）；只补已复现缺口。

- [ ] **完成判据**　多步计划与步骤号/执行号对齐、每步可定位；与 A02 契约不冲突。

### P1-04.T06　回归验收与交接归档（WBS P1-04.04–05）

起始回归 + 本包新增用例 + 受影响旧套件；正式验收（Oracle/MySQL/PG 对照、标准语义识别 ≥95%）以 G1/G2 验证版本为基线，缺环境/缺签署项标真实阻塞。

- [ ] **完成判据**　逐项记录命令、退出码、通过/失败/跳过数；归档六件套 + C4 契约；向 ONT-04 / ONT-05 / P1-08 / ONT-06 交契约与样例。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| P1-04.C01 | 合法语义输入（对象/指标/维度/条件） | 通过发布语义编译，输出契约字段齐全（粒度/时间/版本） | 待验证 |
| P1-04.C02 | 非法关联（类/属性/指标不匹配） | fail-closed 拒绝，稳定原因码，不返回猜测结果 | 待验证 |
| P1-04.C03 | 越权查询（无权列/对象/组织） | 执行层拒绝；不泄露受限列或可反推汇总 | 待验证 |
| P1-04.C04 | 同一语义输入重复编译 | 确定性：SQL/结果摘要一致（不含易变时间） | 待验证 |
| P1-04.C05 | 未发布/已失效语义版本 | 不进入运行态编译（按发布版本裁决） | 待验证 |
| P1-04.C06 | 方言适配（PostgreSQL 实测；Oracle/MySQL 无实例） | PG 实测通过；Oracle/MySQL 如实标待验（不写 0） | 待验证 |
| P1-04.C07 | 多步计划 + 步骤号/执行号 | 每步可定位、与 A02 上下文一致 | 待验证 |
| P1-04.C08 | 直接 API 绕过浏览器（伪造角色/组织/数据源） | 服务端确定身份与来源，拒绝前端覆盖数据源 | 待验证 |

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_semantic_compiler.py \
          app/tests/unit/test_semantic_compiler_bindings.py \
          app/tests/unit/test_semantic_compiler_measures.py \
          app/tests/unit/test_kpi_sql_compiler.py \
          app/tests/unit/test_nl2sql_semantic_guard.py \
          app/tests/unit/test_agent_tools_semantic_gate.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_p104*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 `test_v14_p104_*.py`。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。**新增 integration 测试文件须在归档声明「需重算基线」**，在当批全部合入后统一重算一次。前端若涉及，按现有锁文件准备依赖并留脱敏截图与网络响应。

## 6. 交付、回退与交接

**专项交付**　`C4-contract.md`（输入输出/原因码/版本标识/分页与时间语义）、语义编译现状映射（文件/符号/调用者/测试节点）、同权对照与复跑命令、脱敏样例。向 ONT-04 提供 C4 受控查询、向 ONT-05 / P1-08 / ONT-06 提供语义版本标识样例。

**回退**　停用新增运行态编译路径/开关，恢复旧路径；保留发布版本与审计；不得删除已发布语义数据。旧路径须继续遵守当前授权。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-p104/`。`baseline.md` 记录 HEAD 与复用判断，`design.md` 记录契约、配置与迁移决定，`tasks.md` 对应 T/C 编号，`verification.md` 保存命令与证据路径，`rollback.md` 保存恢复前后对账，`summary.md` 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告**可交接、可验收、可启用**三项结论。

G3 联合回放使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题扩容留在原评测包。

**合规自检**　无明文凭据 / 个人信息 / 未脱敏业务正文；无生产变更 / 生产流量；无采购实际催交 / 发送 / ERP 写回；未擅自推送 / 合并 / 开 PR；未代签验收。
