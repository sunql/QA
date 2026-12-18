"""D01.03 · 身份盘点的**脱敏与分组**口径（V1.4）。

## 本轮要证明什么

D01.03 要求「按最小读取范围盘点缺失身份和歧义资产，**只交分组数量与脱敏
记录**」。V1.3 的演练脚本交的是**原始台账**（含真实 ``owner_code`` /
``agent_code`` / ``schedule_id``）⇒ 落到归档里就等于把标识带出去了。

本文件固化 V1.4 的两条口径：

1. **脱敏**：schedule id / agent code / owner code 全部哈希化 ⇒ 不可反推，
   但同一输入恒得同一假名 ⇒ 跨行、跨次仍可对账；
2. **分组数量**：按 启用状态 × 状态 出分组计数 + 总数对账。

⚠️ **空结果 ≠ 干净**：盘点到 0 条时放行判据**不得**是 PASS
（否则会拿「没查到」当「没问题」去放行）⇒ 判 ``NOT_RECONCILED``。
"""

from __future__ import annotations

from typing import Any

from scripts.v14_d01_identity_inventory import (
    _groupedCounts,
    _pseudonym,
    _redactOwnerCode,
    _reconciliation,
)

#: 本文件全部是**同步纯函数**断言（盘点口径的分组 / 脱敏 / 对账）⇒ 不挂 asyncio mark。


class _Row:
    """``ScheduleRow`` 的最小替身。"""

    def __init__(
        self, scheduleId: int, agentCode: str, status: str, ownerCode: str, isActive: bool
    ) -> None:
        self.scheduleId = scheduleId
        self.agentCode = agentCode
        self.status = status
        self.ownerCode = ownerCode
        self.isActive = isActive


class _Report:
    """``AuditReport`` 的最小替身。"""

    def __init__(self, rows: list[_Row]) -> None:
        self.rows = tuple(rows)
        self.okCount = sum(1 for r in rows if r.status == "ok")
        self.nullCount = sum(1 for r in rows if r.status == "null_identity")
        self.invalidCount = sum(1 for r in rows if r.status == "invalid_user")
        self.conflictCount = sum(1 for r in rows if r.status == "source_conflict")


def _rows() -> list[_Row]:
    return [
        _Row(1, "DRILL_ORG_OWNER", "ok", "PROCUREMENT_DEPT", True),
        _Row(2, "DRILL_ORG_OWNER", "null_identity", "PROCUREMENT_DEPT", True),
        _Row(3, "DRILL_ORG_OWNER", "invalid_user", "PROCUREMENT_DEPT", True),
        _Row(4, "DRILL_USER_OWNER", "source_conflict", "drill-owner", True),
        _Row(5, "DRILL_ORG_OWNER", "ok", "PROCUREMENT_DEPT", False),
        _Row(6, "DRILL_USER_OWNER", "null_identity", "drill-owner", False),
    ]


def test_pseudonym_is_stable_and_not_reversible() -> None:
    """假名：同一输入恒得同一输出，且**不泄露**原值。"""
    first = _pseudonym("SCH", "42")
    second = _pseudonym("SCH", "42")
    other = _pseudonym("SCH", "43")
    assert first == second, "同一标识必须得同一假名（可对账）"
    assert first != other, "不同标识必须得不同假名"
    assert "42" not in first, "假名不得包含原值"


def test_redact_owner_code_hides_organization_and_username() -> None:
    """owner code（组织 code 或用户名，两种语义混存）统一哈希脱敏。"""
    org = _redactOwnerCode("PROCUREMENT_DEPT")
    user = _redactOwnerCode("drill-owner")
    assert org.startswith("OWNER#")
    assert user.startswith("OWNER#")
    assert "PROCUREMENT_DEPT" not in org
    assert "drill-owner" not in user
    assert org != user
    assert _redactOwnerCode("") == ""


def test_grouped_counts_split_by_active_and_status() -> None:
    """分组数量：按 启用状态 × 状态。"""
    report = _Report(_rows())
    grouped = _groupedCounts(report)
    assert grouped["active"]["ok"] == 1
    assert grouped["active"]["null_identity"] == 1
    assert grouped["active"]["invalid_user"] == 1
    assert grouped["active"]["source_conflict"] == 1
    assert grouped["active"]["pending"] == 2
    assert grouped["inactive"]["ok"] == 1
    assert grouped["inactive"]["null_identity"] == 1
    assert grouped["inactive"]["pending"] == 1


def test_reconciliation_balances() -> None:
    """总数对账：总数 = 各状态之和；启用 + 停用 = 总数。"""
    report = _Report(_rows())
    grouped = _groupedCounts(report)
    recon = _reconciliation(report, grouped)
    assert recon["totalSchedules"] == 6
    assert recon["statusSum"] == 6
    assert recon["totalMatchesStatusSum"] is True
    assert recon["activeTotal"] == 4
    assert recon["inactiveTotal"] == 2
    assert recon["activePlusInactiveEqualsTotal"] is True
    # 启用档有 2 条待补录 ⇒ 不放行。
    assert recon["activePending"] == 2
    assert recon["releaseGate"] == "BLOCK"


def test_empty_inventory_is_not_reconciled_not_pass() -> None:
    """⚠️ **空结果 ≠ 干净**：0 条 ⇒ 判 ``NOT_RECONCILED``（不放行）。"""
    report = _Report([])
    grouped = _groupedCounts(report)
    recon = _reconciliation(report, grouped)
    assert recon["totalSchedules"] == 0
    assert recon["releaseGate"] == "NOT_RECONCILED"
    assert recon["releaseGate"] != "PASS"


def test_desensitized_rows_keep_status_but_hide_identifiers() -> None:
    """脱敏台账：保留状态与启用标志，隐藏标识。"""
    from scripts.v14_d01_identity_inventory import _desensitizedRows

    report = _Report(_rows())
    rows = _desensitizedRows(report)
    assert len(rows) == 6
    for row in rows:
        assert row["scheduleRef"].startswith("SCH-")
        assert row["agentRef"].startswith("AGT-")
        assert row["ownerRef"].startswith("OWNER#")
        assert row["status"] in {
            "ok",
            "null_identity",
            "invalid_user",
            "source_conflict",
        }
        assert row["isActive"] in {"active", "inactive"}
    raw = "\n".join(str(row) for row in rows)
    assert "PROCUREMENT_DEPT" not in raw
    assert "drill-owner" not in raw
    assert "DRILL_ORG_OWNER" not in raw
