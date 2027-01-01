"""Q4-D06 · 第 23 行：脱敏标识交 D07 供 L3（不含令牌/连接串/个人信息/受限原文）。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d06_common as C  # noqa: E402
import d06_env as E  # noqa: E402

BANNED_PATTERNS = (
    r"Bearer\s+",
    r"eyJ[A-Za-z0-9_-]{6,}",
    r"\bsk-[A-Za-z0-9]{8,}",
    r"(postgres(?:ql)?|mysql|oracle|mongodb|redis)://",
    r"\b(password|passwd|secret|api[_ -]?key)\s*[:=]",
    r"孙启琳",
    r"\bsunql\b",
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
)


def _dbPassword() -> str:
    from urllib.parse import urlparse

    return urlparse(os.environ["DATABASE_URL"].replace("+asyncpg", "")).password or ""


async def main() -> int:
    receipts: dict[str, Any] = {}
    for name in ("proc-ui", "proc-rest", "proc-mcp", "prod-ui", "prod-rest", "prod-mcp"):
        path = E.EVIDENCE / f"receipt_{name}.json"
        if not path.exists():
            raise SystemExit(f"缺少回执：{name}")
        receipts[name] = json.loads(path.read_text(encoding="utf-8"))
    world = json.loads((E.EVIDENCE / "world.json").read_text(encoding="utf-8"))

    procUi = receipts["proc-ui"]
    prodUi = receipts["prod-ui"]
    payload: dict[str, Any] = {
        "schemaVersion": "q4-d06-l3-handoff/1.0",
        "purpose": "供 Q4-D07 L3 反馈、复测与问题双向追踪使用（脱敏标识；仅获准隔离运行）",
        "environment": "isolated localhost:5434/qa_metadata_test_q4d06 (clone of 5433; writes only in 5434)",
        "runDate": "2027-01-01",
        "identities": {
            "procurement": "d06-proc-a (role D06_PROC_VIEWER; org A)",
            "production": "d06-prod (role D06_PROD_VIEWER; org PLANT)",
        },
        "questions": {
            "procurement": C.PROC_QUESTION,
            "production": C.PROD_QUESTION,
        },
        "truth": {
            "procurement": {
                "asOfDate": C.TRUTH_DATE,
                "A": {"rows": 2, "qty": 60, "rowKeys": ["A:PO01:10", "A:PO04:10"], "detail": "D1 30 + D6 30"},
                "supplierJia": {"rows": 1, "qty": 30, "rowKey": "A:PO01:10"},
                "A_plus_B": {"rows": 3, "qty": 140, "rowKeys": ["A:PO01:10", "A:PO04:10", "B:PO01:10"], "detail": "D1 30 + D5 80 + D6 30"},
                "D2_dueToday_notOverdue": True,
                "D4_missingDateSeparate": ["A:PO03:10"],
                "D7_closedExcluded": ["A:PO05:10"],
                "D5_orgB_invisible_for_A": True,
            },
            "production": {
                "numerator": 110,
                "denominator": 150,
                "value": 73.33,
                "displayText": "73.33%",
                "rowKeys": ["line1", "line2"],
                "aggregateRowKey": "aggregate:line1,line2",
                "zeroTotalPlan": {"status": "NO_DATA", "displayText": "无数据", "rowKey": "aggregate:line-zero-plan"},
                "crossPeriodExcluded": ["line-cross-period"],
                "notRowRatioAverage": "行比例平均 70.00% ≠ 73.33%",
            },
        },
        "versions": {
            "procurement": {
                "appKey": C.PROC_APP,
                "versionNo": procUi["ui"]["versionNo"],
                "manifestDigest": procUi["ui"]["manifestDigest"],
                "ruleCode": C.RULE_CODE,
                "ruleVersion": C.RULE_VERSION,
                "ruleDigest": C.RULE_DIGEST,
                "semanticReleaseId": 21,
                "semanticReleaseVersion": "v-m2p2-defect-rate-1",
            },
            "production": {
                "appKey": C.PROD_APP,
                "versionNo": prodUi["ui"]["versionNo"],
                "manifestDigest": prodUi["ui"]["manifestDigest"],
                "semanticReleaseId": 21,
                "semanticReleaseVersion": "v-m2p2-defect-rate-1",
            },
        },
        "receipts": {
            name: {
                "appKey": rec["appKey"],
                "identity": rec["identity"],
                "ui": {"runId": rec["ui"]["runId"], "executionId": rec["ui"]["executionId"], "sessionId": rec["ui"]["sessionId"]},
                "rest": {"runId": rec["rest"]["runId"], "executionId": rec["rest"]["executionId"]},
                "mcp": {"runId": rec["mcp"]["runId"], "executionId": rec["mcp"]["executionId"]},
                "facts": rec["rest"]["facts"],
            }
            for name, rec in receipts.items()
        },
        "rowKeys": {
            "procurement": ["A:PO01:10", "A:PO04:10", "A:PO02:10", "A:PO03:10", "A:PO05:10", "B:PO01:10"],
            "production": ["line1", "line2", "line-cross-period", "line-zero-plan", "line-other-unit"],
        },
        "sanitization": {
            "containsTokens": False,
            "containsConnectionStrings": False,
            "containsPersonalInfo": False,
            "containsRestrictedRawText": False,
            "note": "仅测试身份代号、应用键、版本、运行号、行键、真值与问题文本；知识快照原文/凭据/连接串未列入",
        },
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    hits: list[str] = []
    dbPassword = _dbPassword()
    for pattern in BANNED_PATTERNS:
        if re.search(pattern, text):
            hits.append(pattern)
    if dbPassword and re.search(re.escape(dbPassword), text):
        hits.append("<isolated-db-password>")
    assert not hits, f"脱敏扫描命中：{hits}"
    outJson = E.DELIVERABLES / "d07-l3-handoff-identifiers.json"
    outJson.write_text(text, encoding="utf-8")
    md = "\n".join(
        [
            "# Q4-D06 → Q4-D07 脱敏标识交接（供 L3）",
            "",
            "- 结构化文件：`deliverables/d07-l3-handoff-identifiers.json`",
            "- 环境：隔离库 5434 `qa_metadata_test_q4d06`（5433 只读克隆；零写入共享 5433）",
            "- 采购原题：`" + C.PROC_QUESTION + "` ｜ 生产原题：`" + C.PROD_QUESTION + "`",
            "- 采购真值：A 2 行 60 件（`A:PO01:10`、`A:PO04:10`）；供应商甲 1 行 30 件；A+B 3 行 140 件（含 `B:PO01:10`）",
            "- 生产真值：110/150 = **73.33%**（非行比例平均 70.00%）；零总计划 `NO_DATA`/「无数据」；跨期 `line-cross-period` 排除",
            "- 版本：采购 `" + C.PROC_APP + "@" + str(procUi["ui"]["versionNo"]) + "` digest `" + procUi["ui"]["manifestDigest"] + "`；规则 `" + C.RULE_CODE + "@" + str(C.RULE_VERSION) + "` digest `" + C.RULE_DIGEST + "`；生产 `" + C.PROD_APP + "@" + str(prodUi["ui"]["versionNo"]) + "` digest `" + prodUi["ui"]["manifestDigest"] + "`",
            "- 六份回执运行号/执行号：见 JSON `receipts` 段（UI/REST/MCP × 两应用，各端独立）",
            "- 脱敏扫描：无令牌/连接串/个人信息/受限原文（`evidence/row_23_l1_06.json`）",
        ]
    )
    (E.DELIVERABLES / "d07-l3-handoff-identifiers.md").write_text(md + "\n", encoding="utf-8")
    scan = {
        "patterns": list(BANNED_PATTERNS) + ["<isolated-db-password escaped>"],
        "hits": hits,
        "passed": not hits,
        "textLength": len(text),
    }
    E.writeEvidence("row_23_sanitization_scan.json", scan)
    C.writeRow(
        23, "L1.06", "R18-CH-L3-FEEDBACK",
        "将一份获准运行的脱敏标识（原题/真值/runId/executionId/行键/版本）交 D07 供 L3 使用；不含令牌/连接串/个人信息/受限原文",
        result="通过",
        evidence={
            "deliverableJson": "deliverables/d07-l3-handoff-identifiers.json",
            "deliverableMd": "deliverables/d07-l3-handoff-identifiers.md",
            "sanitizationScan": scan,
            "contains": ["原题", "真值", "runId", "executionId", "行键", "版本"],
        },
        ids={
            "receiptRuns": {name: rec["ui"]["runId"] for name, rec in receipts.items()},
        },
    )
    print(json.dumps({"ok": True, "hits": hits, "path": str(outJson)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
