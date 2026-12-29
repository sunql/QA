"""D01 · evidence-index 与 R18 台账挂接覆盖表生成器。

产出
----
1. `deliverables/evidence-index.csv`：本包全部证据/产物/历史引用的统一索引
   （字段见 `deliverables/evidence-index-convention.md`），每行计算真实 sha256。
2. `deliverables/r18-ledger-hooks.csv`：按原 R18 预置台账 54 行（L1 23 / L2 17 / L3 14）
   逐行生成 D01 前置证据挂接覆盖表；**不修改原 R18 CSV**，原行 result 保持「待验」。

纪律
----
- 只读扫描；不写目标库；不改历史证据原貌；输出不含口令/token。
- 实际环境证据（env_actual）与代码历史证据（code_history）分列不同 evidenceClass。
- 确定性：同输入重复运行得到相同 evidenceId 与 hooks 行。

用法
----
    python3 tools/build_evidence_index.py --repo-root ../../../.. \\
        --out-index deliverables/evidence-index.csv \\
        --out-hooks deliverables/r18-ledger-hooks.csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CHANGE_REL = "Harness/changes/2026-12-29-v10-d01"
R18_REL = "Harness/changes/2026-12-27-v152-r18"
R17_REL = "Harness/changes/2026-12-27-v152-r17"
R13_REL = "Harness/changes/2026-12-27-v152-r13"
R19_REL = "Harness/changes/2026-12-27-v152-r19"
R20_REL = "Harness/changes/2026-12-27-v152-r20"

ENVIRONMENT = (
    "D01 isolated: frontend http://localhost:5181 → backend http://127.0.0.1:18001; "
    "PG 5434/qa_metadata_test_d01 (alembic 0234); Milvus qa_d01; Neo4j 7688; "
    "MySQL demo 3306/wms_demo (qa_readonly); shared 5173/8000/5433 read-only observed"
)

#: 本包文件规约：rel(相对 change dir) → 元数据（ID 固定，顺序确定）
LOCAL_SPECS: dict[str, dict[str, str]] = {
    "evidence/env-probe.json": {
        "id": "D01-E-001",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "d01_admin_a（API health）; d01_buyer_proc（MySQL RO）",
        "command": "env_probe.py --out evidence/env-probe.json --with-business-datasources",
        "runId": "d01-env-probe-20261229",
        "chainId": "R18-CH-L1-PROC;R18-CH-L1-PROD;R18-CH-L1-CROSS;R18-CH-L2-DISCOVERY;"
        "R18-CH-L2-RULE;R18-CH-L2-ONTO;R18-CH-L2-EVAL;R18-CH-L3-FEEDBACK",
        "result": "PASS 8/8",
        "relatedLedger": "r18-ledger-hooks.csv（全部 54 行环境前置）",
        "note": "只读探针：8 项 PASS（API/隔离 PG/共享 PG 只读/Milvus/MinIO/Neo4j/MySQL RO 写拒绝/业务库连接性）",
    },
    "evidence/env-probe.log": {
        "id": "D01-E-002",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "-",
        "command": "同 D01-E-001（原始 stdout+exit=0）",
        "runId": "d01-env-probe-20261229",
        "chainId": "",
        "result": "exit=0",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "env_probe 原始日志（脱敏，无口令）",
    },
    "evidence/environment-inventory.log": {
        "id": "D01-E-003",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "admin_a（菜单计数引用 role-verification）",
        "command": "capture_inventory.py --out deliverables/environment-inventory.json ...",
        "runId": "d01-inventory-20261229",
        "chainId": "",
        "result": "exit=0",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "环境清单采集原始日志",
    },
    "deliverables/environment-inventory.json": {
        "id": "D01-E-004",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "-",
        "command": "capture_inventory.py（只读）",
        "runId": "d01-inventory-20261229",
        "chainId": "",
        "result": "errors=[]",
        "relatedLedger": "r18-ledger-hooks.csv（环境/开关/入口前置）",
        "note": "候选 SHA/镜像/连接/迁移状态/模型配置/菜单开关/浏览器入口/资源快照（不含密钥）",
    },
    "evidence/role-verification.log": {
        "id": "D01-E-005",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "admin_a; admin_b; buyer_proc; legal_proc; user_plain; reviewer_b",
        "command": "verify_identity_matrix.py --datasource-id 1 --grants-file deliverables/datasource-matrix.json",
        "runId": "d01-role-verify-20261229",
        "chainId": "R18-CH-L1-PROC;R18-CH-L1-PROD;R18-CH-L1-CROSS;R18-CH-L3-FEEDBACK",
        "result": "PASS 14/14; exit=0",
        "relatedLedger": "r18-ledger-hooks.csv（角色/撤权前置）",
        "note": "角色/权限/撤权/回滚实测原始日志",
    },
    "deliverables/role-verification.json": {
        "id": "D01-E-006",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "admin_a; admin_b; buyer_proc; legal_proc; user_plain; reviewer_b",
        "command": "verify_identity_matrix.py（真实 HTTP + 真实 PG）",
        "runId": "d01-role-verify-20261229",
        "chainId": "R18-CH-L1-PROC;R18-CH-L1-PROD;R18-CH-L1-CROSS;R18-CH-L3-FEEDBACK",
        "result": "PASS 14/14",
        "relatedLedger": "r18-ledger-hooks.csv（identity 映射）",
        "note": "含撤权→回滚序列（并集语义、表级授权撤销/恢复）",
    },
    "deliverables/role-matrix.csv": {
        "id": "D01-E-007",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "6 个隔离身份",
        "command": "verify_identity_matrix.py --out-csv",
        "runId": "d01-role-verify-20261229",
        "chainId": "",
        "result": "6 rows",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "逐身份基线快照（角色/组织/菜单/数据源/有效授权）",
    },
    "deliverables/identity-matrix.json": {
        "id": "D01-E-008",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "6 个隔离身份",
        "command": "provision_identities.py --out deliverables/identity-matrix.json",
        "runId": "d01-provision-identities-20261229",
        "chainId": "",
        "result": "PASS 6/6",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "身份/组织/角色/菜单授权与撤权回滚计划（不含口令）",
    },
    "deliverables/datasource-matrix.json": {
        "id": "D01-E-009",
        "class": "env_actual",
        "stage": "isolated_actual",
        "role": "buyer_proc（全量）; legal_proc（子集）",
        "command": "provision_datasource.py --out deliverables/datasource-matrix.json",
        "runId": "d01-provision-datasource-20261229",
        "chainId": "",
        "result": "PASS（introspect PASS；角色授权 PASS）",
        "relatedLedger": "r18-ledger-hooks.csv（数据域前置）",
        "note": "MySQL demo 只读源 + visible_roles + 表级授权（legacy）",
    },
    "deliverables/role-permission-matrix.md": {
        "id": "D01-E-010",
        "class": "deliverable",
        "stage": "package_artifact",
        "role": "6 个隔离身份",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "汇总（引用 D01-E-006）",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "角色/权限/数据域/撤权/回滚矩阵（人读版）",
    },
    "deliverables/approval-checklist.csv": {
        "id": "D01-E-011",
        "class": "deliverable",
        "stage": "package_artifact",
        "role": "-",
        "command": "build_approval_checklist.py（从 R17/R13/R18/R19 证据只读汇总）",
        "runId": "d01-approval-20261229",
        "chainId": "",
        "result": "16 项：1 PASS（A-00 隔离准备）/ 14 BLOCKED / 1 NOT_STARTED",
        "relatedLedger": "r18-ledger-hooks.csv（prereqBlockers 来源）",
        "note": "审批/授权清单（不代签）",
    },
    "deliverables/approval-register.json": {
        "id": "D01-E-012",
        "class": "deliverable",
        "stage": "package_artifact",
        "role": "-",
        "command": "build_approval_checklist.py --out-json",
        "runId": "d01-approval-20261229",
        "chainId": "",
        "result": "统计口径（40/0/11；12/0；anchors 8；rules 0；54 行；R19 45 行）",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "审批清单统计与依据",
    },
    "deliverables/approval-checklist.md": {
        "id": "D01-E-013",
        "class": "deliverable",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "汇总",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "审批清单人读版",
    },
    "deliverables/evidence-index-convention.md": {
        "id": "D01-E-014",
        "class": "deliverable",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "约定",
        "relatedLedger": "r18-ledger-hooks.csv",
        "note": "公共 evidence-index 约定（各线共用）",
    },
    "tools/env_probe.py": {
        "id": "D01-T-001",
        "class": "tool",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "只读环境探针（修复 asyncio import 与本地代理 502）",
    },
    "tools/provision_identities.py": {
        "id": "D01-T-002",
        "class": "tool",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "隔离身份开通（幂等；口令仅环境变量）",
    },
    "tools/provision_datasource.py": {
        "id": "D01-T-003",
        "class": "tool",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "隔离只读业务源登记 + 表级授权",
    },
    "tools/verify_identity_matrix.py": {
        "id": "D01-T-004",
        "class": "tool",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "角色/权限/撤权/回滚实测",
    },
    "tools/capture_inventory.py": {
        "id": "D01-T-005",
        "class": "tool",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "只读环境清单采集",
    },
    "tools/build_approval_checklist.py": {
        "id": "D01-T-006",
        "class": "tool",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "审批/授权清单生成器",
    },
    "tools/build_evidence_index.py": {
        "id": "D01-T-007",
        "class": "tool",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "evidence-index + R18 hooks 生成器",
    },
    "baseline.md": {
        "id": "D01-R-001",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "六件套：基线",
    },
    "design.md": {
        "id": "D01-R-002",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "六件套：设计",
    },
    "tasks.md": {
        "id": "D01-R-003",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "六件套：任务拆解",
    },
    "verification.md": {
        "id": "D01-R-004",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "六件套：验收与证据",
    },
    "rollback.md": {
        "id": "D01-R-005",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "六件套：回退与清理",
    },
    "summary.md": {
        "id": "D01-R-006",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "六件套：总结与交接",
    },
    "runbook.md": {
        "id": "D01-R-007",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "隔离环境运行手册",
    },
    "blockers.md": {
        "id": "D01-R-008",
        "class": "report",
        "stage": "package_artifact",
        "role": "-",
        "command": "-",
        "runId": "-",
        "chainId": "",
        "result": "-",
        "relatedLedger": "-",
        "note": "阻塞项、责任人与下游可用范围",
    },
}

HISTORICAL_SPECS: list[dict[str, str]] = [
    {
        "id": "D01-H-001",
        "path": f"{R17_REL}/pending-signatures.csv",
        "chainId": "R18-CH-L2-EVAL;R18-CH-L2-DISCOVERY",
        "result": "40 rows; approved 0; placeholders 11",
        "note": "R17 待签单（保留原貌，只读引用）",
    },
    {
        "id": "D01-H-002",
        "path": f"{R17_REL}/disputes.csv",
        "chainId": "R18-CH-L2-EVAL;R18-CH-L2-RULE",
        "result": "12 rows; 未裁定 12",
        "note": "R17 争议台账（只读）",
    },
    {
        "id": "D01-H-003",
        "path": f"{R17_REL}/anchors.csv",
        "chainId": "R18-CH-L2-ONTO;R18-CH-L2-EVAL",
        "result": "8 rows; verified_truth_pending 2; blocked_unverifiable 6",
        "note": "R17 PDF 锚点核验（只读）",
    },
    {
        "id": "D01-H-004",
        "path": f"{R17_REL}/pending-signatures.md",
        "chainId": "R18-CH-L2-EVAL",
        "result": "待签说明",
        "note": "R17 待签单说明（只读）",
    },
    {
        "id": "D01-H-005",
        "path": f"{R17_REL}/roster-diff.csv",
        "chainId": "R18-CH-L2-EVAL",
        "result": "40 rows",
        "note": "R17 名册差异（只读）",
    },
    {
        "id": "D01-H-006",
        "path": f"{R17_REL}/o-issues-ledger.csv",
        "chainId": "R18-CH-L2-EVAL",
        "result": "O-1～O-18/N1/N2 台账",
        "note": "R17 问题台账（只读）",
    },
    {
        "id": "D01-H-007",
        "path": f"{R13_REL}/approved-rules.json",
        "chainId": "R18-CH-L2-RULE;R18-CH-L1-PROC",
        "result": "rules=[]（空表）",
        "note": "R13 获准规则登记（只读）",
    },
    {
        "id": "D01-H-008",
        "path": f"{R18_REL}/L1.csv",
        "chainId": "R18-CH-L1-PROC;R18-CH-L1-PROD;R18-CH-L1-CROSS",
        "result": "23 rows; result=待验",
        "note": "R18 预置 L1 台账（原样保留，不改结构）",
    },
    {
        "id": "D01-H-009",
        "path": f"{R18_REL}/L2.csv",
        "chainId": "R18-CH-L2-DISCOVERY;R18-CH-L2-RULE;R18-CH-L2-ONTO;R18-CH-L2-EVAL",
        "result": "17 rows; result=待验",
        "note": "R18 预置 L2 台账（原样保留）",
    },
    {
        "id": "D01-H-010",
        "path": f"{R18_REL}/L3.csv",
        "chainId": "R18-CH-L3-FEEDBACK",
        "result": "14 rows; result=待验",
        "note": "R18 预置 L3 台账（原样保留）",
    },
    {
        "id": "D01-H-011",
        "path": f"{R18_REL}/chain-index.csv",
        "chainId": "R18-CH-L1-PROC;R18-CH-L1-PROD;R18-CH-L1-CROSS;R18-CH-L2-DISCOVERY;"
        "R18-CH-L2-RULE;R18-CH-L2-ONTO;R18-CH-L2-EVAL;R18-CH-L3-FEEDBACK",
        "result": "10 chainIds",
        "note": "R18 链索引（只读）",
    },
    {
        "id": "D01-H-012",
        "path": f"{R18_REL}/evidence-index.csv",
        "chainId": "",
        "result": "R18 原始证据索引（E-00～E-50）",
        "note": "历史证据索引（只读，不覆盖）",
    },
    {
        "id": "D01-H-013",
        "path": f"{R18_REL}/G1-G5.md",
        "chainId": "G1;G2;G3;G4;G5",
        "result": "G1–G5 通过=0（阻断/待验）",
        "note": "R18 G1–G5 判定（只读）",
    },
    {
        "id": "D01-H-014",
        "path": f"{R19_REL}/dialect-execution-record.csv",
        "chainId": "G3",
        "result": "45 rows; PG 15 ok; Oracle 15 / MySQL 15 not_executed",
        "note": "R19 三库记录（只读）",
    },
    {
        "id": "D01-H-015",
        "path": f"{R19_REL}/semantic-accuracy.csv",
        "chainId": "G3",
        "result": "denominator=unknown",
        "note": "R19 语义识别率空集 unknown（只读）",
    },
    {
        "id": "D01-H-016",
        "path": f"{R19_REL}/handover-r19.md",
        "chainId": "G3",
        "result": "R19 契约与两库复跑命令",
        "note": "R19 交接（只读）",
    },
    {
        "id": "D01-H-017",
        "path": f"{R20_REL}/summary.md",
        "chainId": "G1;G5",
        "result": "四组 12 份记录待验",
        "note": "R20 归档（只读）",
    },
    {
        "id": "D01-H-018",
        "path": f"{R20_REL}/group-matrix.csv",
        "chainId": "G1;G5",
        "result": "四组矩阵模板/记录（只读）",
        "note": "R20 分组矩阵（只读）",
    },
    {
        "id": "D01-H-019",
        "path": f"{R18_REL}/恢复对账.md",
        "chainId": "G1;G5",
        "result": "恢复对账模板（待验）",
        "note": "R18 恢复对账（只读）",
    },
]

INDEX_COLUMNS = [
    "evidenceId",
    "evidenceClass",
    "stage",
    "path",
    "sha256",
    "candidateSha",
    "environment",
    "role",
    "command",
    "executedAtUtc",
    "runId",
    "chainId",
    "result",
    "relatedLedger",
    "note",
]

HOOK_COLUMNS = [
    "ledgerFile",
    "ledgerRow",
    "chainId",
    "step",
    "ledgerRole",
    "d01EnvEvidence",
    "d01RoleEvidence",
    "d01IdentityMapping",
    "prereqBlockers",
    "hookStatus",
    "note",
]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _mtimeUtc(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).replace(microsecond=0).isoformat()


def _candidateSha(repoRoot: Path) -> str:
    head = repoRoot / ".git"
    # worktree .git 是文件；直接读 git rev-parse 的稳定结果已由 inventory 记录，这里从 inventory 取
    inv = repoRoot / CHANGE_REL / "deliverables" / "environment-inventory.json"
    if inv.exists():
        try:
            data = json.loads(inv.read_text(encoding="utf-8"))
            return str(data.get("candidate", {}).get("commit", ""))
        except Exception:  # noqa: BLE001
            pass
    return "-"


def buildIndex(repoRoot: Path) -> list[dict[str, Any]]:
    changeDir = repoRoot / CHANGE_REL
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    candidate = _candidateSha(repoRoot)
    # 1) 本包本地文件（按 spec 顺序）
    for rel, spec in LOCAL_SPECS.items():
        path = changeDir / rel
        if not path.exists():
            continue
        seen.add(rel)
        executedAt = _mtimeUtc(path)
        if rel == "deliverables/environment-inventory.json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                executedAt = data.get("generatedAtUtc") or executedAt
            except Exception:  # noqa: BLE001
                pass
        rows.append(
            {
                "evidenceId": spec["id"],
                "evidenceClass": spec["class"],
                "stage": spec["stage"],
                "path": f"{CHANGE_REL}/{rel}",
                "sha256": _sha256(path),
                "candidateSha": candidate if spec["class"] == "env_actual" else "-",
                "environment": ENVIRONMENT if spec["class"] == "env_actual" else "D01 包内产物（isolated workspace）",
                "role": spec["role"],
                "command": spec["command"],
                "executedAtUtc": executedAt if spec["class"] == "env_actual" else "-",
                "runId": spec["runId"],
                "chainId": spec["chainId"],
                "result": spec["result"],
                "relatedLedger": spec["relatedLedger"],
                "note": spec["note"],
            }
        )
    # 2) 未登记的额外本地文件（排除自产索引/缓存）
    exclude = {
        "deliverables/evidence-index.csv",
        "deliverables/r18-ledger-hooks.csv",
        "evidence/evidence-index-build.log",
    }
    counter = 100
    for path in sorted(changeDir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(changeDir).as_posix()
        if "__pycache__" in path.parts or rel in seen or rel in exclude:
            continue
        counter += 1
        rows.append(
            {
                "evidenceId": f"D01-X-{counter:03d}",
                "evidenceClass": "deliverable",
                "stage": "package_artifact",
                "path": f"{CHANGE_REL}/{rel}",
                "sha256": _sha256(path),
                "candidateSha": "-",
                "environment": "D01 包内产物（isolated workspace）",
                "role": "-",
                "command": "-",
                "executedAtUtc": "-",
                "runId": "-",
                "chainId": "",
                "result": "-",
                "relatedLedger": "-",
                "note": "未登记产物（自动补充）",
            }
        )
    # 3) 历史只读引用
    for spec in HISTORICAL_SPECS:
        path = repoRoot / spec["path"]
        if not path.exists():
            continue
        rows.append(
            {
                "evidenceId": spec["id"],
                "evidenceClass": "code_history",
                "stage": "historical_reference",
                "path": spec["path"],
                "sha256": _sha256(path),
                "candidateSha": "fe2fe77e（历史基线，非当前候选）",
                "environment": "historical_reference (read-only)",
                "role": "-",
                "command": "-",
                "executedAtUtc": "2026-12-27（历史归档日期）",
                "runId": "-",
                "chainId": spec["chainId"],
                "result": spec["result"],
                "relatedLedger": "R18 原台账/交接件（只读，不覆盖）",
                "note": spec["note"],
            }
        )
    return rows


def _mapRoles(roleText: str) -> tuple[str, list[str]]:
    mapped: list[str] = []
    gaps: list[str] = []

    def add(alias: str) -> None:
        if alias not in mapped:
            mapped.append(alias)

    if "prod-user" in roleText or "PLANT" in roleText:
        gaps.append("prod-user(org PLANT) 生产身份未建")
    if "dual(" in roleText:
        gaps.append("dual 双组织身份未建")
    if "proc-ab" in roleText:
        add("d01_buyer_proc（A 组织）")
        gaps.append("proc-ab(A+B) 需 B 组织数据范围")
    elif "proc-user" in roleText:
        add("d01_buyer_proc")
    if "admin#1" in roleText:
        add("d01_admin_a")
    if "admin#2" in roleText:
        add("d01_admin_b")
    if "admin" in roleText and "admin#1" not in roleText and "admin#2" not in roleText:
        add("d01_admin_a/d01_admin_b")
    if "ordinary-user" in roleText or "普通用户" in roleText:
        add("d01_user_plain")
    if any(k in roleText for k in ("reader", "无权", "撤权", "revoked-user", "other-org-user")):
        add("d01_user_plain（撤权序列 D01-E-006）")
    if "法务" in roleText or "legal" in roleText:
        add("d01_legal_proc")
    if "A5" in roleText:
        gaps.append("A5 运行账号")
    if any(k in roleText for k in ("治理员", "授权运营人员", "维护者", "B4 治理", "analyst")):
        add("d01_reviewer_b（受限复核，非治理全权）")
        gaps.append("治理/运营专用身份未建")
    if "业务负责人" in roleText or "D 总控" in roleText:
        gaps.append("业务负责人/D 总控签认身份")
    if not mapped and not gaps:
        gaps.append("角色未映射")
    return "; ".join(mapped) or "-", gaps


def _blockers(step: str, roleText: str, expected: str) -> list[str]:
    text = f"{expected} {roleText}"
    blockers: set[str] = set()
    rulesHints = ("已发布规则", "批准规则", "规则仅 PUBLISHED", "规则发布", "正式规则", "binding"
                  , "RULE", "business-rules", "重新校验", "规则审批", "绑定")
    if any(k in text for k in rulesHints) or step in ("L2.02",):
        blockers.add("BLOCKED_APPROVED_RULES")
    truthHints = ("真值", "批准", "业务确认", "业务负责人", "业务签认", "签认", "核定", "已批准", "定稿")
    if any(k in text for k in truthHints):
        blockers.add("BLOCKED_APPROVAL")
    modelHints = ("模型", "建模", "ont08-modeling", "提示版本", "prompt", "来源发现", "候选")
    if any(k in text for k in modelHints):
        blockers.add("BLOCKED_MODEL")
    anchorHints = ("PDF", "Excel", "锚点", "原件", "页区", "单元格")
    if any(k in text for k in anchorHints):
        blockers.add("BLOCKED_ANCHOR")
    if "300" in text or "500" in text:
        blockers.add("BLOCKED_SAMPLES")
    appHints = ("真实应用", "应用发布", "appKey", "两应用")
    if any(k in text for k in appHints) or step in ("L1.01", "L1.03", "L1.05"):
        blockers.add("BLOCKED_APP_AUTH")
    _, gaps = _mapRoles(roleText)
    if gaps:
        blockers.add("BLOCKED_IDENTITY")
    return sorted(blockers)


def buildHooks(repoRoot: Path) -> list[dict[str, Any]]:
    r18 = repoRoot / R18_REL
    rows: list[dict[str, Any]] = []
    envEvidence = "D01-E-001; D01-E-004"
    roleEvidence = "D01-E-006; D01-E-007"
    for name in ("L1", "L2", "L3"):
        path = r18 / f"{name}.csv"
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for idx, row in enumerate(reader, start=1):
                roleText = row.get("role", "")
                expected = row.get("expected", "")
                mapping, _gaps = _mapRoles(roleText)
                blockers = _blockers(row.get("step", ""), roleText, expected)
                rows.append(
                    {
                        "ledgerFile": f"{name}.csv",
                        "ledgerRow": idx,
                        "chainId": row.get("chainId", ""),
                        "step": row.get("step", ""),
                        "ledgerRole": roleText,
                        "d01EnvEvidence": envEvidence,
                        "d01RoleEvidence": roleEvidence,
                        "d01IdentityMapping": mapping,
                        "prereqBlockers": ";".join(blockers) if blockers else "-",
                        "hookStatus": "ENV_READY" if not blockers else "PREREQ_BLOCKED",
                        "note": "仅前置挂接；R18 原行 result 保持「待验」，不改原台账",
                    }
                )
    return rows


def writeCsv(rows: list[dict[str, Any]], columns: list[str], outPath: Path) -> None:
    outPath.parent.mkdir(parents=True, exist_ok=True)
    with outPath.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in columns})


def main() -> int:
    parser = argparse.ArgumentParser(description="D01 evidence-index 与 R18 hooks 生成器")
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--out-index", required=True)
    parser.add_argument("--out-hooks", required=True)
    args = parser.parse_args()
    repoRoot = Path(args.repo_root).resolve()
    indexRows = buildIndex(repoRoot)
    hookRows = buildHooks(repoRoot)
    writeCsv(indexRows, INDEX_COLUMNS, Path(args.out_index))
    writeCsv(hookRows, HOOK_COLUMNS, Path(args.out_hooks))
    summary = {
        "indexRows": len(indexRows),
        "envActual": sum(1 for r in indexRows if r["evidenceClass"] == "env_actual"),
        "codeHistory": sum(1 for r in indexRows if r["evidenceClass"] == "code_history"),
        "hookRows": len(hookRows),
        "hooksEnvReady": sum(1 for r in hookRows if r["hookStatus"] == "ENV_READY"),
        "hooksPrereqBlocked": sum(1 for r in hookRows if r["hookStatus"] == "PREREQ_BLOCKED"),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
