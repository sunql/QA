# GOV-01｜数据、本体与知识质量联查 · P1

QA-System · V1.5.1 ｜ B_数据与语义 ｜ 第 3 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 GOV-01，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 已有质量页及报告 |
| 立即开始 | 补跨数据、关系、知识的问题定位和修订复验 |
| 真实联调所需 | INT-02 关联快照、B 指标、D 健康与 A 证据样例 |
| 交接方向 | OPS-01 链接整改，OPS-02 提供运行状态 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/DataQualityPage.tsx) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/data_quality_rule_llm_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/data_quality_rule_llm_service.py)
- main · [backend/app/services/knowledge/relation_inventory.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/knowledge/relation_inventory.py)
- main · [backend/app/services/knowledge/relation_reconcile.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/knowledge/relation_reconcile.py)
- main · [backend/app/services/object_knowledge_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/object_knowledge_service.py)
- main · [frontend/src/pages/DataQualityPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/DataQualityPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'DataQualityPage|data_quality_rule_llm_service|relation_inventory|relation_reconcile|object_knowledge_service|gov_01|GOV-01' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　扩展 DataQualityPage、现有报告及 Wiki 覆盖检查。B 持有质量规则和问题记录，C 提供知识与关系快照，D 提供运行状态，A 提供答案问题链接。

**建设顺序**　用统一对象标识串联数据空值与重复、资产责任缺失、本体孤立和失效映射、文档过期或解析失败、向量版本错位、指标依赖失效及回答证据缺失。按对象、规则、版本去重。支持责任人、批次、整改、复检及趋势。仅保存必要标识，不复制受限原文。

**验收与交付**　每类至少植入一正一反样例，重复扫描不重复派发，修复后复检关闭，问题复发可追溯。失权用户不能通过计数反推隐藏对象。检查未运行与零问题分开显示。交付规则清单、问题对账和复检报告。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。

### GOV-01.Δ　首项差异验证

- [ ] 把质量问题定位到对象、知识版本及证据，固定去重键和复验入口。
- [ ] 同一异常连续扫描两次，修订后再扫。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### GOV-01.T01　建立差异表

- [ ] 对照 现有质量报告与 Wiki 检查，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### GOV-01.T02　统一检查器结果键和来源定位

- [ ] 统一检查器结果键和来源定位。先固定“同一对象同规则同版本扫描两次”的输入与断言，再补缺口。
- [ ] 完成条件为只出现一个未解决问题。记录实际测试节点、前后差异和受影响的旧入口。

### GOV-01.T03　增加资产、本体及映射缺口适配

- [ ] 增加资产、本体及映射缺口适配。先固定“无责任人、孤立对象、失效字段”的输入与断言，再补缺口。
- [ ] 完成条件为按类展示并跳回有权维护页。记录实际测试节点、前后差异和受影响的旧入口。

### GOV-01.T04　核对文档、索引和指标依赖

- [ ] 核对文档、索引和指标依赖。先固定“版本过期、向量缺失、扫描服务超时”的输入与断言，再补缺口。
- [ ] 完成条件为问题与未知状态分开，超时不记零。记录实际测试节点、前后差异和受影响的旧入口。

### GOV-01.T05　关联回答缺证据和责任人

- [ ] 关联回答缺证据和责任人。先固定“撤权身份查看质量统计”的输入与断言，再补缺口。
- [ ] 完成条件为不泄露隐藏对象、正文及聚合。记录实际测试节点、前后差异和受影响的旧入口。

### GOV-01.T06　复用问题状态和复检机制

- [ ] 复用问题状态和复检机制。先固定“修复、复检、再次出现”的输入与断言，再补缺口。
- [ ] 完成条件为关闭有证明，复发保留前序历史。记录实际测试节点、前后差异和受影响的旧入口。

### GOV-01.T07　跨模块联验

- [ ] 七类各放正常与异常样本。验证交付至少14条预期/实际对照，无重复派发。提供可复查的输入、原始结果与证据路径。OPS-01 链接整改，OPS-02 提供运行状态。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### GOV-01.T08　恢复和交付

- [ ] 暂停新增扫描，保留历史和原报告，不批量改业务数据。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| GOV-01.C01 | T02 | 同一对象同规则同版本扫描两次 | 只出现一个未解决问题 | 待验证 |
| GOV-01.C02 | T03 | 无责任人、孤立对象、失效字段 | 按类展示并跳回有权维护页 | 待验证 |
| GOV-01.C03 | T04 | 版本过期、向量缺失、扫描服务超时 | 问题与未知状态分开，超时不记零 | 待验证 |
| GOV-01.C04 | T05 | 撤权身份查看质量统计 | 不泄露隐藏对象、正文及聚合 | 待验证 |
| GOV-01.C05 | T06 | 修复、复检、再次出现 | 关闭有证明，复发保留前序历史 | 待验证 |
| GOV-01.C06 | T07 | 七类各放正常与异常样本 | 交付至少14条预期/实际对照，无重复派发 | 待验证 |
| GOV-01.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| GOV-01.C08 | T08 | 暂停新增扫描，保留历史和原报告，不批量改业务数据 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| GOV-01.C09 | Δ | 同一异常连续扫描两次，修订后再扫 | 问题不重复创建，复验保留旧证据和新版本 | 待验证 |

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_v14_p105_graph_reconcile.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p105_graph_reconcile.py)
- main · [backend/app/tests/unit/test_v14_p105_relation_fusion.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p105_relation_fusion.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_p105_graph_reconcile.py app/tests/unit/test_v14_p105_relation_fusion.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_gov_01*.py; do suites+=("$f"); done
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
  npm run test -- src/pages/__tests__/v15_gov_01.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_gov_01.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-gov-01/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　暂停新增扫描，保留历史和原报告，不批量改业务数据。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　OPS-01 链接整改，OPS-02 提供运行状态。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
