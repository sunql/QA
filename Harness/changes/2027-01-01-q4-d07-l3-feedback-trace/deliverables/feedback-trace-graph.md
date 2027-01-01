# Q4-D07 · 反馈 / 问题 / 原运行 回链图（真实 ID）

> 环境：隔离库 `localhost:5434/qa_metadata_test_q4d07`（5433 只读克隆；写入仅 5434）；共享 5433 零写入。
> 协议：`ops01-feedback-trace/v1` + `gov01-quality-link/v1`。

```mermaid
flowchart LR
  F1["answer_feedback #1<br/>actor=d07-user-a<br/>rating=down"] --> C1["ops_feedback_case #1<br/>state=APPROVED<br/>sampleKey=134bab30-a3c1-41a0-a7c5-bded1b5cce69"]
  F2["answer_feedback #2<br/>(重复提交)"] -. "不重复建案" .-> C1
  C1 -- "identifiers.feedbackId=1<br/>executionId=134bab30-a3c1-41a0-a7c5-bded1b5cce69<br/>runId=043fc826-6569-4704-b11e-b14d292cb043<br/>sessionId=53e3f172-c450-43a5-b5f9-b570d8bfab12" --> R1["ai_application_run<br/>app=procurement-readonly@v1<br/>rule=PROCUREMENT_LINE_JUDGEMENT@1<br/>错答：A:PO01:10 + A:PO02:10 + A:PO04:10 = 110"]
  C1 -- "trace.navigation.backLink<br/>/data-quality?tab=governanceQuality&objectKey=answer:134bab30-a3c1-41a0-a7c5-bded1b5cce69&versionKey=exec:134bab30-a3c1-41a0-a7c5-bded1b5cce69&executionId=134bab30-a3c1-41a0-a7c5-bded1b5cce69&caseId=1" --> Q["gov_quality_issue<br/>object_key = answer:134bab30-a3c1-41a0-a7c5-bded1b5cce69"]
  Q -. "❌ D-Q4D07-01：无生产产生链路<br/>linkedIssues=[] / /data-quality 空集" .-> C1
  C1 -- "replay 登记（新案件，同 sampleKey）" --> C2["ops_feedback_case #2<br/>state=OPEN<br/>replayOfCaseId=1"]
  C2 --> R2["ai_application_run (新会话)<br/>runId=511d7936-6772-4e1c-914a-f4b68b62b51f<br/>executionId=ded2adcc-88be-42a1-84f2-afb3b54ad9ea<br/>正确：A:PO01:10 + A:PO04:10 = 60"]
  SCAN["POST /governance/quality/scan（真实扫描）"] --> QSCAN["gov_quality_issue（真实）<br/>例：issue #246 class:D07-RETEST-CLASS OWNER_MISSING v1<br/>→ 复检 STILL_HIT 保持 IN_PROGRESS → 修复后 NOT_HIT CLOSED"]
  QSCAN -- "issueBackLink / 详情 backLink（objectKey/versionKey/issueId）" --> Q
  QSCAN -- "admin：feedbackLinks（按显式执行号匹配；扫描问题无显式执行号 ⇒ 空）" --> C1
  QSCAN -- "owner-based ACL（owner NULL 仅 admin；跨部门 404/空集）" --> SEC["安全面（J07/J08 保守隔离）"]
```

## 真实 ID 对照

| 环节 | 标识 | 值 |
|---|---|---|
| 原反馈 | feedbackId | 1（重复提交第 2 条 id=2，只建 1 案） |
| 案件 | caseId | 1（state=APPROVED） |
| 原执行 | executionId | `134bab30-a3c1-41a0-a7c5-bded1b5cce69` |
| 原运行 | runId | `043fc826-6569-4704-b11e-b14d292cb043` |
| 原会话 | sessionId | `53e3f172-c450-43a5-b5f9-b570d8bfab12` |
| 原题 / 真值 | question / truth | `哪些订单逾期？` / A 2 行 60 件（`A:PO01:10`、`A:PO04:10`） |
| 错答（注入副本） | facts | 3 行 110 件（多 `A:PO02:10`；注入差异见 `before-after-diff.md`） |
| 回链参数 | backLink.path | `/data-quality?tab=governanceQuality&objectKey=answer%3A134bab30-a3c1-41a0-a7c5-bded1b5cce69&versionKey=exec%3A134bab30-a3c1-41a0-a7c5-bded1b5cce69&executionId=134bab30-a3c1-41a0-a7c5-bded1b5cce69&caseId=1` |
| 重放案件 | replayCaseId | 2（replayOfCaseId=1） |
| 重放执行 / 运行 | executionId / runId | `ded2adcc-88be-42a1-84f2-afb3b54ad9ea` / `511d7936-6772-4e1c-914a-f4b68b62b51f` |
| 重放答案 | facts | 2 行 60 件（同题/同口径/同快照 `ont06-policy-v1`） |
| 复检问题 | issueId | 246（`class:D07-RETEST-CLASS`，`STILL_HIT`→`NOT_HIT`，CLOSED） |
| 复发问题 | issueId | 3（`DQ_SCORE_LOW`，REOPENED 保留 RECHECK_CLOSED 历史） |
| 无主问题 | issueId | 444（owner=NULL，仅 admin 可见） |
| 维护规则 | rule | `D07_FEEDBACK_FIX_RULE` v1/v2/v3（approvedBy=d07-maint-rule，publishedBy=d07-ops） |

> **断裂点（D-Q4D07-01）**：`case → feedback → execution → run` 真实可追；
> `execution → issue`（`answer:<executionId>`）**无任何生产链路产生**（扫描规则只产
> Wiki 结论 `answer:<pageId>#<claimId>`；现有集成测试用直插夹具 `_answerIssue` 绕过）。
> 本包未用假 ID / 手工修台账冒充；如实登记缺陷并保留失败行。
