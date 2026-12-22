# RULE-01｜业务规则与决策表 · P1

QA-System · V1.5 ｜ B 线 · 数据与语义 ｜ W5–8 ｜ 待执行  
编制日 2026-12-20 ｜ [主线快照 58b3d15c](https://github.com/sunql/QA/commit/58b3d15c2744fbc3330179ffb97a81af02d67098)

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 RULE-01，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 现有特征规则、沙箱与缓存 |
| 立即开始 | 先整理原规则和决策表样例 |
| 真实联调所需 | INT-02 草稿、INT-01 指标、ONT-05 试算 |
| 交接方向 | APP-01 取规则选择器，ONT-08 只交候选 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以下为起查入口，非强制改动清单。确认实际 HEAD、同主题 PR 和已有 Harness 证据。#269 采购整改、#270 应用管理在编制时尚未合并；若已合并则改用实际 merge SHA。仅分支路径不得假设已在主线，优先续原 PR 或核对替代提交。

- main · [backend/app/services/feature_rule_registry.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/feature_rule_registry.py)
- main · [backend/app/services/ont05_dry_run_service.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/ont05_dry_run_service.py)
- main · [backend/app/services/ont05_registry_service.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/ont05_registry_service.py)
- main · [frontend/src/pages/object-workbench/ObjectActionsPanel.tsx](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/frontend/src/pages/object-workbench/ObjectActionsPanel.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'feature_rule_registry|ont05_registry_service|ont05_dry_run_service|ObjectActionsPanel|rule_01|RULE-01' | head -100
```

### V1.5 原计划约束

**复用与依赖**　复用现有特征规则、规则缓存、ONT-05 注册函数与试算能力。依赖 INT-02 草稿和 INT-01 指标。规则只输出判定和原因，不能通过表达式执行外部操作。

**建设顺序**　定义字段、类型、条件组合、优先级、有效期与空值语义。支持决策表、重复与冲突检查、历史回放和版本差异。审批后发布，按版本失效缓存，输出命中规则、输入来源、阈值和解释。先覆盖逾期、临界交期、收齐和缺日期。

**验收与交付**　同级冲突阻止发布，等于当天不判逾期，关闭行排除，缺日期标异常。历史试算无业务副作用。不同实例在版本切换后结果一致，回退恢复原结论。交付规则模板、边界测试及命中对账。采购指标只保留一份权威口径。

## 3. 分步实施清单

### RULE-01.T01　建立差异表

- [ ] 对照 现有特征规则、沙箱与缓存，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### RULE-01.T02　定义类型、运算符、空值及字段范围

- [ ] 定义类型、运算符、空值及字段范围。先固定“无权字段和脚本表达式”的输入与断言，再补缺口。
- [ ] 完成条件为编辑和直接提交均拒绝。记录实际测试节点、前后差异和受影响的旧入口。

### RULE-01.T03　把决策表转为现有安全条件模型

- [ ] 把决策表转为现有安全条件模型。先固定“今天到期、关闭、缺日期”的输入与断言，再补缺口。
- [ ] 完成条件为不逾期、排除、异常三类可区分。记录实际测试节点、前后差异和受影响的旧入口。

### RULE-01.T04　实现重复、同级冲突和区间重叠校验

- [ ] 实现重复、同级冲突和区间重叠校验。先固定“两条同优先级规则给出矛盾判断”的输入与断言，再补缺口。
- [ ] 完成条件为显示冲突行，阻止发布。记录实际测试节点、前后差异和受影响的旧入口。

### RULE-01.T05　试算历史快照并输出命中路径

- [ ] 试算历史快照并输出命中路径。先固定“改变草稿阈值重放旧题”的输入与断言，再补缺口。
- [ ] 完成条件为展示差异和来源，无业务写入。记录实际测试节点、前后差异和受影响的旧入口。

### RULE-01.T06　发布后按版本刷新缓存并复查旧实例

- [ ] 发布后按版本刷新缓存并复查旧实例。先固定“两实例一热一冷”的输入与断言，再补缺口。
- [ ] 完成条件为结果和版本一致，不能复用失效规则。记录实际测试节点、前后差异和受影响的旧入口。

### RULE-01.T07　跨模块联验

- [ ] 退回上一版本后查询原题。验证恢复原命中解释，未重建第二套逾期计算。提供可复查的输入、原始结果与证据路径。APP-01 取规则选择器，ONT-08 只交候选。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### RULE-01.T08　恢复和交付

- [ ] 撤销新规则激活，恢复前版并跨实例失效缓存。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| RULE-01.C01 | T02 | 无权字段和脚本表达式 | 编辑和直接提交均拒绝 | 待验证 |
| RULE-01.C02 | T03 | 今天到期、关闭、缺日期 | 不逾期、排除、异常三类可区分 | 待验证 |
| RULE-01.C03 | T04 | 两条同优先级规则给出矛盾判断 | 显示冲突行，阻止发布 | 待验证 |
| RULE-01.C04 | T05 | 改变草稿阈值重放旧题 | 展示差异和来源，无业务写入 | 待验证 |
| RULE-01.C05 | T06 | 两实例一热一冷 | 结果和版本一致，不能复用失效规则 | 待验证 |
| RULE-01.C06 | T07 | 退回上一版本后查询原题 | 恢复原命中解释，未重建第二套逾期计算 | 待验证 |
| RULE-01.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| RULE-01.C08 | T08 | 撤销新规则激活，恢复前版并跨实例失效缓存 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |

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

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。分支测试未合入先记待验，组合后补跑。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_v14_ont05_sandbox.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/integration/test_v14_ont05_sandbox.py)
- main · [backend/app/tests/unit/test_v14_ont05_policy.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/unit/test_v14_ont05_policy.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_ont05_sandbox.py app/tests/unit/test_v14_ont05_policy.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_rule_01*.py; do suites+=("$f"); done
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
  npm run test -- src/pages/__tests__/v15_rule_01.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_rule_01.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-rule-01/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　撤销新规则激活，恢复前版并跨实例失效缓存。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　APP-01 取规则选择器，ONT-08 只交候选。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
