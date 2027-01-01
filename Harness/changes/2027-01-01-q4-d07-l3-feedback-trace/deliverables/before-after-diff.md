# Q4-D07 · 整改前后差异

## 1　错答样本（隔离副本注入 → 恢复）

| 项 | 值 |
|---|---|
| 副本 | `qa_metadata_test_q4d07`（5433 只读克隆；业务源零写入） |
| 注入类型 | `isolated_dataset_mapping_error`（已标注；**不计入正式评分**） |
| 表/行 | `ai_application_dataset_row` / `procurement_demo_v1` / `A:PO02:10` |
| 注入前（真值口径） | `receipts = [{"qty": 60}]`（D3 已结清） |
| 注入后（错答） | `receipts = [{"qty": 10}]`（D3 净未交 50 ⇒ 被错误映射为逾期） |
| 错答事实 | `['A:PO01:10', 'A:PO02:10', 'A:PO04:10']` = 110 件（应 2 行 60 件） |
| 整改（唯一预期变化） | 恢复 `receipts = [{"qty": 60}]` |

## 2　复测（新会话重放）前后

| 项 | 原运行 | 重放运行 |
|---|---|---|
| runId | `043fc826-6569-4704-b11e-b14d292cb043` | `511d7936-6772-4e1c-914a-f4b68b62b51f` |
| executionId | `134bab30-a3c1-41a0-a7c5-bded1b5cce69` | `ded2adcc-88be-42a1-84f2-afb3b54ad9ea` |
| sessionId | `53e3f172-c450-43a5-b5f9-b570d8bfab12` | `e1cfff5e-e51b-4dc3-87ef-74a087952d48` |
| 答案事实 | ['A:PO01:10', 'A:PO02:10', 'A:PO04:10'] = 110 件 | ['A:PO01:10', 'A:PO04:10'] = 60 件 |
| 应用版本 | v1 | v1（manifestDigest 不变） |
| 原结果哈希保留 | `850d98027d7b49e3…` | 同左（未被覆盖） |
| 重放登记 | case #1（APPROVED） | 新案件 #2（OPEN，同 sampleKey） |
| 对比端点 | `classificationChanged=False`；`delta={"latencyMs": null, "totalTokens": 0, "modelCallCount": 0, "totalCost": "0"}` | 答案差异以事实对照为准 |

## 3　规则整改前后差异（第 8 行）

- 规则：`D07_FEEDBACK_FIX_RULE`；v1→v2 文案修订（结构差异 `unchangedRows`）；v2→v3 结构修订：
  `changedRows = ["overdue"]`
- 审批人 `d07-maint-rule`（≠ 创建人 `d07-ops`，四眼）；发布人 `d07-ops`；
  审批/发布时间见 `evidence/row_08_L3_04.json`（DB 持久化时间戳）。
- 版本差异端点：`GET /api/v1/business-rules/D07_FEEDBACK_FIX_RULE/diff?from_version=2&to_version=3` → 200（修复前 500，缺陷 D-Q4D07-02 已最小修复）。

## 4　复发（第 11 行）

- 问题 #3（`class:D07-Q-RECUR` / `DQ_SCORE_LOW` / `rules`）：
  关闭证据 `{"batchNo": "GOV-20270101-c93e1d", "ruleKey": "DQ_SCORE_LOW", "category": "DATA_QUALITY", "checkedAt": "2027-01-01T15:52:05+00:00", "objectKey": "class:D07-Q-RECUR", "versionKey": "rules"}` 后复发
  `REOPENED`（事件序列 `['DETECTED', 'ACKNOWLEDGED', 'RECHECK_CLOSED', 'REOPENED']`，同一 issueId，occurrence=5）。
