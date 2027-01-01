# Q4-D07 → Q4-D08 交接 ｜ L3 反馈、复测与问题双向追踪（14 行）

**状态**：DONE_WITH_CONCERNS ｜ **分支** `feat/q4-d07-l3-feedback-trace` ｜ **环境** 隔离 5434 `qa_metadata_test_q4d07`（5433 只读克隆，共享 5433 零写入）
**结果**：14 行 = **通过 11 / 失败 3 / 待验 0 / BLOCKED 0**

| 行 | 条款 | 结果 | 关键标识 / 证据 |
|---|---|---|---|
| 1 | L3.01 隔离样本可复现错答（副本注入已标注） | 通过 | runId=043fc826-6569-4704-b11e-b14d292cb043; executionId=134bab30-a3c1-41a0-a7c5-bded1b5cce69; rowKey=A:PO02:10; versionNo=1; rule=PROCUREMENT_LINE_JUDGEMENT@1 ｜ `evidence/row_01_L3_01.json` ｜ — |
| 2 | L3.01 普通用户负反馈重复提交幂等 | 通过 | feedbackId=1; caseId=1; executionId=134bab30-a3c1-41a0-a7c5-bded1b5cce69 ｜ `evidence/row_02_L3_01.json` ｜ O-Q4D07-01（反馈执行归属未校验，观察） |
| 3 | L3.02 trace→/data-quality 原对象/版本/规则 | 失败 | caseId=1; executionId=134bab30-a3c1-41a0-a7c5-bded1b5cce69; runId=043fc826-6569-4704-b11e-b14d292cb043; linkedIssues=0 ｜ `evidence/row_03_L3_02.json` ｜ D-Q4D07-01（无 answer:<executionId> 问题生产者） |
| 4 | L3.02 同对象异版本 POSSIBLE / 人工确认可核才写 | 失败 | caseId=1; orphanIssueId=n/a ｜ `evidence/row_04_L3_02.json` ｜ D-Q4D07-01 |
| 5 | L3.02 缺失/越权拒绝（403/404/空集/无泄露） | 通过 | nonAdminTrace=403; missingCase=404; crossDeptEmpty=true; userAVisible=14 ｜ `evidence/row_05_L3_02.json` ｜ — |
| 6 | L3.03 /status 依赖不可用 + 恢复后扫描七类正反/去重 | 通过 | batches=GOV-20270101-23cd9c/GOV-20270101-dae3d6/GOV-20270101-d990eb/GOV-20270101-b56c84; issues=443 ｜ `evidence/row_06_L3_03.json` ｜ 依赖为进程内隔离故障注入（已标注） |
| 7 | L3.03 指派四类维护者并落库显示 | 通过 | data->d07-maint-data#issue1; rule->d07-maint-rule#issue3; ontology->d07-maint-ontology#issue241; knowledge->d07-maint-knowledge#issue443 ｜ `evidence/row_07_L3_03.json` ｜ — |
| 8 | L3.04 责任人修订并审批发布 + 整改前后差异 | 通过 | rule=D07_FEEDBACK_FIX_RULE v1..v3; approver=d07-maint-rule; publisher=d07-ops ｜ `evidence/row_08_L3_04.json; evidence/defect_d_q4d07_02_diff_500.json` ｜ D-Q4D07-02（已最小修复 + 回归测试） |
| 9 | L3.04 问题页复检 + 真实新会话重放 | 通过 | retestIssue=246; newRunId=511d7936-6772-4e1c-914a-f4b68b62b51f; newExecutionId=ded2adcc-88be-42a1-84f2-afb3b54ad9ea; replayCaseId=2 ｜ `evidence/row_09_L3_04.json` ｜ A5 正式 112 键回放（A05 线）另列待验 |
| 10 | L3.05 反馈页↔问题页↔原运行双向导航与审计 | 失败 | caseId=1; replayCaseId=2; componentTests=57 passed ｜ `evidence/row_10_L3_05.json; logs/vitest_feedback_quality.log` ｜ D-Q4D07-01；真实浏览器待验 |
| 11 | L3.05 复发 REOPENED 保留历史 + 运行次数/独立计量 | 通过 | issueId=3; occurrence=5; runs 5→5 ｜ `evidence/row_11_L3_05.json` ｜ — |
| 12 | L3.06 无权组织/撤权账号：计数、摘要、下载、重放拒绝 | 通过 | orgB visible=2; revokedAfter=401 (all 7 endpoints); exportLeak=false ｜ `evidence/row_12_L3_06.json; logs/vitest_feedback_quality.log` ｜ 真实浏览器切换组织/撤权全链路待验 |
| 13 | L3.06 未知依赖与无主历史（J07/J08 保守隔离） | 通过 | ownerlessIssueId=444; unknownProbes=['backup', 'service_version'] ｜ `evidence/row_13_L3_06.json` ｜ J07/J08 签署/裁定待验（不代签） |
| 14 | L3.06 整改前后差异、拒绝样本与未决项提交 | 通过 | deliverables/{before-after-diff.md,rejection-samples.csv,pending-items.md,defects-d07.md} ｜ `evidence/row_14_L3_06.json` ｜ 外部/恢复窗口/业务签认/G1–G5 单列待验 |

## 缺陷与阻断（对 D08 的结论影响）

1. **D-Q4D07-01（高，未修，已复现登记）**：`answer:<executionId>` 质量问题无生产产生链路 ⇒
   L3.02（行 3/4）与 L3.05（行 10）在“真实机制、不得手工修台账”前提下失败。
   **责任**：B4（GOV-01 规则/扫描）+ D3（OPS-01 反馈桥接）。需新增规则/检查器并处理
   复检关闭口径（现有 `ANSWER_EVIDENCE_MISSING` 类检查只扫 Wiki 结论，会误关 answer 问题）。
2. **D-Q4D07-02（中，已最小修复 + 回归测试）**：规则版本 diff 端点 500 → 200；改动
   `backend/app/api/v1/business_rules.py`（1 处参数名 + 文件级 B008 noqa）与
   `backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`（+1 回归测试）。
3. **O-Q4D07-01（低-中，观察）**：answer-feedback 未校验执行号归属/存在性。
4. **J07/J08 未签**：保守隔离行为已验（未知不记零、无主仅 admin、不自动认领/扩权），
   **不认定已解决**；外部告警、恢复窗口、业务签认、真实浏览器、A5 正式 112 键回放、
   生产规模负载均**单列待验**（见 `deliverables/pending-items.md`），不混入通过数、不代签 G1–G5。

## 交付物

- 14 行实测表：`deliverables/l3-14-rows-actual-table.csv`
- 回链图：`deliverables/feedback-trace-graph.md`
- 安全回归：`deliverables/security-regression.md` + `.json`
- 整改前后差异：`deliverables/before-after-diff.md`
- 拒绝样本：`deliverables/rejection-samples.csv`
- 未决项：`deliverables/pending-items.md`
- 缺陷：`deliverables/defects-d07.md`
- 六件套：`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`
- 证据与日志：`evidence/`（逐行 JSON + 缺陷复现）、`logs/`（请求日志 + 运行日志 + vitest + pytest）
- 工具：`tools/`（可复核脚本）
