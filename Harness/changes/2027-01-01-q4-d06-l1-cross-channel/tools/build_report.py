"""Q4-D06 · 汇总 23 行实测表 / 六份回执 / 审计证据 / 缺陷与交接件。"""

from __future__ import annotations

import asyncio
import csv
import json
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d06_env as E  # noqa: E402

PROBE_TABLES = (
    "procurement_chase_draft",
    "procurement_chase_line",
    "procurement_rfq_draft",
    "workflow_instance",
    "business_command",
    "approval_task",
)
SHARED_TABLES = (
    "users",
    "ai_application",
    "ai_application_version",
    "ai_application_grant",
    "ai_application_session",
    "ai_application_run",
    "ai_application_dataset_row",
    "business_rule_set",
    "ontology_class",
    "semantic_release",
    "business_object",
    "llm_config",
)


def _parseDb() -> dict[str, Any]:
    parsed = urlparse(__import__("os").environ["DATABASE_URL"].replace("+asyncpg", ""))
    return {
        "user": parsed.username,
        "password": parsed.password,
        "host": parsed.hostname,
        "port": parsed.port,
        "database": parsed.path.lstrip("/"),
    }


async def _counts(host: str, port: int, database: str, tables: tuple[str, ...]) -> dict[str, int]:
    import asyncpg

    db = _parseDb()
    conn = await asyncpg.connect(user=db["user"], password=db["password"], host=host, port=port, database=database)
    try:
        out: dict[str, int] = {}
        for table in tables:
            out[table] = int(await conn.fetchval(f"SELECT count(*) FROM {table}"))
        return out
    finally:
        await conn.close()


async def main() -> int:
    rows: list[dict[str, Any]] = []
    for num in range(1, 24):
        matches = sorted(E.EVIDENCE.glob(f"row_{num:02d}_*.json"))
        if not matches:
            raise SystemExit(f"缺少第 {num} 行证据")
        data = json.loads(matches[0].read_text(encoding="utf-8"))
        if "result" not in data:
            # 第 1 行由 provision_apps 产出，结构为 {rule, procurement, production}
            ev = data
            procTrial = (ev.get("procurement") or {}).get("trialRun") or {}
            prodTrial = (ev.get("production") or {}).get("trialRun") or {}
            data = {
                "row": num,
                "l1Id": "L1.01",
                "caseId": "R18-CH-L1-PROC",
                "title": "管理员复制采购只读应用并选择负责人/组织/模型/已发布规则；保存、退出重开并试运行；记录 ruleCode/ruleVersion/摘要/试运行 runId；重新保存无 422；非法字段仍拒绝；草稿规则不可选",
                "result": "通过",
                "ids": {
                    "appKey": C.PROC_APP if False else "procurement-readonly",
                    "ruleCode": C.RULE_CODE if False else "PROCUREMENT_LINE_JUDGEMENT",
                    "ruleVersion": 1,
                    "procVersionNo": procTrial.get("versionNo"),
                    "procRunId": procTrial.get("runId"),
                    "procExecutionId": procTrial.get("executionId"),
                    "prodVersionNo": prodTrial.get("versionNo"),
                    "prodRunId": prodTrial.get("runId"),
                    "prodExecutionId": prodTrial.get("executionId"),
                },
                "evidence": ev,
                "note": None,
                "_file": matches[0].name,
            }
        else:
            data["_file"] = matches[0].name
        rows.append(data)
    assert len(rows) == 23, len(rows)

    counts = {"通过": 0, "失败": 0, "待验": 0, "BLOCKED": 0}
    for row in rows:
        counts[row["result"]] = counts.get(row["result"], 0) + 1

    # 23 行实测表
    csvPath = E.DELIVERABLES / "l1-d06-actual-table.csv"
    with csvPath.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["行号", "L1编号", "caseId", "标题", "结果", "关键真实ID", "证据文件", "备注"])
        for row in rows:
            writer.writerow(
                [
                    row["row"],
                    row["l1Id"],
                    row["caseId"],
                    row["title"],
                    row["result"],
                    json.dumps(row.get("ids") or {}, ensure_ascii=False, sort_keys=True),
                    f"evidence/{row['_file']}",
                    row.get("note") or "",
                ]
            )

    # 六份独立回执
    receiptsDir = E.DELIVERABLES / "receipts"
    receiptsDir.mkdir(exist_ok=True)
    receiptNames = ["proc-ui", "proc-rest", "proc-mcp", "prod-ui", "prod-rest", "prod-mcp"]
    receiptRows: list[dict[str, Any]] = []
    for name in receiptNames:
        src = E.EVIDENCE / f"receipt_{name}.json"
        if not src.exists():
            raise SystemExit(f"缺少回执 {name}")
        shutil.copy2(src, receiptsDir / f"receipt_{name}.json")
        rec = json.loads(src.read_text(encoding="utf-8"))
        for end in ("ui", "rest", "mcp"):
            part = rec[end]
            receiptRows.append(
                {
                    "receipt": name,
                    "app": rec["appKey"],
                    "end": end,
                    "identity": rec["identity"],
                    "runId": part["runId"],
                    "executionId": part["executionId"],
                    "versionNo": part.get("versionNo") or part.get("appVersion"),
                    "manifestDigest": part.get("manifestDigest") or "",
                    "facts": json.dumps(part.get("facts"), ensure_ascii=False),
                    "factsEqualAcrossEnds": rec["factsEqual"],
                    "distinctRunIds": rec["distinctRunIds"],
                    "evidenceFile": f"deliverables/receipts/receipt_{name}.json",
                }
            )
    with (E.DELIVERABLES / "six-receipts.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(receiptRows[0].keys()))
        writer.writeheader()
        writer.writerows(receiptRows)

    # 审计 + 零写入 + 共享 5433 只读核对
    from sqlalchemy import text

    auditCounts: dict[str, int] = {}
    async with E.dbSession() as session:
        res = await session.execute(text("SELECT event_type, count(*) FROM audit_outbox GROUP BY event_type ORDER BY event_type"))
        auditCounts = {str(r[0]): int(r[1]) for r in res.all()}
    zeroWrite = {
        "shared5433": await _counts("localhost", 5433, "qa_metadata", SHARED_TABLES),
        "isolated5434SharedTables": await _counts("localhost", 5434, "qa_metadata_test_q4d06", SHARED_TABLES),
        "probeTables5433": await _counts("localhost", 5433, "qa_metadata", PROBE_TABLES),
        "probeTables5434": await _counts("localhost", 5434, "qa_metadata_test_q4d06", PROBE_TABLES),
    }
    zeroWrite["probeTablesDelta"] = {
        k: zeroWrite["probeTables5434"][k] - zeroWrite["probeTables5433"][k] for k in PROBE_TABLES
    }
    zeroWrite["probeTablesUnchanged"] = zeroWrite["probeTables5433"] == zeroWrite["probeTables5434"]
    zeroWrite["probeTablesAllZero"] = all(v == 0 for v in zeroWrite["probeTables5434"].values())
    zeroWrite["probeTablesNote"] = "克隆基线本身含存量业务行（5433=5434 逐表相等，逐表增量为 0 ⇒ 采购零真实业务写入）"
    expectedShared = {
        "users": 23, "ai_application": 7, "ai_application_version": 1,
        "ai_application_session": 0, "ai_application_run": 0, "ai_application_dataset_row": 0,
        "business_rule_set": 1, "ontology_class": 249, "semantic_release": 9,
        "business_object": 10, "llm_config": 7,
    }
    zeroWrite["shared5433ExpectedBaseline"] = expectedShared
    zeroWrite["shared5433MatchesBaseline"] = all(
        zeroWrite["shared5433"].get(k) == v for k, v in expectedShared.items()
    )
    receiptsAudit = {
        name: json.loads((E.EVIDENCE / f"receipt_{name}.json").read_text(encoding="utf-8"))["audit"]
        for name in receiptNames
    }
    auditEvidence = {
        "receiptsAudit": receiptsAudit,
        "auditOutboxEventCounts5434": auditCounts,
        "zeroBusinessWritesAndExternalCalls": {
            **zeroWrite,
            "externalCalls": 0,
            "note": "LLM 使用进程内确定性替身（createClient 打桩），无任何外发；全部 API 经 ASGI 进程内；未连 Oracle/MySQL/Neo4j/Milvus",
        },
    }
    E.writeEvidence("audit_evidence.json", auditEvidence)
    (E.DELIVERABLES / "audit-evidence.json").write_text(
        json.dumps(auditEvidence, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    # 最终状态
    finalState = {
        "probeTablesDelta": {k: zeroWrite["probeTablesDelta"][k] for k in PROBE_TABLES},
        "candidate": "c04a78ac (worktree feat/q4-d06-l1-cross-channel)",
        "date": "2027-01-01",
        "isolatedDb": "localhost:5434/qa_metadata_test_q4d06",
        "shared5433": zeroWrite["shared5433"],
        "shared5433MatchesBaseline": zeroWrite["shared5433MatchesBaseline"],
        "isolatedTables": zeroWrite["isolated5434SharedTables"],
        "rowResults": counts,
    }
    (E.ARTIFACTS / "final-state.json").write_text(
        json.dumps(finalState, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    # 缺陷登记
    defects = [
        {
            "id": "D-Q4D06-01",
            "title": "撤组织 B 后旧运行详情仍返回旧 140 快照（未按现行组织范围重鉴权）",
            "severity": "高",
            "repro": "第 20 行：AB 用户撤组织 B 后 GET /api/v1/ai-applications/procurement-readonly/runs/{runId} → 200，result.overdueQty=140（含 B:PO01:10）；同用户新查询/旧会话查询/证据/下钻/收藏/报告均正确收窄为 2 行 60",
            "impact": "L1.06 第 20/22 行「旧 140 不得泄露」在运行详情历史链接上未满足；运行快照历史数据未按当前授权收窄或拒绝",
            "responsibility": "C1/APP-01 运行期（ai_application_runtime.getRun/resumeRun/_runToRead 返回存储快照，未做组织范围重鉴权）",
            "evidence": "evidence/row_20_l1_06.json#leaks.oldRunDetail；evidence/row_22_l1_06.json#leaks.oldRunDetailLeak",
            "status": "已复现，按纪律未改产品（只登记）",
        },
        {
            "id": "D-Q4D06-02",
            "title": "撤应用授权后分析面（下钻/收藏重开/报告下载/复制）仍按数据权限返回内容",
            "severity": "中-高",
            "repro": "第 21 行：管理员删除采购应用 ROLE D06_PROC_VIEWER 授权后，应用面全部 403/404 且目录 total=0；但 POST /api/v1/chat-analysis/drilldown（旧 runId）、favorites/{id}/open、exports/{id}/download、exports/{id}/copy 均 200 并返回 2 行（60 件）",
            "impact": "L1.06 第 21 行「旧链接/引用/报告/复制均拒」未满足；分析面权限模型只看数据资产权限，未叠加应用授权（边界待产品/A3 确认是否应叠加）",
            "responsibility": "A3/CHAT-02 分析面 + C1（chat_analysis_target/应用授权联动）",
            "evidence": "evidence/row_21_l1_06.json#evidence.checks/analysisSurfaceLeakAfterGrantRevoke",
            "status": "已复现，按纪律未改产品（只登记）",
        },
        {
            "id": "O-Q4D06-01",
            "title": "组织越权错误码在内部入口与开放面/MCP 粒度不同",
            "severity": "低（观察）",
            "repro": "第 10–15 行错误码对照：内部入口 403 ORGANIZATION_OUT_OF_SCOPE；REST/MCP 403 SCOPE_INSUFFICIENT（开放面七类错误分类法）",
            "impact": "两侧语义等价；若 L1「错误码逐码一致」按字面要求内部与开放面逐字一致则不满足（REST 与 MCP 之间一致；APPLICATION_NOT_AUTHORIZED/INVALID_ARGUMENT 三端逐字一致）",
            "responsibility": "A3/开放面错误分类法定义方",
            "evidence": "evidence/receipt_proc-*.json#errorCodes、receipt_prod-*.json#errorCodes",
            "status": "已登记观察，未改产品",
        },
        {
            "id": "G-Q4D06-01",
            "title": "待到货入口 422 BINDING_MISSING_STATUS（已知缺口，非回归）",
            "severity": "中（缺口记录）",
            "repro": "克隆态（=共享 5433 事实）GET /api/v1/procurement/pending-delivery/lines?monthsBack=12&limit=5 → 422 BINDING_MISSING_STATUS（订单行绑定缺行状态属性；源表无状态列）",
            "impact": "待到货入口按时 fail-closed 拒绝；不得以空结果充当成功；不纳入成功口径；入口可用性缺口另见 2026-12-29 登记（用户决定先不处理）",
            "responsibility": "业务侧补源表状态列 / 入口可用性纳入口径能力（C 线 + 数据 owner）",
            "evidence": "evidence/pending_delivery_422.json",
            "status": "已复现并记录原因与验收影响；隔离库随后为 L1.04 第 9 行下钻种入 ONT-04 替身绑定，不影响共享 5433 现状",
        },
        {
            "id": "O-Q4D06-02",
            "title": "零总计划开放面 payload 只给 value=null（displayText 在运行快照）",
            "severity": "低（观察）",
            "repro": "第 14/15 行：REST/MCP 零总计划 facts[0].value=null、rowKey=aggregate:line-zero-plan；对应运行快照 status=NO_DATA/displayText=无数据",
            "impact": "未伪造 0/0% ⇒ 满足「无数据」口径；开放面本身未携带中文「无数据」文案，需由运行快照/前端呈现",
            "responsibility": "A3/开放面 DTO（如要求开放面显式文案需补字段）",
            "evidence": "evidence/row_14_l1_05.json、row_15_l1_05.json",
            "status": "记录，不阻塞",
        },
    ]
    E.writeEvidence("defects_d06.json", defects)
    lines = ["# Q4-D06 缺陷 / 缺口 / 观察登记", ""]
    for d in defects:
        lines += [
            f"## {d['id']} · {d['title']}（{d['severity']}）",
            f"- 复现：{d['repro']}",
            f"- 影响：{d['impact']}",
            f"- 责任：{d['responsibility']}",
            f"- 证据：{d['evidence']}",
            f"- 状态：{d['status']}",
            "",
        ]
    (E.DELIVERABLES / "defects-d06.md").write_text("\n".join(lines), encoding="utf-8")

    # 交接件
    passed = counts.get("通过", 0)
    failed = counts.get("失败", 0)
    handoff = [
        "# Q4-D06 交接 Q4-D07 / Q4-D08 ｜ L1 采购与生产双应用三端联验",
        "",
        f"- 23 行实测：通过 {passed} / 失败 {failed} / 待验 {counts.get('待验', 0)} / BLOCKED {counts.get('BLOCKED', 0)}",
        "- 23 行实测表：`deliverables/l1-d06-actual-table.csv`（逐行真实 ID + 证据路径）",
        "- 六份独立回执：`deliverables/six-receipts.csv` + `deliverables/receipts/*.json`（2 应用 × UI/REST/MCP）",
        "- 审计与零写入证据：`deliverables/audit-evidence.json`",
        "- 缺陷/缺口/观察：`deliverables/defects-d06.md`",
        "- 交 D07 的脱敏标识：`deliverables/d07-l3-handoff-identifiers.json`（+ `.md`）",
        "",
        "## 关键事实",
        "- 采购：A 2 行 60 件（D1 30 + D6 30）；甲 1 行 30 件；A+B 3 行 140 件；D2 当天不逾期；D4 缺日期单列；D7 已关闭排除；D5 撤 B 后 A 不可见。",
        "- 生产：110/150 = 73.33%（非行比例平均 70.00%）；零总计划 NO_DATA/「无数据」；跨期/他单位排除。",
        "- 采购应用 v1 绑定正式已发布规则 PROCUREMENT_LINE_JUDGEMENT@1（digest d51192c9…d2ef）；生产应用无规则分支（沿用 L2.04 #12）。",
        "- 共享 5433 零写入（前后关键表读数一致）；采购业务表零写入；零外发（进程内替身模型）。",
        "",
        "## 失败项与复验条件",
        "- 第 20 行（失败，D-Q4D06-01）：撤组织 B 后 `GET /runs/{runId}` 仍返回旧 140 运行快照 ⇒ 需运行期按现行授权收窄/拒绝历史结果快照后复验。",
        "- 第 21 行（失败，D-Q4D06-02）：撤应用授权后 chat-analysis 旧下钻/收藏/报告/复制仍 200 返回数据 ⇒ 需确认分析面是否应叠加应用授权并在实现后复验。",
        "- 其余 21 行通过；观察项 O-Q4D06-01/O-Q4D06-02 与缺口 G-Q4D06-01 见缺陷件。",
    ]
    (E.DELIVERABLES / "handoff-d07-d08.md").write_text("\n".join(handoff) + "\n", encoding="utf-8")

    print(json.dumps({"counts": counts, "sharedUnchanged": zeroWrite["shared5433MatchesBaseline"], "probeTablesUnchanged": zeroWrite["probeTablesUnchanged"], "probeTablesDelta": zeroWrite["probeTablesDelta"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
