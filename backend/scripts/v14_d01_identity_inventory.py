"""D01.03 · 调度身份与资产歧义的**盘点**（V1.4）。

## 与 V1.3 演练脚本的分工

V1.3 的 ``scripts/p0_01_schedule_identity_drill.py`` 在**隔离副本**上造数 → 核对
→ 落盘 → 清场，用于证明「核对逻辑本身能跑通」。本脚本是它的**只读**对偶：

- **不造数、不清场** ⇒ 可以指向**只读**连接（含生产只读副本）；
- **最小读取范围**：只读 ``agent_schedule`` / ``agent_definition`` / ``users``
  三张表 + ``data_permission_grant``（歧义盘点），**不**读任何业务库；
- **产出脱敏台账**：按 D01.03 要求「**只交分组数量与脱敏记录**」⇒
  - ``identity-inventory.csv``：逐条记录的**脱敏**版本（owner code 哈希化、
    agent code 泛化、schedule id 假名化）；
  - ``identity-inventory-summary.json``：**分组数量** + 对账 + 歧义分组。

复用（不重写）：``scripts.p0_01_schedule_identity_audit._audit``（身份核对）
与 ``scripts.p0_01_asset_key_backfill._buildPlan``（资产歧义计划）—— 两者
都是**只读**，且是 V1.3 已验证的口径。

## ⚠️ 生产数字未知

生产启用任务缺执行身份的真实数量**未知**。本脚本**不**给出任何生产数字，
生产只输出**只读核对步骤**（``production-steps`` 子命令）⇒ 不得写零、不得放行。

## 用法（在 ``backend/`` 下）

```bash
# 只读盘点（生产只读副本 / 恢复副本）
DATABASE_URL=<只读连接> \\
python -m scripts.v14_d01_identity_inventory inventory --evidence-dir <输出目录>

# 只打印生产只读核对步骤（不连库）
python -m scripts.v14_d01_identity_inventory production-steps
```

退出码：0 成功 / 1 运行失败 / 3 护栏拒绝（``write`` 类子命令才会拒绝）。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILED = 1

#: 状态 → 中文标签（与 V1.3 台账一致）。
_STATUS_LABELS = {
    "ok": "有效",
    "null_identity": "缺失",
    "invalid_user": "失效",
    "source_conflict": "来源冲突",
}


def _pseudonym(prefix: str, raw: str) -> str:
    """任意标识 → 稳定假名（``<prefix>-<8 位哈希>``）。

    同一输入恒得同一输出 ⇒ 跨行 / 跨次可对账，但不可反推真实标识。
    """
    digest = hashlib.sha256((raw or "").encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def _redactOwnerCode(raw: str) -> str:
    """owner code → 脱敏串（``ORG#<8 位哈希>``）。

    ⚠️ owner 字段**两种语义**混存：组织 code（``PROCUREMENT_DEPT``）或用户名
    （``drill-owner``）⇒ 统一按哈希脱敏，**不区分**（区分本身就会泄露语义）。
    """
    text = (raw or "").strip()
    if not text:
        return ""
    return f"OWNER#{hashlib.sha256(text.encode('utf-8')).hexdigest()[:8]}"


async def _collectIdentity(session) -> Any:
    """只读身份盘点（复用 V1.3 的 ``_audit``）。"""
    from scripts.p0_01_schedule_identity_audit import _audit

    return await _audit(session)


async def _collectAmbiguity(session) -> dict[str, Any]:
    """只读资产歧义盘点（复用 V1.3 的 ``_buildPlan``）。"""
    from scripts.p0_01_asset_key_backfill import _buildPlan

    plan = await _buildPlan(session, datasourceId=None)
    counts: dict[str, int] = {}
    for row in plan.rows:
        counts[row.resolution] = counts.get(row.resolution, 0) + 1
    return {
        "total": len(plan.rows),
        "byResolution": counts,
        "ambiguous": counts.get("zero_match", 0) + counts.get("multi_match", 0),
    }


def _desensitizedRows(report: Any) -> list[dict[str, Any]]:
    """逐条身份记录 → 脱敏台账行。

    脱敏口径：``schedule_id`` → 假名、``agent_code`` → 假名、
    ``owner_code`` → 哈希。**状态与启用标志保留**（那是核对结论本身，
    不含业务信息）。
    """
    rows: list[dict[str, Any]] = []
    for row in report.rows:
        rows.append(
            {
                "scheduleRef": _pseudonym("SCH", str(row.scheduleId)),
                "agentRef": _pseudonym("AGT", row.agentCode),
                "ownerRef": _redactOwnerCode(row.ownerCode),
                "isActive": "active" if row.isActive else "inactive",
                "status": row.status,
                "statusLabel": _STATUS_LABELS.get(row.status, row.status),
                "needsBackfill": (
                    "yes" if row.status in ("null_identity", "invalid_user") else "no"
                ),
            }
        )
    return rows


def _groupedCounts(report: Any) -> dict[str, Any]:
    """分组数量（按 启用状态 × 状态）。"""
    grouped: dict[str, dict[str, int]] = {}
    for row in report.rows:
        activeKey = "active" if row.isActive else "inactive"
        bucket = grouped.setdefault(activeKey, {})
        bucket[row.status] = bucket.get(row.status, 0) + 1
    for bucket in grouped.values():
        for status in _STATUS_LABELS:
            bucket.setdefault(status, 0)
        bucket["pending"] = bucket.get("null_identity", 0) + bucket.get(
            "invalid_user", 0
        )
    return grouped


def _reconciliation(report: Any, grouped: dict[str, Any]) -> dict[str, Any]:
    """总数对账（总数 = 各状态之和；启用 + 停用 = 总数）。"""
    total = len(report.rows)
    statusSum = (
        report.okCount + report.nullCount + report.invalidCount + report.conflictCount
    )
    activeTotal = sum(
        count for status, count in grouped.get("active", {}).items()
        if status != "pending"
    )
    inactiveTotal = sum(
        count for status, count in grouped.get("inactive", {}).items()
        if status != "pending"
    )
    activePending = grouped.get("active", {}).get("pending", 0)
    if total == 0:
        # ⚠️ **空结果 ≠ 干净**。零条调度可能意味着「库里真的没有」，
        # 也可能意味着「连错了库 / 查询失败 / 权限不足」⇒ 两种情况都**不能**
        # 判成 PASS（否则会拿一个「没查到」当「没问题」去放行）。
        releaseGate = "NOT_RECONCILED"
        gateNote = "盘点结果为空 ⇒ 未能核对（不写零、不放行）"
    elif activePending > 0:
        releaseGate = "BLOCK"
        gateNote = "启用任务 pending>0 ⇒ 不放行"
    else:
        releaseGate = "PASS"
        gateNote = "启用任务 pending==0 ⇒ 本次盘点口径下可放行"
    return {
        "totalSchedules": total,
        "statusSum": statusSum,
        "totalMatchesStatusSum": total == statusSum,
        "activeTotal": activeTotal,
        "inactiveTotal": inactiveTotal,
        "activePlusInactiveEqualsTotal": activeTotal + inactiveTotal == total,
        "activePending": activePending,
        "releaseGate": releaseGate,
        "note": (
            f"{gateNote}。本数字来自**本次只读盘点**；"
            "生产数字未知（未核对）时不得写零。"
        ),
    }


def _writeCsv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        # lineterminator="\n"：默认的 "\r\n" 会被 git diff --check 判成行尾空白。
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


PRODUCTION_STEPS = """\
# 生产只读核对步骤（D01.03 —— 不得在生产执行写操作）

> 生产启用任务缺执行身份的真实数量**未知**；本包**不**给出任何生产数字，
> 也**不得**把「未核对」写成 0。

1. 只读盘点（维护窗口 / 生产恢复副本 / 只读副本）：

   DATABASE_URL=<生产只读连接> \\
   python -m scripts.v14_d01_identity_inventory inventory \\
     --evidence-dir evidence/prod-identity

2. 只读补录预演（不写）：

   DATABASE_URL=<生产只读连接> \\
   python -m scripts.p0_01_schedule_identity_audit plan --output evidence/prod-schedule-plan.json

3. 资产歧义核对（只读）：

   DATABASE_URL=<生产只读连接> \\
   python -m scripts.p0_01_asset_key_backfill dry-run --output evidence/prod-asset-dry-run.json

4. 判据：
   - `reconciliation.activePending`（= null_identity + invalid_user）**必须为 0**
     才可建议开放；
   - `sourceConflict` 必须由责任人逐条确认（不得自动补录）；
   - `assetAmbiguity.byResolution` 的 `zero_match` / `multi_match` 必须清零
     或转人工认领；
   - 以上任一项**未取得可信证据** ⇒ 结论写「未核对」，不写 0，不放行。

5. 补录写操作（``p0_01_schedule_identity_audit apply``）需**单独审批 + 备份**，
   不在 D01 范围。
"""


async def _runInventory(args: argparse.Namespace) -> int:
    """只读盘点 → 落盘（分组数量 + 脱敏记录）。"""
    from app.infrastructure.database import getSessionFactory

    evidenceDir = Path(args.evidence_dir)
    evidenceDir.mkdir(parents=True, exist_ok=True)

    factory = getSessionFactory()
    async with factory() as session:
        report = await _collectIdentity(session)
        ambiguity = await _collectAmbiguity(session)

    grouped = _groupedCounts(report)
    reconciliation = _reconciliation(report, grouped)
    desensitized = _desensitizedRows(report)

    header = [
        "schedule_ref",
        "agent_ref",
        "owner_ref",
        "is_active",
        "status",
        "status_label",
        "needs_backfill",
    ]
    _writeCsv(
        evidenceDir / "identity-inventory.csv",
        header,
        [
            [
                row["scheduleRef"],
                row["agentRef"],
                row["ownerRef"],
                row["isActive"],
                row["status"],
                row["statusLabel"],
                row["needsBackfill"],
            ]
            for row in desensitized
        ],
    )

    summary = {
        "contract": "v14-d01-identity-inventory-v1",
        "mode": "read-only-inventory",
        "groupedCounts": grouped,
        "reconciliation": reconciliation,
        "assetAmbiguity": ambiguity,
        "production": {
            "status": "not_reconciled",
            "note": (
                "生产启用任务缺身份数**未知**（不得写零）；"
                "只读步骤见 production-steps"
            ),
        },
        "desensitization": (
            "schedule_id / agent_code / owner_code 全部哈希化；"
            "保留状态与启用标志（核对结论本身）。"
        ),
    }
    (evidenceDir / "identity-inventory-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return EXIT_OK


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="D01.03 调度身份与资产歧义盘点（只读）"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    inventory = sub.add_parser("inventory", help="只读盘点 → 落盘")
    inventory.add_argument("--evidence-dir", type=str, required=True)
    sub.add_parser("production-steps", help="只打印生产只读核对步骤")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    args = _buildParser().parse_args(argv)
    try:
        if args.command == "production-steps":
            print(PRODUCTION_STEPS)
            return EXIT_OK
        return asyncio.run(_runInventory(args))
    except Exception as exc:  # noqa: BLE001 - CLI 顶层：失败即非零退出
        logger.error("执行失败：%s", exc, exc_info=True)
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
