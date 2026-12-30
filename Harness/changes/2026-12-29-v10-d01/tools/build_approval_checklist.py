"""D01 · 审批/授权清单生成器（只读汇总既有证据，不代签）。

从仓库既有 R17/R13/R18/R19 证据与 D01 实测产物生成
`deliverables/approval-checklist.csv` 与 `deliverables/approval-register.json`：

- 每项给出：请求范围、应有数量、已批准数量、状态（PASS/BLOCKED/NOT_STARTED）、
  责任人（角色 + ref）、待办、阻断下游、依据文件、证据引用。
- 纪律：**不伪造授权、不代签**；无批准证据一律 BLOCKED/NOT_STARTED，数量按实测统计。
- 唯一 PASS 项为 D01 本包在**隔离环境**内已完成的准备（环境/测试身份），
  并明确标注「仅隔离环境，不替代业务签认」。

用法
----
    python3 tools/build_approval_checklist.py \\
        --repo-root ../.. --out-csv deliverables/approval-checklist.csv \\
        --out-json deliverables/approval-register.json
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

R17 = "Harness/changes/2026-12-27-v152-r17"
R13 = "Harness/changes/2026-12-27-v152-r13"
R18 = "Harness/changes/2026-12-27-v152-r18"
R19 = "Harness/changes/2026-12-27-v152-r19"
R20 = "Harness/changes/2026-12-27-v152-r20"
D01 = "Harness/changes/2026-12-29-v10-d01"

COLUMNS = [
    "id",
    "item",
    "scope",
    "requiredQty",
    "approvedQty",
    "status",
    "ownerRole",
    "ownerRef",
    "pendingAction",
    "blockingDownstream",
    "evidenceRef",
    "requestedOn",
    "note",
]


def _readCsv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _ownerSummary(rows: list[dict[str, str]], ownerKey: str) -> tuple[list[str], list[str]]:
    owners = sorted({r.get(ownerKey, "") for r in rows if r.get(ownerKey)})
    refs = sorted({r.get("owner", "") for r in rows if r.get("owner")})
    return owners, refs


def build(repoRoot: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    r17 = repoRoot / R17
    pending = _readCsv(r17 / "pending-signatures.csv")
    disputes = _readCsv(r17 / "disputes.csv")
    anchors = _readCsv(r17 / "anchors.csv")
    roster = _readCsv(r17 / "roster-diff.csv")
    approvedRules = json.loads((repoRoot / R13 / "approved-rules.json").read_text(encoding="utf-8"))
    r18 = repoRoot / R18
    l1 = _readCsv(r18 / "L1.csv")
    l2 = _readCsv(r18 / "L2.csv")
    l3 = _readCsv(r18 / "L3.csv")
    r19 = repoRoot / R19
    dialect = _readCsv(r19 / "dialect-execution-record.csv")
    semantic = _readCsv(r19 / "semantic-accuracy.csv")

    approvedCases = [r for r in pending if r.get("review_status") == "approved"]
    placeholders = [r for r in pending if r.get("truth_placeholder", "").strip().lower() in ("yes", "true", "y")]
    ruled = [r for r in disputes if r.get("status") and r.get("status") != "未裁定"]
    anchorVerified = [r for r in anchors if r.get("anchor_status") == "verified_anchor_truth_pending"]
    anchorBlocked = [r for r in anchors if r.get("anchor_status") == "blocked_anchor_unverifiable"]
    pgPassCount = sum(
        1 for r in dialect if r.get("executionStatus") == "ok" and r.get("executed") == "yes"
    )
    oracleRows = [r for r in dialect if "oracle" in r.get("dialect", "").lower()]
    mysqlRows = [r for r in dialect if "mysql" in r.get("dialect", "").lower()]
    rules = approvedRules.get("rules", [])

    signerCounts = Counter(r.get("signer_role", "") for r in pending)
    disputeOwners, _ = _ownerSummary(disputes, "business_owner")
    signerRoles = sorted(signerCounts)

    def row(
        itemId: str,
        item: str,
        scope: str,
        required: int | str,
        approved: int | str,
        status: str,
        ownerRole: str,
        ownerRef: str,
        pendingAction: str,
        blocking: str,
        evidenceRef: str,
        note: str = "",
    ) -> dict[str, Any]:
        return {
            "id": itemId,
            "item": item,
            "scope": scope,
            "requiredQty": required,
            "approvedQty": approved,
            "status": status,
            "ownerRole": ownerRole,
            "ownerRef": ownerRef,
            "pendingAction": pendingAction,
            "blockingDownstream": blocking,
            "evidenceRef": evidenceRef,
            "requestedOn": "2026-12-29",
            "note": note,
        }

    items: list[dict[str, Any]] = [
        row(
            "A-00",
            "D01 隔离环境与隔离测试身份准备（本包已完成项）",
            "隔离后端 18001 / 前端 5181 / PG 5434 qa_metadata_test_d01 / Milvus qa_d01 / Neo4j 7688 / MySQL demo 只读 / 6 个隔离身份",
            6,
            6,
            "PASS",
            "D01 环境准备方（本包）",
            "d01-env-prep",
            "维持隔离边界；不得把隔离合成身份当业务签认或生产账号",
            "各线实测 / K",
            f"{D01}/deliverables/environment-inventory.json; {D01}/deliverables/identity-matrix.json; {D01}/deliverables/role-verification.json; {D01}/evidence/env-probe.json",
            "仅隔离环境；14/14 角色/撤权/回滚实测通过；环境探针 8/8 PASS",
        ),
        row(
            "A-01",
            "融合问答 40 题业务签核（真值与口径）",
            "FUSION-001～040；逐题 reviewer_ref + 批准/修改/驳回",
            40,
            len(approvedCases),
            "BLOCKED",
            "；".join(signerRoles),
            "procurement-domain-owner（采购业务/法务合同/安全权限/数据口径/会话产品 + QA 评测落账）",
            "各签核角色逐题签核并回写审批册 reviewer_ref；占位题先给真值或驳回；争议先裁定",
            "G2 / A03 / A04 / D03 / D04 / D06",
            f"{R17}/pending-signatures.csv; {R17}/pending-signatures.md; {R17}/roster-diff.csv",
            f"当前 candidate={len(pending)}，approved={len(approvedCases)}；不得代签",
        ),
        row(
            "A-02",
            "12 项口径争议裁定",
            "Q1～Q12（金额含税、逾期起算、净未交、跨组织可见性、条款真值等）",
            len(disputes),
            len(ruled),
            "BLOCKED",
            "；".join(disputeOwners),
            "采购业务负责人 / 法务合同负责人 / 数据口径负责人 / 安全权限负责人 / 会话产品负责人",
            "逐项裁定并回写审批册 §5；涉及规则须登记获准规则版本与有效期",
            "G2 / A03 / A04 / D03 / D04",
            f"{R17}/disputes.csv",
            f"当前未裁定={len(disputes) - len(ruled)}",
        ),
        row(
            "A-03",
            "11 道占位题真值或驳回",
            "; ".join(r["case_id"] for r in placeholders),
            len(placeholders),
            0,
            "BLOCKED",
            "采购业务负责人 / 法务合同负责人（Q9）等对应签核角色",
            "procurement-domain-owner",
            "由对应签核角色给出真值或书面驳回；deny 题不得补真值",
            "G2 / A03 / A04",
            f"{R17}/pending-signatures.csv; {R17}/roster-diff.csv",
            f"占位题 {len(placeholders)} 题；quote 真值不可编造",
        ),
        row(
            "A-04",
            "PDF 锚点与条款真值（R17 anchors）",
            "FUSION-013～020（contract_001.pdf / contract_002.pdf，页级/条款锚点）",
            len(anchors),
            len(anchorVerified),
            "BLOCKED",
            "C 线（原件版本/锚点）+ 法务 / 合同负责人（Q9）+ A04（量纲 O-6）",
            "procurement-domain-owner",
            "法务确认 013～015 真值与量纲；C 线为 015～020 提供含条款锚点的授权原件；不补造页码",
            "G2 / C03 / A03 / A04 / D03",
            f"{R17}/anchors.csv",
            f"verified_anchor_truth_pending={len(anchorVerified)}，blocked_anchor_unverifiable={len(anchorBlocked)}",
        ),
        row(
            "A-05",
            "Excel/表格可定位锚点授权（C03）",
            "授权 Excel/表格样本的单元格/段落锚点映射（corpus 有 spreadsheet_*.xlsx / excel_*.docx，但无已授权 Excel 锚点真值）",
            0,
            0,
            "BLOCKED",
            "C 线（文档引用锚点）+ 业务/文档提供方",
            "c03-anchor-owner",
            "业务方提供授权 Excel 样本及目录/版本/可见范围；C03 建立可定位锚点并核对（不补造）",
            "C03 / A03 / D03 / K",
            f"{R17}/anchors.csv; backend/scripts/eval/corpus/（现有样本未授权 Excel 锚点）",
            "当前零授权 Excel 锚点样本",
        ),
        row(
            "A-06",
            "R19 三数据库授权：Oracle 15 / MySQL 15（PG 15 已有参照）",
            "Oracle 隔离实例 + INT06/INT06_OTHER owner + 只读/装载账号；MySQL 隔离实例 int06/int06_other（不得用 wms_demo 演示源）；Oracle 11g 适用性裁定",
            30,
            0,
            "BLOCKED",
            "DBA / 业务负责人 / 发布负责人（Oracle 11g 裁定）",
            "dba-owner",
            "DBA 提供两套获准隔离实例与 owner/只读装载账号；发布负责人裁定 Oracle 11g；按 R19 handover §3.2 跑 30 行",
            "G3 / B04 / D06",
            f"{R19}/handover-r19.md; {R19}/dialect-execution-record.csv; {R19}/oracle-11g-not-applicable.md",
            f"PG 15 已有参照（PASS rows={pgPassCount}）；Oracle rows={len(oracleRows)}、MySQL rows={len(mysqlRows)} 待验",
        ),
        row(
            "A-07",
            "R19 确认语义集 300 题 + 语义识别率输入",
            "300 道已确认样本（questionId/confirmedIntent/independentTruth/approvedBy/approvalStatus）",
            300,
            0,
            "BLOCKED",
            "A5 / 业务负责人",
            "a5-owner; business-owner",
            "业务负责人 + A5 提供并冻结 300 题批准语义集；semantic-accuracy 当前输入为空",
            "G3 / B04 / D06",
            f"{R19}/semantic-accuracy.csv; {R19}/handover-r19.md",
            "语义识别率当前 unknown（空集，不得当 0 或通过）",
        ),
        row(
            "A-08",
            "G5 500 题（含 ≥100 融合题）",
            "500 道批准题含至少 100 道融合题；G3 名册扩容 + 退化裁决 + 唯一题数报告",
            500,
            0,
            "BLOCKED",
            "D 总控 / 四线 / 业务负责人",
            "d-controller; business-owner",
            "业务负责人确认样本；D 总控汇总扩容与退化裁决",
            "G5 / D06",
            f"{R18}/G1-G5.md",
            "未具备；不得用其他集合无依据凑数",
        ),
        row(
            "A-09",
            "两真实应用 × UI/REST/MCP 六份回执入口授权",
            "procurement-readonly 与 production-plan-attainment：应用发布配置、真实身份、三渠道入口与回执",
            6,
            0,
            "BLOCKED",
            "采购负责人 / 生产负责人 / 发布负责人 / 应用 owner",
            "procurement-owner; production-owner; release-owner",
            "发布负责人提供两真实应用与三渠道入口；业务负责人确认真值（采购 60/140；生产 73.33%）",
            "G4 / D04 / D05 / D06",
            f"{R18}/chain-index.csv; {R18}/L1.csv",
            "隔离先验回执不等于正式授权回执",
        ),
        row(
            "A-10",
            "Oracle/MySQL 业务库最小权限只读账号（正式验收）",
            "THBI Oracle / SRM-TH-01 MySQL 的只读最小权限账号；仅连接性探针已用平台既有凭据",
            2,
            0,
            "BLOCKED",
            "DBA / 安全负责人",
            "dba-owner; security-owner",
            "DBA 开通只读最小权限账号并按环境变量注入；禁止复用管理员/高权账号",
            "B02 / D03 / D04 / 安全验收",
            f"{D01}/evidence/env-probe.json; {D01}/deliverables/datasource-matrix.json",
            "平台既有账号连通性 PASS ≠ 最小权限只读账号已授权；本地 demo qa_readonly 只读已实测",
        ),
        row(
            "A-11",
            "真实模型凭据与模型配置",
            "d01 隔离库 llm_config 为空；真实模型凭据/端点（R13/R17 记录 8888 无 key 401）",
            1,
            0,
            "BLOCKED",
            "环境方 / A 线",
            "env-owner; a-line",
            "环境方提供获准模型端点与凭据（经环境变量注入，不落库明文）；配置到隔离库后再跑建模/融合",
            "L2.01 / A03 / A04 / D03",
            f"{D01}/deliverables/environment-inventory.json; {R18}/G1-G5.md",
            "llm_config rows=0；embedding_provider 有 3 条（仅 1 条 active），不等于 LLM 可用",
        ),
        row(
            "A-12",
            "正式获准已发布业务规则",
            "R13 approved-rules.json rules[]（规则号/正式版/生效起止 UTC/批准人/来源）",
            1,
            0,
            "BLOCKED",
            "业务负责人 + 独立授权人（四眼）+ B2 / D1",
            "business-owner; independent-approver",
            "独立授权人审批并发布规则；四眼（≠创建人）；回填 rules[] 后通知 A5 重跑",
            "L2.02 / L2.04 / G2 / A04 / D03 / D04",
            f"{R13}/approved-rules.json",
            f"rules 数量={len(rules)}（空表）；草稿不得当作可执行版本",
        ),
        row(
            "A-13",
            "恢复演练窗口 / 快照 / 回滚授权",
            "G1/G5 最终版本恢复、重建/回滚、健康校验与独立恢复窗口",
            1,
            0,
            "BLOCKED",
            "发布负责人 / 运维",
            "release-owner; ops-owner",
            "授权独立恢复窗口与快照/回滚权限；按 rollback / 恢复对账执行并留耗时证据",
            "G1 / G5 / B05 / D06",
            f"{R18}/G1-G5.md; {R18}/恢复对账.md",
            "未授权、未执行；不破坏生产",
        ),
        row(
            "A-14",
            "R20 四组 12 份性能记录的独立资源配额",
            "4 套独立实例（不同端口/库/开关指纹）与 ABCD/DCBA/BADC 三轮执行资源",
            4,
            0,
            "BLOCKED",
            "环境方 / B05",
            "env-owner; b05-owner",
            "K 冻结后由环境方按 resource-plan 分配 4 套隔离实例；B05 用 int08_group_runner 跑 12 份记录",
            "G1 / G5 / B05 / D06",
            f"{D01}/deliverables/environment-inventory.json; {R20}/summary.md",
            "D01 仅预置单套隔离实例；主机 18C/64G/250GiB 可用，四组需单独分配",
        ),
        row(
            "A-15",
            "业务 / 维护者 / 安全 / 发布最终签认",
            "UI-G1、R18.G1–G5、D06 最终发布冻结判断签认",
            1,
            0,
            "NOT_STARTED",
            "项目维护者 / 业务负责人 / 安全·运维负责人",
            "project-maintainer; business-owner; security-ops-owner",
            "D06 汇总证据后由四方签署；不得预填签名",
            "UI-G1 / G1–G5 / 生产发布",
            f"{R18}/G1-G5.md; 03_验收与证据总表.md",
            "最终签认由 D06 执行；D01 不代签",
        ),
    ]

    register = {
        "tool": "D01 build_approval_checklist",
        "generatedAt": "2026-12-29",
        "policy": "只登记真实批准；无批准证据一律 BLOCKED/NOT_STARTED；不伪造授权、不代签、不默认用管理员替代普通用户",
        "stats": {
            "r17PendingTotal": len(pending),
            "r17Approved": len(approvedCases),
            "r17Placeholders": len(placeholders),
            "r17DisputesTotal": len(disputes),
            "r17DisputesRuled": len(ruled),
            "r17AnchorsTotal": len(anchors),
            "r17AnchorsVerifiedTruthPending": len(anchorVerified),
            "r17AnchorsBlockedUnverifiable": len(anchorBlocked),
            "r13ApprovedRules": len(rules),
            "r18LedgerRows": {"L1": len(l1), "L2": len(l2), "L3": len(l3), "total": len(l1) + len(l2) + len(l3)},
            "r19DialectRows": len(dialect),
            "r19PgPassRows": pgPassCount,
            "r19OracleRows": len(oracleRows),
            "r19MysqlRows": len(mysqlRows),
            "r19SemanticRows": len(semantic),
        },
        "items": items,
    }
    return items, register


def writeCsv(items: list[dict[str, Any]], outPath: Path) -> None:
    outPath.parent.mkdir(parents=True, exist_ok=True)
    with outPath.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for item in items:
            writer.writerow({k: item.get(k, "") for k in COLUMNS})


def main() -> int:
    parser = argparse.ArgumentParser(description="D01 审批/授权清单生成器（只读汇总）")
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--out-csv", required=True)
    parser.add_argument("--out-json", required=True)
    args = parser.parse_args()
    repoRoot = Path(args.repo_root).resolve()
    items, register = build(repoRoot)
    writeCsv(items, Path(args.out_csv))
    outJson = Path(args.out_json)
    outJson.parent.mkdir(parents=True, exist_ok=True)
    outJson.write_text(json.dumps(register, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(register["stats"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
