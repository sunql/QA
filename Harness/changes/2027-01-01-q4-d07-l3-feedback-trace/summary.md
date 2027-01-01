# Q4-D07 · summary ｜ L3 反馈、复测与问题双向追踪

**状态**：**DONE_WITH_CONCERNS**
**任务**：Q4-D07（第四批 V1.3 ｜ D 线 ｜ W5 ｜ 授权实测 ｜ 来源 D05、L3）
**分支**：`feat/q4-d07-l3-feedback-trace` ｜ **基点**：`e3047a57`（= main）｜ **日期**：2027-01-01
**环境**：隔离库 `localhost:5434/qa_metadata_test_q4d07`（5433 只读克隆）+ 完整 ASGI API 链路 + 真实 DB 身份 + 前端组件测试；**共享 5433 零写入**
**上游**：D06（第 23 行脱敏标识）、A05（110 条真实失败样本）、D05（生效规则/语义/版本）、R17/R18 L3 台账
**下游**：Q4-D08（汇总）

---

## 1　一句话结论

L3 14 行逐行实测：**通过 11 / 失败 3（第 3、4、10 行，同一缺陷 D-Q4D07-01）/ 待验 0 / BLOCKED 0**；
真实链路 `case → feedback → execution → run` 与重复提交幂等（2 条重复反馈 → 1 案）、真实新会话重放（新 runId/executionId、真值 2 行 60、原答案不覆盖、复检 NOT_HIT 关单）、
复发 REOPENED 保留历史、七类扫描正反对照/去重、四类维护者指派、规则四眼审批发布与差异、越权/撤权/无主/未知拒绝全部实测通过；
**发现 2 个产品缺陷（D-Q4D07-02 已最小修复 + 回归；D-Q4D07-01 高、复现登记未修）与 2 个观察（O-Q4D07-01/02）**；
J07/J08 未签仅验证保守隔离、**不认定已解决**；外部告警/恢复窗口/业务签认/真实浏览器/A5 正式 112 键回放单列待验，不混入通过数、不代签 G1–G5。

## 2　逐行结果

见 `deliverables/l3-14-rows-actual-table.csv`（14 行）与 `verification.md` §1。

- **通过（11 行）**：1、2、5、6、7、8、9、11、12、13、14。
- **失败（3 行）**：3、4、10 —— 均因 **D-Q4D07-01**（`answer:<executionId>` 质量问题无生产产生链路；`case→issue` 断裂），非本包执行失败或造假；其余断言均通过并保留现场。

## 3　关键数字

| 项 | 读数 |
|---|---|
| 反馈幂等 | 重复提交 2 条 `answer_feedback` → 1 个 `ops_feedback_case`（caseId=1，feedbackId=1，executionId=`134bab30-…`，runId=`043fc826-…`） |
| 错答样本 | 隔离副本注入 `A:PO02:10` receipts 60→10 ⇒ 错答 3 行 110 件（真值 2 行 60）；已标注、不计正式评分 |
| 真实重放 | 新会话 `executionId=ded2adcc-…`、`runId=511d7936-…`、`sessionId=e1cfff5e-…`；真值 2 行 60；原运行哈希不变；重放案件 case 2（replayOfCaseId=1）；重复重放 409 |
| 复检/关单 | 问题 #246：`STILL_HIT` 保持 IN_PROGRESS → 修复后 `NOT_HIT` CLOSED；仅在复检 + 业务真值均通过后关单 |
| 复发 | 问题 #3 同一 issueId `REOPENED`（occurrence=5），事件序列保留 `DETECTED→ACKNOWLEDGED→RECHECK_CLOSED→REOPENED`；重复反馈/读历史不增运行（5→5） |
| 扫描去重 | 4 批次（A/B/C/D）；443 条问题 / 443 唯一键；重复扫描 `created=0`；`ASSET_OWNER` 故障批次 `ERROR` 不关单、不记零 |
| 七类正反 | 10 条正反对照全部符合（数据空值/责任缺失/本体孤立与失效映射/文档过期与解析失败/向量版本/指标依赖/回答证据） |
| 维护规则 | `D07_FEEDBACK_FIX_RULE` v1/v2/v3（approvedBy=`d07-maint-rule`、publishedBy=`d07-ops`）；v2→v3 `changedRows=['overdue']`；无权 403 零写入 |
| 安全 | 25 条拒绝样例全符合；撤权后 7 类端点全 401 且无泄露；跨部门空集/404；无主仅 admin；unknown 探针不误报 normal |
| 测试 | 前端 `vitest` 3 文件 **57 passed**；后端 `pytest test_v15_rule_01_rule_lifecycle.py` **10 passed**；`ruff check` 通过；`git diff --check` 0 |
| 共享 5433 | 193 表逐表行数 before/after SHA-256 相同（零写入）；脱敏扫描 0 命中 |
| **J07/J08** | **未签/未裁定 ⇒ 保守隔离已验证，不认定已解决** |

## 4　缺陷 / 观察（详见 `deliverables/defects-d07.md`）

| # | 内容 | 级别 | 状态 | 责任 |
|---|---|---|---|---|
| D-Q4D07-01 | `answer:<executionId>` 质量问题无生产产生链路（扫描只产 wiki 结论 `answer:<pageId>#<claimId>`；无其它 producer）⇒ trace `linkedIssues=[]`、`/data-quality` 空集、问题详情 `sourceRun=None` | 高 | **复现 + 登记（未改产品）** | B4（GOV-01 规则/扫描）+ D3（OPS-01 桥接） |
| D-Q4D07-02 | `GET /business-rules/{code}/diff` 参数名 `to_version` 不匹配 ⇒ 500 | 中 | **复现 → 最小修复 → 复验 200 + 回归测试** | 本包修复；原 B2/RULE-01 |
| O-Q4D07-01 | `POST /answer-feedback` 不校验执行号归属/存在性（他人/不存在执行号均 201） | 低-中 | 观察登记（未改） | CHAT-01 / OPS-01 |
| O-Q4D07-02 | 应用运行运营分类恒 `DEGRADED`（静态数据集/未绑定统一查询） | 低 | 观察记录 | A1 / OPS-01 |

## 5　单列待验（不混入通过数、不代签）

- 外部告警真实外发/凭据；独立恢复窗口/生产故障演练（本包仅进程内隔离故障注入并已标注）；
- 业务签认与 **G1–G5**（不代签）；**J07/J08** 裁定/签署（保守隔离已验，未认定已解决）；
- 真实浏览器走查（双向导航/刷新后退深链/组织切换撤权）——本包为真实 API 链路 + jsdom 组件级 57 passed；
- A5 正式 112 键复测（本包为真实应用 API 同题/同口径/同快照重放，非 A5 正式评分轮）；生产规模扫描负载。
详见 `deliverables/pending-items.md`。

## 6　改动边界

- 新增 `Harness/changes/2027-01-01-q4-d07-l3-feedback-trace/`（六件套 + `tools/` + `evidence/` + `logs/` + `deliverables/` + `artifacts/`）；
- 产品最小修复：`backend/app/api/v1/business_rules.py`（1 处参数名 + B008 noqa）、`backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`（+C11 回归）；
- **未改**其它产品代码 / 迁移 / i18n / 题签 / 争议 / 真值登记；**未写共享 5433**；未写业务源；**未 push / 未开 PR / 未合并**。

## 7　交付物清单

| 文件 | 内容 |
|---|---|
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` | 六件套 |
| `deliverables/l3-14-rows-actual-table.csv` | **14 行实测表** |
| `deliverables/feedback-trace-graph.md` | **回链图**（真实 ID + 断裂点） |
| `deliverables/security-regression.md` + `.json` | **安全回归证据** |
| `deliverables/before-after-diff.md` | 整改前后差异（注入/重放/规则/复发） |
| `deliverables/rejection-samples.csv` | 25 条拒绝样本 |
| `deliverables/defects-d07.md` | 缺陷/观察登记 |
| `deliverables/pending-items.md` | 未决项/外部待验（单列） |
| `deliverables/handoff-d08-14rows.md` | **交 D08 的 14 行与结论** |
| `evidence/`（29 个 JSON） | 逐行读数、缺陷复现、脱敏与 5433 只读核验 |
| `logs/`（17 个日志） | 请求日志 + 各步骤日志 + vitest + pytest |
| `tools/`（17 个脚本） | 可复核实测/汇总脚本 |
| `artifacts/final-state.json` | 交付时状态快照 |
