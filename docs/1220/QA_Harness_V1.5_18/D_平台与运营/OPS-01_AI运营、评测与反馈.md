# OPS-01｜AI 运营、评测与反馈 · P1

QA-System · V1.5 ｜ D 线 · 平台与运营 ｜ W7–10 ｜ 待执行  
编制日 2026-12-20 ｜ [主线快照 58b3d15c](https://github.com/sunql/QA/commit/58b3d15c2744fbc3330179ffb97a81af02d67098)

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 OPS-01，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 既有计量、题库与检索评测 |
| 立即开始 | 核用量、评测和看板现有指标 |
| 真实联调所需 | INT-03 结果与模型用量；反馈接 CHAT-01 |
| 交接方向 | A 持有评分器，D 提供运营与G5证据视图 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以下为起查入口，非强制改动清单。确认实际 HEAD、同主题 PR 和已有 Harness 证据。#269 采购整改、#270 应用管理在编制时尚未合并；若已合并则改用实际 merge SHA。仅分支路径不得假设已在主线，优先续原 PR 或核对替代提交。

- main · [backend/app/services/token_usage_service.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/token_usage_service.py)
- main · [backend/scripts/eval/p1_09_review.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/scripts/eval/p1_09_review.py)
- main · [frontend/src/pages/OpsDashboardPage.tsx](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/frontend/src/pages/OpsDashboardPage.tsx)
- main · [frontend/src/pages/RetrievalEvalPage.tsx](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/frontend/src/pages/RetrievalEvalPage.tsx)
- main · [frontend/src/pages/UsagePage.tsx](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/frontend/src/pages/UsagePage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'RetrievalEvalPage|UsagePage|OpsDashboardPage|token_usage_service|p1_09_review|ops_01|OPS-01' | head -100
```

### V1.5 原计划约束

**复用与依赖**　扩展 RetrievalEvalPage、UsagePage、OpsDashboardPage 及 P1-09 评分器。A 管题目和评分逻辑，D 管运营界面与权限。接 INT-03、CHAT-01 的反馈接口，历史样本导入不等新界面。

**建设顺序**　按应用、版本、模型和期间展示问答量、活跃用户、无答案、检索命中、SQL 成功率、响应时间、Token 及成本。统一分母、去重键和失败分类。将反馈关联执行号，支持问题归因、争议裁定、题目审批、版本对比、修复重放和关闭。运营视图默认脱敏。

**验收与交付**　抽取含重试、取消、拒绝、降级及多次模型调用的同一批记录，对账执行量和用量，实际调用不漏计、重放不重复入题。零分母显示无数据。未批准样本不进入正式评分，注入退化能关联到具体题目和版本。交付指标字典、权限矩阵及反馈闭环样例。

## 3. 分步实施清单

### OPS-01.T01　建立差异表

- [ ] 对照 既有计量、题库与检索评测，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### OPS-01.T02　定义请求、执行、尝试与模型调用粒度

- [ ] 定义请求、执行、尝试与模型调用粒度。先固定“同一次回答多次实际调用及一次取消”的输入与断言，再补缺口。
- [ ] 完成条件为问答量去重，真实Token逐次计量，取消独立统计。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-01.T03　按应用、模型和期间扩展指标及分母

- [ ] 按应用、模型和期间扩展指标及分母。先固定“空期间、拒绝、无答案、检索未命中”的输入与断言，再补缺口。
- [ ] 完成条件为零分母无数据，分类与明细可复算。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-01.T04　复核创建默认值和降级、重试对账

- [ ] 复核创建默认值和降级、重试对账。先固定“已有管理员值及新建模型对照”的输入与断言，再补缺口。
- [ ] 完成条件为既有值不被覆盖，新建遵循后端，实际成本一致。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-01.T05　关联反馈、问题归因和批准流程

- [ ] 关联反馈、问题归因和批准流程。先固定“同反馈重复提交，未审批时尝试正式回放”的输入与断言，再补缺口。
- [ ] 完成条件为不重复入题，未批样本不计正式得分。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-01.T06　展示同样本版本差异与整改重放

- [ ] 展示同样本版本差异与整改重放。先固定“注入错误口径并修复后重放”的输入与断言，再补缺口。
- [ ] 完成条件为首个失败保留，能追溯题、责任包和复测。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-01.T07　跨模块联验

- [ ] 受限运营账号打开跨组织明细。验证无未授权正文或聚合，导出沿用同等权限。提供可复查的输入、原始结果与证据路径。A 持有评分器，D 提供运营与G5证据视图。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### OPS-01.T08　恢复和交付

- [ ] 关新聚合和反馈入口，保留原调用明细与审批历史。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| OPS-01.C01 | T02 | 同一次回答多次实际调用及一次取消 | 问答量去重，真实Token逐次计量，取消独立统计 | 待验证 |
| OPS-01.C02 | T03 | 空期间、拒绝、无答案、检索未命中 | 零分母无数据，分类与明细可复算 | 待验证 |
| OPS-01.C03 | T04 | 已有管理员值及新建模型对照 | 既有值不被覆盖，新建遵循后端，实际成本一致 | 待验证 |
| OPS-01.C04 | T05 | 同反馈重复提交，未审批时尝试正式回放 | 不重复入题，未批样本不计正式得分 | 待验证 |
| OPS-01.C05 | T06 | 注入错误口径并修复后重放 | 首个失败保留，能追溯题、责任包和复测 | 待验证 |
| OPS-01.C06 | T07 | 受限运营账号打开跨组织明细 | 无未授权正文或聚合，导出沿用同等权限 | 待验证 |
| OPS-01.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| OPS-01.C08 | T08 | 关新聚合和反馈入口，保留原调用明细与审批历史 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |

**关口对照**　仅交付本包责任范围内的证据，总控统一判定。

| 关口 | 牵头与必须提交的证据 | 通过条件 |
|---|---|---|
| G3 核心架构 | A 汇总，B 验三库，D 验工具与网关 | 300 道已确认样本回放，三库、编排、模型计量、工具停用和恢复有证据；错误口径、过时引用和越权退化均能阻断。未确定阈值先由负责人确认 |
| G5 最终发布 | D 汇总，四线及业务签署 | 500 道题含至少 100 道融合题，完成退化裁决、最终版本回退与恢复演练。G3 样本可在同一名册扩容，报告实际唯一题数，不能把重复执行算新增题 |

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。分支测试未合入先记待验，组合后补跑。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_v14_d04_model_defaults.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/integration/test_v14_d04_model_defaults.py)
- main · [backend/app/tests/unit/test_v14_a04_recompute.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/unit/test_v14_a04_recompute.py)
- main · [backend/app/tests/unit/test_v14_d04_usage_gap.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/unit/test_v14_d04_usage_gap.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_d04_model_defaults.py app/tests/unit/test_v14_a04_recompute.py app/tests/unit/test_v14_d04_usage_gap.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_ops_01*.py; do suites+=("$f"); done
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
  npm run test -- src/pages/__tests__/v15_ops_01.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_ops_01.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-ops-01/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　关新聚合和反馈入口，保留原调用明细与审批历史。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　A 持有评分器，D 提供运营与G5证据视图。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
