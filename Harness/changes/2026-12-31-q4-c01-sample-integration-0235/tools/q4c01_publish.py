#!/usr/bin/env python3
"""Q4-C01 · 在隔离库上**真实触发** 0235 多作用域发布动作（写路径）。

背景
----
5433 存量上 `business_object_release_publication` 0 行、`published_release_id` 全空
⇒ 10 个对象 `publishStatus` 全为「未知」⇒ 0235 的写路径从未被真实触发。
本脚本在**本包专用测试库** 5434/qa_metadata_test_q4c01 上，用 B02 承接对象
`B02OBJ01/02/03` 真实走一遍：草稿 → 校验 → 激活（全局 + 两域三作用域交叠）
→ 归档（逐个作用域）→ 回滚（副本式）→ 恢复。

实现口径
--------
- 草稿：`semanticReleaseService.createDraftFromManifest`（与 B02 验证脚本同路径，
  受控最小合法 manifest —— 不依赖治理表编译，避免 5433 既有治理数据污染）。
- 校验 / 激活 / 归档 / 回滚：**真实 HTTP**（POST /api/v1/semantic/releases/...）。
- 只写本包专用库；断言 DSN 含 `qa_metadata_test_`。
- 口令只从环境变量 `Q4C01_PASSWORD` 读取，不落盘、不打印 token。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.infrastructure.database import disposeEngine, getSessionFactory
from app.services.semantic_release_service import semanticReleaseService

BASE = os.environ.get("Q4C01_API_BASE", "http://127.0.0.1:8041/api/v1")
DSN = os.environ.get(
    "DATABASE_URL", f"postgresql+asyncpg://qa_user:{os.environ.get('Q4C01_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c01"
)
PASSWORD = os.environ.get("Q4C01_PASSWORD")

OBJ_A, OBJ_B, OBJ_C = "B02OBJ01", "B02OBJ02", "B02OBJ03"
DOMAINS = [
    {"code": "PROCUREMENT", "name": "采购域", "description": None, "enabled": True},
    {"code": "QUALITY", "name": "质量域", "description": None, "enabled": True},
]
CLASSES = [
    {
        "className": "B02HeaderA",
        "classAlias": "B02 头表类一",
        "description": None,
        "sourceTable": "DIM_SUPPLIER",
        "objectType": "Master",
        "objectOwner": None,
        "parentClassName": None,
        "properties": [],
    },
    {
        "className": "B02HeaderB",
        "classAlias": "B02 头表类二",
        "description": None,
        "sourceTable": "DWD_PURCHASE_ORDER_DTL",
        "objectType": "Transaction",
        "objectOwner": None,
        "parentClassName": "B02HeaderA",
        "properties": [],
    },
    {
        "className": "B02HeaderC",
        "classAlias": "B02 头表类三",
        "description": None,
        "sourceTable": "DWD_GOODS_RECEIPT_DTL",
        "objectType": "Transaction",
        "objectOwner": None,
        "parentClassName": None,
        "properties": [],
    },
]
OBJECTS = [
    {
        "code": OBJ_A,
        "name": "B02 对象一",
        "headerClassName": "B02HeaderA",
        "primaryDomainCode": "PROCUREMENT",
        "attachedDomainCodes": ["QUALITY"],
        "graphLabel": "B02HeaderA",
        "description": "Q4-C01 承 B02 三作用域交叠对象",
    },
    {
        "code": OBJ_B,
        "name": "B02 对象二",
        "headerClassName": "B02HeaderB",
        "primaryDomainCode": "PROCUREMENT",
        "attachedDomainCodes": [],
        "graphLabel": "B02HeaderB",
        "description": "Q4-C01 承 B02 仅全局覆盖对象",
    },
    {
        "code": OBJ_C,
        "name": "B02 对象三",
        "headerClassName": "B02HeaderC",
        "primaryDomainCode": "QUALITY",
        "attachedDomainCodes": [],
        "graphLabel": "B02HeaderC",
        "description": "Q4-C01 承 B02 无覆盖（未知）对象",
    },
]


def _assert_test_dsn() -> None:
    if "qa_metadata_test_" not in DSN:
        raise SystemExit("拒绝执行：DSN 未指向测试库")


def _manifestFor(codes: set[str]) -> dict[str, Any]:
    return {
        "schemaVersion": _schema_version(),
        "domains": DOMAINS,
        "classes": CLASSES,
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [obj for obj in OBJECTS if obj["code"] in codes],
        "sourceBindings": [],
    }


def _schema_version() -> str:
    from app.domain.semantic_manifest_schema import SCHEMA_VERSION

    return SCHEMA_VERSION


def http(method: str, path: str, body: dict[str, Any] | None = None, token: str | None = None) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, raw


def login(username: str) -> str:
    if not PASSWORD:
        raise SystemExit("缺少 Q4C01_PASSWORD")
    status, body = http("POST", "/auth/login", {"username": username, "password": PASSWORD})
    if status != 200:
        raise SystemExit(f"登录失败 {username}: HTTP {status}")
    return body["accessToken"]


async def dbRows() -> dict[str, Any]:
    factory = getSessionFactory()
    async with factory() as session:
        rel = (
            await session.execute(
                text(
                    "SELECT bo_code, release_id FROM business_object_release_publication "
                    "ORDER BY bo_code, release_id"
                )
            )
        ).all()
        ptr = (
            await session.execute(
                text(
                    "SELECT code, published_release_id FROM business_object "
                    "WHERE code LIKE 'B02OBJ%' ORDER BY code"
                )
            )
        ).all()
        rels = (
            await session.execute(
                text(
                    "SELECT id, version, status, domain_code FROM semantic_release "
                    "WHERE version LIKE 'q4c01-%' ORDER BY id"
                )
            )
        ).all()
    return {
        "relationRows": [[r[0], int(r[1])] for r in rel],
        "pointers": {r[0]: (int(r[1]) if r[1] is not None else None) for r in ptr},
        "releases": [
            {"id": int(r[0]), "version": r[1], "status": r[2], "domain": r[3]} for r in rels
        ],
    }


def apiState(token: str) -> dict[str, Any]:
    status, rows = http("GET", "/business-objects", token=token)
    if status != 200 or not isinstance(rows, list):
        return {"status": status, "error": rows}
    wanted = {OBJ_A, OBJ_B, OBJ_C}
    return {
        "status": status,
        "objects": {
            r["code"]: {
                "publishStatus": r.get("publishStatus"),
                "publishedReleaseId": r.get("publishedReleaseId"),
                "publishedReleaseVersion": r.get("publishedReleaseVersion"),
            }
            for r in rows
            if r.get("code") in wanted
        },
    }


async def publish(token: str, *, version: str, codes: set[str], domain: str | None) -> int:
    factory = getSessionFactory()
    async with factory() as session:
        operation = await semanticReleaseService.createDraftFromManifest(
            session,
            version=version,
            manifest=_manifestFor(codes),
            actor="q4c01_admin",
            domainCode=domain,
        )
        releaseId = operation.release.id
    status, body = http("POST", f"/semantic/releases/{releaseId}/validate", token=token)
    if status != 200:
        raise SystemExit(f"validate 失败 {version}: HTTP {status} {body}")
    status, body = http("POST", f"/semantic/releases/{releaseId}/activate", token=token)
    if status != 200:
        raise SystemExit(f"activate 失败 {version}: HTTP {status} {body}")
    return releaseId


async def cmdSetupScopes() -> None:
    token = login("q4c01_admin")
    g0 = await publish(token, version="q4c01-global-v1", codes={OBJ_A, OBJ_B}, domain=None)
    dp = await publish(token, version="q4c01-proc-v1", codes={OBJ_A}, domain="PROCUREMENT")
    dq = await publish(token, version="q4c01-qual-v1", codes={OBJ_A}, domain="QUALITY")
    g1 = await publish(token, version="q4c01-global-v2", codes={OBJ_A, OBJ_B}, domain=None)
    print(json.dumps({"releases": {"globalV1": g0, "procurementV1": dp, "qualityV1": dq, "globalV2": g1},
                      "state": await dbRows(), "api": apiState(token)}, ensure_ascii=False, indent=2))


async def cmdRollback() -> None:
    token = login("q4c01_admin")
    state = await dbRows()
    g0 = next(r["id"] for r in state["releases"] if r["version"] == "q4c01-global-v1")
    status, body = http(
        "POST",
        f"/semantic/releases/{g0}/rollback",
        {"version": "q4c01-global-rollback", "note": "Q4-C01 回滚演练：回滚到 global-v1 内容"},
        token=token,
    )
    if status != 200:
        raise SystemExit(f"rollback 失败: HTTP {status} {body}")
    print(json.dumps({"rollbackOf": g0, "status": status, "release": body.get("release", {}).get("id"),
                      "state": await dbRows(), "api": apiState(token)}, ensure_ascii=False, indent=2))


async def cmdArchiveProbe() -> None:
    token = login("q4c01_admin")
    state = await dbRows()
    ids = {r["version"]: r["id"] for r in state["releases"]}
    out = []
    for version in ("q4c01-qual-v1", "q4c01-proc-v1", "q4c01-global-rollback"):
        rid = ids.get(version)
        if rid is None:
            raise SystemExit(f"缺少发布 {version}")
        status, body = http("POST", f"/semantic/releases/{rid}/archive", token=token)
        out.append({"archived": version, "id": rid, "status": status,
                    "api": apiState(token)})
    print(json.dumps({"steps": out, "state": await dbRows()}, ensure_ascii=False, indent=2))


async def cmdRestore() -> None:
    token = login("q4c01_admin")
    g = await publish(token, version="q4c01-global-restored", codes={OBJ_A, OBJ_B}, domain=None)
    print(json.dumps({"release": g, "state": await dbRows(), "api": apiState(token)},
                     ensure_ascii=False, indent=2))


async def cmdState() -> None:
    token = login("q4c01_admin")
    print(json.dumps({"db": await dbRows(), "api": apiState(token)}, ensure_ascii=False, indent=2))


COMMANDS = {
    "setup-scopes": cmdSetupScopes,
    "rollback": cmdRollback,
    "archive-probe": cmdArchiveProbe,
    "restore": cmdRestore,
    "state": cmdState,
}


async def main() -> int:
    _assert_test_dsn()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "state"
    if cmd not in COMMANDS:
        raise SystemExit(f"未知命令 {cmd}; 可选 {list(COMMANDS)}")
    try:
        await COMMANDS[cmd]()
    finally:
        await disposeEngine()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
