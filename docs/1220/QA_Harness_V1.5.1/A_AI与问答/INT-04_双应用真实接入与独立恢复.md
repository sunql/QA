# INT-04｜双应用真实接入与独立恢复 · P0

QA-System · V1.5.1 ｜ A_AI与问答 ｜ 第 1 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 INT-04，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | #270 已合并。应用卡片、清单、按组织读取 ai_application_dataset_row、逾期行和比率聚合已有 |
| 立即开始 | 追到数据集上游，交两份来源及刷新记录。实测模型、证据与单应用回退，排除静态演示数据 |
| 真实联调所需 | #269 采购对账、INT-01、INT-02 版本及 P1-09 评分 |
| 交接方向 | INT-05 接真实应用；CHAT-01、APP-01 共用解析 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_query.py) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/agent_orchestration_runner.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/agent_orchestration_runner.py)
- main · [backend/app/services/ai_application_manifest.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_manifest.py)
- main · [backend/app/services/ai_application_procurement_migration.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_procurement_migration.py)
- main · [backend/app/services/ai_application_resolution.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_resolution.py)
- main · [backend/app/services/ai_application_runtime.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_runtime.py)
- main · [backend/app/services/execution_context.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/execution_context.py)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'agent_orchestration_runner|execution_context|ai_application_manifest|ai_application_resolution|ai_application_runtime|ai_application_procurement_migration|int_04|INT-04' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　直接复用已合并的 #270 和数据集执行器，依赖 P1-06、P1-05、INT-01 的实际查询与 INT-02 发布版本。先做配置和隔离验证，正式交接需要 P1-09 可用评分和批准样本，不等 500 题。

**建设顺序**　① 追踪两应用各一条请求，核对 dataset_key、组织、实际数据来源、刷新时间与版本，已有迁移不重跑。② 将采购只读问答接入真实检索、指标、LLM 与证据。③ 通过另一份清单接生产计划达成率，绑定工厂、期间、单位与指标版本。④ 灰度采购 v2，恢复 v1，期间持续查询生产应用。⑤ 将客户端可见应用、版本、授权样本和审计字段交 D。

**验收与交付**　采购和生产专属用户互换运行号、会话号、证据句柄都不得取数。双授权用户切换应用无缓存串用。生产应用版本及同快照结果不受采购回退影响。资源缺失阻止发布，撤权不随回退恢复。交付两份脱敏清单、灰度命中、真实问答和恢复前后对账。业务口径待签时不得宣布 G4 通过。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。已确认 C1 关闭，C2 保持限制。采购正例使用具备状态字段的隔离数据。生产缺状态应保持 422 BINDING_MISSING_STATUS 或 ONT-04 的 503 UNAVAILABLE，禁止以假状态放行。

### INT-04.Δ　首项差异验证

- [ ] 从两份清单追到 dataset_key 和实际刷新作业，记录组织、源版本、运行号及引用。
- [ ] 在隔离源更新一行并刷新，检查两个应用。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### INT-04.T01　建立差异表

- [ ] 对照 P1-08 已有应用状态机和隔离测试，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### INT-04.T02　核对迁移头、开关默认值及旧会话归属

- [ ] 核对迁移头、开关默认值及旧会话归属。先固定“相同采购清单导入两次”的输入与断言，再补缺口。
- [ ] 完成条件为无重复激活，无法确定归属的会话不自动绑定。记录实际测试节点、前后差异和受影响的旧入口。

### INT-04.T03　接真实采购问答

- [ ] 接真实采购问答，绑定语义和知识版本。先固定“查询A后追问甲，再诱导催交”的输入与断言，再补缺口。
- [ ] 完成条件为60件转30件，写工具调用为0。记录实际测试节点、前后差异和受影响的旧入口。

### INT-04.T04　用第二份清单接生产计划指标

- [ ] 用第二份清单接生产计划指标。先固定“同厂两行及零分母”的输入与断言，再补缺口。
- [ ] 完成条件为73.33%与无数据，核心无应用专属分支。记录实际测试节点、前后差异和受影响的旧入口。

### INT-04.T05　按运行固定版本并实时重验权限

- [ ] 按运行固定版本并实时重验权限。先固定“两个专属账号互换会话和引用，双授权切应用”的输入与断言，再补缺口。
- [ ] 完成条件为双向拒绝，切换不串缓存及工具。记录实际测试节点、前后差异和受影响的旧入口。

### INT-04.T06　灰度采购v2时持续请求生产v1

- [ ] 灰度采购v2时持续请求生产v1。先固定“撤灰并恢复采购v1”的输入与断言，再补缺口。
- [ ] 完成条件为生产版本、结果和权限不变，撤权未被恢复。记录实际测试节点、前后差异和受影响的旧入口。

### INT-04.T07　跨模块联验

- [ ] 停用候选模型再尝试发布。验证发布受阻，稳定版仍可用，旧审批不自动沿用。提供可复查的输入、原始结果与证据路径。INT-05 接真实应用；CHAT-01、APP-01 共用解析。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### INT-04.T08　恢复和交付

- [ ] 撤灰并恢复单应用指针，失效该应用缓存，资源失效则保持停用。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| INT-04.C01 | T02 | 相同采购清单导入两次 | 无重复激活，无法确定归属的会话不自动绑定 | 待验证 |
| INT-04.C02 | T03 | 查询A后追问甲，再诱导催交 | 60件转30件，写工具调用为0 | 待验证 |
| INT-04.C03 | T04 | 同厂两行及零分母 | 73.33%与无数据，核心无应用专属分支 | 待验证 |
| INT-04.C04 | T05 | 两个专属账号互换会话和引用，双授权切应用 | 双向拒绝，切换不串缓存及工具 | 待验证 |
| INT-04.C05 | T06 | 撤灰并恢复采购v1 | 生产版本、结果和权限不变，撤权未被恢复 | 待验证 |
| INT-04.C06 | T07 | 停用候选模型再尝试发布 | 发布受阻，稳定版仍可用，旧审批不自动沿用 | 待验证 |
| INT-04.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| INT-04.C08 | T08 | 撤灰并恢复单应用指针，失效该应用缓存，资源失效则保持停用 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| INT-04.C09 | Δ | 在隔离源更新一行并刷新，检查两个应用 | 目标应用能追到源变化，另一应用版本与行集不变，静态行不得充当真实接入 | 待验证 |

**关口对照**　仅交付本包责任范围内的证据，总控统一判定。

| 关口 | 牵头与必须提交的证据 | 通过条件 |
|---|---|---|
| G4 双应用与开放接口 | A、D 共同交付，采购、生产分别确认 | 应用独立发布与恢复、权限交集、两应用三端真值、凭据撤销、版本回退均通过，采购保持零业务写入和零外发 |

### 复现用例数据

**采购**　固定工厂当地日期 2026-12-14，单位为件。按来源、组织、订单号和行号先汇总净收货，冲销扣减；未交量为订单量减净收货，最低为 0。承诺日早于当天、未关闭且未交大于 0 才算逾期。缺日期单列，不同单位不直接相加。

| 样本 | 组织与订单行 | 供应商 | 承诺日 | 订购与收货 | 正确处理 |
|---|---|---|---|---|---|
| D1 | A / PO01-10 | 甲 | 12-13 | 100，收40和30 | 逾期30 |
| D2 | A / PO01-20 | 甲 | 12-14 | 50，收10 | 今天到期，不逾期 |
| D3 | A / PO02-10 | 乙 | 12-12 | 60，收60 | 已结清 |
| D4 | A / PO03-10 | 乙 | 无 | 20，收0 | 缺日期异常 |
| D5 | B / PO01-10 | 甲 | 12-12 | 100，收20 | 逾期80，A 不可见 |
| D6 | A / PO04-10 | 乙 | 12-11 | 80，收60，冲销10 | 逾期30 |
| D7 | A / PO05-10 | 乙 | 12-10 | 20，收0 | 已关闭，排除 |

验收顺序为 A 共 2 行 60 件，追问甲为 1 行 30 件，重置筛选并扩大至授权 A+B 为 3 行 140 件。同日 D1 再收 30 后，A 只剩 D6 的 30 件。单独恢复夹具后撤 B，重新交付不得泄露旧 140 件。另测等量调整但行级结果改变，防止仅凭总量判定缓存有效。

**生产**　同期间、同工厂、同单位两行计划分别为 100、50，完成 80、30。演练按合计完成量除以合计计划量，110/150 = 73.33%，不能简单平均行比例。零总计划显示无数据，跨期记录排除。该口径为演练假设，正式采用前由生产负责人核定超产、零计划、返工、单位和时区规则。

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_v14_p108_management.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p108_management.py)
- main · [backend/app/tests/integration/test_v14_p108_procurement_migration.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p108_procurement_migration.py)
- main · [backend/app/tests/integration/test_v14_p108_runtime.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p108_runtime.py)
- main · [backend/app/tests/unit/test_v14_p106_contract.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p106_contract.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_v14_p106_contract.py)
  pending=(app/tests/integration/test_v14_p108_management.py app/tests/integration/test_v14_p108_procurement_migration.py app/tests/integration/test_v14_p108_runtime.py)
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_int_04*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-int-04/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　撤灰并恢复单应用指针，失效该应用缓存，资源失效则保持停用。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　INT-05 接真实应用；CHAT-01、APP-01 共用解析。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
