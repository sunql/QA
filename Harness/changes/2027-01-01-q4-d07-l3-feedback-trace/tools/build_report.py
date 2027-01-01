"""Q4-D07 · 汇总：14 行实测表 / 回链图 / 安全回归 / 差异 / 拒绝样本 / 未决项 / 交 D08。"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

PKG = Path(__file__).resolve().parents[1]
EV = PKG / "evidence"
DEL = PKG / "deliverables"
ART = PKG / "artifacts"
TOOLS = PKG / "tools"
for d in (DEL, ART):
    d.mkdir(parents=True, exist_ok=True)


def load(name: str) -> dict[str, Any]:
    return json.loads((EV / name).read_text(encoding="utf-8"))


def write_ev(name: str, payload: Any) -> None:
    (EV / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def main() -> int:
    import subprocess

    chain = load("chain_identifiers.json")
    row1 = load("row_01_L3_01.json")
    row2 = load("row_02_L3_01.json")
    row3 = load("row_03_L3_02.json")
    row4 = load("row_04_L3_02.json")
    row5 = load("row_05_L3_02.json")
    row6 = load("row_06_L3_03.json")
    row7 = load("row_07_L3_03.json")
    row8 = load("row_08_L3_04.json")
    row9 = load("row_09_L3_04.json")
    row10 = load("row_10_L3_05.json")
    row11 = load("row_11_L3_05.json")
    row12 = load("row_12_L3_06.json")
    row13 = load("row_13_L3_06.json")
    obs = load("observation_o_q4d07_01.json")

    rows: list[dict[str, Any]] = [
        {
            "row": 1, "l3Id": "L3.01", "title": "隔离样本可复现错答（副本注入已标注）",
            "result": "通过",
            "conclusion": "真实应用查询链路产出可复现错答（3 行 110 vs 真值 2 行 60）；原题/真值/runId/executionId/行键/版本齐备；隔离副本注入已标注、不改业务源、不计正式评分",
            "keyIds": f"runId={row1['identifiers']['runId']}; executionId={row1['identifiers']['executionId']}; rowKey={row1['injection']['rowKey']}; versionNo={row1['identifiers']['versionNo']}; rule=PROCUREMENT_LINE_JUDGEMENT@1",
            "evidence": "evidence/row_01_L3_01.json",
            "pendingOrDefect": "—",
        },
        {
            "row": 2, "l3Id": "L3.01", "title": "普通用户负反馈重复提交幂等",
            "result": "通过",
            "conclusion": "重复提交 2 条反馈只建 1 案（caseId=1, feedbackId=1）；case 关联原执行号；非 admin 写 403；自报 actor 422；重复导入不再建案",
            "keyIds": f"feedbackId={row2['feedbackId']}; caseId={row2['caseId']}; executionId={row2['executionId']}",
            "evidence": "evidence/row_02_L3_01.json",
            "pendingOrDefect": "O-Q4D07-01（反馈执行归属未校验，观察）",
        },
        {
            "row": 3, "l3Id": "L3.02", "title": "trace→/data-quality 原对象/版本/规则",
            "result": "失败",
            "conclusion": "trace 标识 caseId→feedbackId→executionId→runId 与回链参数全通；但 /data-quality 无 answer:<executionId> 问题（linkedIssues=0）⇒ case→issue 环节断裂",
            "keyIds": f"caseId={row3['trace']['caseId']}; executionId={row3['trace']['identifiers']['executionId']}; runId={row3['trace']['identifiers']['runId']}; linkedIssues=0",
            "evidence": "evidence/row_03_L3_02.json",
            "pendingOrDefect": "D-Q4D07-01（无 answer:<executionId> 问题生产者）",
        },
        {
            "row": 4, "l3Id": "L3.02", "title": "同对象异版本 POSSIBLE / 人工确认可核才写",
            "result": "失败",
            "conclusion": "无 answer 问题对象 ⇒ 同对象异版本与 confirm-link 正向路径不可测；负例 403/404/422 + 证据/事件零写入通过",
            "keyIds": f"caseId={chain['caseId']}; orphanIssueId={row5['visibleControl'].get('issueId', 'n/a')}",
            "evidence": "evidence/row_04_L3_02.json",
            "pendingOrDefect": "D-Q4D07-01",
        },
        {
            "row": 5, "l3Id": "L3.02", "title": "缺失/越权拒绝（403/404/空集/无泄露）",
            "result": "通过",
            "conclusion": "非 admin trace 403；不存在案件 404；跨部门过滤空集 total=0；详情 404 无标题/版本/对象键/回链；同部门可见且回链精确",
            "keyIds": f"nonAdminTrace=403; missingCase=404; crossDeptEmpty=true; userAVisible={row5['visibleControl']['userA_visibleIssues']}",
            "evidence": "evidence/row_05_L3_02.json",
            "pendingOrDefect": "—",
        },
        {
            "row": 6, "l3Id": "L3.03", "title": "/status 依赖不可用 + 恢复后扫描七类正反/去重",
            "result": "通过",
            "conclusion": "依赖不可用显示 down/unknown 不记零；扫描 ERROR 类别不关单不记零；恢复后两次扫描七类 10 条正反对照通过；443 键唯一；重复扫描 created=0",
            "keyIds": f"batches={row6['scans']['A']['batchNo']}/{row6['scans']['B']['batchNo']}/{row6['scans']['C']['batchNo']}/{row6['scans']['D']['batchNo']}; issues={row6['dedupe']['totalIssues']}",
            "evidence": "evidence/row_06_L3_03.json",
            "pendingOrDefect": "依赖为进程内隔离故障注入（已标注）",
        },
        {
            "row": 7, "l3Id": "L3.03", "title": "指派四类维护者并落库显示",
            "result": "通过",
            "conclusion": "数据/规则/本体/知识四类维护者指派落库并在详情显示；非 admin 403 零写入；案件默认不归错数据（attribution=null），非法归因 422",
            "keyIds": "; ".join(f"{a['domain']}->{a['maintainer']}#issue{a['issueId']}" for a in row7["assignments"]),
            "evidence": "evidence/row_07_L3_03.json",
            "pendingOrDefect": "—",
        },
        {
            "row": 8, "l3Id": "L3.04", "title": "责任人修订并审批发布 + 整改前后差异",
            "result": "通过",
            "conclusion": "规则 D07_FEEDBACK_FIX_RULE v1/v2/v3 经四眼审批（d07-maint-rule）与发布（d07-ops），记录版本/审批人/发布时间；无权限 403 零写入；差异端点 500 缺陷已最小修复并复验（v2→v3 changedRows=[overdue]）",
            "keyIds": f"rule={row8['ruleCode']} v1..v3; approver=d07-maint-rule; publisher=d07-ops",
            "evidence": "evidence/row_08_L3_04.json; evidence/defect_d_q4d07_02_diff_500.json",
            "pendingOrDefect": "D-Q4D07-02（已最小修复 + 回归测试）",
        },
        {
            "row": 9, "l3Id": "L3.04", "title": "问题页复检 + 真实新会话重放",
            "result": "通过",
            "conclusion": "仍错保持开放（RESOLVED→IN_PROGRESS/STILL_HIT）；修复后真实新会话重放命中业务真值（2 行 60）；原运行哈希不变；复检 NOT_HIT 与真值双通过后才关单；新 runId/executionId/sessionId；重放案件独立",
            "keyIds": f"retestIssue={row9['retest']['issueId']}; newRunId={row9['replay']['new']['runId']}; newExecutionId={row9['replay']['new']['executionId']}; replayCaseId={row9['replay']['replayCaseId']}",
            "evidence": "evidence/row_09_L3_04.json",
            "pendingOrDefect": "A5 正式 112 键回放（A05 线）另列待验",
        },
        {
            "row": 10, "l3Id": "L3.05", "title": "反馈页↔问题页↔原运行双向导航与审计",
            "result": "失败",
            "conclusion": "反馈→质量页回链参数/深链/组件导航（57 tests）与审计流水通过；问题页→原运行不可达（无 answer 问题 ⇒ sourceRun=None、linkedIssues=[]）",
            "keyIds": f"caseId={chain['caseId']}; replayCaseId={row9['replay']['replayCaseId']}; componentTests=57 passed",
            "evidence": "evidence/row_10_L3_05.json; logs/vitest_feedback_quality.log",
            "pendingOrDefect": "D-Q4D07-01；真实浏览器待验",
        },
        {
            "row": 11, "l3Id": "L3.05", "title": "复发 REOPENED 保留历史 + 运行次数/独立计量",
            "result": "通过",
            "conclusion": "同类异常再引入 → 同一问题 REOPENED（保留 DETECTED/RECHECK_CLOSED 旧事件，occurrence=5）；重复反馈/读历史不增运行（5→5）；重放新 runId/executionId 独立计量",
            "keyIds": f"issueId={row11['recurrence']['issueId']}; occurrence={row11['recurrence']['occurrenceCount']}; runs {row11['noExtraRuns']['runCountBefore']}→{row11['noExtraRuns']['runCountAfter']}",
            "evidence": "evidence/row_11_L3_05.json",
            "pendingOrDefect": "—",
        },
        {
            "row": 12, "l3Id": "L3.06", "title": "无权组织/撤权账号：计数、摘要、下载、重放拒绝",
            "result": "通过",
            "conclusion": "orgB 仅见本部门（2）；跨部门 404/空集；trace/replay 403；导出不含他人执行；撤权后 issues/summary/detail/export/trace/replay/深链全 401 且无泄露；组件级撤权清理通过",
            "keyIds": f"orgB visible=2; revokedAfter=401 (all 7 endpoints); exportLeak=false",
            "evidence": "evidence/row_12_L3_06.json; logs/vitest_feedback_quality.log",
            "pendingOrDefect": "真实浏览器切换组织/撤权全链路待验",
        },
        {
            "row": 13, "l3Id": "L3.06", "title": "未知依赖与无主历史（J07/J08 保守隔离）",
            "result": "通过",
            "conclusion": "未知探针（backup/service_version）不误报正常、扫描 ERROR 不记零；无主问题（owner NULL, id=444）仅 admin 可见，非 admin 空集/404，不自动认领/派单；J07/J08 未签保持待验不认定已解决",
            "keyIds": f"ownerlessIssueId={row13['ownerlessHistory']['issueId']}; unknownProbes={row13['unknownDependency']['unknownProbes']}",
            "evidence": "evidence/row_13_L3_06.json",
            "pendingOrDefect": "J07/J08 签署/裁定待验（不代签）",
        },
        {
            "row": 14, "l3Id": "L3.06", "title": "整改前后差异、拒绝样本与未决项提交",
            "result": "通过",
            "conclusion": "已提交整改前后差异、拒绝样本、缺陷与未决项；外部告警/恢复窗口/业务签认单列待验不计通过数；不代签 G1–G5",
            "keyIds": "deliverables/{before-after-diff.md,rejection-samples.csv,pending-items.md,defects-d07.md}",
            "evidence": "evidence/row_14_L3_06.json",
            "pendingOrDefect": "外部/恢复窗口/业务签认/G1–G5 单列待验",
        },
    ]

    # 1) 14 行实测表 CSV
    csvPath = DEL / "l3-14-rows-actual-table.csv"
    with csvPath.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["row", "l3Id", "title", "result", "conclusion", "keyIds", "evidence", "pendingOrDefect"],
        )
        writer.writeheader()
        for r in rows:
            writer.writerow(r)

    # 2) 回链图
    graph = f"""# Q4-D07 · 反馈 / 问题 / 原运行 回链图（真实 ID）

> 环境：隔离库 `localhost:5434/qa_metadata_test_q4d07`（5433 只读克隆；写入仅 5434）；共享 5433 零写入。
> 协议：`ops01-feedback-trace/v1` + `gov01-quality-link/v1`。

```mermaid
flowchart LR
  F1["answer_feedback #1<br/>actor=d07-user-a<br/>rating=down"] --> C1["ops_feedback_case #1<br/>state=APPROVED<br/>sampleKey={chain['executionId']}"]
  F2["answer_feedback #2<br/>(重复提交)"] -. "不重复建案" .-> C1
  C1 -- "identifiers.feedbackId=1<br/>executionId={chain['executionId']}<br/>runId={chain['runId']}<br/>sessionId={chain['sessionId']}" --> R1["ai_application_run<br/>app=procurement-readonly@v1<br/>rule=PROCUREMENT_LINE_JUDGEMENT@1<br/>错答：A:PO01:10 + A:PO02:10 + A:PO04:10 = 110"]
  C1 -- "trace.navigation.backLink<br/>/data-quality?tab=governanceQuality&objectKey=answer:{chain['executionId']}&versionKey=exec:{chain['executionId']}&executionId={chain['executionId']}&caseId=1" --> Q["gov_quality_issue<br/>object_key = answer:{chain['executionId']}"]
  Q -. "❌ D-Q4D07-01：无生产产生链路<br/>linkedIssues=[] / /data-quality 空集" .-> C1
  C1 -- "replay 登记（新案件，同 sampleKey）" --> C2["ops_feedback_case #2<br/>state=OPEN<br/>replayOfCaseId=1"]
  C2 --> R2["ai_application_run (新会话)<br/>runId={row9['replay']['new']['runId']}<br/>executionId={row9['replay']['new']['executionId']}<br/>正确：A:PO01:10 + A:PO04:10 = 60"]
  SCAN["POST /governance/quality/scan（真实扫描）"] --> QSCAN["gov_quality_issue（真实）<br/>例：issue #246 class:D07-RETEST-CLASS OWNER_MISSING v1<br/>→ 复检 STILL_HIT 保持 IN_PROGRESS → 修复后 NOT_HIT CLOSED"]
  QSCAN -- "issueBackLink / 详情 backLink（objectKey/versionKey/issueId）" --> Q
  QSCAN -- "admin：feedbackLinks（按显式执行号匹配；扫描问题无显式执行号 ⇒ 空）" --> C1
  QSCAN -- "owner-based ACL（owner NULL 仅 admin；跨部门 404/空集）" --> SEC["安全面（J07/J08 保守隔离）"]
```

## 真实 ID 对照

| 环节 | 标识 | 值 |
|---|---|---|
| 原反馈 | feedbackId | {row2['feedbackId']}（重复提交第 2 条 id=2，只建 1 案） |
| 案件 | caseId | {row2['caseId']}（state=APPROVED） |
| 原执行 | executionId | `{chain['executionId']}` |
| 原运行 | runId | `{chain['runId']}` |
| 原会话 | sessionId | `{chain['sessionId']}` |
| 原题 / 真值 | question / truth | `{chain['question']}` / A 2 行 60 件（`A:PO01:10`、`A:PO04:10`） |
| 错答（注入副本） | facts | 3 行 110 件（多 `A:PO02:10`；注入差异见 `before-after-diff.md`） |
| 回链参数 | backLink.path | `{row3['trace']['backLink']['path']}` |
| 重放案件 | replayCaseId | {row9['replay']['replayCaseId']}（replayOfCaseId=1） |
| 重放执行 / 运行 | executionId / runId | `{row9['replay']['new']['executionId']}` / `{row9['replay']['new']['runId']}` |
| 重放答案 | facts | 2 行 60 件（同题/同口径/同快照 `ont06-policy-v1`） |
| 复检问题 | issueId | {row9['retest']['issueId']}（`class:D07-RETEST-CLASS`，`STILL_HIT`→`NOT_HIT`，CLOSED） |
| 复发问题 | issueId | {row11['recurrence']['issueId']}（`DQ_SCORE_LOW`，REOPENED 保留 RECHECK_CLOSED 历史） |
| 无主问题 | issueId | {row13['ownerlessHistory']['issueId']}（owner=NULL，仅 admin 可见） |
| 维护规则 | rule | `{row8['ruleCode']}` v1/v2/v3（approvedBy=d07-maint-rule，publishedBy=d07-ops） |

> **断裂点（D-Q4D07-01）**：`case → feedback → execution → run` 真实可追；
> `execution → issue`（`answer:<executionId>`）**无任何生产链路产生**（扫描规则只产
> Wiki 结论 `answer:<pageId>#<claimId>`；现有集成测试用直插夹具 `_answerIssue` 绕过）。
> 本包未用假 ID / 手工修台账冒充；如实登记缺陷并保留失败行。
"""
    (DEL / "feedback-trace-graph.md").write_text(graph, encoding="utf-8")

    # 3) 安全回归
    sec = {
        "rows": [5, 12, 13],
        "crossOrg": row12["unauthorizedOrgB"],
        "revoked": row12["revokedAccount"],
        "ownerless": row13["ownerlessHistory"],
        "traceAndDetailRejections": row5["negativeSamples"],
        "j07j08": row13["j07j08"],
        "componentRevocationCleanup": "57 passed（GovernanceQualityPanel: 撤权 403 清旧证据 / 详情 403 不泄露；v15_ops_01: 追溯 403 清旧链接、导出取件 403 收起入口）",
        "conclusion": "无泄漏、无越权；J07/J08 未签不认定已解决（保守隔离）",
    }
    (DEL / "security-regression-evidence.json").write_text(
        json.dumps(sec, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DEL / "security-regression.md").write_text(
        "# Q4-D07 · 安全回归（J07/J08 保守隔离）\n\n"
        f"- 跨部门（org B）：可见 {row12['unauthorizedOrgB']['visibleIssues']} 条（仅本部门）；"
        "跨部门详情 404 无标题/版本/对象键/回链；trace/replay 403；导出不含他人执行。\n"
        "- 撤权账号（真实 Bearer 会话吊销）：撤权前 200 → 撤权后 issues/summary/detail/export/trace/replay/深链 **全部 401**，响应无标题/版本/对象键/回链。\n"
        f"- 无主历史（owner=NULL，issue #{row13['ownerlessHistory']['issueId']}）：仅 admin 可见；"
        "user-a/user-b/user-none 列表空集 + 详情 404；不自动认领、不自动派单；非 admin 认领 403。\n"
        "- 未知依赖：ops-health `unknown` 探针不显示 normal；质量扫描 `ERROR` 类别不关单、不记零。\n"
        "- J07/J08：仓库无新裁定/签认 ⇒ **待验（保守隔离）**，不认定已解决、不代签。\n"
        "- 组件级：`logs/vitest_feedback_quality.log`（57 passed，含撤权 403 清理与导出取件 403）。\n",
        encoding="utf-8",
    )

    # 4) 整改前后差异
    diffMd = f"""# Q4-D07 · 整改前后差异

## 1　错答样本（隔离副本注入 → 恢复）

| 项 | 值 |
|---|---|
| 副本 | `qa_metadata_test_q4d07`（5433 只读克隆；业务源零写入） |
| 注入类型 | `isolated_dataset_mapping_error`（已标注；**不计入正式评分**） |
| 表/行 | `ai_application_dataset_row` / `procurement_demo_v1` / `A:PO02:10` |
| 注入前（真值口径） | `receipts = {json.dumps(row1['injection']['diff']['before']['receipts'], ensure_ascii=False)}`（D3 已结清） |
| 注入后（错答） | `receipts = {json.dumps(row1['injection']['diff']['after']['receipts'], ensure_ascii=False)}`（D3 净未交 50 ⇒ 被错误映射为逾期） |
| 错答事实 | `{row1['wrongAnswer']['rowKeys']}` = {row1['wrongAnswer']['qty']} 件（应 2 行 60 件） |
| 整改（唯一预期变化） | 恢复 `receipts = {json.dumps(row9['replay']['uniqueExpectedChange']['after'], ensure_ascii=False)}` |

## 2　复测（新会话重放）前后

| 项 | 原运行 | 重放运行 |
|---|---|---|
| runId | `{row9['replay']['original']['runId']}` | `{row9['replay']['new']['runId']}` |
| executionId | `{row9['replay']['original']['executionId']}` | `{row9['replay']['new']['executionId']}` |
| sessionId | `{row9['replay']['original']['sessionId']}` | `{row9['replay']['new']['sessionId']}` |
| 答案事实 | {row9['replay']['original']['factRowKeys']} = {row9['replay']['original']['factQty']} 件 | {row9['replay']['new']['factRowKeys']} = {row9['replay']['new']['factQty']} 件 |
| 应用版本 | v{row9['replay']['original'].get('versionNo', 1)} | v{row9['replay']['new']['versionNo']}（manifestDigest 不变） |
| 原结果哈希保留 | `{row9['replay']['originalNotOverwritten']['resultHashBefore'][:16]}…` | 同左（未被覆盖） |
| 重放登记 | case #{chain['caseId']}（APPROVED） | 新案件 #{row9['replay']['replayCaseId']}（OPEN，同 sampleKey） |
| 对比端点 | `classificationChanged={row9['replay']['comparison']['classificationChanged']}`；`delta={json.dumps(row9['replay']['comparison']['delta'], ensure_ascii=False)}` | 答案差异以事实对照为准 |

## 3　规则整改前后差异（第 8 行）

- 规则：`{row8['ruleCode']}`；v1→v2 文案修订（结构差异 `unchangedRows`）；v2→v3 结构修订：
  `changedRows = {json.dumps(row8.get('structuralDiff', {}).get('table', {}).get('changedRows', []), ensure_ascii=False)}`
- 审批人 `d07-maint-rule`（≠ 创建人 `d07-ops`，四眼）；发布人 `d07-ops`；
  审批/发布时间见 `evidence/row_08_L3_04.json`（DB 持久化时间戳）。
- 版本差异端点：`GET /api/v1/business-rules/{row8['ruleCode']}/diff?from_version=2&to_version=3` → 200（修复前 500，缺陷 D-Q4D07-02 已最小修复）。

## 4　复发（第 11 行）

- 问题 #{row11['recurrence']['issueId']}（`class:D07-Q-RECUR` / `DQ_SCORE_LOW` / `rules`）：
  关闭证据 `{json.dumps(row11['recurrence']['firstCloseEvidence'], ensure_ascii=False)}` 后复发
  `REOPENED`（事件序列 `{row11['recurrence']['events']}`，同一 issueId，occurrence={row11['recurrence']['occurrenceCount']}）。
"""
    (DEL / "before-after-diff.md").write_text(diffMd, encoding="utf-8")

    # 5) 拒绝样本 CSV
    rejections = [
        ("row2", "POST /api/v1/answer-feedback 携带 actor=admin", "d07-user-a", "422 extra forbid", "422", "通过"),
        ("row2", "POST /api/v1/ops-feedback/ingest", "d07-user-a(非 admin)", "403", "403", "通过"),
        ("row2", "GET /api/v1/ops-feedback/cases/1", "d07-user-a", "403", "403", "通过"),
        ("row2", "POST /api/v1/ops-feedback/cases/1/attribution", "d07-user-a", "403", "403", "通过"),
        ("row4", "POST /governance/quality/issues/{id}/confirm-link?caseId=1", "d07-user-a", "403", "403", "通过"),
        ("row4", "confirm-link 缺 caseId", "d07-ops", "422", "422", "通过"),
        ("row4", "confirm-link caseId=99999999", "d07-ops", "404", "404", "通过"),
        ("row4", "confirm-link executionId 不一致", "d07-ops", "422 LINK_EXECUTION_MISMATCH", "422", "通过"),
        ("row4", "confirm-link 非 answer 对象/版本不一致", "d07-ops", "422 LINK_OBJECT_MISMATCH", "422", "通过"),
        ("row5", "GET /ops-feedback/cases/1/trace", "d07-user-a", "403 无标识泄露", "403", "通过"),
        ("row5", "GET /ops-feedback/cases/99999999/trace", "d07-ops", "404", "404", "通过"),
        ("row5", "GET quality issues?objectKey=class:D07-ORPHAN-BAD&versionKey=v1", "d07-user-b(跨部门)", "空集 []", "[]", "通过"),
        ("row5", "GET quality issues/{ownerA}", "d07-user-b", "404 无标题/版本/回链", "404", "通过"),
        ("row5", "GET quality issues/{ownerA}", "d07-user-none(无部门)", "404", "404", "通过"),
        ("row7", "POST issues/{id}/acknowledge", "d07-user-a", "403 零写入", "403", "通过"),
        ("row7", "POST /ops-feedback/cases/1/attribution {AUTO_BLAME_DATA}", "d07-ops", "422 不默认归错数据", "422", "通过"),
        ("row8", "POST/PUT/approve/publish /business-rules", "d07-user-a", "403 零写入", "403", "通过"),
        ("row12", "GET quality issues/{ownerA}", "d07-user-b", "404 无泄露", "404", "通过"),
        ("row12", "GET /ops-feedback/cases/1/trace", "d07-user-b", "403", "403", "通过"),
        ("row12", "POST /ops-feedback/cases/1/replay", "d07-user-b", "403", "403", "通过"),
        ("row12", "GET /ops-metrics/export（撤权后）", "d07-user-revoked", "401/403", "401", "通过"),
        ("row12", "GET quality issues/summary/detail/trace/replay/深链（撤权后）", "d07-user-revoked", "401/403", "401", "通过"),
        ("row13", "POST issues/{ownerless}/acknowledge", "d07-user-a", "403 不扩权", "403", "通过"),
        ("row13", "GET issues/{ownerless}", "d07-user-a", "404 无泄露", "404", "通过"),
        ("row13", "GET /ops-health/report", "d07-user-b", "403", "403", "通过"),
    ]
    with (DEL / "rejection-samples.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["row", "request", "identity", "expected", "actual", "verdict"])
        for r in rejections:
            w.writerow(r)

    # 6) 未决项
    pending = f"""# Q4-D07 · 未决项 / 外部待验（**单列，不混入通过数**）

| # | 项 | 现状 | 责任人 / 角色 | 补验条件 |
|---|---|---|---|---|
| P1 | 外部告警（真实外发/凭据） | 本包未触发外部告警；ops-health 告警无外部通道 | 运维 / 安全 | 签署 + 通道凭据后演练并回执 |
| P2 | 独立恢复窗口 / 故障演练 | 仅进程内隔离故障注入（依赖探针超时、扫描检查器超时，均已标注） | 发布负责人 / 运维 | 授权窗口按 rollback 执行恢复并记录前后版本/权限/审计 |
| P3 | 业务签认（G1–G5） | **不代签**；无任何 G 级签署 | 总控 / 业务负责人 | 四线汇总后由业务签署 |
| P4 | J07 无主内容裁定 | 保守隔离已验证（仅 admin 可见、不自动认领/扩权）；**未签** | D01/D02/治理负责人 | 裁定后按当前权限复验并回填 |
| P5 | J08 依赖未知裁定 | 未知不误报正常、扫描 ERROR 不记零已验证；**未签** | D01/D02/A5/治理负责人 | 裁定 + A5 回放后按当前权限复验 |
| P6 | 真实浏览器走查（双向导航 / 刷新后退深链 / 组织切换撤权） | 仅 jsdom 组件级（57 passed）+ 真实 API 链路；无真实浏览器驱动 | 前端 / 发布负责人 | 起真实前端栈按 L3.05/L3.06 走查并留截图/URL |
| P7 | A5 正式 112 键复测 | A05 已交 110 条失败样本；本包重放为真实应用 API（同题/同口径/同快照）而非 A5 正式评分轮 | A05 / A 线 | 正式修复版本 + 新候选重跑 112 键并取前后差异 |
| P8 | 生产规模扫描负载 | 隔离库扫描耗时/负载不代表生产 | 运维 / 治理负责人 | 授权窗口只读测量 |
"""
    (DEL / "pending-items.md").write_text(pending, encoding="utf-8")

    # 7) 缺陷登记
    defects = f"""# Q4-D07 · 缺陷 / 观察登记

| # | 标题 | 级别 | 状态 | 复现 / 证据 | 影响 | 责任 |
|---|---|---|---|---|---|---|
| **D-Q4D07-01** | 应用回答执行（`answer:<executionId>`）无质量问题生产链路 ⇒ `case→issue` 断裂 | 高 | **已复现并登记；未改产品** | `evidence/row_03_L3_02.json` / `row_04_L3_02.json` / `row_10_L3_05.json`；真实错答 run + 真实反馈 + 真实导入 + 真实扫描后，`GET /issues?objectKey=answer:<exec>...` 空集；`trace.linkedIssues=[]`；扫描仅产 Wiki 结论 `answer:<pageId>#<claimId>`；规则清单无应用回答规则 | L3.02 行 3/4、L3.05 行 10 无法通过真实机制完成（现有集成测试用直插 `_answerIssue` 夹具绕过，违反“不得手工修台账”）；且若以现有 `ANSWER_EVIDENCE_MISSING` 规则产出 answer 问题，`recheck` 会跑 Wiki 结论检查而误判 `NOT_HIT` 自动关单（代码阅读观察） | B4（GOV-01 规则/扫描）+ D3（OPS-01 反馈桥接）；需设计新规则/检查器与复检口径，非最小修复，故只登记 |
| **D-Q4D07-02** | `GET /api/v1/business-rules/{{code}}/diff` 关键字参数名不匹配（`to_version`）⇒ 500 | 中 | **已复现 → 最小修复 → 复验通过** | `evidence/defect_d_q4d07_02_diff_500.json`；修复：`backend/app/api/v1/business_rules.py` 调用改 `toVersion=to_version`（并补文件级 B008 noqa 与其它 API 文件一致）；回归测试 `test_c11_version_diff_endpoint_returns_structure_diff`；`pytest test_v15_rule_01_rule_lifecycle.py` 10 passed；`ruff check` 通过 | 整改前后差异端点不可用（L3.04 行 8 差异可查） | 已修复（本包）；原责任 B2/RULE-01 |
| **O-Q4D07-01** | `POST /api/v1/answer-feedback` 不校验 executionId 归属/存在性 | 低-中（观察） | 已复现登记（未改） | `evidence/observation_o_q4d07_01.json`：他人执行号 201、不存在执行号 201 | 普通用户可对他人/不存在执行写反馈行（actor 仍服务端派生，不冒充他人）；OPS-01 导入可能产生 `runId=null` 案件 | CHAT-01 / OPS-01（D3/A 线） |
| **O-Q4D07-02** | 应用运行运营分类为 `DEGRADED`（`UNIFIED_QUERY_NOT_BOUND` / `STATIC_DATASET_NO_REFRESH`） | 低（观察） | 记录 | `evidence/row_09_L3_04.json` comparison | 重放前后均 DEGRADED，对比端点 `classificationChanged=false`；不影响答案真值判定 | A1 / OPS-01 |
"""
    (DEL / "defects-d07.md").write_text(defects, encoding="utf-8")

    # 8) 交 D08
    passed = sum(1 for r in rows if r["result"] == "通过")
    failed = sum(1 for r in rows if r["result"] == "失败")
    pendingCount = sum(1 for r in rows if r["result"] == "待验")
    blocked = sum(1 for r in rows if r["result"] == "BLOCKED")
    handoff = f"""# Q4-D07 → Q4-D08 交接 ｜ L3 反馈、复测与问题双向追踪（14 行）

**状态**：DONE_WITH_CONCERNS ｜ **分支** `feat/q4-d07-l3-feedback-trace` ｜ **环境** 隔离 5434 `qa_metadata_test_q4d07`（5433 只读克隆，共享 5433 零写入）
**结果**：14 行 = **通过 {passed} / 失败 {failed} / 待验 {pendingCount} / BLOCKED {blocked}**

| 行 | 条款 | 结果 | 关键标识 / 证据 |
|---|---|---|---|
""" + "\n".join(
        f"| {r['row']} | {r['l3Id']} {r['title']} | {r['result']} | {r['keyIds']} ｜ `{r['evidence']}` ｜ {r['pendingOrDefect']} |"
        for r in rows
    ) + """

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
"""
    (DEL / "handoff-d08-14rows.md").write_text(handoff, encoding="utf-8")

    # 9) row_14 evidence
    row14 = {
        "row": 14,
        "l3Id": "L3.06",
        "result": "通过",
        "submitted": [
            "deliverables/before-after-diff.md",
            "deliverables/rejection-samples.csv",
            "deliverables/pending-items.md",
            "deliverables/defects-d07.md",
            "deliverables/l3-14-rows-actual-table.csv",
            "deliverables/feedback-trace-graph.md",
            "deliverables/security-regression.md",
            "deliverables/handoff-d08-14rows.md",
        ],
        "externalPendingSeparated": True,
        "doesNotSignG1toG5": True,
        "totals": {"pass": passed, "fail": failed, "pending": pendingCount, "blocked": blocked},
    }
    write_ev("row_14_L3_06.json", row14)

    # 10) shared 5433 read-only proof + sanitization + final state
    def sha256(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    beforePath = Path("/tmp/q4d07/shared_5433_before.txt")
    afterPath = Path("/tmp/q4d07/shared_5433_after.txt")
    shared = {
        "database": "localhost:5433/qa_metadata (read-only; zero writes)",
        "tablesCounted": len([l for l in beforePath.read_text().splitlines() if l.strip()]),
        "beforeSha256": sha256(beforePath),
        "afterSha256": sha256(afterPath),
        "unchanged": sha256(beforePath) == sha256(afterPath),
        "method": "per-table row counts over all 193 public tables + alembic_version, before and after all Q4-D07 execution",
    }
    write_ev("shared_5433_readonly.json", shared)

    # sanitization scan over change dir
    patterns = {
        "jwt": re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
        "sk_key": re.compile(r"sk-[A-Za-z0-9]{16,}"),
        "db_password": re.compile(r"qa_pg_" + r"dev_" + r"2026"),
        "api_key_assignment": re.compile(
            r"(?i)(api[_-]?key|secret[_-]?key|password|token)\s*[=:]\s*[\"']?[A-Za-z0-9_\-]{12,}"
        ),
    }
    hits: list[dict[str, Any]] = []
    filesScanned = 0
    for p in sorted(PKG.rglob("*")):
        if not p.is_file() or p.name == "requests.jsonl":
            # requests.jsonl 单独扫描（响应体可能含脱敏 endpoint）
            continue
        filesScanned += 1
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for name, rx in patterns.items():
            for m in rx.finditer(text):
                hits.append({"file": str(p.relative_to(PKG)), "pattern": name, "sample": m.group(0)[:10] + "…"})
    reqLog = PKG / "logs" / "requests.jsonl"
    reqHits: list[dict[str, Any]] = []
    if reqLog.exists():
        filesScanned += 1
        text = reqLog.read_text(encoding="utf-8", errors="ignore")
        for name, rx in patterns.items():
            for m in rx.finditer(text):
                reqHits.append({"file": "logs/requests.jsonl", "pattern": name, "sample": m.group(0)[:10] + "…"})
    sanitization = {
        "filesScanned": filesScanned,
        "hits": hits + reqHits,
        "clean": len(hits) + len(reqHits) == 0,
        "note": "evidence/artifacts/deliverables/logs 全局扫描：无 JWT / API key / DB 口令；请求日志不记录 Authorization 头",
    }
    write_ev("sanitization_scan.json", sanitization)

    # final state DB counts (via psql; venv has no psycopg2)
    tables = [
        "answer_feedback",
        "ops_feedback_case",
        "ops_feedback_event",
        "gov_quality_issue",
        "gov_quality_issue_event",
        "gov_quality_scan_batch",
        "ai_application",
        "ai_application_version",
        "ai_application_run",
        "business_rule_set",
        "ontology_class",
        "users",
        "user_sessions",
        "audit_outbox",
    ]
    sql = " union all ".join(f"select '{t}', count(*) from {t}" for t in tables)
    from urllib.parse import urlparse

    dotenvPath = PKG.parents[2] / "backend" / ".env"
    dbUrl = ""
    for line in dotenvPath.read_text(encoding="utf-8").splitlines():
        if line.startswith("DATABASE_URL="):
            dbUrl = line.split("=", 1)[1].strip()
            break
    parsedDb = urlparse(dbUrl.replace("+asyncpg", ""))
    env = {**__import__("os").environ, "PGPASSWORD": parsedDb.password or ""}
    out = subprocess.check_output(
        [
            "psql", "-h", "localhost", "-p", "5434", "-U", "qa_user",
            "-d", "qa_metadata_test_q4d07", "-tAc", sql,
        ],
        env=env,
        text=True,
    )
    counts = {}
    for line in out.strip().splitlines():
        name, value = line.split("|")
        counts[name] = int(value)

    final = {
        "environment": "localhost:5434/qa_metadata_test_q4d07 (alembic 0235; clone of 5433 + D07 isolated writes)",
        "shared5433Unchanged": shared["unchanged"],
        "sanitizationClean": sanitization["clean"],
        "dbCounts": counts,
        "productChanges": [
            "backend/app/api/v1/business_rules.py (D-Q4D07-02 参数名修复 + B008 noqa)",
            "backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py (+C11 回归)",
        ],
        "totals": row14["totals"],
        "caseIds": {"wrongCase": chain["caseId"], "replayCase": row9["replay"]["replayCaseId"]},
        "executions": {
            "wrong": {"executionId": chain["executionId"], "runId": chain["runId"]},
            "replay": {"executionId": row9["replay"]["new"]["executionId"], "runId": row9["replay"]["new"]["runId"]},
        },
        "issueHighlights": {
            "retest": row9["retest"]["issueId"],
            "recurrence": row11["recurrence"]["issueId"],
            "ownerless": row13["ownerlessHistory"]["issueId"],
            "totalIssuesScanned": row6["dedupe"]["totalIssues"],
        },
        "rule": {"code": row8["ruleCode"], "versions": sorted(row8["revision"].keys())},
    }
    (ART / "final-state.json").write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"totals": row14["totals"], "shared5433Unchanged": shared["unchanged"], "sanitizationClean": sanitization["clean"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
