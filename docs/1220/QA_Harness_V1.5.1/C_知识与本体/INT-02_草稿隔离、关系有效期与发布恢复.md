# INT-02｜草稿隔离、关系有效期与发布恢复 · P0

QA-System · V1.5.1 ｜ C_知识与本体 ｜ 第 1 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 INT-02，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | #274 已加关系有效期，#275 已有写保护与审计 |
| 立即开始 | 交写入口清单、草稿不污染生效版的测试、成组切换和恢复记录 |
| 真实联调所需 | 核对现有迁移、审批策略、时区与生效定义 |
| 交接方向 | 首周交 B 版本契约、A 原件，后交 C 所有建模包 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/relation_validity.py) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/knowledge/relation_access.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/knowledge/relation_access.py)
- main · [backend/app/services/knowledge/relation_reconcile.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/knowledge/relation_reconcile.py)
- main · [backend/app/services/ontology_governance_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ontology_governance_service.py)
- main · [backend/app/services/ontology_impact_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ontology_impact_service.py)
- main · [backend/app/services/semantic_release_baseline.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/semantic_release_baseline.py)
- main · [frontend/src/pages/object-workbench/ObjectGovernancePanel.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/object-workbench/ObjectGovernancePanel.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'ontology_governance_service|ontology_impact_service|semantic_release_baseline|relation_access|relation_reconcile|ObjectGovernancePanel|int_02|INT-02' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　沿用 ONT-03 审批、差异和影响检查、P1-05 关联准入、语义发布及 ONT-04 原文回查。先核对当前 updateField 等写路径是否还能污染生效数据。与 B 固定查询时点，与 D 固定维护和发布权限。

**建设顺序**

1. 盘点对象、属性、关系、指标、映射的增删改、导入、AI 采纳及旧 API。草稿指向发布基线，修订号只用于并发控制。现有记录映射至初始生效版，保留业务键与依赖。
2. 复用 #274 的 0225 迁移和有效期读取。补起止边界、长期有效、重叠写入、历史回看及缓存切换测试。先确认项目时区和已有区间约定，仅修复有失败用例的差异。
3. 提交前给出关联数据、知识、规则和应用的差异及影响。审批绑定候选摘要和基线，审批后编辑必须重新确认。影响未知或不完整时禁止激活。
4. 关联对象成组发布，切换失败不留半生效状态。缓存、图投影、索引按版本核对，失败可重放，投影滞后时提示并按权威版本读取或拒绝。明确恢复指针与审计策略。
5. 复查 PDF 页码及区域、Excel 工作表与单元格、旧文档失效、原件缺失和同义词修订。为 A 提供真实定位及撤权样本。

**验收与交付**　编辑草稿期间原问答结果不变，两个并发发布只能一个成功；生效边界前、中、后结果正确。审批陈旧、图同步中断、旧接口绕行均有负例。回退后当前权限不回退，历史引用可按权查看。交付迁移演练、版本差异、关联有效期测试、恢复前后对账。禁止以删除生产历史的方式回滚。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。已确认 C1 关闭，C2 保持限制。采购正例使用具备状态字段的隔离数据。生产缺状态应保持 422 BINDING_MISSING_STATUS 或 ONT-04 的 503 UNAVAILABLE，禁止以假状态放行。

### INT-02.Δ　首项差异验证

- [ ] 逐入口记录草稿写入前后生效摘要，核对 0225 与 VALIDITY_END_IS_INCLUSIVE，不新建同义字段。
- [ ] 同一结束瞬间分别查关联和文档，再改草稿回查现行版。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### INT-02.T01　建立差异表

- [ ] 对照 已有治理、关联准入与影响分析，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### INT-02.T02　盘点 updateField、旧API、导入及候选采纳

- [ ] 盘点 updateField、旧API、导入及候选采纳，隔离草稿。先固定“编辑属性后直接读取生效对象”的输入与断言，再补缺口。
- [ ] 完成条件为问答与当前版不变，旧写入口不能绕行。记录实际测试节点、前后差异和受影响的旧入口。

### INT-02.T03　回归既有关联有效期和区间约束

- [ ] 回归既有关联有效期和区间约束。先固定“开始前、起点、结束时、重叠区间”的输入与断言，再补缺口。
- [ ] 完成条件为按签署时区区分关联右闭和文档右开，冲突拒绝，空结束长期有效。记录实际测试节点、前后差异和受影响的旧入口。

### INT-02.T04　绑定审批基线和摘要

- [ ] 绑定审批基线和摘要，检查依赖影响。先固定“审批后改字段、影响服务不可用”的输入与断言，再补缺口。
- [ ] 完成条件为旧批准失效，未知影响不激活。记录实际测试节点、前后差异和受影响的旧入口。

### INT-02.T05　成组发布并按版本刷新缓存和投影

- [ ] 成组发布并按版本刷新缓存和投影。先固定“并发发布和图同步中断”的输入与断言，再补缺口。
- [ ] 完成条件为唯一成功，权威版本完整，投影可重试无重复。记录实际测试节点、前后差异和受影响的旧入口。

### INT-02.T06　用真实授权原件验证版本、定位和清理

- [ ] 用真实授权原件验证版本、定位和清理。先固定“PDF换页、Excel换表、删除和拒绝后重抽”的输入与断言，再补缺口。
- [ ] 完成条件为页区和单元格可查，失效引用不混入，拒绝历史不丢。记录实际测试节点、前后差异和受影响的旧入口。

### INT-02.T07　跨模块联验

- [ ] 演练旧数据升级后恢复和失权回查。验证业务键与有效关联可对账，历史不越权，交付J04素材。提供可复查的输入、原始结果与证据路径。首周交 B 版本契约、A 原件，后交 C 所有建模包。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### INT-02.T08　恢复和交付

- [ ] 暂停发布，恢复前一完整发布指针并重放投影，禁止删除历史版本。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| INT-02.C01 | T02 | 编辑属性后直接读取生效对象 | 问答与当前版不变，旧写入口不能绕行 | 待验证 |
| INT-02.C02 | T03 | 开始前、起点、结束时、重叠区间 | 按签署时区区分关联右闭和文档右开，冲突拒绝，空结束长期有效 | 待验证 |
| INT-02.C03 | T04 | 审批后改字段、影响服务不可用 | 旧批准失效，未知影响不激活 | 待验证 |
| INT-02.C04 | T05 | 并发发布和图同步中断 | 唯一成功，权威版本完整，投影可重试无重复 | 待验证 |
| INT-02.C05 | T06 | PDF换页、Excel换表、删除和拒绝后重抽 | 页区和单元格可查，失效引用不混入，拒绝历史不丢 | 待验证 |
| INT-02.C06 | T07 | 演练旧数据升级后恢复和失权回查 | 业务键与有效关联可对账，历史不越权，交付J04素材 | 待验证 |
| INT-02.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| INT-02.C08 | T08 | 暂停发布，恢复前一完整发布指针并重放投影，禁止删除历史版本 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| INT-02.C09 | Δ | 同一结束瞬间分别查关联和文档，再改草稿回查现行版 | 现行关联含终点，文档排除终点，草稿不改变生效摘要，变更口径须单独批准 | 待验证 |

**关口对照**　仅交付本包责任范围内的证据，总控统一判定。

| 关口 | 牵头与必须提交的证据 | 通过条件 |
|---|---|---|
| G1 联合验收 | D 主责，B 提供冻结记录，A/C 提供撤权与原文样本 | 11 项逐项可查，权限与数据阻断项清零；独立门禁、三轮完整结果、迁移和恢复对账完成，生产未知项不得代签 |

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_v14_ont03_governance.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_ont03_governance.py)
- main · [backend/app/tests/unit/test_v14_ont03_impact.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_ont03_impact.py)
- main · [backend/app/tests/unit/test_v14_p105_relation_fusion.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p105_relation_fusion.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_ont03_governance.py app/tests/unit/test_v14_ont03_impact.py app/tests/unit/test_v14_p105_relation_fusion.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_int_02*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

前端沿用当前页面与请求封装，分页按现有规范。以下为建议新增测试名，已覆盖时替换为真实路径。验证空态、超时、错误重试、长文本、键盘、窄屏、中英文、失权及旧深链，留脱敏截图与实际响应。先确认依赖与测试服务。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/v15_int_02.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_int_02.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-int-02/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　暂停发布，恢复前一完整发布指针并重放投影，禁止删除历史版本。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　首周交 B 版本契约、A 原件，后交 C 所有建模包。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
