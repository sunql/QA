#!/usr/bin/env python3
"""V1.0 B02 · R13 approved-rules.json 合同校验（O-11）。

- 对真实 R13 交付文件校验：``rules=[]`` 必须明确记为 **EMPTY_RULES / 不通过**
  （不得把空表当通过；业务审批/发布由 D03 负责，本工具不代签）；
- 合成负例：失效 / 未生效 / 冲突（有效期重叠 + 同版本重复）/ 撤销（顶层与条目级）/
  非法撤销 / 缺六字段 / 非法 UTC 窗口 / 裸字符串列表；
- 输出逐例问题码 + 有效规则 trace + passed（不含任何敏感内容）。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from scripts.eval.fusion.approved_rules import (
    approvedRuleTrace,
    validateApprovedRules,
)

#: 合成合同样例（**非真实批准**；approvedBy/source 显式标注 TEST-ONLY，
#: 不能作为生产/正式 --approved-rules 来源）。
VALID_RULE = {
    "ruleCode": "RULE-001",
    "formalVersion": "1",
    "effectiveFromUtc": "2026-12-01",
    "effectiveToUtc": "2027-01-01",
    "approvedBy": "TEST-ONLY-SYNTHETIC",
    "source": "test-fixture/v152-rule01/1.0",
    "_syntheticFixture": "B02 contract test only; NOT a business approval",
}


def _r13(rules: list[object], **extra: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "schemaVersion": "v152-r13/1.0",
        "rules": rules,
        "pending": [],
    }
    payload.update(extra)
    return payload


def _cases() -> dict[str, dict[str, Any]]:
    return {
        "valid-active": {
            "payload": _r13([VALID_RULE]),
            "asOf": "2026-12-14T00:00:00Z",
        },
        "expired": {
            "payload": _r13([VALID_RULE]),
            "asOf": "2027-02-01T00:00:00Z",
        },
        "not-yet-effective": {
            "payload": _r13([VALID_RULE]),
            "asOf": "2026-11-30T00:00:00Z",
        },
        "conflict-overlap": {
            "payload": _r13(
                [
                    VALID_RULE,
                    dict(
                        VALID_RULE,
                        formalVersion="2",
                        effectiveFromUtc="2026-12-15",
                        effectiveToUtc="2027-03-01",
                    ),
                ]
            ),
            "asOf": "2026-12-20T00:00:00Z",
        },
        "conflict-duplicate-version": {
            "payload": _r13([VALID_RULE, dict(VALID_RULE)]),
            "asOf": "2026-12-14T00:00:00Z",
        },
        "revoked-top-level": {
            "payload": _r13(
                [VALID_RULE],
                revocations=[
                    {
                        "ruleCode": "RULE-001",
                        "formalVersion": "1",
                        "revokedAtUtc": "2026-12-10",
                        "revokedBy": "procurement-owner",
                        "reason": "撤回批准",
                    }
                ],
            ),
            "asOf": "2026-12-14T00:00:00Z",
        },
        "revoked-entry-level": {
            "payload": _r13(
                [
                    dict(
                        VALID_RULE,
                        revokedAtUtc="2026-12-10T00:00:00Z",
                        revokedBy="procurement-owner",
                    )
                ]
            ),
            "asOf": "2026-12-14T00:00:00Z",
        },
        "invalid-revocation-non-utc": {
            "payload": _r13(
                [VALID_RULE],
                revocations=[
                    {
                        "ruleCode": "RULE-001",
                        "formalVersion": "1",
                        "revokedAtUtc": "2026-12-10T00:00:00+08:00",
                        "revokedBy": "procurement-owner",
                    }
                ],
            ),
            "asOf": "2026-12-14T00:00:00Z",
        },
        "missing-six-fields": {
            "payload": _r13(
                [{k: v for k, v in VALID_RULE.items() if k != "source"}]
            ),
            "asOf": "2026-12-14T00:00:00Z",
        },
        "invalid-utc-window": {
            "payload": _r13(
                [
                    dict(
                        VALID_RULE,
                        effectiveFromUtc="2027-01-01",
                        effectiveToUtc="2026-12-01",
                    )
                ]
            ),
            "asOf": "2026-12-14T00:00:00Z",
        },
        "plain-string-draft-list": {
            "payload": {"rules": ["RULE-DRAFT-001"]},
            "asOf": "2026-12-14T00:00:00Z",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="B02 approved-rules 合同校验")
    parser.add_argument("--r13-file", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    outDir = Path(args.out_dir)
    casesDir = outDir / "rules-cases"
    casesDir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    # 真实 R13 文件（空表 ⇒ EMPTY_RULES，不通过；不代签）
    r13Path = Path(args.r13_file)
    report = validateApprovedRules(
        str(r13Path), asOf=datetime(2026, 12, 29, tzinfo=UTC)
    )
    realPayload = report.asDict()
    realPayload["file"] = str(r13Path)
    realPayload["rulesCountRaw"] = report.rulesCount
    (outDir / "r13-real-validation.json").write_text(
        json.dumps(realPayload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rows.append(
        {
            "case": "r13-real-file",
            "file": str(r13Path),
            "as_of": report.asOf.isoformat(timespec="seconds"),
            "rules_count": report.rulesCount,
            "active_count": len(report.activeRules),
            "issue_codes": "|".join(report.issueCodes()),
            "passed": report.passed,
            "trace": ";".join(r.trace() for r in report.activeRules),
        }
    )

    for name, spec in _cases().items():
        path = casesDir / f"{name}.json"
        path.write_text(
            json.dumps(spec["payload"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        moment = datetime.fromisoformat(
            str(spec["asOf"]).replace("Z", "+00:00")
        ).astimezone(UTC)
        report = validateApprovedRules(str(path), asOf=moment)
        rows.append(
            {
                "case": name,
                "file": str(path),
                "as_of": report.asOf.isoformat(timespec="seconds"),
                "rules_count": report.rulesCount,
                "active_count": len(report.activeRules),
                "issue_codes": "|".join(report.issueCodes()),
                "passed": report.passed,
                "trace": approvedRuleTrace(str(path), asOf=moment),
            }
        )

    summaryPath = outDir / "rules-contract-summary.json"
    summaryPath.write_text(
        json.dumps(
            {
                "tool": "B02 verify_rules_contract",
                "r13File": str(r13Path),
                "r13Passed": realPayload["passed"],
                "r13IssueCodes": realPayload["issueCodes"],
                "cases": rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    with open(outDir / "rules-contract-summary.csv", "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    expected = {
        "r13-real-file": {"issue": "EMPTY_RULES", "active": 0, "passed": False},
        "valid-active": {"active": 1, "passed": True},
        "expired": {"issue": "EXPIRED", "active": 0, "passed": False},
        "not-yet-effective": {
            "issue": "NOT_YET_EFFECTIVE",
            "active": 0,
            "passed": False,
        },
        "conflict-overlap": {"issue": "CONFLICT", "active": 0, "passed": False},
        "conflict-duplicate-version": {
            "issue": "CONFLICT",
            "active": 0,
            "passed": False,
        },
        "revoked-top-level": {"issue": "REVOKED", "active": 0, "passed": False},
        "revoked-entry-level": {"issue": "REVOKED", "active": 0, "passed": False},
        "invalid-revocation-non-utc": {
            "issue": "INVALID_REVOCATION",
            "active": 0,
            "passed": False,
        },
        "missing-six-fields": {
            "issue": "MISSING_FIELDS",
            "active": 0,
            "passed": False,
        },
        "invalid-utc-window": {
            "issue": "INVALID_UTC_WINDOW",
            "active": 0,
            "passed": False,
        },
        "plain-string-draft-list": {
            "issue": "INVALID_SHAPE",
            "active": 0,
            "passed": False,
        },
    }
    failures: list[str] = []
    for row in rows:
        want = expected[row["case"]]
        if row["active_count"] != want["active"]:
            failures.append(f"{row['case']}: active={row['active_count']} want {want['active']}")
        if bool(row["passed"]) != want["passed"]:
            failures.append(f"{row['case']}: passed={row['passed']} want {want['passed']}")
        if want.get("issue") and want["issue"] not in row["issue_codes"]:
            failures.append(
                f"{row['case']}: issue_codes={row['issue_codes']} missing {want['issue']}"
            )
    print(f"规则合同校验：{len(rows)} 例；失败 {len(failures)}")
    for failure in failures:
        print("  FAIL:", failure)
    print(f"R13 真实文件：issues={realPayload['issueCodes']} passed={realPayload['passed']}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
