"""V1.0 B02 · 评测真实身份映射 + 获准规则合同校验（纯函数层）。

- R17-N2 / O-12：``scripts.eval.fusion.identity`` 的映射读取 / 精确匹配 / fail-closed；
- O-11：``scripts.eval.fusion.approved_rules`` 的六字段 + UTC 有效期 + 失效 / 冲突 /
  撤销 / 空表不算通过（B02 收口）。
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts.eval.fusion.approved_rules import (
    ISSUE_CONFLICT,
    ISSUE_EMPTY_RULES,
    ISSUE_EXPIRED,
    ISSUE_INVALID_REVOCATION,
    ISSUE_INVALID_SHAPE,
    ISSUE_INVALID_UTC_WINDOW,
    ISSUE_MISSING_FIELDS,
    ISSUE_NOT_YET_EFFECTIVE,
    ISSUE_REVOCATION_TARGET_UNKNOWN,
    ISSUE_REVOKED,
    loadApprovedRules,
    validateApprovedRules,
)
from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.identity import (
    CODE_MAP_INVALID,
    CODE_MAP_MISSING,
    CODE_UNMAPPED,
    EvalIdentityError,
    loadIdentityMap,
    matchIdentityBinding,
)

_VALID_RULE = {
    "ruleCode": "RULE-001",
    "formalVersion": "1",
    "effectiveFromUtc": "2026-12-01",
    "effectiveToUtc": "2027-01-01",
    "approvedBy": "procurement-owner",
    "source": "candidate-17/v152-rule01/1.0",
}

_MAP = {
    "schemaVersion": "v10-b02/1.0",
    "environment": "unit",
    "entries": [
        {
            "role": "purchaser",
            "org": "A",
            "user": "",
            "username": "d01_buyer_proc",
            "roleCode": "d01_buyer_proc",
            "orgCode": "d01_org_proc",
        },
        {
            "role": "legal",
            "org": "A",
            "user": "",
            "username": "d01_legal_proc",
            "roleCode": "d01_legal_proc",
            "orgCode": "d01_org_legal",
        },
    ],
}


def _write(tmp_path: Path, name: str, payload: object) -> str:
    target = tmp_path / name
    target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return str(target)


def _r13(rules: list[object], **extra: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "schemaVersion": "v152-r13/1.0",
        "rules": rules,
        "pending": [],
    }
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# 身份映射（纯函数；DB 解析见 integration 用例）
# ---------------------------------------------------------------------------


def test_identity_map_loads_and_matches_by_role_org(tmp_path: Path) -> None:
    path = _write(tmp_path, "map.json", _MAP)
    entries = loadIdentityMap(path)
    assert len(entries) == 2
    binding = matchIdentityBinding(parseIdentity("role=legal;org=A"), entries)
    assert binding.username == "d01_legal_proc"
    assert binding.roleCode == "d01_legal_proc"


def test_identity_map_missing_env_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("V15_EVAL_IDENTITY_MAP", raising=False)
    with pytest.raises(EvalIdentityError) as exc:
        loadIdentityMap()
    assert exc.value.code == CODE_MAP_MISSING


def test_identity_map_invalid_schema_fails_closed(tmp_path: Path) -> None:
    path = _write(tmp_path, "map.json", {"schemaVersion": "x", "entries": []})
    with pytest.raises(EvalIdentityError) as exc:
        loadIdentityMap(path)
    assert exc.value.code == CODE_MAP_INVALID


def test_identity_unmapped_user_suffix_is_not_silently_merged(tmp_path: Path) -> None:
    """identity_ref 带 user= 必须精确映射（不得忽略 user 后缀）。"""
    entries = loadIdentityMap(_write(tmp_path, "map.json", _MAP))
    with pytest.raises(EvalIdentityError) as exc:
        matchIdentityBinding(
            parseIdentity("role=purchaser;org=A;user=甲"), entries
        )
    assert exc.value.code == CODE_UNMAPPED


def test_identity_map_unknown_org_fails_closed(tmp_path: Path) -> None:
    entries = loadIdentityMap(_write(tmp_path, "map.json", _MAP))
    with pytest.raises(EvalIdentityError) as exc:
        matchIdentityBinding(parseIdentity("role=purchaser;org=A+B"), entries)
    assert exc.value.code == CODE_UNMAPPED


# ---------------------------------------------------------------------------
# 获准规则合同（O-11）
# ---------------------------------------------------------------------------


def test_empty_rules_is_not_passed(tmp_path: Path) -> None:
    path = _write(tmp_path, "rules.json", _r13([]))
    report = validateApprovedRules(path)
    assert report.activeRules == ()
    assert report.passed is False
    assert ISSUE_EMPTY_RULES in report.issueCodes()
    assert loadApprovedRules(path) == ()


def test_expired_rule_is_explicit_and_not_used(tmp_path: Path) -> None:
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE]))
    asOf = datetime(2027, 2, 1, tzinfo=UTC)  # 已过 effectiveToUtc
    report = validateApprovedRules(path, asOf=asOf)
    assert report.activeRules == ()
    assert ISSUE_EXPIRED in report.issueCodes()
    assert loadApprovedRules(path, asOf=asOf) == ()


def test_not_yet_effective_rule_is_explicit(tmp_path: Path) -> None:
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE]))
    asOf = datetime(2026, 11, 30, tzinfo=UTC)
    report = validateApprovedRules(path, asOf=asOf)
    assert report.activeRules == ()
    assert ISSUE_NOT_YET_EFFECTIVE in report.issueCodes()


def test_active_rule_passes_at_as_of(tmp_path: Path) -> None:
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE]))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.passed is True
    assert len(report.activeRules) == 1
    assert "RULE-001@1" in report.activeRules[0].trace()


def test_conflicting_overlapping_rules_fail_closed(tmp_path: Path) -> None:
    second = dict(
        _VALID_RULE,
        ruleCode="RULE-001",
        formalVersion="2",
        effectiveFromUtc="2026-12-15",
        effectiveToUtc="2027-03-01",
    )
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE, second]))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 20, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_CONFLICT in report.issueCodes()
    assert report.passed is False


def test_same_code_same_version_duplicate_is_conflict(tmp_path: Path) -> None:
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE, dict(_VALID_RULE)]))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_CONFLICT in report.issueCodes()


def test_different_codes_active_are_fine(tmp_path: Path) -> None:
    other = dict(_VALID_RULE, ruleCode="RULE-002", source="candidate-18/v152-rule01/1.0")
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE, other]))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert len(report.activeRules) == 2
    assert report.passed is True


def test_revoked_via_top_level_revocations(tmp_path: Path) -> None:
    revocations = [
        {
            "ruleCode": "RULE-001",
            "formalVersion": "1",
            "revokedAtUtc": "2026-12-10",
            "revokedBy": "procurement-owner",
            "reason": "撤回批准",
        }
    ]
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE], revocations=revocations))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_REVOKED in report.issueCodes()


def test_revoked_via_entry_level_fields(tmp_path: Path) -> None:
    revoked = dict(
        _VALID_RULE,
        revokedAtUtc="2026-12-10T00:00:00Z",
        revokedBy="procurement-owner",
    )
    path = _write(tmp_path, "rules.json", _r13([revoked]))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_REVOKED in report.issueCodes()


def test_future_revocation_does_not_take_effect_early(tmp_path: Path) -> None:
    revocations = [
        {
            "ruleCode": "RULE-001",
            "formalVersion": "1",
            "revokedAtUtc": "2027-02-01",
            "revokedBy": "procurement-owner",
        }
    ]
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE], revocations=revocations))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert len(report.activeRules) == 1
    assert ISSUE_REVOKED not in report.issueCodes()


def test_invalid_revocation_fails_closed_and_excludes_rule(tmp_path: Path) -> None:
    revocations = [
        {
            "ruleCode": "RULE-001",
            "formalVersion": "1",
            "revokedAtUtc": "2026-12-10T00:00:00+08:00",
            "revokedBy": "procurement-owner",
        }
    ]
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE], revocations=revocations))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_INVALID_REVOCATION in report.issueCodes()


def test_revocation_target_unknown_is_reported(tmp_path: Path) -> None:
    revocations = [
        {
            "ruleCode": "RULE-404",
            "formalVersion": "1",
            "revokedAtUtc": "2026-12-10",
            "revokedBy": "procurement-owner",
        }
    ]
    path = _write(tmp_path, "rules.json", _r13([_VALID_RULE], revocations=revocations))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert ISSUE_REVOCATION_TARGET_UNKNOWN in report.issueCodes()


def test_missing_six_field_and_bad_window(tmp_path: Path) -> None:
    partial = {k: v for k, v in _VALID_RULE.items() if k != "source"}
    path = _write(tmp_path, "rules.json", _r13([partial]))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_MISSING_FIELDS in report.issueCodes()

    badWindow = dict(_VALID_RULE, effectiveFromUtc="2027-01-01", effectiveToUtc="2026-12-01")
    path2 = _write(tmp_path, "rules2.json", _r13([badWindow]))
    report2 = validateApprovedRules(path2, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report2.activeRules == ()
    assert ISSUE_INVALID_UTC_WINDOW in report2.issueCodes()


def test_runner_evalUser_no_fabricated_identity_source_guard() -> None:
    """R17-N2 守卫：评测身份入口不得再固定 purchaser / dbUserId=0。"""
    import inspect

    from scripts.eval.fusion.v15_runner_docs import _evalUser

    source = inspect.getsource(_evalUser)
    firstDocEnd = source.find('"""', source.find('"""') + 3)
    body = source[firstDocEnd + 3 :] if firstDocEnd >= 0 else source
    assert "CurrentUser(" not in body
    assert "dbUserId" not in body
    assert "resolveEvalUser" in body


@pytest.mark.asyncio
async def test_timeout_fail_closed_is_not_weakened() -> None:
    """O-17：生产执行包装超时必须抛 TimeoutError（不是空结果成功）。"""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    from app.infrastructure import business_db_pool as pool
    from app.infrastructure.business_db_pool import _SqlaAdapter

    class _Tx:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc: object) -> bool:
            return False

    class _SlowConn:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc: object) -> bool:
            return False

        def begin(self):
            return _Tx()

        async def execute(self, stmt: object) -> object:
            if "SELECT 1" in str(stmt):
                await asyncio.sleep(2)
            return MagicMock()

    engine = MagicMock()
    engine.connect = MagicMock(return_value=_SlowConn())
    adapter = _SqlaAdapter("mysql+aiomysql://u:p@h:3306/db")
    with patch.object(adapter, "_ensureEngine", return_value=engine), patch.object(
        pool,
        "getSettings",
        return_value=SimpleNamespace(
            queryRowLimit=100, queryTimeoutSeconds=0.2
        ),
    ), pytest.raises(TimeoutError):
        await adapter.execute_read_only("SELECT 1")


def test_non_r13_schema_version_is_invalid_shape(tmp_path: Path) -> None:
    """草稿/其它 schemaVersion 不得冒充 R13 已批准登记。"""
    payload = {"schemaVersion": "v152-draft/1.0", "rules": [_VALID_RULE]}
    path = _write(tmp_path, "draft-schema.json", payload)
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_INVALID_SHAPE in report.issueCodes()
    missing = _write(tmp_path, "no-schema.json", {"rules": [_VALID_RULE]})
    assert loadApprovedRules(missing) == ()


def test_date_plus_offset_is_rejected_not_treated_as_utc(tmp_path: Path) -> None:
    """Python 3.12 fromisoformat('2026-12-01+08:00') 会被误读为无时区时间 ⇒ 必须拒绝。"""
    rule = dict(_VALID_RULE, effectiveFromUtc="2026-12-01+08:00")
    path = _write(tmp_path, "offset-date.json", _r13([rule]))
    report = validateApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC))
    assert report.activeRules == ()
    assert ISSUE_INVALID_UTC_WINDOW in report.issueCodes()


def test_unknown_revocation_target_fail_closed_whole_file(tmp_path: Path) -> None:
    revocations = [
        {
            "ruleCode": "RULE-404",
            "formalVersion": "1",
            "revokedAtUtc": "2026-12-10",
            "revokedBy": "procurement-owner",
        }
    ]
    path = _write(tmp_path, "unknown-rev.json", _r13([_VALID_RULE], revocations=revocations))
    assert loadApprovedRules(path, asOf=datetime(2026, 12, 14, tzinfo=UTC)) == ()


def test_non_utf8_files_fail_closed(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe\x00")
    report = validateApprovedRules(str(bad))
    assert report.activeRules == ()
    assert any(code for code in report.issueCodes())
    with pytest.raises(EvalIdentityError) as exc:
        loadIdentityMap(str(bad))
    assert exc.value.code == CODE_MAP_INVALID
