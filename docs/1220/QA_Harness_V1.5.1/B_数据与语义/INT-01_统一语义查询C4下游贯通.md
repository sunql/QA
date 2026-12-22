# INT-01｜统一语义查询 C4 下游贯通 · P0

QA-System · V1.5.1 ｜ B_数据与语义 ｜ 第 1 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 INT-01，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | #271 已能解释 C4，采购汇总仍有独立 SQL。#277、#278 已处理部分匹配和展示 |
| 立即开始 | 交解释计划、实发 SQL、行键及合计四列对照，避免二次实现编译器 |
| 真实联调所需 | #269 组合回归、INT-02 新版切换；先交 C4 样例 |
| 交接方向 | INT-06、INT-03、INT-04、RULE-01，外部由 INT-05 验 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/object_metric_c4.py) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/controlled_query_compiler.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/controlled_query_compiler.py)
- main · [backend/app/services/object_instance_query.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/object_instance_query.py)
- main · [backend/app/services/object_metric_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/object_metric_service.py)
- main · [backend/app/services/pending_delivery_sql.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/pending_delivery_sql.py)
- main · [backend/app/services/procurement_query_utils.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/procurement_query_utils.py)
- main · [backend/app/services/runtime_semantic_compiler.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/runtime_semantic_compiler.py)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'controlled_query_compiler|runtime_semantic_compiler|object_metric_service|object_instance_query|pending_delivery_sql|procurement_query_utils|int_01|INT-01' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　复用 #266 编译器、#263 工作台端点和 #269 采购口径。C 提供版本契约。先核验当前可用版本，再对新版本做切换。B 维护查询服务，A、C、D 各自接消费入口。

**建设顺序**　① 清点工作台、问答、采购、AI 应用、REST/MCP 的原有计算路径及默认开关。② 统一对象键、指标编码、组织、时区、单位、业务时点、快照和语义发布号。③ 先对照已有 C4 解释和 ONT-04 实际 SQL，验证汇总及下钻逐行等价后灰度切换，再接问答与应用，外部接口经 D 消费同一服务。④ 影子对照旧路径，分类处理授权、口径、方言、版本差异。⑤ 验证 THBI 组织键、状态键、收货来源和冲销字段，缺键时明确不可用。

**验收与交付**　同权同快照下各已接入口返回相同业务行、数值、单位和语义版本。A、A甲、A+B 分别为 60、30、140 件。补收、冲销、跨组织同号、关闭、缺日期、异常值都有用例。禁止将授权失败或缺字段降级为全量查询或零值。交付消费者清单、差异表和逐入口关闭开关步骤。外部真实调用由 INT-05 验收一次。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。已确认 C1 关闭，C2 保持限制。采购正例使用具备状态字段的隔离数据。生产缺状态应保持 422 BINDING_MISSING_STATUS 或 ONT-04 的 503 UNAVAILABLE，禁止以假状态放行。

### INT-01.Δ　首项差异验证

- [ ] 同一快照分别记录解释计划、实发 SQL 摘要、行键及合计，核对开关两态。
- [ ] 两行等量反向调整，保持总量不变，重查下钻。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### INT-01.T01　建立差异表

- [ ] 对照 C4 编译与 ONT-04 现有汇总，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### INT-01.T02　登记输入输出与旧路径

- [ ] 登记输入输出与旧路径，锁定组织和来源键。先固定“THBI 缺组织或状态映射”的输入与断言，再补缺口。
- [ ] 完成条件为返回不可用及可诊断原因，不能给零值。记录实际测试节点、前后差异和受影响的旧入口。

### INT-01.T03　先接工作台汇总和实例下钻

- [ ] 先接工作台汇总和实例下钻。先固定“D1 多次收货、D6 冲销、D5 跨组织同号”的输入与断言，再补缺口。
- [ ] 完成条件为A共60，D4异常单列，关闭行排除。记录实际测试节点、前后差异和受影响的旧入口。

### INT-01.T04　让问答和应用消费同一指标

- [ ] 让问答和应用消费同一指标，不在页面计算。先固定“A甲和A+B分别查询”的输入与断言，再补缺口。
- [ ] 完成条件为1行30、3行140，行键和单位相同。记录实际测试节点、前后差异和受影响的旧入口。

### INT-01.T05　核验 #269 数据戳和规则缓存失效

- [ ] 核验 #269 数据戳和规则缓存失效。先固定“D1补收30，再做跨行等量调整”的输入与断言，再补缺口。
- [ ] 完成条件为先剩D6，后者即使总量不变也不能返回错误行。记录实际测试节点、前后差异和受影响的旧入口。

### INT-01.T06　影子对照已批准版本并逐入口切换

- [ ] 影子对照已批准版本并逐入口切换。先固定“切版中恢复旧会话，夹入未发布定义”的输入与断言，再补缺口。
- [ ] 完成条件为版本可追溯，草稿不参与，拒绝不降权。记录实际测试节点、前后差异和受影响的旧入口。

### INT-01.T07　跨模块联验

- [ ] 构造异常数量、不同单位和失效规则。验证异常按批准口径单列，异单位不合计，错误不吞没。提供可复查的输入、原始结果与证据路径。INT-06、INT-03、INT-04、RULE-01，外部由 INT-05 验。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### INT-01.T08　恢复和交付

- [ ] 逐入口关闭新查询，只有经同权验证的旧路径可用，否则明确不可用。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| INT-01.C01 | T02 | THBI 缺组织或状态映射 | 返回不可用及可诊断原因，不能给零值 | 待验证 |
| INT-01.C02 | T03 | D1 多次收货、D6 冲销、D5 跨组织同号 | A共60，D4异常单列，关闭行排除 | 待验证 |
| INT-01.C03 | T04 | A甲和A+B分别查询 | 1行30、3行140，行键和单位相同 | 待验证 |
| INT-01.C04 | T05 | D1补收30，再做跨行等量调整 | 先剩D6，后者即使总量不变也不能返回错误行 | 待验证 |
| INT-01.C05 | T06 | 切版中恢复旧会话，夹入未发布定义 | 版本可追溯，草稿不参与，拒绝不降权 | 待验证 |
| INT-01.C06 | T07 | 构造异常数量、不同单位和失效规则 | 异常按批准口径单列，异单位不合计，错误不吞没 | 待验证 |
| INT-01.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| INT-01.C08 | T08 | 逐入口关闭新查询，只有经同权验证的旧路径可用，否则明确不可用 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| INT-01.C09 | Δ | 两行等量反向调整，保持总量不变，重查下钻 | 新行集与源一致，不能用总量相同掩盖旧缓存或将解释成功当成执行成功 | 待验证 |

**关口对照**　仅交付本包责任范围内的证据，总控统一判定。

| 关口 | 牵头与必须提交的证据 | 通过条件 |
|---|---|---|
| G3 核心架构 | A 汇总，B 验三库，D 验工具与网关 | 300 道已确认样本回放，三库、编排、模型计量、工具停用和恢复有证据；错误口径、过时引用和越权退化均能阻断。未确定阈值先由负责人确认 |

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

- main · [backend/app/tests/integration/test_v14_ont04_instances.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_ont04_instances.py)
- main · [backend/app/tests/integration/test_v14_ont06_fixture_scope.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_ont06_fixture_scope.py)
- main · [backend/app/tests/integration/test_v14_p104_contract_api.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p104_contract_api.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_ont04_instances.py app/tests/integration/test_v14_ont06_fixture_scope.py app/tests/integration/test_v14_p104_contract_api.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_int_01*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-int-01/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　逐入口关闭新查询，只有经同权验证的旧路径可用，否则明确不可用。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　INT-06、INT-03、INT-04、RULE-01，外部由 INT-05 验。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
