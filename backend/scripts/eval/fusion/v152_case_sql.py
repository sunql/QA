"""题库题 ⇒ 正式驱动数据面**只读** SQL（D-Q4A05-01 修复）。

## 为什么需要本模块

正式计划执行器原先由 ``fusionSampleFromCase`` 对题库题构造样本时写死
``sql=None``（「不补造数据」）⇒ 数据类题在 prompt 里只有「（无数据）」；
``_runOne`` 还会把「无数据面查询且无文档注入」改判成期望拒答 ⇒ 与评分器
期望 ``answer`` 分叉。

本模块从**题目身份与声明口径**派生确定性只读查询：读取采购夹具表
``v14a05_proc.proc_order_line`` 中当前身份可见的行，并附带与
``procurement_fixture.ProcurementRow`` 同构的派生列（``net_open`` /
``is_overdue``）。**不注入题库期望值**（期望仍只由评分器对照）；
**不写库**（只生成 SELECT，由只读守卫执行）。

## 边界

- deny 题（题级 ``expected_decision=deny``）不得有数据面查询（否则会诱导作答）；
- 纯文档锚点题（全部 ``evidence_refs`` 为 ``DOC-*`` / ``POLICY-*``）没有数据面
  查询（答案来源是文档）；
- 组织范围来自 ``identity_ref`` 的 ``org=``（A / A+B）；``user=`` 视为采购员
  行范围（SELF），按 ``supplier_code`` 整除过滤（夹具 D1 的供应商甲即采购员
  甲可见范围）；
- 标识符只允许安全字符（字母/数字/下划线/连字符/中文），防止拼接注入。
"""

from __future__ import annotations

import re
from typing import Any

from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.procurement_db_fixture import FIXTURE_TABLE
from scripts.eval.fusion.procurement_fixture import AS_OF

__all__ = ["caseDataSql", "fixtureRowsSql"]

#: 允许出现在 SQL 字面量里的标识符（组织码 / 采购员标识）。
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-一-鿿]+$")

_AS_OF_ISO = AS_OF.isoformat()

#: 行级逾期判定 SQL 片段（与 ``procurement_fixture.ProcurementRow.isOverdue`` 同构）。
_OVERDUE_COND = (
    "closed = FALSE AND promised_at IS NOT NULL "
    f"AND promised_at < DATE '{_AS_OF_ISO}' "
    "AND (ordered_qty - received_qty + reversed_qty) > 0"
)


def _safeToken(value: str) -> str:
    token = value.strip()
    if not token or not _SAFE_TOKEN_RE.match(token):
        raise ValueError(f"身份标识含不安全字符：{value!r}")
    return token


def _isDocAnchor(ref: str) -> bool:
    head = ref.split("#", 1)[0].strip().upper()
    return head.startswith("DOC-") or head.startswith("POLICY-")


def _identityOrgs(identityRef: str) -> tuple[str, ...]:
    identity = parseIdentity(identityRef)
    raw = identity.org.replace(",", "+")
    parts = [_safeToken(part) for part in raw.split("+") if part.strip()]
    deduped = tuple(dict.fromkeys(parts))
    return deduped or ("A",)


def fixtureRowsSql(identityRef: str) -> str:
    """当前身份可见的采购夹具行（含 ``net_open`` / ``is_overdue`` 派生列）。"""
    identity = parseIdentity(identityRef)
    orgs = _identityOrgs(identityRef)
    literals = ", ".join(f"'{org}'" for org in orgs)
    clauses = [f"org_code IN ({literals})"]
    if identity.user:
        clauses.append(f"supplier_code = '{_safeToken(identity.user)}'")
    where = " AND ".join(clauses)
    return (
        "SELECT sample_id, org_code, order_no, line_no, supplier_code, promised_at, "
        "ordered_qty, received_qty, reversed_qty, closed, "
        "(ordered_qty - received_qty + reversed_qty) AS net_open, "
        f"({_OVERDUE_COND}) AS is_overdue "
        f"FROM {FIXTURE_TABLE} WHERE {where} ORDER BY sample_id"
    )


def caseDataSql(case: dict[str, Any]) -> str | None:
    """题库题的数据面只读 SQL；deny 题 / 纯文档锚点题 ⇒ ``None``。"""
    if str(case.get("expected_decision") or "answer") == "deny":
        return None
    refs = [str(ref) for ref in (case.get("evidence_refs") or [])]
    rows = [row for row in (case.get("expected_rows") or []) if isinstance(row, dict)]
    if rows and refs and all(_isDocAnchor(ref) for ref in refs):
        return None
    return fixtureRowsSql(str(case.get("identity_ref") or ""))
