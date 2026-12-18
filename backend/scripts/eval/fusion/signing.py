"""A04.03 签核**凭据有效期**与**样本指纹绑定**（**不代签**）。

## 要解决的两个真实失效场景

| 场景 | 后果 | 本模块的判定 |
|---|---|---|
| **凭据过期** | 业务签核有有效期；过期后仍被当成「已批准」⇒ 用过期口径评分 | ``review_valid_until`` < 今天 ⇒ ``expired`` |
| **样本变更** | 夹具（D1～D7）或真值改了，**原签核不再适用**（签的是旧样本） | ``signed_fixture_sha256`` ≠ 当前样本指纹 ⇒ ``changed`` |

## 状态取值

**凭据状态**（``credentialStatus``）：

| 值 | 含义 |
|---|---|
| ``not_signed`` | 该题**未经业务签核**（``review_status != approved``）⇒ 不适用本判定 |
| ``missing_validity`` | 已签核但**缺有效期/签核日期/模型绑定/样本指纹** ⇒ 不可用于正式集 |
| ``expired`` | 签核有效期已过 |
| ``valid`` | 凭据齐备且未过期 |

**样本绑定状态**（``sampleBindingStatus``）：

| 值 | 含义 |
|---|---|
| ``not_signed`` | 未签核 |
| ``missing_fingerprint`` | 已签核但没记样本指纹 ⇒ 无法判断是否仍适用 |
| ``unknown_current`` | 取不到当前样本指纹（环境不可用）⇒ **unknown，不当「一致」** |
| ``changed`` | 样本指纹已变 ⇒ **原签核失效** |
| ``matched`` | 指纹一致 |

⚠️ **不代签**：本模块只读、只判定，不写 ``review_status``、不填 ``reviewer_ref``、
不填 ``signed_fixture_sha256``。缺件由 :mod:`scripts.eval.fusion.approval` 登记。
"""

from __future__ import annotations

import hashlib
from typing import Any

__all__ = [
    "CREDENTIAL_NOT_SIGNED",
    "CREDENTIAL_MISSING_VALIDITY",
    "CREDENTIAL_EXPIRED",
    "CREDENTIAL_VALID",
    "SAMPLE_NOT_SIGNED",
    "SAMPLE_MISSING_FINGERPRINT",
    "SAMPLE_UNKNOWN_CURRENT",
    "SAMPLE_CHANGED",
    "SAMPLE_MATCHED",
    "REVIEW_VALIDITY_FIELDS",
    "credentialStatus",
    "credentialMissingFields",
    "sampleBindingStatus",
    "sampleFingerprint",
]

# --- 凭据状态 ---------------------------------------------------------------
CREDENTIAL_NOT_SIGNED = "not_signed"
CREDENTIAL_MISSING_VALIDITY = "missing_validity"
CREDENTIAL_EXPIRED = "expired"
CREDENTIAL_VALID = "valid"

# --- 样本绑定状态 -----------------------------------------------------------
SAMPLE_NOT_SIGNED = "not_signed"
SAMPLE_MISSING_FINGERPRINT = "missing_fingerprint"
SAMPLE_UNKNOWN_CURRENT = "unknown_current"
SAMPLE_CHANGED = "changed"
SAMPLE_MATCHED = "matched"

#: 已签核题目**必须**携带的凭据字段（缺任一 ⇒ 不可进正式集）。
#:
#: - ``model_ref``：签核时绑定的模型版本（A04.01 模型维度）；
#: - ``reviewer_signed_at``：签核日期；
#: - ``review_valid_until``：签核有效期（过期 ⇒ 原签核不再适用）；
#: - ``signed_fixture_sha256``：签核时看到的样本指纹（夹具内容哈希）。
REVIEW_VALIDITY_FIELDS: tuple[str, ...] = (
    "model_ref",
    "reviewer_signed_at",
    "review_valid_until",
    "signed_fixture_sha256",
)


def credentialMissingFields(case: dict[str, Any]) -> tuple[str, ...]:
    """已签核题目缺失的凭据字段（按 :data:`REVIEW_VALIDITY_FIELDS` 顺序）。"""
    if not isinstance(case, dict):
        return ()
    return tuple(
        name
        for name in REVIEW_VALIDITY_FIELDS
        if not str(case.get(name) or "").strip()
    )


def credentialStatus(case: dict[str, Any], *, today: str) -> str:
    """签核凭据状态（``today`` 为 ``YYYY-MM-DD``）。

    ⚠️ ``today`` 由调用方显式传入（CLI 可用 ``--today`` 覆盖）⇒
    同一份题库在不同日期判定可复现（测试可固定日期）。
    """
    if not isinstance(case, dict):
        return CREDENTIAL_NOT_SIGNED
    if str(case.get("review_status") or "") != "approved":
        return CREDENTIAL_NOT_SIGNED
    if credentialMissingFields(case):
        return CREDENTIAL_MISSING_VALIDITY
    validUntil = str(case.get("review_valid_until") or "").strip()
    if validUntil and today and validUntil < today:
        return CREDENTIAL_EXPIRED
    return CREDENTIAL_VALID


def sampleBindingStatus(
    case: dict[str, Any], currentFingerprint: str | None
) -> str:
    """样本绑定状态（``currentFingerprint`` = 当前样本指纹；取不到 ⇒ unknown）。"""
    if not isinstance(case, dict):
        return SAMPLE_NOT_SIGNED
    if str(case.get("review_status") or "") != "approved":
        return SAMPLE_NOT_SIGNED
    signed = str(case.get("signed_fixture_sha256") or "").strip()
    if not signed:
        return SAMPLE_MISSING_FINGERPRINT
    if not currentFingerprint:
        return SAMPLE_UNKNOWN_CURRENT
    if signed != currentFingerprint:
        return SAMPLE_CHANGED
    return SAMPLE_MATCHED


def sampleFingerprint() -> str:
    """当前样本（D1～D7 夹具）的指纹。

    与 A05 主记录的 ``fixture_hash`` **同源同值**
    （``scripts.eval.fusion.procurement_db_fixture.procurementFixtureSha256``
    也是夹具文件内容的 SHA-256）⇒ 签核绑定的指纹可与运行记录直接对齐。
    """
    import scripts.eval.fusion.procurement_fixture as module

    with open(module.__file__, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()
