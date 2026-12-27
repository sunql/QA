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

import csv
import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[4]
_SCRIPT_DIR = _REPO_ROOT / "scripts" / "ci"
sys.path.insert(0, str(_SCRIPT_DIR))

import b03_experiment_guard as guard  # noqa: E402
import int08_group_runner as groupRunner  # noqa: E402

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


# ---------------------------------------------------------------------------
# 分组编排器（V1.5.2 · R20.T03）：3 顺序 × 4 组 = 12 份分组记录
# ---------------------------------------------------------------------------


def _fourGroupEnvs() -> dict[str, dict[str, str]]:
    return {group: _groupEnv(group) for group in "ABCD"}


def _fakeRepo(root: Path) -> Path:
    """合成仓库布局：8 个 integration 测试文件，按现行下标 mod 4 分片。"""
    testDir = root / "backend" / "app" / "tests" / "integration"
    testDir.mkdir(parents=True)
    for index in range(8):
        (testDir / f"test_{index}.py").write_text("def test_ok():\n    pass\n", encoding="utf-8")
    return root


def test_group_runner_plan_is_three_orders_times_four_groups() -> None:
    plan = groupRunner.buildPlan()
    assert len(plan) == 12
    expectedSequences = {
        "ABCD": ("A", "B", "C", "D"),
        "DCBA": ("D", "C", "B", "A"),
        "BADC": ("B", "A", "D", "C"),
    }
    assert [spec.order for spec in plan[::4]] == ["ABCD", "DCBA", "BADC"]

    byRound: dict[int, list] = {}
    for spec in plan:
        byRound.setdefault(spec.round, []).append(spec)
    assert sorted(byRound) == [1, 2, 3]
    for roundIndex, specs in byRound.items():
        order = specs[0].order
        assert expectedSequences[order] == tuple(spec.group for spec in specs)
        assert [spec.position for spec in specs] == [1, 2, 3, 4]
        assert all(spec.round == roundIndex for spec in specs)
    assert len({(spec.round, spec.group) for spec in plan}) == 12
    assert len({(spec.order, spec.group) for spec in plan}) == 12


def test_group_runner_resolves_isolated_matrix_and_rejects_shared_or_missing() -> None:
    resolved = groupRunner.resolveGroupMatrix(_fourGroupEnvs())
    assert set(resolved) == set("ABCD")
    assert len({item.environmentId for item in resolved.values()}) == 4
    assert len({item.runtimeFingerprint for item in resolved.values()}) == 1
    for group, item in resolved.items():
        assert item.pgResetMode == _APPROVED[group][0]
        assert item.wikiBatchEnabled is _APPROVED[group][1]
        assert item.wikiVectorSyncEnabled is True

    with pytest.raises(groupRunner.GroupRunnerError, match="缺组|四组|A|B|C|D"):
        groupRunner.resolveGroupMatrix({group: _groupEnv(group) for group in "ABC"})

    shared = _fourGroupEnvs()
    for group in "ABCD":
        shared[group]["TEST_DATABASE_URL"] = (
            "postgresql+asyncpg://qa_user:topsecret@127.0.0.1:5437/qa_metadata_test_v152_r20_shared"
        )
    with pytest.raises(groupRunner.GroupRunnerError, match="共用|PG|pgIdentity"):
        groupRunner.resolveGroupMatrix(shared)


def test_group_runner_runs_twelve_records_with_timing_and_slowest_shard(tmp_path: Path) -> None:
    repoRoot = _fakeRepo(tmp_path / "repo")
    outDir = tmp_path / "out"
    envs = _fourGroupEnvs()
    calls: list[tuple] = []

    def fakeRunner(spec, shard, files, env, workDir):
        calls.append((spec.round, spec.order, spec.group, shard, tuple(files), env.get("TEST_DATABASE_URL")))
        seconds = {0: 1.0, 1: 2.0, 2: 5.0, 3: 1.5}[shard] + spec.round * 0.1
        exitCode = 1 if (spec.round == 3 and spec.group == "D" and shard == 0) else 0
        return groupRunner.ShardRun(shard=shard, seconds=seconds, exitCode=exitCode, complete=True)

    report = groupRunner.runGroupMatrix(
        repoRoot=repoRoot,
        envs=envs,
        sha="candidate-sha-synthetic",
        outDir=outDir,
        runner=fakeRunner,
        snapshotSet="synthetic-r20-test",
    )
    assert report["ok"] is True
    assert report["records"] == 12
    assert len(calls) == 48
    assert [call[2] for call in calls[::4]] == list("ABCD") + list("DCBA") + list("BADC")
    assert calls[0][4] == (
        "app/tests/integration/test_0.py",
        "app/tests/integration/test_4.py",
    )
    assert calls[1][4] == (
        "app/tests/integration/test_1.py",
        "app/tests/integration/test_5.py",
    )
    # 每次调用拿到的是该组自己的隔离库（不是别的组）
    assert "qa_metadata_test_v151b_a" in calls[0][5]
    assert "qa_metadata_test_v151b_d" in calls[12][5]

    rows = groupRunner.readGroupMatrix(outDir / "group-matrix.csv")
    assert len(rows) == 12
    byKey = {(int(row["round"]), row["group"]): row for row in rows}
    for row in rows:
        assert row["snapshot_set"] == "synthetic-r20-test"
        assert row["sha"] == "candidate-sha-synthetic"
        assert row["slowestShard"] == "2"
        roundIndex = int(row["round"])
        assert float(row["slowestShardSeconds"]) == pytest.approx(5.0 + roundIndex * 0.1, abs=0.01)
        assert float(row["totalSeconds"]) == pytest.approx(9.5 + 4 * roundIndex * 0.1, abs=0.01)
        assert float(row["timerOverheadSeconds"]) >= 0.0
        assert row["environmentId"].startswith(row["group"] + "-")
    assert byKey[(3, "D")]["exitCode"] == "1"
    assert byKey[(3, "D")]["status"] == "failed"
    assert byKey[(1, "A")]["exitCode"] == "0"
    assert byKey[(1, "A")]["status"] == "passed"
    assert report["failedRuns"] == [
        {"round": 3, "order": "BADC", "group": "D", "exitCode": 1}
    ]
    assert groupRunner.validateGroupRows(rows)["ok"] is True

    # 不混历史数据：同一输出目录已有记录 ⇒ 拒绝覆盖
    with pytest.raises(groupRunner.GroupRunnerError, match="已存在|历史|覆盖"):
        groupRunner.runGroupMatrix(
            repoRoot=repoRoot,
            envs=envs,
            sha="candidate-sha-synthetic",
            outDir=outDir,
            runner=fakeRunner,
        )


def test_group_runner_validate_rejects_bad_records(tmp_path: Path) -> None:
    repoRoot = _fakeRepo(tmp_path / "repo")
    outDir = tmp_path / "out"

    def fakeRunner(spec, shard, files, env, workDir):
        return groupRunner.ShardRun(shard=shard, seconds=1.0 + shard, exitCode=0, complete=True)

    report = groupRunner.runGroupMatrix(
        repoRoot=repoRoot,
        envs=_fourGroupEnvs(),
        sha="candidate-sha-synthetic",
        outDir=outDir,
        runner=fakeRunner,
        snapshotSet="synthetic-r20-test",
    )
    good = report["rows"]
    assert groupRunner.validateGroupRows(good)["ok"] is True

    def mutated(mutator):
        copy = [dict(row) for row in good]
        mutator(copy)
        return copy

    def dropRoundGroups(rows):
        rows[:] = [row for row in rows if not (row["round"] == "2" and row["group"] == "C")]

    def dropRound(rows):
        rows[:] = [row for row in rows if row["round"] != "3"]

    def mixSha(rows):
        rows[4]["sha"] = "other-sha"

    def sharePg(rows):
        value = next(row["pgIdentity"] for row in rows if row["group"] == "A")
        for row in rows:
            if row["group"] == "B":
                row["pgIdentity"] = value

    def shareMilvus(rows):
        value = next(row["milvusIdentity"] for row in rows if row["group"] == "A")
        for row in rows:
            if row["group"] == "B":
                row["milvusIdentity"] = value

    def shareNeo4j(rows):
        value = next(row["neo4jIdentity"] for row in rows if row["group"] == "A")
        for row in rows:
            if row["group"] == "B":
                row["neo4jIdentity"] = value

    def incomplete(rows):
        rows[6]["complete"] = "False"

    def duplicate(rows):
        rows.append(dict(rows[0]))

    def driftEnv(rows):
        next(row for row in rows if row["round"] == "2" and row["group"] == "A")["environmentId"] = "A-deadbeef0000"

    def missingShard(rows):
        rows[0]["shardSeconds"] = "0=1.000;1=2.000;2=3.000"

    def mixedManifest(rows):
        rows[5]["manifestSha256"] = "other-manifest"

    def wrongShardCount(rows):
        for row in rows:
            row["shardCount"] = "3"
            row["shardSeconds"] = "0=1.000;1=2.000;2=3.000"
            row["slowestShard"] = "2"
            row["slowestShardSeconds"] = "3.000"
            row["totalSeconds"] = "6.000"

    def mixedShardCount(rows):
        rows[0]["shardCount"] = "3"
        rows[0]["shardSeconds"] = "0=1.000;1=2.000;2=3.000"
        rows[0]["slowestShard"] = "2"

    def zeroShardCount(rows):
        rows[0]["shardCount"] = "0"
        rows[0]["shardSeconds"] = ";"

    def mixedSnapshotSet(rows):
        rows[0]["snapshot_set"] = "other-set"

    def tamperedTotal(rows):
        rows[0]["totalSeconds"] = "99.000"

    def tamperedSlowestSeconds(rows):
        rows[0]["slowestShardSeconds"] = "99.000"

    cases = [
        (dropRoundGroups, "缺组"),
        (dropRound, "缺轮|三轮"),
        (mixSha, "SHA|sha|混"),
        (sharePg, "共用|PG|pgIdentity"),
        (shareMilvus, "共用|Milvus|milvus"),
        (shareNeo4j, "共用|Neo4j|neo4j"),
        (incomplete, "未完成|complete"),
        (duplicate, "重复|12|多"),
        (driftEnv, "环境|environment|一致"),
        (missingShard, "缺片|shard"),
        (mixedManifest, "清单|manifest"),
        (wrongShardCount, "shardCount|分片"),
        (mixedShardCount, "shardCount|分片"),
        (zeroShardCount, "shardCount|分片"),
        (mixedSnapshotSet, "snapshot_set|混"),
        (tamperedTotal, "计时|total|不一致"),
        (tamperedSlowestSeconds, "计时|slowest|不一致"),
    ]
    for mutator, pattern in cases:
        with pytest.raises(groupRunner.GroupRunnerError, match=pattern):
            groupRunner.validateGroupRows(mutated(mutator))


def test_group_runner_cli_plan_validate_and_reject_shared(tmp_path: Path) -> None:
    script = str(_SCRIPT_DIR / "int08_group_runner.py")
    plan = subprocess.run(
        [sys.executable, script, "plan", "--json"],
        capture_output=True,
        text=True,
    )
    assert plan.returncode == 0, plan.stderr
    assert len(json.loads(plan.stdout)["runs"]) == 12

    shared = _fourGroupEnvs()
    for group in "ABCD":
        shared[group]["TEST_DATABASE_URL"] = (
            "postgresql+asyncpg://qa_user:topsecret@127.0.0.1:5437/qa_metadata_test_v152_r20_shared"
        )
        shared[group]["TEST_NEO4J_URI"] = "bolt://localhost:17688"
        shared[group]["MILVUS_URI"] = "http://127.0.0.1:19601"
        shared[group]["MILVUS_TEST_DB_NAME"] = "qa_v152_r20_shared"
    envFile = tmp_path / "envs.json"
    envFile.write_text(json.dumps(shared), encoding="utf-8")
    rejectedOut = tmp_path / "rejected"
    rejected = subprocess.run(
        [
            sys.executable,
            script,
            "run",
            "--env-file",
            str(envFile),
            "--out",
            str(rejectedOut),
            "--sha",
            "synthetic-sha",
        ],
        capture_output=True,
        text=True,
        cwd=str(_REPO_ROOT),
    )
    assert rejected.returncode == 2
    assert "拒绝" in rejected.stderr
    assert not (rejectedOut / "group-matrix.csv").exists()

    repoRoot = _fakeRepo(tmp_path / "repo")
    validOut = tmp_path / "valid"

    def fakeRunner(spec, shard, files, env, workDir):
        return groupRunner.ShardRun(shard=shard, seconds=2.0 + shard, exitCode=0, complete=True)

    report = groupRunner.runGroupMatrix(
        repoRoot=repoRoot,
        envs=_fourGroupEnvs(),
        sha="candidate-sha-synthetic",
        outDir=validOut,
        runner=fakeRunner,
        snapshotSet="synthetic-r20-test",
    )
    validMatrix = validOut / "group-matrix.csv"
    accepted = subprocess.run(
        [sys.executable, script, "validate", "--matrix", str(validMatrix), "--json"],
        capture_output=True,
        text=True,
    )
    assert accepted.returncode == 0, accepted.stderr
    assert json.loads(accepted.stdout)["records"] == 12

    badMatrix = tmp_path / "bad-group-matrix.csv"
    columns = list(report["rows"][0].keys())
    with badMatrix.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in report["rows"][:7]:
            writer.writerow(row)
    invalid = subprocess.run(
        [sys.executable, script, "validate", "--matrix", str(badMatrix), "--json"],
        capture_output=True,
        text=True,
    )
    assert invalid.returncode == 2
    assert "拒绝" in invalid.stderr

    binaryMatrix = tmp_path / "binary.csv"
    binaryMatrix.write_bytes(b"\xff\xfe\x00not-a-csv")
    badEncoding = subprocess.run(
        [sys.executable, script, "validate", "--matrix", str(binaryMatrix), "--json"],
        capture_output=True,
        text=True,
    )
    assert badEncoding.returncode == 2
    assert "拒绝" in badEncoding.stderr


def test_group_runner_default_runner_uses_absolute_paths_and_ci_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _fakeRepo(tmp_path / "repo")
    calls: list[dict] = []

    def fakeRun(argv, **kwargs):
        calls.append({"argv": list(argv), "cwd": kwargs["cwd"], "env": kwargs["env"]})
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(groupRunner.subprocess, "run", fakeRun)
    defaultRunner = groupRunner._buildDefaultRunner(Path("repo"), None, None, 30.0)
    spec = groupRunner.buildPlan()[0]
    groupEnv = {
        "TEST_DATABASE_URL": (
            "postgresql+asyncpg://qa_user:pw@127.0.0.1:5437/qa_metadata_test_v152_r20_a"
        ),
        "TEST_NEO4J_URI": "bolt://localhost:17688",
        "QA_TEST_PG_RESET": "full",
        "WIKI_VECTOR_SYNC_ENABLED": "true",
    }
    result = defaultRunner(
        spec,
        0,
        ("app/tests/integration/test_0.py",),
        groupEnv,
        Path("out") / "round1" / "A",
    )
    assert result.complete is True
    assert result.exitCode == 0
    assert result.seconds >= 0.0
    call = calls[-1]
    assert call["cwd"] == (tmp_path / "repo" / "backend").resolve()
    assert call["argv"][1:3] == ["-m", "pytest"]
    assert "-p" in call["argv"] and "ci_phase_times" in call["argv"]
    assert Path(call["env"]["QA_PHASE_LOG"]).is_absolute()
    assert str(tmp_path) in call["env"]["QA_PHASE_LOG"]
    assert call["env"]["PYTHONPATH"].split(os.pathsep)[0] == str(
        (tmp_path / "repo" / "backend").resolve()
    )
    assert call["env"]["WIKI_VECTOR_SYNC_ENABLED"] == "true"

    # 调度器父进程残留的目标变量不得串入子进程
    monkeypatch.setenv("MILVUS_DB_NAME", "default")
    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")
    defaultRunner(spec, 0, ("x",), groupEnv, Path("out") / "round1" / "A")
    sanitized = calls[-1]["env"]
    assert "MILVUS_DB_NAME" not in sanitized
    assert sanitized["QA_TEST_PG_RESET"] == "full"

    def raiseTimeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="pytest", timeout=1)

    monkeypatch.setattr(groupRunner.subprocess, "run", raiseTimeout)
    timedOut = defaultRunner(spec, 1, ("x",), groupEnv, Path("out") / "round1" / "A")
    assert timedOut.complete is False
    assert timedOut.exitCode == 124

    def raiseOsError(*args, **kwargs):
        raise OSError("no python")

    monkeypatch.setattr(groupRunner.subprocess, "run", raiseOsError)
    failed = defaultRunner(spec, 2, ("x",), groupEnv, Path("out") / "round1" / "A")
    assert failed.complete is False
    assert failed.exitCode == 127

    badRunner = groupRunner._buildDefaultRunner(
        Path("repo"), "{python} -c 'x' {unknown}", None, 30.0
    )
    with pytest.raises(groupRunner.GroupRunnerError, match="命令模板"):
        badRunner(spec, 0, ("x",), groupEnv, Path("out") / "round1" / "A")


def test_group_runner_build_shard_files_rejects_non_ci_shard_count() -> None:
    with pytest.raises(groupRunner.GroupRunnerError, match="shardCount|分片"):
        groupRunner.buildShardFiles(["a.py", "b.py"], 3)
    with pytest.raises(groupRunner.GroupRunnerError, match="shardCount|分片"):
        groupRunner.buildShardFiles(["a.py", "b.py"], 0)
