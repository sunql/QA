#!/usr/bin/env python3
"""Q4-B06 · 产出「三库 45 例 + 300 题」证据 CSV（2027-01-01）。

输入（均为本包已落盘产物或只读上游参照）：
  - deliverables/int06-pg-run.csv          （PG 腿 --emit-csv 实测 15 行）
  - deliverables/semantic-accuracy-300-unknown.csv（300 题空集实跑 9 行 summary）
  - Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json
  - Harness/changes/2026-12-27-v152-r19/dialect-execution-record.csv（covers/title/expected 文案）

输出：
  1. deliverables/dialect-execution-record-b06.csv
     45 行（与 R19 dialect-execution-record.csv 同列）：15 PG 正式实测 + 15 Oracle 占位 + 15 MySQL 占位
  2. deliverables/b06-acceptance-evidence.csv
     逐条证据表：45 行三库 + 9 行 300 题 summary（全 unknown）= 54 行

纪律：Oracle/MySQL 行只写 BLOCKED / not_executed；300 题只写 unknown；
**不得**用 PG 结果填充其他库，不得把 unknown 写成 0 或通过。
"""

from __future__ import annotations

import csv
import json
from collections import OrderedDict
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
ROOT = PKG.parents[2]
PG_RUN = PKG / "deliverables/int06-pg-run.csv"
SEMANTIC_CSV = PKG / "deliverables/semantic-accuracy-300-unknown.csv"
REFERENCE = ROOT / "Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json"
R19_RECORD = ROOT / "Harness/changes/2026-12-27-v152-r19/dialect-execution-record.csv"
OUT_45 = PKG / "deliverables/dialect-execution-record-b06.csv"
OUT_EVIDENCE = PKG / "deliverables/b06-acceptance-evidence.csv"

EXIT_CODE_UNKNOWN = 3
REDACTED_DSN_PG = "postgresql://qa_user:<redacted>@localhost:5434/qa_metadata_test_q4b06"
REDACTED_DSN_ORA = "oracledb://<user>:<redacted>@<host>:1521/?service_name=<svc>"
REDACTED_DSN_MYSQL = "mysql://<user>:<redacted>@<host>:3306/int06"

RERUN_PG = (
    f"INT06_DIALECT=postgresql INT06_DSN='{REDACTED_DSN_PG}' "
    ".venv/bin/python scripts/int06_crossdb_drill.py --load "
    "--emit-csv ../Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance/"
    "deliverables/int06-pg-run.csv "
    "--compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json"
)
RERUN_ORA = (
    f"INT06_DIALECT=oracle INT06_DSN='{REDACTED_DSN_ORA}' "
    ".venv/bin/python scripts/int06_crossdb_drill.py --load "
    "--emit-csv <out>/int06_oracle.csv "
    "--compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json"
)
RERUN_MYSQL = (
    f"INT06_DIALECT=mysql INT06_DSN='{REDACTED_DSN_MYSQL}' "
    ".venv/bin/python scripts/int06_crossdb_drill.py --load "
    "--emit-csv <out>/int06_mysql.csv "
    "--compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json"
)

ORA_BLOCKED_REASON = (
    "未获准：无获准 Oracle 隔离实例（已登记源 THBI 为生产业务库且持 DBA 角色，严禁写入；"
    "LQ-Supply 服务层不可达）；无只读/装载账号；无 INT06/INT06_OTHER owner；"
    "11g 适用性未裁定（B4/B05-ORA）"
)
MYSQL_BLOCKED_REASON = (
    "未获准：无获准 MySQL 隔离实例（SRM-TH-01 为生产业务库；本地 demo 口令未交付且不得代替）；"
    "无 int06/int06_other 库；只读账号无 CREATE/DROP 装载权（B4/B05-MYSQL）"
)
Q300_BLOCKED_REASON = (
    "300 题批准语义集为空（唯一题数=0；仓内仅 R19 空清单与 synthetic 合成样例）；"
    "缺 A5 / 业务负责人确认并冻结的批准语义集（A-07 / B4/B05-300）"
)

PG_ENVIRONMENT = (
    "Q4-B06 正式实测 2027-01-01：隔离库 qa_metadata_test_q4b06 @ localhost:5434 "
    "（PostgreSQL 16.14, alembic 0235, public 187 表）；--load 装载 INT-06 快照"
    "（order 18 / receipt 9 / other 1+1）后跑 15 场景并与 pg-reference-digests.json 逐项比对；"
    "--emit-csv 产出 deliverables/int06-pg-run.csv；exit 0"
)
ORA_ENVIRONMENT = (
    "Q4-B06 2027-01-01 未执行：无获准隔离实例；仅 --dry-run 编译级（exit 0）与"
    " 端口探针（THBI 192.168.205.70:1521 OPEN；LQ-Supply 10.179.1.81:1522 TIMEOUT；"
    "本机 127.0.0.1:1521 CLOSED）；未登录、未发送任何 SQL"
)
MYSQL_ENVIRONMENT = (
    "Q4-B06 2027-01-01 未执行：无获准隔离实例；仅 --dry-run 编译级（exit 0）与"
    " 端口探针（SRM-TH-01 10.10.101.55:3306 OPEN；本地 demo 127.0.0.1:3306 OPEN）；"
    "未登录、未发送任何 SQL"
)

FIELDS_45 = [
    "runId",
    "dialect",
    "scenario",
    "covers",
    "title",
    "executionEnvironment",
    "bindingType",
    "compileStatus",
    "compileReason",
    "executed",
    "executionStatus",
    "rowCount",
    "digest",
    "expectedDigest",
    "expected",
    "observed",
    "conclusion",
    "notExecutedReason",
    "rerunCommand",
]


def readCsv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def writeCsv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fields})


def build45() -> list[dict[str, str]]:
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))["digests"]
    pgRows = {row["scenario"]: row for row in readCsv(PG_RUN)}
    r19Rows = readCsv(R19_RECORD)
    r19ByScenario = {row["scenario"]: row for row in r19Rows}
    order = list(reference.keys())
    if len(pgRows) != 15 or len(order) != 15:
        raise SystemExit(f"场景数异常：pg={len(pgRows)} reference={len(order)}")

    rows: list[dict[str, str]] = []

    for scenario in order:
        pg = pgRows[scenario]
        ref = r19ByScenario[scenario]
        matched = (
            pg["status"] == "match"
            and pg["digest"] == reference[scenario]
            and pg["digest"] == pg["expectedDigest"]
        )
        if not matched:
            raise SystemExit(f"PG 场景 {scenario} 未匹配，拒绝产出正式记录")
        rows.append(
            {
                "runId": "b06-20270101-pg-q4b06",
                "dialect": "postgresql",
                "scenario": scenario,
                "covers": pg["covers"],
                "title": pg["title"],
                "executionEnvironment": PG_ENVIRONMENT,
                "bindingType": "literal-inline（生产 builder 内联字面量 SQL；驱动绑定参数类型推断未对照）",
                "compileStatus": "compiled",
                "compileReason": "生产 builder 生成（方言分叉）",
                "executed": "yes",
                "executionStatus": "ok",
                "rowCount": pg["rowCount"],
                "digest": pg["digest"],
                "expectedDigest": reference[scenario],
                "expected": ref["expected"],
                "observed": f"{pg['rowCount']} 行；摘要 {pg['digest']}",
                "conclusion": "PASS（PG 腿正式实测：场景摘要与参照逐项相等；Oracle/MySQL 阻断，不签三库等价）",
                "notExecutedReason": "",
                "rerunCommand": RERUN_PG,
            }
        )

    for dialect, runId, env, reason, rerun in (
        ("oracle", "b06-20270101-oracle-blocked", ORA_ENVIRONMENT, ORA_BLOCKED_REASON, RERUN_ORA),
        ("mysql", "b06-20270101-mysql-blocked", MYSQL_ENVIRONMENT, MYSQL_BLOCKED_REASON, RERUN_MYSQL),
    ):
        for scenario in order:
            ref = r19ByScenario[scenario]
            rows.append(
                {
                    "runId": runId,
                    "dialect": dialect,
                    "scenario": scenario,
                    "covers": ref["covers"],
                    "title": ref["title"],
                    "executionEnvironment": env,
                    "bindingType": "literal-inline（生产 builder 内联字面量 SQL；驱动绑定参数类型推断未对照）",
                    "compileStatus": "compiled",
                    "compileReason": "生产 builder 生成（方言分叉）；仅 --dry-run 编译级",
                    "executed": "no",
                    "executionStatus": "not_executed",
                    "rowCount": "",
                    "digest": "",
                    "expectedDigest": reference[scenario],
                    "expected": ref["expected"],
                    "observed": "",
                    "conclusion": "BLOCKED / not_executed（缺获准隔离实例与账号/owner；未用 PG 替代、未 mock）",
                    "notExecutedReason": reason,
                    "rerunCommand": rerun,
                }
            )
    return rows


def buildEvidence(rows45: list[dict[str, str]]) -> list[dict[str, str]]:
    evidenceRows: list[dict[str, str]] = []
    counters = {"postgresql": 0, "oracle": 0, "mysql": 0}
    for row in rows45:
        dialect = row["dialect"]
        counters[dialect] += 1
        prefix = {"postgresql": "PG", "oracle": "ORA", "mysql": "MY"}[dialect]
        itemId = f"{prefix}-{counters[dialect]:02d}"
        if dialect == "postgresql":
            status = "pass"
            exitCode = "0"
            conclusion = "match（15/15 场景摘要与参照逐项相等）"
            blockedReason = ""
            owner = ""
            evidencePath = "evidence/02-pg-leg-run.log"
        else:
            status = "blocked_not_executed"
            exitCode = ""
            conclusion = "BLOCKED / not_executed（无正式成绩；未用 PG 替代、未 mock）"
            blockedReason = row["notExecutedReason"]
            owner = (
                "DBA + 发布负责人 + 安全/业务负责人"
                if dialect == "oracle"
                else "DBA + 安全负责人"
            )
            evidencePath = "evidence/04-oracle-mysql-blocked.log"
        evidenceRows.append(
            {
                "itemId": itemId,
                "category": "three_db_45",
                "dialect": dialect,
                "item": row["scenario"],
                "metric": "",
                "covers": row["covers"],
                "title": row["title"],
                "expected": row["expected"],
                "observed": row["observed"],
                "rowCount": row["rowCount"],
                "digest": row["digest"],
                "expectedDigest": row["expectedDigest"],
                "status": status,
                "exitCode": exitCode,
                "conclusion": conclusion,
                "blockedReason": blockedReason,
                "owner": owner,
                "evidencePath": evidencePath,
            }
        )

    semanticRows = readCsv(SEMANTIC_CSV)
    for idx, row in enumerate(semanticRows, start=1):
        metric = row.get("metric", "")
        value = row.get("value", "")
        evidenceRows.append(
            {
                "itemId": f"Q300-{idx:02d}",
                "category": "300q_semantic",
                "dialect": "",
                "item": metric,
                "metric": metric,
                "covers": "",
                "title": "300 题正式语义识别率（空集 ⇒ unknown）",
                "expected": row.get("note", ""),
                "observed": value,
                "rowCount": "",
                "digest": "",
                "expectedDigest": "",
                "status": "unknown",
                "exitCode": str(EXIT_CODE_UNKNOWN),
                "conclusion": "unknown（空集/无批准语义集，不得算 0、不得算通过）",
                "blockedReason": Q300_BLOCKED_REASON,
                "owner": "A5 + 业务负责人",
                "evidencePath": "evidence/03-semantic-300-unknown.log",
            }
        )
    return evidenceRows


def main() -> int:
    rows45 = build45()
    writeCsv(OUT_45, FIELDS_45, rows45)
    evidenceRows = buildEvidence(rows45)
    fieldsEvidence = [
        "itemId",
        "category",
        "dialect",
        "item",
        "metric",
        "covers",
        "title",
        "expected",
        "observed",
        "rowCount",
        "digest",
        "expectedDigest",
        "status",
        "exitCode",
        "conclusion",
        "blockedReason",
        "owner",
        "evidencePath",
    ]
    writeCsv(OUT_EVIDENCE, fieldsEvidence, evidenceRows)
    print(f"写出 {OUT_45}：{len(rows45)} 行")
    print(f"写出 {OUT_EVIDENCE}：{len(evidenceRows)} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
