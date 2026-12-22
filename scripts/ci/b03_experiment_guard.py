#!/usr/bin/env python3
"""B03-QA 四组对照环境守卫（V1.5.1 · INT-08 C01 / C09 / C08）。

用途
----
在跑四组对照（A/B/C/D）与冻结三轮之前，先校验：
1. 每组只使用批准的两个开关，且向量同步主开关必须保持开启；
2. 四组的 PG 库/服务、Milvus 逻辑库/集合/服务、Neo4j 服务互不共享；
3. 四组依赖/镜像指纹一致 —— 只允许批准变量不同；
4. 每组输出独立的环境标识（脱敏：不含账号、口令、连接串）；
5. 冻结三轮必须同 SHA / 同依赖 / 同清单且三轮齐全，缺轮或混版拒绝，
   不得用历史数据拼轮；
6. 恢复检查：``QA_TEST_PG_RESET=full``、批量开关关闭、向量同步开启。

为什么是独立脚本
----------------
CLI 需要能被 ``python3 scripts/ci/...`` 直接调用（不依赖 backend 虚拟环境），
因此只用标准库；与 ``backend/app/tests/integration/test_b03_wiki_vector_delete.py``
的独占 Milvus 闸、``_pg_support.assertTestDatabase`` 的白名单口径保持一致。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from importlib import metadata as importlibMetadata
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

GROUPS: dict[str, dict[str, Any]] = {
    "A": {"pgResetMode": "full", "wikiBatchEnabled": False},
    "B": {"pgResetMode": "selective", "wikiBatchEnabled": False},
    "C": {"pgResetMode": "full", "wikiBatchEnabled": True},
    "D": {"pgResetMode": "selective", "wikiBatchEnabled": True},
}
GROUP_ORDER = ("A", "B", "C", "D")
APPROVED_SWITCH_VARS = ("QA_TEST_PG_RESET", "WIKI_BATCH_VECTOR_DELETE_ENABLED")
TEST_DB_PATTERN = re.compile(r"^qa_metadata_test($|_)")
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
VALID_RESET_MODES = frozenset({"full", "shadow", "selective"})
TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
FALSE_VALUES = frozenset({"0", "false", "no", "off"})
RUNTIME_PACKAGES = ("pymilvus", "sqlalchemy", "asyncpg", "neo4j", "fastapi", "pydantic")
REQUIRED_ROUND_FIELDS = (
    "round",
    "sha",
    "runtimeFingerprint",
    "manifestSha256",
    "switchFingerprint",
    "complete",
)
ROUND_EQUALITY_FIELDS = (
    ("sha", "拒绝：冻结三轮混入不同 SHA"),
    ("runtimeFingerprint", "拒绝：冻结三轮依赖版本不一致（runtimeFingerprint）"),
    ("manifestSha256", "拒绝：冻结三轮测试清单不一致（manifestSha256）"),
    ("switchFingerprint", "拒绝：冻结三轮开关配置不一致（switchFingerprint）"),
)
class ExperimentGuardError(ValueError):
    """实验环境不满足隔离/同版前提，拒绝运行。"""


@dataclass(frozen=True)
class ResolvedEnv:
    """单组已校验环境（脱敏快照；字段即 CLI JSON 契约）。"""

    group: str
    pgResetMode: str
    wikiBatchEnabled: bool
    wikiVectorSyncEnabled: bool
    pgIdentity: str
    pgService: str
    milvusIdentity: str
    milvusService: str
    neo4jIdentity: str
    runtimeFingerprint: str
    switchFingerprint: str
    imageDigest: str
    environmentId: str


def _sha256Json(payload: Any) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parseBool(name: str, raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    raise ExperimentGuardError(f"拒绝：{name}={raw!r} 不是合法布尔值")


def _strictResetMode(raw: str | None) -> str:
    normalized = (raw or "").strip().lower() or "full"
    if normalized not in VALID_RESET_MODES:
        raise ExperimentGuardError(
            f"拒绝：QA_TEST_PG_RESET={raw!r} 未知（只允许 full/shadow/selective）"
        )
    return normalized


def _requireNonDefaultDb(environ: Mapping[str, str]) -> str:
    dbName = (environ.get("MILVUS_TEST_DB_NAME") or "").strip()
    if not dbName or dbName.lower() == "default":
        raise ExperimentGuardError(
            "拒绝：MILVUS_TEST_DB_NAME 必须指向独立逻辑库（不能为空或 default）"
        )
    explicit = (environ.get("MILVUS_DB_NAME") or "").strip()
    if explicit and explicit != dbName:
        raise ExperimentGuardError(
            f"拒绝：MILVUS_DB_NAME={explicit!r} 与 MILVUS_TEST_DB_NAME={dbName!r} 不一致"
        )
    return dbName


def _parsePostgresTarget(environ: Mapping[str, str]) -> tuple[str, str]:
    raw = (environ.get("TEST_DATABASE_URL") or "").strip()
    if not raw:
        raise ExperimentGuardError("拒绝：缺少 TEST_DATABASE_URL（必须显式指向独立测试库）")
    normalized = raw
    for prefix in ("postgresql+asyncpg://", "postgres+asyncpg://", "postgresql://", "postgres://"):
        if normalized.startswith(prefix):
            normalized = "postgresql://" + normalized[len(prefix):]
            break
    if not normalized.startswith("postgresql://"):
        raise ExperimentGuardError("拒绝：TEST_DATABASE_URL 不是 PostgreSQL 连接串")
    parts = urlsplit(normalized)
    dbName = parts.path.lstrip("/")
    if not TEST_DB_PATTERN.match(dbName):
        raise ExperimentGuardError(
            f"拒绝在非测试库 {dbName!r} 上运行实验：必须匹配 qa_metadata_test*"
        )
    host = (parts.hostname or "").lower()
    if host not in LOOPBACK_HOSTS and environ.get("QA_TEST_DB_ALLOW_REMOTE") != "1":
        raise ExperimentGuardError(
            f"拒绝在非回环主机 {host!r} 上运行实验（需显式 QA_TEST_DB_ALLOW_REMOTE=1）"
        )
    port = parts.port or 5432
    return f"{host}:{port}/{dbName}", f"{host}:{port}"


def _allowedMilvusPorts(environ: Mapping[str, str]) -> set[int]:
    raw = (environ.get("B03_ALLOWED_MILVUS_PORTS") or "").strip()
    if raw:
        try:
            ports = {int(item) for item in raw.split(",") if item.strip()}
        except ValueError as exc:
            raise ExperimentGuardError(
                f"拒绝：B03_ALLOWED_MILVUS_PORTS={raw!r} 不是合法端口列表"
            ) from exc
        if not ports:
            raise ExperimentGuardError("拒绝：B03_ALLOWED_MILVUS_PORTS 不能为空")
        return ports
    return {19530, 19531} if environ.get("CI") == "true" else {19531}


def _parseMilvusTarget(environ: Mapping[str, str]) -> tuple[str, str]:
    dbName = _requireNonDefaultDb(environ)
    raw = (environ.get("MILVUS_URI") or "").strip()
    if not raw:
        raise ExperimentGuardError("拒绝：缺少 MILVUS_URI")
    uri = raw if "://" in raw else f"//{raw}"
    parts = urlsplit(uri)
    host = (parts.hostname or "localhost").lower()
    if host not in LOOPBACK_HOSTS and environ.get("B03_ALLOW_REMOTE_SERVICES") != "1":
        raise ExperimentGuardError(f"拒绝非回环 Milvus 地址：{host!r}")
    port = parts.port or 19530
    allowed = _allowedMilvusPorts(environ)
    if port not in allowed:
        raise ExperimentGuardError(
            f"拒绝非独占 Milvus 端口：{port!r}（允许 {sorted(allowed)}）"
        )
    return f"{host}:{port}/{dbName}", f"{host}:{port}"


def _parseNeo4jTarget(environ: Mapping[str, str]) -> str:
    raw = (environ.get("TEST_NEO4J_URI") or "").strip()
    if not raw:
        raise ExperimentGuardError("拒绝：缺少 TEST_NEO4J_URI")
    parts = urlsplit(raw)
    host = (parts.hostname or "localhost").lower()
    if host not in LOOPBACK_HOSTS and environ.get("B03_ALLOW_REMOTE_SERVICES") != "1":
        raise ExperimentGuardError(f"拒绝非回环 Neo4j 地址：{host!r}")
    port = parts.port or 7687
    if port == 7687:
        raise ExperimentGuardError("拒绝使用默认 Neo4j 端口 7687（生产/共享实例）")
    return f"{host}:{port}"


def collectRuntimeFingerprint(environ: Mapping[str, str]) -> str:
    """依赖/锁文件指纹：只取版本号与显式锁摘要，不含路径或凭据。"""
    versions = {"python": f"{sys.version_info.major}.{sys.version_info.minor}"}
    for package in RUNTIME_PACKAGES:
        try:
            versions[package] = importlibMetadata.version(package)
        except importlibMetadata.PackageNotFoundError:
            versions[package] = "unknown"
    lockDigest = (environ.get("B03_DEPENDENCY_LOCK_SHA256") or "").strip()
    return _sha256Json({"versions": versions, "lockDigest": lockDigest})[:16]


def _switchFingerprint(pgMode: str, wikiBatch: bool, vectorSync: bool) -> str:
    return _sha256Json(
        {
            "QA_TEST_PG_RESET": pgMode,
            "WIKI_BATCH_VECTOR_DELETE_ENABLED": wikiBatch,
            "WIKI_VECTOR_SYNC_ENABLED": vectorSync,
        }
    )[:12]


def resolveGroupEnv(group: str, environ: Mapping[str, str]) -> ResolvedEnv:
    """校验单组开关与目标隔离，返回脱敏快照与独立环境标识。"""
    if group not in GROUPS:
        raise ExperimentGuardError(f"拒绝：未知实验组 {group!r}（只支持 A/B/C/D）")
    spec = GROUPS[group]
    pgMode = _strictResetMode(environ.get("QA_TEST_PG_RESET"))
    if pgMode != spec["pgResetMode"]:
        raise ExperimentGuardError(
            f"拒绝：组 {group} 要求 QA_TEST_PG_RESET={spec['pgResetMode']}，实得 {pgMode}"
        )
    wikiBatch = _parseBool(
        "WIKI_BATCH_VECTOR_DELETE_ENABLED",
        environ.get("WIKI_BATCH_VECTOR_DELETE_ENABLED"),
        False,
    )
    if wikiBatch is not spec["wikiBatchEnabled"]:
        raise ExperimentGuardError(
            f"拒绝：组 {group} 要求 WIKI_BATCH_VECTOR_DELETE_ENABLED="
            f"{str(spec['wikiBatchEnabled']).lower()}，实得 {str(wikiBatch).lower()}"
        )
    vectorSync = _parseBool(
        "WIKI_VECTOR_SYNC_ENABLED", environ.get("WIKI_VECTOR_SYNC_ENABLED"), True
    )
    if not vectorSync:
        raise ExperimentGuardError(
            f"拒绝：组 {group} 必须保持 WIKI_VECTOR_SYNC_ENABLED=true（四组均保留向量同步主开关）"
        )
    pgIdentity, pgService = _parsePostgresTarget(environ)
    milvusIdentity, milvusService = _parseMilvusTarget(environ)
    neo4jIdentity = _parseNeo4jTarget(environ)
    runtimeFingerprint = collectRuntimeFingerprint(environ)
    switchFingerprint = _switchFingerprint(pgMode, wikiBatch, vectorSync)
    imageDigest = (environ.get("B03_IMAGE_DIGEST") or "").strip()
    environmentId = f"{group}-" + _sha256Json(
        {
            "group": group,
            "pgIdentity": pgIdentity,
            "pgService": pgService,
            "milvusIdentity": milvusIdentity,
            "milvusService": milvusService,
            "neo4jIdentity": neo4jIdentity,
            "switchFingerprint": switchFingerprint,
            "runtimeFingerprint": runtimeFingerprint,
            "imageDigest": imageDigest,
        }
    )[:12]
    return ResolvedEnv(
        group=group,
        pgResetMode=pgMode,
        wikiBatchEnabled=wikiBatch,
        wikiVectorSyncEnabled=vectorSync,
        pgIdentity=pgIdentity,
        pgService=pgService,
        milvusIdentity=milvusIdentity,
        milvusService=milvusService,
        neo4jIdentity=neo4jIdentity,
        runtimeFingerprint=runtimeFingerprint,
        switchFingerprint=switchFingerprint,
        imageDigest=imageDigest,
        environmentId=environmentId,
    )


def _asSnapshot(item: Any) -> dict[str, Any]:
    if isinstance(item, ResolvedEnv):
        return asdict(item)
    if isinstance(item, Mapping):
        return dict(item)
    raise ExperimentGuardError("拒绝：环境快照必须是对象")


def _checkIsolation(byGroup: dict[str, dict[str, Any]]) -> None:
    fieldSpecs = (
        ("pgIdentity", "拒绝：不同组共用 PG 库（pgIdentity）"),
        ("pgService", "拒绝：不同组共用 PG 服务（pgService）"),
        ("milvusIdentity", "拒绝：不同组共用 Milvus 逻辑库/集合（milvusIdentity）"),
        ("milvusService", "拒绝：不同组共用 Milvus 服务（milvusService）"),
        ("neo4jIdentity", "拒绝：不同组共用 Neo4j 服务（neo4jIdentity）"),
    )
    for field, message in fieldSpecs:
        seen: dict[str, list[str]] = {}
        for group in GROUP_ORDER:
            value = str(byGroup[group].get(field) or "")
            if not value:
                raise ExperimentGuardError(f"拒绝：组 {group} 缺少隔离字段 {field}")
            seen.setdefault(value, []).append(group)
        for groups in seen.values():
            if len(groups) > 1:
                raise ExperimentGuardError(f"{message}：{','.join(groups)}")


def _checkMatrixSwitches(byGroup: dict[str, dict[str, Any]]) -> None:
    for group in GROUP_ORDER:
        snapshot = byGroup[group]
        spec = GROUPS[group]
        if snapshot.get("pgResetMode") != spec["pgResetMode"]:
            raise ExperimentGuardError(f"拒绝：组 {group} pgResetMode 与批准矩阵不符")
        if snapshot.get("wikiBatchEnabled") is not spec["wikiBatchEnabled"]:
            raise ExperimentGuardError(f"拒绝：组 {group} wikiBatchEnabled 与批准矩阵不符")
        if snapshot.get("wikiVectorSyncEnabled") is not True:
            raise ExperimentGuardError(
                f"拒绝：组 {group} 必须保持 WIKI_VECTOR_SYNC_ENABLED=true"
            )


def validateMatrix(entries: Sequence[Any]) -> dict[str, Any]:
    """校验四组矩阵：A/B/C/D 齐全、资源互不共享、只允许批准变量不同。"""
    byGroup: dict[str, dict[str, Any]] = {}
    for raw in entries:
        snapshot = _asSnapshot(raw)
        group = snapshot.get("group")
        if group not in GROUPS:
            raise ExperimentGuardError(f"拒绝：未知实验组 {group!r}")
        if group in byGroup:
            raise ExperimentGuardError(f"拒绝：四组矩阵出现重复组 {group}")
        byGroup[group] = snapshot
    missing = [g for g in GROUP_ORDER if g not in byGroup]
    if missing:
        raise ExperimentGuardError(
            f"拒绝：四组矩阵必须恰好包含 A、B、C、D 各一组，缺组：{','.join(missing)}"
        )
    _checkMatrixSwitches(byGroup)
    _checkIsolation(byGroup)
    runtimeValues = {str(byGroup[g].get("runtimeFingerprint") or "") for g in GROUP_ORDER}
    if "" in runtimeValues or len(runtimeValues) != 1:
        raise ExperimentGuardError(
            "拒绝：四组依赖版本指纹不一致（runtimeFingerprint），只允许批准开关不同"
        )
    digests = {str(byGroup[g].get("imageDigest") or "") for g in GROUP_ORDER}
    if any(digests) and ("" in digests or len(digests) != 1):
        raise ExperimentGuardError("拒绝：四组镜像 digest 不一致（imageDigest）")
    environmentIds = {g: str(byGroup[g].get("environmentId") or "") for g in GROUP_ORDER}
    if any(not value for value in environmentIds.values()):
        raise ExperimentGuardError("拒绝：环境标识缺失")
    if len(set(environmentIds.values())) != len(GROUP_ORDER):
        raise ExperimentGuardError("拒绝：四组环境标识必须互不相同")
    return {
        "ok": True,
        "environmentIds": environmentIds,
        "runtimeFingerprint": next(iter(runtimeValues)),
        "imageDigest": next(iter(digests)),
        "isolation": {
            field: {g: byGroup[g][field] for g in GROUP_ORDER}
            for field in ("pgIdentity", "milvusIdentity", "neo4jIdentity")
        },
    }


def _validateRoundsShape(rounds: Sequence[Any]) -> list[dict[str, Any]]:
    if len(rounds) != 3:
        raise ExperimentGuardError(
            f"拒绝：冻结三轮必须齐全（缺轮不得拼历史数据）：需要 3 轮，实得 {len(rounds)}"
        )
    normalized: list[dict[str, Any]] = []
    for raw in rounds:
        if not isinstance(raw, Mapping):
            raise ExperimentGuardError("拒绝：轮次记录必须是对象（缺少 round 等必填字段）")
        missing = [field for field in REQUIRED_ROUND_FIELDS if field not in raw]
        if missing:
            raise ExperimentGuardError(f"拒绝：轮次记录缺少必填字段 {','.join(missing)}")
        normalized.append(dict(raw))
    indexes = [item["round"] for item in normalized]
    if sorted(indexes) != [1, 2, 3]:
        raise ExperimentGuardError("拒绝：冻结三轮轮次编号必须为 1/2/3 且不得重复")
    for item in normalized:
        if item.get("complete") is not True:
            raise ExperimentGuardError(
                f"拒绝：第 {item['round']} 轮未完成（complete=False/取消/超时），拒绝拼轮"
            )
    return normalized


def validateFrozenRounds(rounds: Sequence[Any]) -> dict[str, Any]:
    """校验冻结候选连续三轮：同 SHA / 同依赖 / 同清单 / 三轮齐全。"""
    normalized = _validateRoundsShape(rounds)
    normalized.sort(key=lambda item: int(item["round"]))
    for field, message in ROUND_EQUALITY_FIELDS:
        values = [str(item.get(field) or "") for item in normalized]
        if "" in values or len(set(values)) != 1:
            raise ExperimentGuardError(f"{message}：{values}")
    digests = [str(item.get("imageDigest") or "") for item in normalized]
    if any(digests) and ("" in digests or len(set(digests)) != 1):
        raise ExperimentGuardError(f"拒绝：冻结三轮镜像 digest 不一致（imageDigest）：{digests}")
    return {
        "ok": True,
        "sha": normalized[0]["sha"],
        "rounds": [item["round"] for item in normalized],
        "runtimeFingerprint": normalized[0]["runtimeFingerprint"],
        "manifestSha256": normalized[0]["manifestSha256"],
        "switchFingerprint": normalized[0]["switchFingerprint"],
        "imageDigest": digests[0],
        "failuresPreserved": True,
        "exitCodes": [item.get("exitCode") for item in normalized],
        "failed": [item.get("failed") for item in normalized],
        "skipped": [item.get("skipped") for item in normalized],
    }


def validateRestoredDefaults(environ: Mapping[str, str]) -> dict[str, Any]:
    """恢复后默认值：full 清理 + 批量开关关 + 向量同步总开关开。"""
    errors: list[str] = []
    try:
        mode = _strictResetMode(environ.get("QA_TEST_PG_RESET"))
    except ExperimentGuardError as exc:
        mode = "invalid"
        errors.append(str(exc))
    try:
        wikiBatch = _parseBool(
            "WIKI_BATCH_VECTOR_DELETE_ENABLED",
            environ.get("WIKI_BATCH_VECTOR_DELETE_ENABLED"),
            False,
        )
    except ExperimentGuardError as exc:
        wikiBatch = False
        errors.append(str(exc))
    try:
        vectorSync = _parseBool(
            "WIKI_VECTOR_SYNC_ENABLED", environ.get("WIKI_VECTOR_SYNC_ENABLED"), True
        )
    except ExperimentGuardError as exc:
        vectorSync = True
        errors.append(str(exc))
    if mode != "full":
        errors.append(f"QA_TEST_PG_RESET 必须恢复 full，实得 {mode!r}")
    if wikiBatch is not False:
        errors.append("WIKI_BATCH_VECTOR_DELETE_ENABLED 必须恢复关闭（false）")
    if vectorSync is not True:
        errors.append("WIKI_VECTOR_SYNC_ENABLED 必须保持开启（true）")
    return {
        "ok": not errors,
        "errors": errors,
        "effective": {
            "QA_TEST_PG_RESET": mode,
            "WIKI_BATCH_VECTOR_DELETE_ENABLED": wikiBatch,
            "WIKI_VECTOR_SYNC_ENABLED": vectorSync,
        },
    }


def _loadMatrixSnapshots(manifestPath: str | None, groupsDir: str | None) -> list[Any]:
    if manifestPath:
        payload = json.loads(Path(manifestPath).read_text(encoding="utf-8"))
        entries = payload.get("groups") if isinstance(payload, dict) else payload
        if not isinstance(entries, list):
            raise ExperimentGuardError("拒绝：矩阵清单必须包含 groups 数组")
        return entries
    if not groupsDir:
        raise ExperimentGuardError("拒绝：缺少 --manifest 或 --groups-dir")
    entries: list[Any] = []
    for group in GROUP_ORDER:
        path = Path(groupsDir) / f"{group}.json"
        if not path.is_file():
            raise ExperimentGuardError(f"拒绝：缺少组快照 {path}")
        entries.append(json.loads(path.read_text(encoding="utf-8")))
    return entries


def _emit(payload: Any, asJson: bool) -> None:
    if asJson:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(payload, ensure_ascii=False))


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="B03-QA 四组对照环境守卫（INT-08）")
    sub = parser.add_subparsers(dest="command", required=True)

    groupCmd = sub.add_parser("group", help="校验当前进程环境属于指定实验组")
    groupCmd.add_argument("--group", required=True, choices=GROUP_ORDER)
    groupCmd.add_argument("--json", action="store_true")

    matrixCmd = sub.add_parser("matrix", help="校验 A/B/C/D 四组环境快照矩阵")
    matrixCmd.add_argument("--manifest")
    matrixCmd.add_argument("--groups-dir")
    matrixCmd.add_argument("--json", action="store_true")

    roundsCmd = sub.add_parser("rounds", help="校验冻结候选连续三轮")
    roundsCmd.add_argument("--manifest", required=True)
    roundsCmd.add_argument("--json", action="store_true")

    restoreCmd = sub.add_parser("restore-check", help="校验恢复后的默认开关")
    restoreCmd.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    try:
        if args.command == "group":
            resolved = resolveGroupEnv(args.group, os.environ)
            _emit(asdict(resolved), args.json)
            return 0
        if args.command == "matrix":
            entries = _loadMatrixSnapshots(args.manifest, args.groups_dir)
            _emit(validateMatrix(entries), args.json)
            return 0
        if args.command == "rounds":
            payload = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
            rounds = payload.get("rounds") if isinstance(payload, dict) else payload
            if not isinstance(rounds, list):
                raise ExperimentGuardError("拒绝：轮次清单必须包含 rounds 数组")
            _emit(validateFrozenRounds(rounds), args.json)
            return 0
        if args.command == "restore-check":
            result = validateRestoredDefaults(os.environ)
            _emit(result, args.json)
            return 0 if result["ok"] else 2
    except ExperimentGuardError as exc:
        message = str(exc)
        print(message if message.startswith("拒绝") else f"拒绝：{message}", file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError) as exc:
        print(f"拒绝：无法读取清单（{type(exc).__name__}）", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
