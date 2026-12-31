#!/usr/bin/env python3
"""Q4-D01 · 由 D01-R 原 54 行 hooks 生成「就绪条件（环境 / 业务分列）」新表。

原则
----
* **只登记真实授权和签名**：没有任何正式签署的行，业务列一律 `BLOCKED`。
* **环境可用与业务执行分列**：`envStatus` 只描述本包 2026-12-31 实测到的资源事实，
  不写「通过」；`businessStatus` 只描述批准/签署是否到位。
* 不改写原 R18 台账（L1/L2/L3.csv 的 `result` 仍为「待验」），只产出新表。
"""
from __future__ import annotations

import csv
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SRC = REPO / "Harness/changes/2026-12-29-v10-d01/deliverables/r18-ledger-hooks.csv"
OUT = (
    REPO
    / "Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables"
    / "r18-hooks-readiness-q4d01.csv"
)

# blocker → (环境列事实, 业务列结论, 缺失审批项)
BLOCKER_MAP = {
    "BLOCKED_IDENTITY": (
        "ENV_PARTIAL：共享库只有 admin/user 两档角色（5433 qa_metadata roles=2），"
        "无 role=purchaser/legal/评审 等业务角色码；l3_acl=0 行",
        "BLOCKED：业务签核角色无平台身份可复核",
        "A-01 身份映射; A-10 最小权限只读账号",
    ),
    "BLOCKED_APP_AUTH": (
        "ENV_BLOCKED：ai_application 无 procurement-readonly / production-plan-attainment"
        "（7 条 app_key=001~007 且 active_version_id 全为 NULL）；ai_application_grant=0 行",
        "BLOCKED：两真实应用与三渠道入口未发布",
        "A-09 两应用三渠道回执授权",
    ),
    "BLOCKED_APPROVAL": (
        "ENV_AVAILABLE：5434/5433 只读可达；环境不构成阻断",
        "BLOCKED：题库/口径未签核（40 题 0/40、12 争议 0/12、11 占位 0/11）",
        "A-01 40 题签核; A-02 12 争议; A-03 11 占位",
    ),
    "BLOCKED_APPROVED_RULES": (
        "ENV_BLOCKED：approved-rules.json rules=[]；business_rule_set=0 行；"
        "semantic_release 无批准人字段（仅 created_by/status）",
        "BLOCKED：无可执行的获准已发布规则",
        "A-12 获准已发布业务规则（四眼）",
    ),
    "BLOCKED_MODEL": (
        "ENV_PARTIAL：5433 llm_config 7 行 / 4 active（仅登记模型名与启停）；"
        "无「获准端点与凭据」授权登记",
        "BLOCKED：模型调用未获授权登记",
        "A-11 真实模型凭据与配置",
    ),
    "BLOCKED_ANCHOR": (
        "ENV_AVAILABLE：文档目录含 DOC-EVAL-001(L1)/002(L2)（5433 ACTIVE）；"
        "但无 ≥L2 密级授权身份（普通用户仅 L0/L1）",
        "BLOCKED：锚点真值与原件未获授权",
        "A-04 PDF 锚点与条款真值; A-05 Excel 锚点授权",
    ),
    "-": (
        "ENV_AVAILABLE：技术环境不构成阻断",
        "BLOCKED：无任何一栏正式签署；准备就绪 ≠ 业务执行通过",
        "A-15 四方最终签认（待 D06 汇总后）",
    ),
}

HEADER = [
    "ledgerFile",
    "ledgerRow",
    "chainId",
    "step",
    "ledgerRole",
    "envStatus",
    "envFact20261231",
    "businessStatus",
    "requiredApprovals",
    "readiness",
    "note",
]


def main() -> int:
    with SRC.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    out: list[dict[str, str]] = []
    for row in rows:
        blockers = [
            b for b in row["prereqBlockers"].split(";") if b and b != "-"
        ]
        if not blockers:
            blockers = ["-"]
        envFacts = []
        approvals = []
        for blocker in blockers:
            env, biz, appr = BLOCKER_MAP[blocker]
            envFacts.append(f"[{blocker}] {env}")
            approvals.append(appr)
        envStatus = "ENV_BLOCKED" if any(
            b in {"BLOCKED_APP_AUTH", "BLOCKED_APPROVED_RULES"} for b in blockers
        ) else ("ENV_PARTIAL" if any("ENV_PARTIAL" in f for f in envFacts) else "ENV_AVAILABLE")
        readiness = "PREREQ_BLOCKED" if blockers != ["-"] else "ENV_READY_BUT_UNSIGNED"
        out.append(
            {
                "ledgerFile": row["ledgerFile"],
                "ledgerRow": row["ledgerRow"],
                "chainId": row["chainId"],
                "step": row["step"],
                "ledgerRole": row["ledgerRole"],
                "envStatus": envStatus,
                "envFact20261231": " ｜ ".join(envFacts),
                "businessStatus": "BLOCKED（无正式签署）",
                "requiredApprovals": "; ".join(approvals),
                "readiness": readiness,
                "note": "环境可用与业务执行分列；R18 原行 result 保持「待验」，本表不改原台账",
            }
        )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(out)
    print(f"写出 {len(out)} 行 → {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
