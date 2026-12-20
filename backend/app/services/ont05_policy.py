"""ONT-05 规则函数与动作绑定 —— 纯策略 / 规范化 / 门禁（无 IO 可单测）。"""

from __future__ import annotations

import hashlib
import json
import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.engine import make_url

from app.config import getSettings
from app.domain.exceptions import PermissionDeniedError, ValidationError

SANDBOX_MODE = "ISOLATED_SANDBOX"
POLICY_VERSION = "ONT05-POLICY-V1"
#: **占位**语义版本（**不是**发布版本号）：仅在沙箱内不存在任何已激活语义发布时
#: 使用，且必须以 ``semanticVersionSource="SANDBOX_PLACEHOLDER"`` 显式标注
#: （见 ``app/domain/semantic_version.py``：不得自造版本号代替发布版本）。
SEMANTIC_VERSION = "ONT05-SANDBOX-V1"
#: 语义版本来源标记。
SEMANTIC_SOURCE_RELEASE = "SEMANTIC_RELEASE"
SEMANTIC_SOURCE_PLACEHOLDER = "SANDBOX_PLACEHOLDER"
#: 占位原因（沙箱内没有已激活的语义发布）。
SEMANTIC_REASON_NO_RELEASE = "SEMANTIC_RELEASE_UNAVAILABLE"
SANDBOX_APP_ENV = "test"
SANDBOX_DB_PATTERN = re.compile(r"^qa_metadata_test($|_)")

GRANT_TTL_SECONDS = 300
PREVIEW_TTL_SECONDS = 900
COMMIT_WAIT_SECONDS = 5.0

ALLOWED_KINDS = frozenset({"RULE", "FUNCTION", "ACTION"})
WHITELISTED_HANDLERS: dict[str, frozenset[str]] = {
    "RULE": frozenset({"rule_positive_open"}),
    "FUNCTION": frozenset({"fn_available_qty"}),
    "ACTION": frozenset({"action_sim_register"}),
}

_NAME_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_FIELD_PATTERN = re.compile(r"^[a-z][a-zA-Z0-9_]{0,31}$")
_ROLE_PATTERN = re.compile(r"^[A-Za-z0-9_:-]{1,64}$")
_FORBIDDEN_TOKENS = (
    "<script",
    "javascript:",
    "http://",
    "https://",
    "data:text/html",
    "__import__",
    "eval(",
    "exec(",
    "import(",
    "os.system",
    "subprocess",
    "urllib",
    "urlopen",
)
_SCHEMA_KEYS = frozenset(
    {"allowedFields", "required", "types", "maxLength", "defaults", "units"}
)
_SCHEMA_TYPES = frozenset({"number", "string", "boolean"})
_MAX_PARAM_FIELDS = 20
_MAX_STRING_LEN = 128
_MAX_ROLES = 20

#: 执行/授权阻断原因码（API ``details.code`` 与时间线共用）。
REASON_SANDBOX_DISABLED = "SANDBOX_DISABLED"
REASON_NOT_SANDBOX_ENV = "NOT_SANDBOX_ENV"
REASON_NOT_SANDBOX_DB = "NOT_SANDBOX_DB"
REASON_AMBIGUOUS_TARGET = "AMBIGUOUS_TARGET"
REASON_TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
REASON_ACTION_NOT_REGISTERED = "ACTION_NOT_REGISTERED"
REASON_CAPABILITY_DISABLED = "CAPABILITY_DISABLED"
REASON_BINDING_DISABLED = "BINDING_DISABLED"
REASON_ACTION_DISABLED = "ACTION_DISABLED"
REASON_ROLE_NOT_ALLOWED = "ROLE_NOT_ALLOWED"
REASON_ROLE_REVOKED = "ROLE_REVOKED"
REASON_VERSION_MISMATCH = "VERSION_MISMATCH"
REASON_TAMPERED_PARAMETER = "TAMPERED_PARAMETER"
REASON_RULE_CLOSED = "RULE_CLOSED"
REASON_RULE_NOT_POSITIVE = "RULE_NOT_POSITIVE"
REASON_PREVIEW_STALE = "PREVIEW_STALE"
REASON_INTENT_CONFLICT = "INTENT_CONFLICT"
REASON_GRANT_REQUIRED = "GRANT_REQUIRED"
REASON_GRANT_NOT_FOUND = "GRANT_NOT_FOUND"
REASON_GRANT_NOT_APPROVED = "GRANT_NOT_APPROVED"
REASON_GRANT_REJECTED = "GRANT_REJECTED"
REASON_GRANT_REVOKED = "GRANT_REVOKED"
REASON_GRANT_EXPIRED = "GRANT_EXPIRED"
REASON_GRANT_MISMATCH = "GRANT_MISMATCH"
REASON_SELF_APPROVAL = "SELF_APPROVAL"
REASON_APPROVER_ROLE_REQUIRED = "APPROVER_ROLE_REQUIRED"
REASON_OBJECT_REVISED = "OBJECT_REVISED"
REASON_OBJECT_CLOSED = "OBJECT_CLOSED"
REASON_STATE_UNVERIFIABLE = "STATE_UNVERIFIABLE"


def _deny(message: str, code: str) -> PermissionDeniedError:
    return PermissionDeniedError(message, details={"code": code})


def _safeDbName(url: str) -> str:
    try:
        return make_url(url).database or ""
    except Exception:  # noqa: BLE001 - 非法 URL 一律 fail-closed
        return ""


def isSandboxRuntime() -> bool:
    """总开关打开 + APP_ENV=test + 测试库名三条件均满足才算隔离沙箱。"""
    settings = getSettings()
    if not settings.enableOntologyActions:
        return False
    if (settings.appEnv or "").strip().lower() != SANDBOX_APP_ENV:
        return False
    return bool(SANDBOX_DB_PATTERN.match(_safeDbName(settings.databaseUrl)))


def assertSandboxEnabled() -> None:
    """服务入口硬门禁：关闭 / 非沙箱环境 / 非测试库一律在处理前拒绝。"""
    settings = getSettings()
    if not settings.enableOntologyActions:
        raise _deny("规则函数与动作沙箱入口未启用", REASON_SANDBOX_DISABLED)
    if (settings.appEnv or "").strip().lower() != SANDBOX_APP_ENV:
        raise _deny("仅隔离测试沙箱允许执行该操作", REASON_NOT_SANDBOX_ENV)
    if not SANDBOX_DB_PATTERN.match(_safeDbName(settings.databaseUrl)):
        raise _deny("仅隔离测试沙箱允许执行该操作", REASON_NOT_SANDBOX_DB)


def findForbiddenToken(value: Any) -> str | None:
    """递归扫描任意字符串值，返回命中的危险 token（脚本/URL/动态导入）。"""
    if isinstance(value, str):
        lowered = value.lower()
        for token in _FORBIDDEN_TOKENS:
            if token in lowered:
                return token
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                hit = findForbiddenToken(key)
                if hit:
                    return hit
            hit = findForbiddenToken(item)
            if hit:
                return hit
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            hit = findForbiddenToken(item)
            if hit:
                return hit
    return None


def _forbiddenError(token: str) -> ValidationError:
    if "http" in token or token == "data:text/html":
        return ValidationError(
            "拒绝 URL：绑定与能力配置不接受外部地址",
            details={"code": "URL_FORBIDDEN"},
        )
    if token in ("__import__", "eval(", "exec(", "import(", "os.system", "subprocess"):
        return ValidationError(
            "拒绝动态导入 / 脚本执行",
            details={"code": "DYNAMIC_IMPORT_FORBIDDEN"},
        )
    return ValidationError(
        "拒绝任意脚本内容",
        details={"code": "SCRIPT_FORBIDDEN"},
    )


def assertNoForbiddenTokens(value: Any) -> None:
    hit = findForbiddenToken(value)
    if hit is not None:
        raise _forbiddenError(hit)


def validateCapabilityName(name: str, kind: str) -> str:
    normalized = (name or "").strip().upper()
    if kind not in ALLOWED_KINDS:
        raise ValidationError("能力类别不受支持", details={"code": "INVALID_KIND"})
    if not _NAME_PATTERN.match(normalized):
        raise ValidationError(
            "能力名称不合法（仅允许大写字母/数字/下划线，2-64 位）",
            details={"code": "INVALID_NAME"},
        )
    return normalized


def validateHandlerRef(kind: str, handlerRef: str) -> str:
    assertNoForbiddenTokens(handlerRef)
    ref = (handlerRef or "").strip()
    allowed = WHITELISTED_HANDLERS.get(kind, frozenset())
    if ref not in allowed:
        raise ValidationError(
            "仅允许已注册的内置 handler（拒绝任意脚本 / URL / 动态导入）",
            details={"code": "HANDLER_NOT_ALLOWED"},
        )
    return ref


def validateDescription(description: str | None) -> str | None:
    if description is None:
        return None
    if len(description) > 500:
        raise ValidationError(
            "描述过长（最多 500 字符）", details={"code": "DESCRIPTION_TOO_LONG"}
        )
    assertNoForbiddenTokens(description)
    return description


def validateRoles(roles: list[str]) -> list[str]:
    if not isinstance(roles, list) or not roles:
        raise ValidationError(
            "允许角色列表不能为空", details={"code": "INVALID_ROLES"}
        )
    if len(roles) > _MAX_ROLES:
        raise ValidationError(
            "角色数量超限", details={"code": "INVALID_ROLES"}
        )
    cleaned: list[str] = []
    for role in roles:
        if not isinstance(role, str):
            raise ValidationError(
                "角色必须是字符串", details={"code": "INVALID_ROLES"}
            )
        assertNoForbiddenTokens(role)
        if not _ROLE_PATTERN.match(role):
            raise ValidationError(
                "角色标识不合法", details={"code": "INVALID_ROLES"}
            )
        if role not in cleaned:
            cleaned.append(role)
    return sorted(cleaned)


def validateParamsSchema(kind: str, schema: Any) -> dict[str, Any]:
    """校验能力参数 schema（限制字段、类型、长度、默认值、单位）。"""
    if not isinstance(schema, dict):
        raise ValidationError(
            "参数 schema 必须是对象", details={"code": "INVALID_PARAMS_SCHEMA"}
        )
    assertNoForbiddenTokens(schema)
    unknown = set(schema) - _SCHEMA_KEYS
    if unknown:
        raise ValidationError(
            "参数 schema 含不允许的字段",
            details={"code": "INVALID_PARAMS_SCHEMA"},
        )
    allowedFields = schema.get("allowedFields", [])
    if not isinstance(allowedFields, list):
        raise ValidationError(
            "allowedFields 必须是数组",
            details={"code": "INVALID_PARAMS_SCHEMA"},
        )
    if len(allowedFields) > _MAX_PARAM_FIELDS:
        raise ValidationError(
            "allowedFields 数量超限",
            details={"code": "INVALID_PARAMS_SCHEMA"},
        )
    seen: list[str] = []
    for field in allowedFields:
        if not isinstance(field, str) or not _FIELD_PATTERN.match(field):
            raise ValidationError(
                "参数名不合法", details={"code": "INVALID_PARAMS_SCHEMA"}
            )
        if field in seen:
            raise ValidationError(
                "参数名重复", details={"code": "INVALID_PARAMS_SCHEMA"}
            )
        seen.append(field)
    required = schema.get("required", [])
    if not isinstance(required, list) or any(r not in seen for r in required):
        raise ValidationError(
            "required 必须属于 allowedFields",
            details={"code": "INVALID_PARAMS_SCHEMA"},
        )
    types = schema.get("types", {})
    if not isinstance(types, dict) or any(
        k not in seen or v not in _SCHEMA_TYPES for k, v in types.items()
    ):
        raise ValidationError(
            "types 必须声明允许字段且仅含 number/string/boolean",
            details={"code": "INVALID_PARAMS_SCHEMA"},
        )
    maxLength = schema.get("maxLength", {})
    if not isinstance(maxLength, dict) or any(
        k not in seen or not isinstance(v, int) or not (1 <= v <= _MAX_STRING_LEN)
        for k, v in maxLength.items()
    ):
        raise ValidationError(
            "maxLength 不合法", details={"code": "INVALID_PARAMS_SCHEMA"}
        )
    defaults = schema.get("defaults", {})
    if not isinstance(defaults, dict) or any(k not in seen for k in defaults):
        raise ValidationError(
            "defaults 不合法", details={"code": "INVALID_PARAMS_SCHEMA"}
        )
    units = schema.get("units", {})
    if not isinstance(units, dict) or any(k not in seen for k in units):
        raise ValidationError(
            "units 不合法", details={"code": "INVALID_PARAMS_SCHEMA"}
        )
    for _field, values in units.items():
        if (
            not isinstance(values, list)
            or not values
            or len(values) > 16
            or any(not isinstance(v, str) or not v.strip() for v in values)
        ):
            raise ValidationError(
                "units 允许值不合法", details={"code": "INVALID_PARAMS_SCHEMA"}
            )
    if kind == "ACTION" and not seen:
        raise ValidationError(
            "动作能力必须声明 allowedFields",
            details={"code": "INVALID_PARAMS_SCHEMA"},
        )
    return {
        "allowedFields": list(seen),
        "required": list(required),
        "types": dict(types),
        "maxLength": dict(maxLength),
        "defaults": dict(defaults),
        "units": {k: list(v) for k, v in units.items()},
    }


def formatDecimal(value: Any) -> str:
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            "数值格式不合法", details={"code": "INVALID_PARAMETER"}
        ) from exc
    if not dec.is_finite():
        raise ValidationError(
            "数值必须为有限数", details={"code": "INVALID_PARAMETER"}
        )
    return str(dec.quantize(Decimal("0.0001")))


def normalizeTargets(targets: list[dict[str, Any]]) -> list[dict[str, str]]:
    """规范排序去重目标（objectCode/itemCode 去空白 + 大写）。"""
    normalized: dict[tuple[str, str], dict[str, str]] = {}
    for target in targets:
        obj = str(target.get("objectCode") or "").strip().upper()
        item = str(target.get("itemCode") or "").strip().upper()
        if not obj or not item:
            raise ValidationError(
                "目标缺少对象或明细标识",
                details={"code": "INVALID_TARGET"},
            )
        assertNoForbiddenTokens(obj)
        assertNoForbiddenTokens(item)
        normalized[(obj, item)] = {"objectCode": obj, "itemCode": item}
    return [normalized[key] for key in sorted(normalized)]


def canonicalParams(
    params: Any, schema: dict[str, Any]
) -> dict[str, Any]:
    """按能力 schema 校验并规范化参数（统一单位、数值、缺省值）。"""
    if not isinstance(params, dict):
        raise ValidationError(
            "params 必须是对象", details={"code": "INVALID_PARAMETER"}
        )
    allowed = list(schema.get("allowedFields", []))
    if any(key not in allowed for key in params):
        raise ValidationError(
            "params 含未允许字段", details={"code": "INVALID_PARAMETER"}
        )
    assertNoForbiddenTokens(params)
    types = schema.get("types", {})
    required = schema.get("required", [])
    maxLength = schema.get("maxLength", {})
    defaults = schema.get("defaults", {})
    units = schema.get("units", {})
    merged = dict(params)
    for field in allowed:
        if field not in merged and field in defaults:
            merged[field] = defaults[field]
        if field in required and field not in merged:
            raise ValidationError(
                f"缺少必填参数：{field}",
                details={"code": "PARAM_REQUIRED", "field": field},
            )
    canonical: dict[str, Any] = {}
    for field in sorted(merged):
        value = merged[field]
        fieldType = types.get(field, "string")
        if isinstance(value, (dict, list)):
            raise ValidationError(
                "参数值必须为标量", details={"code": "INVALID_PARAMETER"}
            )
        if fieldType == "number":
            if isinstance(value, bool):
                raise ValidationError(
                    "数值参数不接受布尔值",
                    details={"code": "INVALID_PARAMETER"},
                )
            if isinstance(value, str):
                try:
                    number = float(value)
                except ValueError as exc:
                    raise ValidationError(
                        "数值格式不合法", details={"code": "INVALID_PARAMETER"}
                    ) from exc
                if not math.isfinite(number):
                    raise ValidationError(
                        "数值必须为有限数", details={"code": "INVALID_PARAMETER"}
                    )
            canonical[field] = formatDecimal(value)
        elif fieldType == "boolean":
            if not isinstance(value, bool):
                raise ValidationError(
                    "布尔参数类型不合法",
                    details={"code": "INVALID_PARAMETER"},
                )
            canonical[field] = value
        else:
            if not isinstance(value, str):
                raise ValidationError(
                    "字符串参数类型不合法",
                    details={"code": "INVALID_PARAMETER"},
                )
            text = value.strip()
            assertNoForbiddenTokens(text)
            limit = int(maxLength.get(field, _MAX_STRING_LEN))
            if len(text) > limit:
                raise ValidationError(
                    "字符串参数长度超限",
                    details={"code": "INVALID_PARAMETER"},
                )
            if field in units:
                text = text.upper()
                allowedUnits = [str(u).upper() for u in units[field]]
                if text not in allowedUnits:
                    raise ValidationError(
                        "单位不在允许值域内",
                        details={"code": "INVALID_PARAMETER"},
                    )
            canonical[field] = text
    return canonical


def buildVersions(
    *,
    ruleVersion: int,
    ruleBindingVersion: int,
    functionVersion: int,
    functionBindingVersion: int,
    actionVersion: int,
    actionBindingVersion: int,
    semanticVersion: str = SEMANTIC_VERSION,
    semanticReleaseId: int | None = None,
    semanticManifestHash: str | None = None,
    semanticBaseReleaseId: int | None = None,
    semanticVersionSource: str = SEMANTIC_SOURCE_PLACEHOLDER,
    semanticVersionReason: str | None = None,
) -> dict[str, Any]:
    """版本快照（能力 / 绑定 / 工具 / 策略 / **语义发布版本**）。

    语义版本来自 ONT-03 的已激活发布（复用 P1-04 ``resolveSemanticVersionRef``）；
    沙箱内没有任何发布时保留占位并**显式标注来源与原因**（不伪装成发布版本）。
    """
    return {
        "ruleVersion": ruleVersion,
        "ruleBindingVersion": ruleBindingVersion,
        "functionVersion": functionVersion,
        "functionBindingVersion": functionBindingVersion,
        "actionVersion": actionVersion,
        "toolVersion": actionVersion,
        "bindingVersion": actionBindingVersion,
        "policyVersion": POLICY_VERSION,
        "semanticVersion": semanticVersion,
        "semanticReleaseId": semanticReleaseId,
        "semanticManifestHash": semanticManifestHash,
        "semanticBaseReleaseId": semanticBaseReleaseId,
        "semanticVersionSource": semanticVersionSource,
        "semanticVersionReason": semanticVersionReason,
    }


def buildIntentSummary(
    *,
    organization: str,
    operator: str,
    objectCode: str,
    itemCode: str,
    objectRevision: int,
    targetQty: Any,
    params: dict[str, Any],
    versions: dict[str, Any],
    ruleConclusion: str,
) -> dict[str, Any]:
    return {
        "sandboxMode": SANDBOX_MODE,
        "organization": organization,
        "operator": operator,
        "target": {"objectCode": objectCode, "itemCode": itemCode},
        "objectRevision": objectRevision,
        "targetQty": formatDecimal(targetQty),
        "params": params,
        "versions": versions,
        "ruleConclusion": ruleConclusion,
        "policyVersion": POLICY_VERSION,
        # 语义版本以版本快照为准（避免摘要与凭据两处口径漂移）。
        "semanticVersion": str(versions.get("semanticVersion") or SEMANTIC_VERSION),
    }


def digestSummary(summary: dict[str, Any]) -> str:
    raw = json.dumps(
        summary, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def computeIdempotencyKey(
    *,
    organization: str,
    principal: str,
    actionId: str,
    canonicalDigest: str,
    intentId: str,
) -> str:
    payload = {
        "sandboxMode": SANDBOX_MODE,
        "organization": organization,
        "principal": principal,
        "actionId": actionId,
        "canonicalDigest": canonicalDigest,
        "intentId": intentId,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def redactRefs(
    *, organization: str, objectCode: str, itemCode: str, actor: str
) -> dict[str, str]:
    """脱敏标识（时间线 / 日志用）：只输出不可逆短摘要，不回显原始值。"""

    def _ref(prefix: str, value: str) -> str:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
        return f"{prefix}-{digest}"

    return {
        "orgRef": _ref("ORG", organization),
        "objectRef": _ref("OBJ", objectCode),
        "itemRef": _ref("ITEM", itemCode),
        "actorRef": _ref("ACT", actor),
    }


def evaluateRule(quantity: Any, status: str) -> tuple[str, str | None]:
    """内置规则 handler：正数且开放。"""
    qty = Decimal(str(quantity))
    if str(status).upper() != "OPEN":
        return "REJECT", REASON_RULE_CLOSED
    if qty <= Decimal("0"):
        return "REJECT", REASON_RULE_NOT_POSITIVE
    return "PASS", None


def readAvailableQty(quantity: Any) -> Decimal:
    """内置只读函数 handler：读取权威可用量。"""
    return Decimal(str(quantity)).quantize(Decimal("0.0001"))
