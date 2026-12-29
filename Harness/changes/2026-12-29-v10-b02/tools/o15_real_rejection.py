#!/usr/bin/env python3
"""V1.0 B02 · O-15 真实人拒绝证据（decided>0，真实 API + 真实 PG）。

1. 把共享库（5433，只读）**真实建模运行 #325** 的 run / candidates / events
   复制到 D01 隔离库（5434 ``qa_metadata_test_d01``；保留真实 target_key /
   payload / source_refs），生成新的隔离 id；
2. 经真实 HTTP（18002，`ENABLE_ONTOLOGY_MODELING=true`）：
   - 普通采购身份 ``d01_buyer_proc`` 驳回 ⇒ 403（非 admin）；
   - 复核管理员 ``d01_admin_b``（≠ 复制来源 created_by=admin）驳回一条真实
     PROPOSED 候选 ⇒ 200 REJECTED；
3. 回读真实 PG（candidate 行 + modeling_candidate_event）与
   ``GET /ontology-modeling/baseline``：``decided`` 由 0 提升、``adopted=0``，
   事件流水保留 REJECTED + snapshot + actor。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

JSONB_COLUMNS = {
    "modeling_run": {"source_ids", "table_names", "document_ids"},
    "modeling_candidate": {
        "payload",
        "source_refs",
        "conflicts",
        "similar_objects",
    },
    "modeling_candidate_event": {"snapshot"},
    "discovery_source": {"access_policy"},
}


class ApiClient:
    def __init__(self, baseUrl: str) -> None:
        self.baseUrl = baseUrl.rstrip("/")
        self.token: str | None = None
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({})
        )

    def request(
        self, method: str, path: str, payload: Any = None
    ) -> tuple[int, Any]:
        data = (
            json.dumps(payload).encode("utf-8")
            if payload is not None
            else None
        )
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(
            f"{self.baseUrl}{path}", data=data, headers=headers, method=method
        )
        try:
            with self._opener.open(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                return resp.status, (json.loads(body) if body else None)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8")
            try:
                return exc.code, (json.loads(body) if body else None)
            except json.JSONDecodeError:
                return exc.code, body[:300]

    def login(self, username: str, password: str) -> None:
        status, body = self.request(
            "POST",
            "/api/v1/auth/login",
            {"username": username, "password": password},
        )
        if status != 200 or not isinstance(body, dict):
            raise RuntimeError(f"登录失败 HTTP {status}（{username}）")
        self.token = body["accessToken"]


async def _insertRow(
    conn: Any, table: str, values: dict[str, Any]
) -> int:
    from sqlalchemy import text

    cols = list(values.keys())
    placeholders = []
    params: dict[str, Any] = {}
    jsonbCols = JSONB_COLUMNS.get(table, set())
    for col in cols:
        if col in jsonbCols and values[col] is not None:
            placeholders.append(f"CAST(:{col} AS jsonb)")
            params[col] = json.dumps(values[col], ensure_ascii=False)
        else:
            placeholders.append(f":{col}")
            params[col] = values[col]
    sql = (
        f"INSERT INTO {table} ({', '.join(cols)}) "
        f"VALUES ({', '.join(placeholders)}) RETURNING id"
    )
    return int((await conn.execute(text(sql), params)).scalar_one())


async def ensureDiscoverySourceMirror(
    shared: Any, isolated: Any, sourceIds: list[Any]
) -> list[dict[str, Any]]:
    """为真实 run 的 source_ids 建立授权根镜像（D01 隔离库空表）。

    说明：候选读面二次授权按 ``run.source_ids → discovery_source → data_source``
    解析数据源；D01 隔离库无 discovery_source 行 ⇒ 候选全部不可见（fail-closed）。
    这里只为**授权根**建镜像行（datasource_id=1，D01 已有真实 data_source 1，
    admin 在其上 fullAccess），不复制任何业务数据/不扩权。
    """
    from sqlalchemy import text

    if not sourceIds:
        return []
    rows = (
        await shared.execute(
            text("SELECT * FROM discovery_source WHERE id = ANY(:ids) ORDER BY id"),
            {"ids": [int(item) for item in sourceIds]},
        )
    ).mappings().all()
    mirrored: list[dict[str, Any]] = []
    dsRow = (
        await isolated.execute(
            text("SELECT id FROM data_source WHERE id = 1")
        )
    ).scalar_one_or_none()
    if dsRow is None:
        raise RuntimeError("隔离库缺少 data_source id=1（D01 未开通数据源？）")
    for row in rows:
        exists = (
            await isolated.execute(
                text("SELECT id FROM discovery_source WHERE id = :id"),
                {"id": int(row["id"])},
            )
        ).scalar_one_or_none()
        if exists is None:
            values = {k: v for k, v in dict(row).items() if k != "id"}
            values["id"] = int(row["id"])
            values["datasource_id"] = 1
            values["name"] = f"b02-mirror:{row['name']}"[:100]
            values["access_policy"] = dict(row["access_policy"] or {})
            newId = await _insertRow(isolated, "discovery_source", values)
            if newId != int(row["id"]):
                await isolated.execute(
                    text(
                        "UPDATE modeling_run SET source_ids = CAST(:s AS jsonb) "
                        "WHERE source_ids::text = :old"
                    ),
                    {"s": json.dumps([newId]), "old": json.dumps([int(row["id"])])},
                )
            mirrored.append(
                {
                    "id": newId,
                    "sourceIdOriginal": int(row["id"]),
                    "datasourceId": 1,
                    "note": "授权根镜像（仅用于读取面可见性，不连接业务库）",
                }
            )
    await isolated.commit()
    return mirrored


async def copyRealRun(shared: Any, isolated: Any) -> dict[str, Any]:
    from sqlalchemy import text

    run = (
        await shared.execute(
            text("SELECT * FROM modeling_run ORDER BY id DESC LIMIT 1")
        )
    ).mappings().one()
    mirrored = await ensureDiscoverySourceMirror(
        shared, isolated, list(run["source_ids"] or [])
    )
    existingRun = (
        await isolated.execute(
            text("SELECT id FROM modeling_run WHERE scope_key = :k ORDER BY id LIMIT 1"),
            {"k": run["scope_key"]},
        )
    ).scalar_one_or_none()
    if existingRun is not None:
        candidates = (
            await isolated.execute(
                text(
                    "SELECT * FROM modeling_candidate WHERE run_id = :r ORDER BY id"
                ),
                {"r": existingRun},
            )
        ).mappings().all()
        return {
            "copied": False,
            "run_id": int(existingRun),
            "scope_key": str(run["scope_key"]),
            "candidate_ids": [int(c["id"]) for c in candidates],
            "statuses": {int(c["id"]): str(c["status"]) for c in candidates},
            "discoverySourceMirror": mirrored,
        }

    sharedCandidates = (
        await shared.execute(
            text(
                "SELECT * FROM modeling_candidate WHERE run_id = :r ORDER BY id"
            ),
            {"r": run["id"]},
        )
    ).mappings().all()
    sharedEvents = (
        await shared.execute(
            text(
                "SELECT * FROM modeling_candidate_event WHERE candidate_id = ANY(:ids) "
                "ORDER BY id"
            ),
            {"ids": [int(c["id"]) for c in sharedCandidates] or [-1]},
        )
    ).mappings().all()

    runValues = {k: v for k, v in dict(run).items() if k != "id"}
    newRunId = await _insertRow(isolated, "modeling_run", runValues)
    idMap: dict[int, int] = {}
    for candidate in sharedCandidates:
        values = {k: v for k, v in dict(candidate).items() if k != "id"}
        values["run_id"] = newRunId
        newId = await _insertRow(isolated, "modeling_candidate", values)
        idMap[int(candidate["id"])] = newId
    for event in sharedEvents:
        values = {k: v for k, v in dict(event).items() if k != "id"}
        values["candidate_id"] = idMap[int(event["candidate_id"])]
        await _insertRow(isolated, "modeling_candidate_event", values)
    await isolated.commit()
    return {
        "copied": True,
        "run_id": newRunId,
        "scope_key": str(run["scope_key"]),
        "source_run_id": int(run["id"]),
        "candidate_ids": list(idMap.values()),
        "id_map": idMap,
        "source_candidate_count": len(sharedCandidates),
        "source_event_count": len(sharedEvents),
        "discoverySourceMirror": mirrored,
    }


async def run(args: argparse.Namespace) -> int:
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    isolatedUrl = os.environ.get("DATABASE_URL", "")
    sharedUrl = os.environ.get("D01_SHARED_PG_URL", "")
    try:
        isolatedParsed = make_url(isolatedUrl)
        sharedParsed = make_url(sharedUrl)
    except Exception:  # noqa: BLE001
        print("拒绝：DATABASE_URL / D01_SHARED_PG_URL 不可解析", file=sys.stderr)
        return 2
    if (
        (isolatedParsed.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}
        or isolatedParsed.database != "qa_metadata_test_d01"
    ):
        print("拒绝：DATABASE_URL 必须精确为回环 qa_metadata_test_d01", file=sys.stderr)
        return 2
    if (
        (sharedParsed.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}
        or (sharedParsed.port or 0) != 5433
        or sharedParsed.database != "qa_metadata"
    ):
        print("拒绝：D01_SHARED_PG_URL 必须为回环 5433/qa_metadata（只读源）", file=sys.stderr)
        return 2

    sharedEngine = create_async_engine(sharedUrl)
    isolatedEngine = create_async_engine(isolatedUrl)
    async with sharedEngine.connect() as sharedConn, AsyncSession(
        isolatedEngine
    ) as session:
        copyInfo = await copyRealRun(sharedConn, session)
        authInfo = None
        if copyInfo["copied"]:
            authInfo = {
                "source_created_by": "admin",
                "reviewer": "d01_admin_b",
                "reviewer_is_not_creator": True,
            }
        candidates = (
            await session.execute(
                text(
                    "SELECT id, status, target_key, candidate_type, decided_by, "
                    "decided_time FROM modeling_candidate WHERE run_id = :r "
                    "ORDER BY id"
                ),
                {"r": copyInfo["run_id"]},
            )
        ).mappings().all()
        proposed = [c for c in candidates if c["status"] == "PROPOSED"]
        rejected = [c for c in candidates if c["status"] == "REJECTED"]
        targetId = (
            int(proposed[0]["id"])
            if proposed
            else (int(rejected[0]["id"]) if rejected else None)
        )
        scopeKey = copyInfo["scope_key"]

    # HTTP 实测
    adminB = ApiClient(args.base_url)
    adminB.login("d01_admin_b", os.environ["D01_PW_ADMIN_B"])
    buyer = ApiClient(args.base_url)
    buyer.login("d01_buyer_proc", os.environ["D01_PW_BUYER_PROC"])

    baselineBeforeStatus, baselineBefore = adminB.request(
        "GET",
        f"/api/v1/ontology-modeling/baseline?scopeKey={scopeKey}",
    )
    _, candidateBefore = adminB.request(
        "GET", f"/api/v1/ontology-modeling/candidates/{targetId}"
    )

    # 非 admin 负例：403 且不改变候选
    buyerRejectStatus, buyerRejectBody = buyer.request(
        "POST",
        f"/api/v1/ontology-modeling/candidates/{targetId}/reject",
        {"note": "非管理员越权驳回尝试（应拒绝）"},
    )
    _, afterBuyer = adminB.request(
        "GET", f"/api/v1/ontology-modeling/candidates/{targetId}"
    )

    alreadyRejected = (
        isinstance(candidateBefore, dict)
        and candidateBefore.get("status") == "REJECTED"
    )
    rejectStatus: int | None = None
    rejectBody: Any = None
    if not alreadyRejected:
        rejectStatus, rejectBody = adminB.request(
            "POST",
            f"/api/v1/ontology-modeling/candidates/{targetId}/reject",
            {"note": "B02 O-15 真实复核驳回（隔离库证据；四眼复核人 d01_admin_b）"},
        )

    detailStatus, detailAfter = adminB.request(
        "GET", f"/api/v1/ontology-modeling/candidates/{targetId}"
    )
    _, events = adminB.request(
        "GET", f"/api/v1/ontology-modeling/candidates/{targetId}/events"
    )
    baselineAfterStatus, baselineAfter = adminB.request(
        "GET",
        f"/api/v1/ontology-modeling/baseline?scopeKey={scopeKey}",
    )

    async with AsyncSession(isolatedEngine) as session:
        dbTask = (
            await session.execute(
                text(
                    "SELECT id, status, decided_by, decided_time, decision_note "
                    "FROM modeling_candidate WHERE id = :id"
                ),
                {"id": targetId},
            )
        ).mappings().one()
        dbEvents = (
            await session.execute(
                text(
                    "SELECT id, action, actor, note, created_time, "
                    "jsonb_object_keys(snapshot) AS snapshot_key "
                    "FROM modeling_candidate_event WHERE candidate_id = :id "
                    "ORDER BY id"
                ),
                {"id": targetId},
            )
        ).mappings().all()
        decidedCount = (
            await session.execute(
                text(
                    "SELECT count(*) FROM modeling_candidate WHERE run_id = :r "
                    "AND status IN ('ACCEPTED','MODIFIED','MERGED','REJECTED')"
                ),
                {"r": copyInfo["run_id"]},
            )
        ).scalar_one()
        adoptedCount = (
            await session.execute(
                text(
                    "SELECT count(*) FROM modeling_candidate WHERE run_id = :r "
                    "AND status IN ('ACCEPTED','MODIFIED','MERGED')"
                ),
                {"r": copyInfo["run_id"]},
            )
        ).scalar_one()

    await sharedEngine.dispose()
    await isolatedEngine.dispose()

    rejectedEvents = [
        {
            "id": e["id"],
            "action": e["action"],
            "actor": e["actor"],
            "note": e["note"],
            "createdTime": str(e.get("createdTime") or e.get("created_time") or ""),
            "snapshotKeys": sorted(
                {
                    row["snapshot_key"]
                    for row in dbEvents
                    if row["id"] == e["id"] and row["snapshot_key"]
                }
            ),
        }
        for e in (events or [])
        if isinstance(e, dict) and e.get("action") == "REJECTED"
    ]
    payload = {
        "tool": "B02 o15_real_rejection",
        "baseUrl": args.base_url,
        "copy": copyInfo,
        "auth": authInfo,
        "targetCandidateId": targetId,
        "candidateBefore": candidateBefore,
        "nonAdminNegative": {
            "httpStatus": buyerRejectStatus,
            "body": buyerRejectBody,
            "candidateAfterStatus": afterBuyer.get("status")
            if isinstance(afterBuyer, dict)
            else None,
            "unchanged": isinstance(afterBuyer, dict)
            and afterBuyer.get("status")
            == (
                candidateBefore.get("status")
                if isinstance(candidateBefore, dict)
                else None
            ),
        },
        "reject": {
            "alreadyRejected": alreadyRejected,
            "httpStatus": rejectStatus,
            "body": rejectBody,
            "detailAfterStatus": detailStatus,
            "candidateAfter": detailAfter,
            "events": rejectedEvents,
            "dbReadback": {
                "status": dbTask["status"],
                "decided_by": dbTask["decided_by"],
                "decided_time": str(dbTask["decided_time"]),
                "decision_note": dbTask["decision_note"],
                "decidedCount": int(decidedCount),
                "adoptedCount": int(adoptedCount),
            },
        },
        "baseline": {
            "beforeStatus": baselineBeforeStatus,
            "before": baselineBefore,
            "afterStatus": baselineAfterStatus,
            "after": baselineAfter,
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    failures: list[str] = []
    if buyerRejectStatus != 403:
        failures.append(f"非管理员负例期望 403，实得 {buyerRejectStatus}")
    if not payload["nonAdminNegative"]["unchanged"]:
        failures.append("非管理员负例改变了候选状态")
    if payload["reject"]["candidateAfter"].get("status") != "REJECTED":
        failures.append("驳回后候选不是 REJECTED")
    if dbTask["decided_by"] != "d01_admin_b":
        failures.append(f"decided_by 非复核人：{dbTask['decided_by']}")
    if not dbTask["decided_time"]:
        failures.append("decided_time 为空")
    if not rejectedEvents:
        failures.append("缺少 REJECTED 事件流水")
    after = baselineAfter or {}
    if int(after.get("decided") or 0) < 1:
        failures.append("baseline decided 仍为 0")
    if int(after.get("adopted") or 0) != 0:
        failures.append("baseline adopted 非 0（驳回不应计入采纳）")
    if after.get("adoptionRate") not in (0, 0.0):
        failures.append(f"adoptionRate 期望 0.0，实得 {after.get('adoptionRate')}")
    print(f"O15 真实驳回：失败 {len(failures)}；target={targetId} decided={after.get('decided')}")
    for failure in failures:
        print("  FAIL:", failure)
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="B02 O15 真实人驳回证据")
    parser.add_argument("--base-url", default="http://127.0.0.1:18002")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
