"""ONT-05 纯策略单测（规范化 / 摘要 / 参数 / 脚本拒绝 / 沙箱门禁）。"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.config import getSettings
from app.domain.exceptions import PermissionDeniedError, ValidationError
from app.services.ont05_policy import (
    assertSandboxEnabled,
    buildIntentSummary,
    canonicalParams,
    computeIdempotencyKey,
    digestSummary,
    evaluateRule,
    formatDecimal,
    normalizeTargets,
    readAvailableQty,
    redactRefs,
    validateCapabilityName,
    validateHandlerRef,
    validateParamsSchema,
    validateRoles,
)

SCHEMA = {
    "allowedFields": ["quantity", "unit"],
    "required": ["quantity"],
    "types": {"quantity": "number", "unit": "string"},
    "maxLength": {"unit": 8},
    "defaults": {"unit": "EA"},
    "units": {"unit": ["EA", "PCS"]},
}


def test_目标规范排序去重并大写() -> None:
    targets = normalizeTargets(
        [
            {"objectCode": " sim_item ", "itemCode": "x-01"},
            {"objectCode": "SIM_ITEM", "itemCode": "X-01"},
            {"objectCode": "SIM_ITEM", "itemCode": "X-02"},
        ]
    )
    assert targets == [
        {"objectCode": "SIM_ITEM", "itemCode": "X-01"},
        {"objectCode": "SIM_ITEM", "itemCode": "X-02"},
    ]


def test_参数统一单位数值与缺省值() -> None:
    normalized = canonicalParams({"quantity": 3}, SCHEMA)
    assert normalized == {"quantity": "3.0000", "unit": "EA"}
    assert formatDecimal(Decimal("1.23456")) == "1.2346"
    pcs = canonicalParams({"quantity": "4", "unit": "pcs"}, SCHEMA)
    assert pcs == {"quantity": "4.0000", "unit": "PCS"}


@pytest.mark.parametrize(
    "params,code",
    [
        ({"quantity": 3, "extra": 1}, "INVALID_PARAMETER"),
        ({"quantity": True}, "INVALID_PARAMETER"),
        ({"quantity": "NaN"}, "INVALID_PARAMETER"),
        ({"quantity": 3, "unit": "KG"}, "INVALID_PARAMETER"),
        ({"unit": "EA"}, "PARAM_REQUIRED"),
    ],
)
def test_参数非法值被拒(params: dict, code: str) -> None:
    with pytest.raises(ValidationError) as exc:
        canonicalParams(params, SCHEMA)
    assert exc.value.details["code"] == code


@pytest.mark.parametrize(
    "text,code",
    [
        ("<script>alert(1)</script>", "SCRIPT_FORBIDDEN"),
        ("http://evil.example/x", "URL_FORBIDDEN"),
        ("__import__('os').system('id')", "DYNAMIC_IMPORT_FORBIDDEN"),
    ],
)
def test_拒绝任意脚本URL与动态导入(text: str, code: str) -> None:
    with pytest.raises(ValidationError) as exc:
        validateRoles([text])
    assert exc.value.details["code"] == code
    with pytest.raises(ValidationError) as exc2:
        validateHandlerRef("ACTION", text)
    assert exc2.value.details["code"] == code
    with pytest.raises(ValidationError):
        canonicalParams({"quantity": 3, "unit": text}, SCHEMA)


def test_能力名与handler白名单() -> None:
    assert validateCapabilityName("sim_register", "ACTION") == "SIM_REGISTER"
    with pytest.raises(ValidationError):
        validateCapabilityName("bad name", "ACTION")
    assert validateHandlerRef("ACTION", "action_sim_register") == "action_sim_register"
    with pytest.raises(ValidationError) as exc:
        validateHandlerRef("ACTION", "arbitrary_handler")
    assert exc.value.details["code"] == "HANDLER_NOT_ALLOWED"


def test_参数schema限制字段类型长度与未知键() -> None:
    ok = validateParamsSchema("ACTION", SCHEMA)
    assert ok["allowedFields"] == ["quantity", "unit"]
    with pytest.raises(ValidationError):
        validateParamsSchema("ACTION", {"allowedFields": ["quantity"], "evil": 1})
    with pytest.raises(ValidationError):
        validateParamsSchema("ACTION", {})
    with pytest.raises(ValidationError):
        validateParamsSchema(
            "ACTION",
            {
                "allowedFields": ["x"],
                "types": {"x": "object"},
            },
        )


def test_摘要稳定且绑定版本目标修订() -> None:
    versions = {"actionVersion": 1, "bindingVersion": 1}
    base = buildIntentSummary(
        organization="ORG_A",
        operator="u1",
        objectCode="SIM_ITEM",
        itemCode="X-01",
        objectRevision=7,
        targetQty=Decimal("3"),
        params={"quantity": "3.0000", "unit": "EA"},
        versions=versions,
        ruleConclusion="PASS",
    )
    reordered = dict(reversed(list(base.items())))
    assert digestSummary(base) == digestSummary(reordered)
    changed = buildIntentSummary(
        organization="ORG_A",
        operator="u1",
        objectCode="SIM_ITEM",
        itemCode="X-01",
        objectRevision=8,
        targetQty=Decimal("3"),
        params={"quantity": "3.0000", "unit": "EA"},
        versions=versions,
        ruleConclusion="PASS",
    )
    assert digestSummary(base) != digestSummary(changed)


def test_幂等键不含requestId且区分意图() -> None:
    key1 = computeIdempotencyKey(
        organization="ORG_A",
        principal="u1",
        actionId="SIM_REGISTER",
        canonicalDigest="d1",
        intentId="i1",
    )
    key2 = computeIdempotencyKey(
        organization="ORG_A",
        principal="u1",
        actionId="SIM_REGISTER",
        canonicalDigest="d1",
        intentId="i2",
    )
    assert key1 != key2
    assert "req" not in key1


def test_脱敏标识不回显原值() -> None:
    refs = redactRefs(
        organization="ORG_A", objectCode="SIM_ITEM", itemCode="X-01", actor="u1"
    )
    joined = " ".join(refs.values())
    assert "ORG_A" not in joined
    assert "SIM_ITEM" not in joined
    assert "X-01" not in joined


def test_规则与只读函数() -> None:
    assert evaluateRule(3, "OPEN") == ("PASS", None)
    assert evaluateRule(0, "OPEN") == ("REJECT", "RULE_NOT_POSITIVE")
    assert evaluateRule(3, "CLOSED") == ("REJECT", "RULE_CLOSED")
    assert readAvailableQty(3) == Decimal("3.0000")


def test_沙箱门禁_默认关闭_非test环境拒绝(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENABLE_ONTOLOGY_ACTIONS", raising=False)
    getSettings.cache_clear()
    try:
        with pytest.raises(PermissionDeniedError) as exc:
            assertSandboxEnabled()
        assert exc.value.details["code"] == "SANDBOX_DISABLED"
        monkeypatch.setenv("ENABLE_ONTOLOGY_ACTIONS", "true")
        monkeypatch.setenv("APP_ENV", "production")
        getSettings.cache_clear()
        with pytest.raises(PermissionDeniedError) as exc2:
            assertSandboxEnabled()
        assert exc2.value.details["code"] == "NOT_SANDBOX_ENV"
    finally:
        monkeypatch.delenv("ENABLE_ONTOLOGY_ACTIONS", raising=False)
        getSettings.cache_clear()
