# INT-08｜B03-QA 性能归因与发布恢复 · P0

QA-System · V1.5.1 ｜ B_数据与语义 ｜ 第 1 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 INT-08，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | #279 已调整 Milvus 客户端与核对逻辑。#282 提供方案和模板 |
| 立即开始 | 固定依赖与镜像，先查既有结果，补四组实测和冻结三轮 |
| 真实联调所需 | 独立 PG/Milvus、固定依赖、候选和 CI 权限 |
| 交接方向 | INT-07 引用三轮，OPS-02 取性能数据 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/document_service.py) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/wiki_page_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/wiki_page_service.py)
- main · [backend/app/services/wiki_vector_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/wiki_vector_service.py)
- main · [backend/app/tests/_pg_reset.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/_pg_reset.py)
- main · [backend/app/tests/_pg_support.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/_pg_support.py)
- main · [backend/scripts/audit_wiki_vector_orphans.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/scripts/audit_wiki_vector_orphans.py)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei '_pg_reset|_pg_support|wiki_vector_service|wiki_page_service|audit_wiki_vector_orphans|int_08|INT-08' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　沿用 B03-PG、B03-MV、#237 计时及 #246 分析工具。先核实际开关名和基线文件。独立测试库、集合与同版本依赖就绪即可开始。各包增加 integration 文件后汇总一次重算清单，禁止并行改分片。

| 组 | PG 清理 | Wiki 批量删除 | 用途 |
|---|---|---|---|
| A | full | 关 | 原始对照 |
| B | selective | 关 | 单看 PG |
| C | full | 开 | 单看 Milvus |
| D | selective | 开 | 组合与交互影响 |

**建设顺序**　同一组合 SHA 保持向量同步开启，先跑小样三对，再按 ABCD、DCBA、BADC 交错三轮全分片。比较单项和组合，记录运行器、分片、计时开销、外部调用及失败集合。另对冻结候选连续三轮完整 CI，核对迁移、恢复、核心节点、覆盖率、跳过和独立门禁。计时和发布验收分表归档。

**验收与交付**　沿用原专项目标：PG 累计执行器耗时下降 ≥15%，最慢片中位数不增加；Wiki 正常命中 200 页由 200 次降至 1 次 flush，请求耗时中位数下降，向量残留、旁路误删和跨用例污染均为 0。计时开销 ≤3%，仓库覆盖率 ≥80%。未达标保留原默认值并登记原因。只有调用量稳定且连续三轮偏斜 >15% 才模拟加权分片。交付原始计时、四组差异、三轮运行链接、失败裁决及恢复对账供 D 引用。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。已确认 C1 关闭，C2 保持限制。采购正例使用具备状态字段的隔离数据。生产缺状态应保持 422 BINDING_MISSING_STATUS 或 ONT-04 的 503 UNAVAILABLE，禁止以假状态放行。

### INT-08.Δ　首项差异验证

- [ ] 逐组登记 #282 方案对应开关、实际依赖、集合与计时字段，复核 #279 兼容范围。
- [ ] 比较四组环境指纹，检查冻结三轮是否混入不同版本。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### INT-08.T01　建立差异表

- [ ] 对照 B03-PG/MV 与 B05 分析器，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### INT-08.T02　核对开关与实验目录

- [ ] 核对开关与实验目录，先做小样三对。先固定“不同组共用库或向量集合”的输入与断言，再补缺口。
- [ ] 完成条件为拒绝运行，输出独立环境标识。记录实际测试节点、前后差异和受影响的旧入口。

### INT-08.T03　比较A/B并核清理范围和序列

- [ ] 比较A/B并核清理范围和序列。先固定“跨用例残留、未触及表及失败回滚”的输入与断言，再补缺口。
- [ ] 完成条件为无污染，累计耗时降幅和最慢片可复算。记录实际测试节点、前后差异和受影响的旧入口。

### INT-08.T04　比较A/C并核真实向量

- [ ] 比较A/C并核真实向量。先固定“200页命中、空命中及跨域同名”的输入与断言，再补缺口。
- [ ] 完成条件为正常200页只flush一次，旁路误删和残留为零。记录实际测试节点、前后差异和受影响的旧入口。

### INT-08.T05　交错跑全分片并与D对比

- [ ] 交错跑全分片并与D对比。先固定“三轮ABCD、DCBA、BADC”的输入与断言，再补缺口。
- [ ] 完成条件为12份分组记录齐全，分离单项与交互影响。记录实际测试节点、前后差异和受影响的旧入口。

### INT-08.T06　复核新增测试文件

- [ ] 复核新增测试文件，统一重算并冻结候选。先固定“相同SHA连续三轮完整CI”的输入与断言，再补缺口。
- [ ] 完成条件为保留失败、跳过、取消和独立门禁，不拼轮。记录实际测试节点、前后差异和受影响的旧入口。

### INT-08.T07　跨模块联验

- [ ] 执行迁移恢复后复查元数据、索引与授权。验证恢复前后对账可追踪，旧权限不被重新授予。提供可复查的输入、原始结果与证据路径。INT-07 引用三轮，OPS-02 取性能数据。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### INT-08.T08　恢复和交付

- [ ] 恢复 full 清理和单项原默认开关，确认向量同步未关闭。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| INT-08.C01 | T02 | 不同组共用库或向量集合 | 拒绝运行，输出独立环境标识 | 待验证 |
| INT-08.C02 | T03 | 跨用例残留、未触及表及失败回滚 | 无污染，累计耗时降幅和最慢片可复算 | 待验证 |
| INT-08.C03 | T04 | 200页命中、空命中及跨域同名 | 正常200页只flush一次，旁路误删和残留为零 | 待验证 |
| INT-08.C04 | T05 | 三轮ABCD、DCBA、BADC | 12份分组记录齐全，分离单项与交互影响 | 待验证 |
| INT-08.C05 | T06 | 相同SHA连续三轮完整CI | 保留失败、跳过、取消和独立门禁，不拼轮 | 待验证 |
| INT-08.C06 | T07 | 执行迁移恢复后复查元数据、索引与授权 | 恢复前后对账可追踪，旧权限不被重新授予 | 待验证 |
| INT-08.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| INT-08.C08 | T08 | 恢复 full 清理和单项原默认开关，确认向量同步未关闭 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| INT-08.C09 | Δ | 比较四组环境指纹，检查冻结三轮是否混入不同版本 | 四组仅批准变量不同，冻结三轮同版可复算，缺一轮不得拼历史数据 | 待验证 |

**关口对照**　仅交付本包责任范围内的证据，总控统一判定。

| 关口 | 牵头与必须提交的证据 | 通过条件 |
|---|---|---|
| G1 联合验收 | D 主责，B 提供冻结记录，A/C 提供撤权与原文样本 | 11 项逐项可查，权限与数据阻断项清零；独立门禁、三轮完整结果、迁移和恢复对账完成，生产未知项不得代签 |
| G5 最终发布 | D 汇总，四线及业务签署 | 500 道题含至少 100 道融合题，完成退化裁决、最终版本回退与恢复演练。G3 样本可在同一名册扩容，报告实际唯一题数，不能把重复执行算新增题 |

### 四组复跑参数

建议两个开关分别为 QA_TEST_PG_RESET 和 WIKI_BATCH_VECTOR_DELETE_ENABLED。确认实现后的真实变量名及优先级。所有组均保留向量同步主开关。以下四组仅在相同组合候选 SHA 的隔离诊断环境运行，不改变发布工作流。

先小样三对，出现污染、误删、授权差异、异常未捕获即停该路径。通过后对组合候选做全分片对照，建议按 ABCD、DCBA、BADC 顺序交错三轮，分组使用等价且互不共享的库、集合和服务。资源不足时优先完成 A/B 与 Wiki 小样、A/D，缺少的全量实验明确列出，不得宣称已完成隔离归因。不得把历史数据填入缺失组。

- PG 目标为累计执行器下降≥15%，最慢片中位数不增加。Wiki 目标为正常 200 页命中从 200 次到 1 次 flush，真实向量残留和旁路误删均为 0，中位请求耗时下降。组合不得掩盖某项失败。计时开销开关对照≤3%，不把诊断子步骤与外层总计相加。

- 维持原分片。偏斜≤15%及最慢片降低≥10%属于分片调整目标，本包不据此宣布加权算法上线。若环境噪声大或三对方向冲突，列出原值，补样后再判断。不能挑选最快轮次。

- 仓库覆盖率≥80%，独立核查核心套件、失败集合、skip/xfail 差异、取消和未完成标记。既有失败也保留，不写零。任何数据残留、序列漂移、误删、新越权、错误吞没或未知状态误判为成功，均停止默认启用。

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_b03_pg_reset.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_b03_pg_reset.py)
- main · [backend/app/tests/integration/test_b03_wiki_vector_delete.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_b03_wiki_vector_delete.py)
- main · [backend/app/tests/unit/test_v14_b05_three_rounds.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_b05_three_rounds.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_b03_pg_reset.py app/tests/integration/test_b03_wiki_vector_delete.py app/tests/unit/test_v14_b05_three_rounds.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_int_08*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-int-08/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　恢复 full 清理和单项原默认开关，确认向量同步未关闭。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　INT-07 引用三轮，OPS-02 取性能数据。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
