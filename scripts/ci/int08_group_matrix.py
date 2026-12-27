"""INT-08 四组分组矩阵模型与校验（V1.5.2 · R20.T03）。

负责：3 顺序 × 4 组 = 12 个运行位的计划、现行 CI 分片清单/清单指纹、
分组记录（group-matrix.csv）的行构建与读取、以及 12 份记录的完整性校验。

校验直接复用 ``b03_experiment_guard``：
- 四组矩阵（缺组 / 共享实例 / 开关或指纹不符）走 ``validateMatrix``；
- 缺轮 / 混 SHA / 混清单 / 未完成走 ``validateFrozenRounds``（缺轮拒绝）；
- 记录的 ``shardCount`` 口径复用 ``ci_perf_rounds.EXPECTED_SHARD_COUNT``。

只做数据模型与校验，不执行子进程；执行编排与 CLI 在
``int08_group_runner.py`` 中。只用标准库。
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import b03_experiment_guard as guard  # noqa: E402
from ci_perf_rounds import EXPECTED_SHARD_COUNT  # noqa: E402

GROUP_ORDER = guard.GROUP_ORDER
ORDERS = ("ABCD", "DCBA", "BADC")
ORDER_SEQUENCES: dict[str, tuple[str, ...]] = {
    "ABCD": ("A", "B", "C", "D"),
    "DCBA": ("D", "C", "B", "A"),
    "BADC": ("B", "A", "D", "C"),
}
EXPECTED_ROUNDS = (1, 2, 3)
ORDER_BY_ROUND: dict[int, str] = {
    1: "ABCD",
    2: "DCBA",
    3: "BADC",
}
EXPECTED_RECORD_COUNT = len(EXPECTED_ROUNDS) * len(GROUP_ORDER)
DEFAULT_SHARD_COUNT = EXPECTED_SHARD_COUNT
DEFAULT_TIMEOUT_SECONDS = 5400.0
BACKEND_DIR_NAME = "backend"
INTEGRATION_TEST_ROOT = Path("app/tests/integration")
MATRIX_FILE_NAME = "group-matrix.csv"

GROUP_MATRIX_COLUMNS = (
    "snapshot_set",
    "order",
    "round",
    "group",
    "position",
    "pgResetMode",
    "wikiBatchEnabled",
    "wikiVectorSyncEnabled",
    "environmentId",
    "runtimeFingerprint",
    "switchFingerprint",
    "imageDigest",
    "pgIdentity",
    "pgService",
    "milvusIdentity",
    "milvusService",
    "neo4jIdentity",
    "sha",
    "manifestSha256",
    "shardCount",
    "slowestShard",
    "slowestShardSeconds",
    "totalSeconds",
    "timerOverheadSeconds",
    "shardSeconds",
    "exitCode",
    "complete",
    "status",
    "notes",
)
#: ``imageDigest`` 允许为空（守卫允许未固定镜像）；``notes`` 可空。
OPTIONAL_RESULT_FIELDS = ("imageDigest", "notes")
REQUIRED_RESULT_FIELDS = tuple(
    column for column in GROUP_MATRIX_COLUMNS if column not in OPTIONAL_RESULT_FIELDS
)
SAME_GROUP_ENV_FIELDS = (
    "environmentId",
    "pgResetMode",
    "wikiBatchEnabled",
    "wikiVectorSyncEnabled",
    "runtimeFingerprint",
    "switchFingerprint",
    "imageDigest",
    "pgIdentity",
    "pgService",
    "milvusIdentity",
    "milvusService",
    "neo4jIdentity",
)
TRUE_VALUES = frozenset({"true", "1", "yes", "on"})
FALSE_VALUES = frozenset({"false", "0", "no", "off"})


class GroupRunnerError(ValueError):
    """分组编排不满足隔离/完整/同版前提，拒绝运行或拒绝采信。"""


@dataclass(frozen=True)
class RunSpec:
    """一个分组运行位（3 顺序 × 4 组 = 12 个）。"""

    round: int
    order: str
    group: str
    position: int


@dataclass(frozen=True)
class ShardRun:
    """单次分片执行的计时与结果。"""

    shard: int
    seconds: float
    exitCode: int
    complete: bool = True


CommandRunner = Callable[
    [RunSpec, int, tuple[str, ...], Mapping[str, str], Path],
    ShardRun,
]


def buildPlan() -> tuple[RunSpec, ...]:
    """3 顺序（ABCD、DCBA、BADC）× 4 组 = 12 个运行位。"""
    specs: list[RunSpec] = []
    for roundIndex in EXPECTED_ROUNDS:
        order = ORDER_BY_ROUND[roundIndex]
        for position, group in enumerate(ORDER_SEQUENCES[order], start=1):
            specs.append(RunSpec(round=roundIndex, order=order, group=group, position=position))
    return tuple(specs)


def _asInt(raw: Any, field: str) -> int:
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError) as exc:
        raise GroupRunnerError(f"拒绝：字段 {field} 不是整数：{raw!r}") from exc


def _asFloat(raw: Any, field: str) -> float:
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError) as exc:
        raise GroupRunnerError(f"拒绝：字段 {field} 不是数值：{raw!r}") from exc


def _asBool(raw: Any, field: str) -> bool:
    if isinstance(raw, bool):
        return raw
    normalized = str(raw).strip().lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    raise GroupRunnerError(f"拒绝：字段 {field} 不是布尔值：{raw!r}")


def _sha256Text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def collectIntegrationTests(repoRoot: Path | str) -> tuple[str, ...]:
    """按 CI 同款口径取 integration 测试文件清单（相对 ``backend/``，排序）。"""
    backendDir = Path(repoRoot) / BACKEND_DIR_NAME
    testDir = backendDir / INTEGRATION_TEST_ROOT
    if not testDir.is_dir():
        raise GroupRunnerError(f"拒绝：缺少 integration 测试目录 {testDir}")
    files = sorted(
        path.relative_to(backendDir).as_posix()
        for path in testDir.rglob("test_*.py")
        if path.is_file()
    )
    if not files:
        raise GroupRunnerError("拒绝：未找到任何 integration 测试文件")
    return tuple(files)


def buildShardFiles(
    files: Sequence[str], shardCount: int | None = None
) -> dict[int, tuple[str, ...]]:
    """按现行 CI 算法（排序后下标 mod 4）切分分片；空分片拒绝。"""
    count = DEFAULT_SHARD_COUNT if shardCount is None else shardCount
    if count != EXPECTED_SHARD_COUNT:
        raise GroupRunnerError(
            f"拒绝：shardCount 必须与 CI 口径一致（{EXPECTED_SHARD_COUNT} 片），实得 {count!r}"
        )
    buckets: dict[int, list[str]] = {index: [] for index in range(count)}
    for index, name in enumerate(files):
        buckets[index % count].append(name)
    empty = sorted(index for index, names in buckets.items() if not names)
    if empty:
        raise GroupRunnerError(
            f"拒绝：分片 {empty} 未分到测试文件（空分片会回落到整个测试树）"
        )
    return {index: tuple(names) for index, names in buckets.items()}


def shardManifestSha256(files: Sequence[str]) -> str:
    """测试清单指纹（与 CI 的排序文件清单同口径）。"""
    return _sha256Text("\n".join(files) + "\n")


def _shardSummary(
    shardRuns: Sequence[ShardRun],
) -> tuple[tuple[ShardRun, ...], ShardRun, float, int, bool]:
    ordered = tuple(sorted(shardRuns, key=lambda item: item.shard))
    slowest = max(ordered, key=lambda item: item.seconds)
    totalSeconds = sum(item.seconds for item in ordered)
    firstFailure = next((item.exitCode for item in ordered if item.exitCode != 0), 0)
    return ordered, slowest, totalSeconds, firstFailure, all(item.complete for item in ordered)


def _rowStatus(complete: bool, exitCode: int) -> tuple[str, str]:
    if not complete:
        return "incomplete", "存在未完成分片（超时或启动失败），不得参与四组交互计算"
    if exitCode != 0:
        return "failed", "保留失败退出码与分片计时"
    return "passed", ""


def _buildRow(
    snapshotSet: str,
    spec: RunSpec,
    resolved: guard.ResolvedEnv,
    sha: str,
    manifestSha256: str,
    shardCount: int,
    shardRuns: Sequence[ShardRun],
    wallSeconds: float,
) -> dict[str, str]:
    ordered, slowest, sumShardSeconds, firstFailure, complete = _shardSummary(shardRuns)
    status, notes = _rowStatus(complete, firstFailure)
    overhead = max(0.0, wallSeconds - sumShardSeconds)
    return {
        "snapshot_set": snapshotSet,
        "order": spec.order,
        "round": str(spec.round),
        "group": spec.group,
        "position": str(spec.position),
        "pgResetMode": resolved.pgResetMode,
        "wikiBatchEnabled": str(resolved.wikiBatchEnabled),
        "wikiVectorSyncEnabled": str(resolved.wikiVectorSyncEnabled),
        "environmentId": resolved.environmentId,
        "runtimeFingerprint": resolved.runtimeFingerprint,
        "switchFingerprint": resolved.switchFingerprint,
        "imageDigest": resolved.imageDigest,
        "pgIdentity": resolved.pgIdentity,
        "pgService": resolved.pgService,
        "milvusIdentity": resolved.milvusIdentity,
        "milvusService": resolved.milvusService,
        "neo4jIdentity": resolved.neo4jIdentity,
        "sha": sha,
        "manifestSha256": manifestSha256,
        "shardCount": str(shardCount),
        "slowestShard": str(slowest.shard),
        "slowestShardSeconds": f"{slowest.seconds:.3f}",
        "totalSeconds": f"{sumShardSeconds:.3f}",
        "timerOverheadSeconds": f"{overhead:.3f}",
        "shardSeconds": ";".join(
            f"{item.shard}={item.seconds:.3f}" for item in ordered
        ),
        "exitCode": str(firstFailure),
        "complete": str(complete),
        "status": status,
        "notes": notes,
    }


def _appendRow(path: Path, row: Mapping[str, Any]) -> None:
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(GROUP_MATRIX_COLUMNS))
        writer.writerow({column: row.get(column, "") for column in GROUP_MATRIX_COLUMNS})


def readGroupMatrix(path: Path | str) -> list[dict[str, str]]:
    """读取编排器产出的 ``group-matrix.csv``（严格表头契约）。"""
    try:
        with Path(path).open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if list(reader.fieldnames or []) != list(GROUP_MATRIX_COLUMNS):
                raise GroupRunnerError(
                    "拒绝：分组矩阵表头不符合编排器契约（不得混用旧模板）"
                )
            return [dict(row) for row in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise GroupRunnerError(f"拒绝：无法读取分组矩阵（{type(exc).__name__}）") from exc


def _normalizeRows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    if not rows:
        raise GroupRunnerError("拒绝：分组记录为空（缺轮且缺组）")
    normalized: list[dict[str, str]] = []
    for index, raw in enumerate(rows, start=1):
        missing = [
            field
            for field in REQUIRED_RESULT_FIELDS
            if field not in raw
            or raw.get(field) is None
            or str(raw.get(field, "")).strip() == ""
        ]
        if missing:
            raise GroupRunnerError(
                f"拒绝：第 {index} 条分组记录缺少必填字段 {','.join(missing)}"
            )
        item = {
            column: "" if raw.get(column) is None else str(raw.get(column, "")).strip()
            for column in GROUP_MATRIX_COLUMNS
        }
        extra = sorted(
            str(key) for key in raw if key not in GROUP_MATRIX_COLUMNS
        )
        if extra:
            raise GroupRunnerError(f"拒绝：第 {index} 条分组记录含未知列 {','.join(extra)}")
        for field in ("round", "position", "shardCount", "slowestShard", "exitCode"):
            _asInt(item[field], field)
        for field in (
            "wikiBatchEnabled",
            "wikiVectorSyncEnabled",
            "complete",
        ):
            _asBool(item[field], field)
        for field in ("slowestShardSeconds", "totalSeconds", "timerOverheadSeconds"):
            _asFloat(item[field], field)
        if item["group"] not in GROUP_ORDER:
            raise GroupRunnerError(f"拒绝：未知实验组 {item['group']!r}（缺组且非法）")
        _parseShardSeconds(item["shardSeconds"], _asInt(item["shardCount"], "shardCount"))
        normalized.append(item)
    return normalized


def _parseShardSeconds(raw: str, shardCount: int) -> dict[int, float]:
    if shardCount != EXPECTED_SHARD_COUNT:
        raise GroupRunnerError(
            f"拒绝：shardCount 必须与 CI 口径一致（{EXPECTED_SHARD_COUNT} 片），实得 {shardCount!r}"
        )
    timings: dict[int, float] = {}
    for part in raw.split(";"):
        if not part.strip():
            continue
        if "=" not in part:
            raise GroupRunnerError("拒绝：shardSeconds 格式错误（应为 0=秒;1=秒）")
        key, value = part.split("=", 1)
        timings[_asInt(key.strip(), "shardSeconds")] = _asFloat(
            value.strip(), "shardSeconds"
        )
    expected = set(range(EXPECTED_SHARD_COUNT))
    missing = sorted(expected - set(timings))
    if missing:
        raise GroupRunnerError(f"拒绝：记录缺片 shard={missing}（不得用不完整分片计时）")
    extra = sorted(set(timings) - expected)
    if extra:
        raise GroupRunnerError(f"拒绝：shardSeconds 含超界分片 {extra}")
    return timings


def _checkRoundShape(items: list[dict[str, str]]) -> dict[int, list[dict[str, str]]]:
    roundsPresent = sorted({_asInt(item["round"], "round") for item in items})
    missingRounds = [index for index in EXPECTED_ROUNDS if index not in roundsPresent]
    extraRounds = [index for index in roundsPresent if index not in EXPECTED_ROUNDS]
    if missingRounds or extraRounds:
        raise GroupRunnerError(
            "拒绝：分组记录必须三轮齐全（缺轮不得拼历史数据）："
            f"缺轮 {missingRounds}，超界 {extraRounds}"
        )
    byRound: dict[int, list[dict[str, str]]] = {}
    for roundIndex in EXPECTED_ROUNDS:
        roundItems = sorted(
            (item for item in items if _asInt(item["round"], "round") == roundIndex),
            key=lambda item: _asInt(item["position"], "position"),
        )
        expectedOrder = ORDER_BY_ROUND[roundIndex]
        expectedGroups = ORDER_SEQUENCES[expectedOrder]
        presentGroups = {item["group"] for item in roundItems}
        missingGroups = [group for group in expectedGroups if group not in presentGroups]
        if missingGroups:
            raise GroupRunnerError(
                f"拒绝：第 {roundIndex} 轮缺组：{','.join(missingGroups)}"
            )
        actualOrders = {item["order"] for item in roundItems}
        if actualOrders != {expectedOrder}:
            raise GroupRunnerError(
                f"拒绝：第 {roundIndex} 轮顺序必须为 {expectedOrder}，"
                f"实得 {','.join(sorted(actualOrders))}"
            )
        byGroup = {item["group"]: item for item in roundItems}
        for position, group in enumerate(expectedGroups, start=1):
            item = byGroup[group]
            if _asInt(item["position"], "position") != position:
                raise GroupRunnerError(
                    f"拒绝：第 {roundIndex} 轮顺序必须为 {expectedOrder}（组 {group} 位置错误）"
                )
        byRound[roundIndex] = roundItems
    return byRound


def _snapshotFromItem(item: Mapping[str, str]) -> dict[str, Any]:
    return {
        "group": item["group"],
        "pgResetMode": item["pgResetMode"],
        "wikiBatchEnabled": _asBool(item["wikiBatchEnabled"], "wikiBatchEnabled"),
        "wikiVectorSyncEnabled": _asBool(
            item["wikiVectorSyncEnabled"], "wikiVectorSyncEnabled"
        ),
        "pgIdentity": item["pgIdentity"],
        "pgService": item["pgService"],
        "milvusIdentity": item["milvusIdentity"],
        "milvusService": item["milvusService"],
        "neo4jIdentity": item["neo4jIdentity"],
        "runtimeFingerprint": item["runtimeFingerprint"],
        "switchFingerprint": item["switchFingerprint"],
        "imageDigest": item["imageDigest"],
        "environmentId": item["environmentId"],
    }


def _checkDuplicates(items: Sequence[Mapping[str, str]]) -> None:
    seenRoundGroup: set[tuple[int, str]] = set()
    seenOrderGroup: set[tuple[str, str]] = set()
    for item in items:
        roundIndex = _asInt(item["round"], "round")
        keyRound = (roundIndex, item["group"])
        if keyRound in seenRoundGroup:
            raise GroupRunnerError(
                f"拒绝：分组记录重复（round={roundIndex}, group={item['group']}）"
            )
        seenRoundGroup.add(keyRound)
        keyOrder = (item["order"], item["group"])
        if keyOrder in seenOrderGroup:
            raise GroupRunnerError(
                f"拒绝：分组记录重复（order={item['order']}, group={item['group']}）"
            )
        seenOrderGroup.add(keyOrder)


def _checkCompletenessAndTiming(items: Sequence[Mapping[str, str]]) -> None:
    for item in items:
        if not _asBool(item["complete"], "complete"):
            raise GroupRunnerError(
                f"拒绝：第 {item['round']} 轮组 {item['group']} 未完成（complete=False），不得拼接"
            )
        shardCount = _asInt(item["shardCount"], "shardCount")
        timings = _parseShardSeconds(item["shardSeconds"], shardCount)
        slowestShard = _asInt(item["slowestShard"], "slowestShard")
        expectedSlowest = max(sorted(timings), key=lambda shard: timings[shard])
        if slowestShard != expectedSlowest:
            raise GroupRunnerError(
                f"拒绝：组 {item['group']} 第 {item['round']} 轮最慢片与分片计时不一致"
            )
        slowestSeconds = _asFloat(item["slowestShardSeconds"], "slowestShardSeconds")
        totalSeconds = _asFloat(item["totalSeconds"], "totalSeconds")
        if abs(slowestSeconds - timings[expectedSlowest]) > 0.01:
            raise GroupRunnerError(
                f"拒绝：组 {item['group']} 第 {item['round']} 轮最慢片耗时与分片计时不一致"
            )
        if abs(totalSeconds - sum(timings.values())) > 0.01:
            raise GroupRunnerError(
                f"拒绝：组 {item['group']} 第 {item['round']} 轮总计时与分片计时不一致"
            )


def _checkGlobalFingerprints(items: Sequence[Mapping[str, str]]) -> None:
    shas = {item["sha"] for item in items}
    if "" in shas or len(shas) != 1:
        raise GroupRunnerError(f"拒绝：12 份分组记录混入不同 SHA：{sorted(shas)}")
    manifests = {item["manifestSha256"] for item in items}
    if "" in manifests or len(manifests) != 1:
        raise GroupRunnerError(
            "拒绝：分组记录混入不同测试清单（manifestSha256），不得跨清单拼接"
        )
    snapshotSets = {item["snapshot_set"] for item in items}
    if "" in snapshotSets or len(snapshotSets) != 1:
        raise GroupRunnerError(
            f"拒绝：分组记录混入不同 snapshot_set：{sorted(snapshotSets)}"
        )


def _checkGroupConsistency(items: Sequence[Mapping[str, str]]) -> None:
    for group in GROUP_ORDER:
        groupItems = [item for item in items if item["group"] == group]
        for field in SAME_GROUP_ENV_FIELDS:
            values = {item[field] for item in groupItems}
            if len(values) != 1:
                raise GroupRunnerError(
                    f"拒绝：组 {group} 在轮次间环境指纹不一致（{field}）"
                )


def _checkRoundMatrices(byRound: Mapping[int, list[dict[str, str]]]) -> None:
    for roundIndex in EXPECTED_ROUNDS:
        byGroup = {item["group"]: item for item in byRound[roundIndex]}
        snapshots = [_snapshotFromItem(byGroup[group]) for group in GROUP_ORDER]
        try:
            guard.validateMatrix(snapshots)
        except guard.ExperimentGuardError as exc:
            raise GroupRunnerError(str(exc)) from exc


def _roundSummary(
    roundIndex: int, roundItems: Sequence[Mapping[str, str]]
) -> dict[str, Any]:
    first = roundItems[0]
    combinedSwitch = _sha256Text(
        json.dumps(
            {
                item["group"]: item["switchFingerprint"]
                for item in sorted(roundItems, key=lambda row: row["group"])
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )[:12]
    firstFailure = next(
        (
            _asInt(item["exitCode"], "exitCode")
            for item in roundItems
            if _asInt(item["exitCode"], "exitCode") != 0
        ),
        0,
    )
    return {
        "round": roundIndex,
        "sha": first["sha"],
        "runtimeFingerprint": first["runtimeFingerprint"],
        "manifestSha256": first["manifestSha256"],
        "switchFingerprint": combinedSwitch,
        "imageDigest": first["imageDigest"],
        "complete": True,
        "exitCode": firstFailure,
    }


def _checkFrozenRounds(
    byRound: Mapping[int, list[dict[str, str]]]
) -> dict[str, Any]:
    roundRecords = [
        _roundSummary(roundIndex, byRound[roundIndex]) for roundIndex in EXPECTED_ROUNDS
    ]
    try:
        return guard.validateFrozenRounds(roundRecords)
    except guard.ExperimentGuardError as exc:
        raise GroupRunnerError(str(exc)) from exc


def _buildValidationReport(
    items: Sequence[Mapping[str, str]], frozen: Mapping[str, Any]
) -> dict[str, Any]:
    orderedItems = sorted(
        items,
        key=lambda item: (
            _asInt(item["round"], "round"),
            _asInt(item["position"], "position"),
        ),
    )
    failedRuns = [
        {
            "round": _asInt(item["round"], "round"),
            "order": item["order"],
            "group": item["group"],
            "exitCode": _asInt(item["exitCode"], "exitCode"),
        }
        for item in orderedItems
        if _asInt(item["exitCode"], "exitCode") != 0
    ]
    slowestShards = [
        {
            "round": _asInt(item["round"], "round"),
            "order": item["order"],
            "group": item["group"],
            "slowestShard": _asInt(item["slowestShard"], "slowestShard"),
            "slowestShardSeconds": item["slowestShardSeconds"],
        }
        for item in orderedItems
    ]
    return {
        "ok": True,
        "records": len(items),
        "sha": frozen["sha"],
        "rounds": frozen["rounds"],
        "orders": [ORDER_BY_ROUND[index] for index in EXPECTED_ROUNDS],
        "runtimeFingerprint": frozen["runtimeFingerprint"],
        "manifestSha256": frozen["manifestSha256"],
        "imageDigest": frozen["imageDigest"],
        "environmentIds": {
            group: next(
                item["environmentId"] for item in items if item["group"] == group
            )
            for group in GROUP_ORDER
        },
        "exitCodes": [_asInt(item["exitCode"], "exitCode") for item in orderedItems],
        "failedRuns": failedRuns,
        "slowestShards": slowestShards,
    }


def validateGroupRows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """校验 12 份分组记录：缺组/缺轮/混 SHA/共享实例/未完成/缺片直接拒。"""
    items = _normalizeRows(rows)
    byRound = _checkRoundShape(items)
    _checkDuplicates(items)
    if len(items) != EXPECTED_RECORD_COUNT:
        raise GroupRunnerError(
            f"拒绝：分组记录必须为 {EXPECTED_RECORD_COUNT} 份（3 顺序 × 4 组），实得 {len(items)}"
        )
    _checkCompletenessAndTiming(items)
    _checkGlobalFingerprints(items)
    _checkGroupConsistency(items)
    _checkRoundMatrices(byRound)
    frozen = _checkFrozenRounds(byRound)
    return _buildValidationReport(items, frozen)


