"""V1.5.1 INT-08 · B03-QA 四组对照环境守卫行为测试。

覆盖 INT-08.C01 / C09 / C08 的环境侧契约（纯守卫，无外部连接）：

- 四组 ``A/B/C/D`` 只允许批准开关（``QA_TEST_PG_RESET`` /
  ``WIKI_BATCH_VECTOR_DELETE_ENABLED``）不同，其余依赖版本指纹必须一致；
- 不同组共用 PG 库/服务、Milvus 库或集合/服务、Neo4j 服务 ⇒ 拒绝运行；
- 每组输出独立的脱敏环境标识（不含账号、口令或连接串）；
- 冻结三轮必须同 SHA / 同依赖指纹 / 同清单且三轮齐全，缺轮、混版、
  重复、未完成一律拒绝，不得用历史数据拼轮；
- 恢复默认值：``full`` 清理、批量开关关、向量同步总开关开。

用例数刻意保持较少：``unit/conftest.py`` 的 autouse 夹具会连真实 PG，
参数化拆成大量短用例会让单文件在共享 pytest 锁下排队过久。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[4]
_SCRIPT_DIR = _REPO_ROOT / "scripts" / "ci"
sys.path.insert(0, str(_SCRIPT_DIR))

import b03_experiment_guard as guard  # noqa: E402

_MILVUS_PORTS = "19601,19602,19603,19604"
_APPROVED = {
    "A": ("full", False),
    "B": ("selective", False),
    "C": ("full", True),
    "D": ("selective", True),
}


def _groupEnv(group: str, **overrides: str) -> dict[str, str]:
    index = "ABCD".index(group)
    env = {
        "TEST_DATABASE_URL": (
            "postgresql+asyncpg://qa_user:topsecret@127.0.0.1:"
            f"{5437 + index}/qa_metadata_test_v151b_{group.lower()}"
        ),
        "TEST_NEO4J_URI": f"bolt://localhost:{17688 + index}",
        "MILVUS_URI": f"http://127.0.0.1:{19601 + index}",
        "MILVUS_TEST_DB_NAME": f"qa_v151b_{group.lower()}",
        "QA_TEST_PG_RESET": _APPROVED[group][0],
        "WIKI_BATCH_VECTOR_DELETE_ENABLED": "true" if _APPROVED[group][1] else "false",
        "WIKI_VECTOR_SYNC_ENABLED": "true",
        "B03_ALLOWED_MILVUS_PORTS": _MILVUS_PORTS,
    }
    env.update(overrides)
    return env


def _snapshot(group: str, **overrides: str) -> dict:
    return asdict(guard.resolveGroupEnv(group, _groupEnv(group, **overrides)))


def _round(index: int, **overrides) -> dict:
    payload = {
        "round": index,
        "sha": "candidate-sha",
        "runtimeFingerprint": "deps-abc",
        "manifestSha256": "manifest-abc",
        "switchFingerprint": "switch-abc",
        "complete": True,
        "exitCode": 0,
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# 四组批准开关与独立环境标识（C01 / C09）
# ---------------------------------------------------------------------------


def test_group_switches_resolve_with_independent_redacted_identifier() -> None:
    first = {g: guard.resolveGroupEnv(g, _groupEnv(g)) for g in "ABCD"}
    second = {g: guard.resolveGroupEnv(g, _groupEnv(g)) for g in "ABCD"}
    for group, (pgMode, wikiBatch) in _APPROVED.items():
        resolved = first[group]
        assert resolved.group == group
        assert resolved.pgResetMode == pgMode
        assert resolved.wikiBatchEnabled is wikiBatch
        assert resolved.wikiVectorSyncEnabled is True
        assert resolved.environmentId.startswith(f"{group}-")
        assert resolved.environmentId == second[group].environmentId
        rendered = json.dumps(asdict(resolved), ensure_ascii=False)
        for secret in ("topsecret", "qa_user", "postgresql+asyncpg"):
            assert secret not in rendered
    assert len({r.environmentId for r in first.values()}) == 4
    assert len({r.runtimeFingerprint for r in first.values()}) == 1


def test_group_rejects_unapproved_switches_and_master_switch_off() -> None:
    cases = [
        ("A", {"QA_TEST_PG_RESET": "selective"}),
        ("B", {"QA_TEST_PG_RESET": "full"}),
        ("C", {"WIKI_BATCH_VECTOR_DELETE_ENABLED": "false"}),
        ("D", {"WIKI_BATCH_VECTOR_DELETE_ENABLED": "false"}),
        ("A", {"QA_TEST_PG_RESET": "turbo"}),
        ("A", {"WIKI_BATCH_VECTOR_DELETE_ENABLED": "maybe"}),
    ]
    for group, overrides in cases:
        with pytest.raises(guard.ExperimentGuardError):
            guard.resolveGroupEnv(group, _groupEnv(group, **overrides))
    for group in "ABCD":
        with pytest.raises(guard.ExperimentGuardError, match="WIKI_VECTOR_SYNC_ENABLED"):
            guard.resolveGroupEnv(group, _groupEnv(group, WIKI_VECTOR_SYNC_ENABLED="false"))


def test_group_rejects_unsafe_or_shared_targets() -> None:
    cases = [
        ({"TEST_DATABASE_URL": "postgresql+asyncpg://qa_user:x@10.0.0.8:5432/qa_metadata_test_a"}, "回环|主机"),
        ({"TEST_DATABASE_URL": "postgresql+asyncpg://qa_user:x@127.0.0.1:5437/qa_metadata"}, "测试库|拒绝"),
        ({"MILVUS_TEST_DB_NAME": ""}, "MILVUS_TEST_DB_NAME|default"),
        ({"MILVUS_TEST_DB_NAME": "default"}, "MILVUS_TEST_DB_NAME|default"),
        ({"MILVUS_DB_NAME": "qa_other"}, "MILVUS_DB_NAME"),
        ({"MILVUS_URI": "http://127.0.0.1:19530"}, "端口|port"),
        ({"TEST_NEO4J_URI": "bolt://localhost:7687"}, "7687"),
        ({"TEST_NEO4J_URI": ""}, "TEST_NEO4J_URI"),
    ]
    for overrides, pattern in cases:
        with pytest.raises(guard.ExperimentGuardError, match=pattern):
            guard.resolveGroupEnv("A", _groupEnv("A", **overrides))


def test_matrix_accepts_four_isolated_groups_only() -> None:
    report = guard.validateMatrix([_snapshot(g) for g in "ABCD"])
    assert set(report["environmentIds"]) == set("ABCD")
    assert len(set(report["environmentIds"].values())) == 4
    assert report["runtimeFingerprint"]


def test_matrix_rejects_shared_pg_milvus_or_neo4j() -> None:
    snapshots = [_snapshot(g) for g in "ABCD"]
    cases = [
        ("pgIdentity", "PG", 1),
        ("pgService", "PG", 1),
        ("milvusIdentity", "Milvus", 2),
        ("milvusService", "Milvus", 2),
        ("neo4jIdentity", "Neo4j", 2),
    ]
    for field, pattern, targetIndex in cases:
        cloned = [dict(s) for s in snapshots]
        cloned[targetIndex][field] = cloned[0][field]
        with pytest.raises(guard.ExperimentGuardError, match=pattern):
            guard.validateMatrix(cloned)


def test_matrix_rejects_missing_duplicate_or_mixed_version() -> None:
    with pytest.raises(guard.ExperimentGuardError, match="A.*B.*C.*D|四组|缺"):
        guard.validateMatrix([_snapshot(g) for g in "ABC"])
    with pytest.raises(guard.ExperimentGuardError, match="重复|duplicate|A"):
        guard.validateMatrix([_snapshot(g) for g in "ABCD"] + [_snapshot("A")])

    snapshots = [_snapshot(g) for g in "ABCD"]
    for snapshot in snapshots[:2]:
        snapshot["runtimeFingerprint"] = "deps-old"
    with pytest.raises(guard.ExperimentGuardError, match="依赖|版本|runtime"):
        guard.validateMatrix(snapshots)

    snapshots = [_snapshot(g) for g in "ABCD"]
    for snapshot in snapshots:
        snapshot["imageDigest"] = "sha256:abc"
    guard.validateMatrix(snapshots)
    snapshots[3]["imageDigest"] = "sha256:def"
    with pytest.raises(guard.ExperimentGuardError, match="镜像|image|Digest"):
        guard.validateMatrix(snapshots)


# ---------------------------------------------------------------------------
# 冻结三轮（C09）
# ---------------------------------------------------------------------------


def test_frozen_rounds_accept_three_same_version_rounds() -> None:
    report = guard.validateFrozenRounds([_round(1), _round(2), _round(3)])
    assert report["sha"] == "candidate-sha"
    assert report["rounds"] == [1, 2, 3]
    assert report["failuresPreserved"] is True


def test_frozen_rounds_reject_missing_duplicate_incomplete() -> None:
    cases = [
        ([_round(1), _round(2)], "三轮|3|缺"),
        ([_round(1), _round(2), _round(4)], "轮次|缺|1"),
        ([_round(1), _round(2), _round(2)], "重复|轮次"),
        ([_round(1), _round(2, complete=False), _round(3)], "未完成|complete|取消"),
        ([_round(1), {"round": 2}, _round(3)], "round|缺|必填"),
    ]
    for rounds, pattern in cases:
        with pytest.raises(guard.ExperimentGuardError, match=pattern):
            guard.validateFrozenRounds(rounds)


def test_frozen_rounds_reject_mixed_version_or_manifest() -> None:
    cases = [
        ("sha", "other-sha", "SHA|sha|混"),
        ("runtimeFingerprint", "deps-new", "依赖|版本|runtime"),
        ("manifestSha256", "manifest-new", "清单|manifest"),
        ("switchFingerprint", "switch-new", "开关|switch"),
        ("imageDigest", "sha256:other", "镜像|image|Digest"),
    ]
    for field, value, pattern in cases:
        rounds = [_round(1), _round(2), _round(3)]
        if field == "imageDigest":
            for item in rounds:
                item[field] = "sha256:base"
        rounds[1][field] = value
        with pytest.raises(guard.ExperimentGuardError, match=pattern):
            guard.validateFrozenRounds(rounds)


# ---------------------------------------------------------------------------
# 恢复默认值与 CLI
# ---------------------------------------------------------------------------


def test_restore_defaults_accept_full_false_true_and_reject_changes() -> None:
    ok = guard.validateRestoredDefaults({})
    assert ok["ok"] is True
    assert ok["effective"] == {
        "QA_TEST_PG_RESET": "full",
        "WIKI_BATCH_VECTOR_DELETE_ENABLED": False,
        "WIKI_VECTOR_SYNC_ENABLED": True,
    }
    for bad in (
        {"QA_TEST_PG_RESET": "selective"},
        {"WIKI_BATCH_VECTOR_DELETE_ENABLED": "true"},
        {"WIKI_VECTOR_SYNC_ENABLED": "false"},
    ):
        result = guard.validateRestoredDefaults(bad)
        assert result["ok"] is False
        assert result["errors"]


def test_cli_group_matrix_rounds_and_restore_check(tmp_path: Path) -> None:
    script = str(_SCRIPT_DIR / "b03_experiment_guard.py")
    ok = subprocess.run(
        [sys.executable, script, "group", "--group", "A", "--json"],
        env=_groupEnv("A"),
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["environmentId"].startswith("A-")

    bad = subprocess.run(
        [sys.executable, script, "group", "--group", "A", "--json"],
        env=_groupEnv("A", QA_TEST_PG_RESET="selective"),
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 2
    assert "拒绝" in bad.stderr

    groupsDir = tmp_path / "groups"
    groupsDir.mkdir()
    for group in "ABCD":
        (groupsDir / f"{group}.json").write_text(
            json.dumps(_snapshot(group)), encoding="utf-8"
        )
    matrix = subprocess.run(
        [sys.executable, script, "matrix", "--groups-dir", str(groupsDir), "--json"],
        capture_output=True,
        text=True,
    )
    assert matrix.returncode == 0, matrix.stderr
    assert json.loads(matrix.stdout)["ok"] is True

    manifest = tmp_path / "rounds.json"
    manifest.write_text(
        json.dumps({"rounds": [_round(1), _round(2), _round(3)]}), encoding="utf-8"
    )
    rounds = subprocess.run(
        [sys.executable, script, "rounds", "--manifest", str(manifest), "--json"],
        capture_output=True,
        text=True,
    )
    assert rounds.returncode == 0, rounds.stderr
    manifest.write_text(json.dumps({"rounds": [_round(1), _round(2)]}), encoding="utf-8")
    badRounds = subprocess.run(
        [sys.executable, script, "rounds", "--manifest", str(manifest), "--json"],
        capture_output=True,
        text=True,
    )
    assert badRounds.returncode == 2

    cleanEnv = {"PATH": os.environ.get("PATH", "")}
    restoreOk = subprocess.run(
        [sys.executable, script, "restore-check", "--json"],
        env=cleanEnv,
        capture_output=True,
        text=True,
    )
    assert restoreOk.returncode == 0, restoreOk.stderr
    assert json.loads(restoreOk.stdout)["effective"]["QA_TEST_PG_RESET"] == "full"
    restoreBad = subprocess.run(
        [sys.executable, script, "restore-check", "--json"],
        env={**cleanEnv, "QA_TEST_PG_RESET": "selective"},
        capture_output=True,
        text=True,
    )
    assert restoreBad.returncode == 2
    assert json.loads(restoreBad.stdout)["ok"] is False


def test_conservative_defaults_match_restore_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import getSettings
    from app.tests._pg_reset import resolveResetMode

    monkeypatch.delenv("QA_TEST_PG_RESET", raising=False)
    monkeypatch.delenv("QA_TEST_PG_RESET_LOCK_TIMEOUT_MS", raising=False)
    assert resolveResetMode(None) == "full"

    for var in ("WIKI_VECTOR_SYNC_ENABLED", "WIKI_BATCH_VECTOR_DELETE_ENABLED"):
        monkeypatch.delenv(var, raising=False)
    getSettings.cache_clear()
    try:
        settings = getSettings()
        assert settings.wikiVectorSyncEnabled is True
        assert settings.wikiBatchVectorDeleteEnabled is False
    finally:
        getSettings.cache_clear()
