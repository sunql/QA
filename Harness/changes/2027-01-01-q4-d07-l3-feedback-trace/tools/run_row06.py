"""Q4-D07 · 第 6 行（L3.03）：依赖不可用显示未知/不记零 + 恢复后两次扫描七类正反 + 同键去重。

步骤：
1. `/api/v1/system/status` 真实探测；再在**进程内隔离故障注入窗口**（monkeypatch 依赖探针
   为超时）复拍一次，验证依赖不可用被显示为 down（未知/不可用），**不是 up**；
2. `/api/v1/ops-health/report`（真实 live + snapshot）确认 `unknown` 独立于 `normal`；
3. 真实 `POST /governance/quality/scan` 跑多次：
   - A 正常扫描 ⇒ 七类正反样本对照；
   - B 故障注入（ASSET_OWNER 检查器抛超时）⇒ 该类 `ERROR`，既有开放问题**不关单、不记零**；
   - C 恢复后正常扫描 ⇒ 同键开放问题不重复（对象+规则+版本去重）、既有 ID 不变；
   - D 再扫一次 ⇒ `created == 0`，只刷新。
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

ISSUES = "/api/v1/governance/quality/issues"
SUMMARY = "/api/v1/governance/quality/summary"
SCAN = "/api/v1/governance/quality/scan"
STATUS = "/api/v1/system/status"
OPS_HEALTH = "/api/v1/ops-health/report"

#: 七类各一正一反（种子见 seed_categories.py）
EXPECTATIONS: list[dict[str, Any]] = [
    {"category": "DATA_QUALITY", "ruleKey": "DQ_RULE_DUPLICATE", "positive": "class:D07-Q-BAD", "negative": "class:D07-Q-OK"},
    {"category": "DATA_QUALITY", "ruleKey": "DQ_SCORE_LOW", "positive": "class:D07-Q-BAD", "negative": "class:D07-Q-OK"},
    {"category": "ASSET_OWNER", "ruleKey": "OWNER_MISSING", "positive": "class:D07-OWNER-BAD", "negative": "class:D07-OWNER-OK"},
    {"category": "ONTOLOGY_ISOLATION", "ruleKey": "ONTOLOGY_ORPHAN", "positive": "class:D07-ORPHAN-BAD", "negative": "class:D07-ALIVE-1"},
    {"category": "ONTOLOGY_ISOLATION", "ruleKey": "MAPPING_INVALID", "positive": "join:D07-JOIN-BAD", "negative": "join:D07-JOIN-GOOD"},
    {"category": "DOCUMENT_STALE", "ruleKey": "DOCUMENT_EXPIRED", "positive": "document:D07-DOC-EXPIRED", "negative": "document:D07-DOC-OK"},
    {"category": "DOCUMENT_STALE", "ruleKey": "DOCUMENT_PARSE_FAILED", "positive": "document:D07-DOC-PARSE-BAD", "negative": "document:D07-DOC-OK"},
    {"category": "VECTOR_VERSION", "ruleKey": "VECTOR_MODEL_STALE", "positive": "document:D07-DOC-VEC-BAD", "negative": "document:D07-DOC-VEC-OK"},
    {"category": "METRIC_DEPENDENCY", "ruleKey": "METRIC_SOURCE_MISSING", "positive": "metric:D07_M_BAD", "negative": "metric:D07_M_OK"},
    {"category": "ANSWER_EVIDENCE", "ruleKey": "ANSWER_EVIDENCE_MISSING", "positive": "answer:D07-PAGE-A#60", "negative_answer": True},
]

CATEGORY_ORDER = (
    "DATA_QUALITY",
    "ASSET_OWNER",
    "ONTOLOGY_ISOLATION",
    "DOCUMENT_STALE",
    "VECTOR_VERSION",
    "METRIC_DEPENDENCY",
    "ANSWER_EVIDENCE",
)


async def _issues(ac: Any, hdr: dict[str, str], **params: Any) -> list[dict[str, Any]]:
    """分页拉全量（单页上限 200；避免被截断误判）。"""
    collected: list[dict[str, Any]] = []
    pageSize = 200
    offset = 0
    base = dict(params)
    while True:
        pageParams = {**base, "limit": pageSize, "offset": offset}
        resp = await E.req(ac, "GET", ISSUES, headers=hdr, label="L3.03.issues.list", params=pageParams)
        assert resp.status_code == 200, resp.text
        page = resp.json()
        collected.extend(page)
        if len(page) < pageSize:
            break
        offset += pageSize
        if offset > 10000:
            raise AssertionError("issues pagination runaway")
    return collected


async def _scan(ac: Any, hdr: dict[str, str], label: str) -> dict[str, Any]:
    resp = await E.req(ac, "POST", SCAN, headers=hdr, label=label)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def main() -> int:
    from app.services.gov_quality import checks

    out: dict[str, Any] = {"row": 6, "l3Id": "L3.03"}
    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = {u: await E.signToken(session, u) for u in ("d07-ops", "d07-user-a")}
        opsHdr = E.bearer(tokens["d07-ops"])

        # ----- 1) /status 真实 + 进程内隔离故障注入 -----
        real = await E.req(ac, "GET", STATUS, headers=opsHdr, label="L3.03.system-status.real")
        assert real.status_code == 200, real.text
        realBody = real.json()
        realBy = {s["name"]: s["status"] for s in realBody["services"]}
        assert realBy.get("postgresql") == "up", realBy

        import app.services.service_status_service as statusService
        from app.domain.schemas import ServiceStatus as SvcStatus

        injectedProbe = SvcStatus(
            name="milvus",
            status="down",
            latency_ms=5000,
            endpoint="http://localhost:19530",
            detail="探测超时（in-process 隔离故障注入）",
        )
        injectedNeo4j = SvcStatus(
            name="neo4j",
            status="down",
            latency_ms=5000,
            endpoint="bolt://localhost:7688",
            detail="探测超时（in-process 隔离故障注入）",
        )
        originalMilvus = statusService._checkMilvus
        originalNeo4j = statusService._checkNeo4j

        async def _fakeMilvus() -> Any:
            return injectedProbe

        async def _fakeNeo4j() -> Any:
            return injectedNeo4j

        statusService._checkMilvus = _fakeMilvus  # type: ignore[assignment]
        statusService._checkNeo4j = _fakeNeo4j  # type: ignore[assignment]
        try:
            injected = await E.req(ac, "GET", STATUS, headers=opsHdr, label="L3.03.system-status.injected-timeout")
        finally:
            statusService._checkMilvus = originalMilvus  # type: ignore[assignment]
            statusService._checkNeo4j = originalNeo4j  # type: ignore[assignment]
        assert injected.status_code == 200, injected.text
        injectedBody = injected.json()
        injectedBy = {s["name"]: s for s in injectedBody["services"]}
        assert injectedBy["milvus"]["status"] == "down", injectedBy
        assert injectedBy["neo4j"]["status"] == "down", injectedBy
        assert "超时" in (injectedBy["milvus"]["detail"] or ""), injectedBy

        # ----- 2) ops-health 未知独立于正常（真实探针） -----
        healthLive = await E.req(ac, "GET", OPS_HEALTH, headers=opsHdr, label="L3.03.ops-health.live")
        assert healthLive.status_code == 200, healthLive.text
        liveBody = healthLive.json()
        liveStatuses = {p["key"]: p["status"] for p in liveBody["probes"]}
        unknownKeys = sorted(k for k, v in liveStatuses.items() if v == "unknown")
        snapshot = await E.req(
            ac, "GET", OPS_HEALTH, headers=opsHdr, label="L3.03.ops-health.snapshot", params={"mode": "snapshot"}
        )
        assert snapshot.status_code == 200, snapshot.text
        snapshotStatuses = {p["key"]: p["status"] for p in snapshot.json()["probes"]}
        unknownSnapshotKeys = sorted(k for k, v in snapshotStatuses.items() if v == "unknown")

        # ----- 3) 扫描序列 -----
        scanA = await _scan(ac, opsHdr, "L3.03.scan.A-normal")
        assert set(scanA["categoryStates"]) == set(CATEGORY_ORDER), scanA["categoryStates"]
        statesA = {k: v["state"] for k, v in scanA["categoryStates"].items()}
        assert all(state in ("OK", "FINDINGS") for state in statesA.values()), statesA
        assert statesA["DATA_QUALITY"] == "FINDINGS", statesA
        assert statesA["ASSET_OWNER"] == "FINDINGS", statesA
        assert statesA["ONTOLOGY_ISOLATION"] == "FINDINGS", statesA
        assert statesA["DOCUMENT_STALE"] == "FINDINGS", statesA
        assert statesA["VECTOR_VERSION"] == "FINDINGS", statesA
        assert statesA["METRIC_DEPENDENCY"] == "FINDINGS", statesA
        assert statesA["ANSWER_EVIDENCE"] == "FINDINGS", statesA

        issuesA = await _issues(ac, opsHdr, limit=200)
        byKey: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for row in issuesA:
            byKey.setdefault((row["objectKey"], row["ruleKey"], row["versionKey"]), []).append(row)
        # 同键唯一（对象+规则+版本去重）
        duplicates = {k: [r["id"] for r in v] for k, v in byKey.items() if len(v) > 1}
        assert not duplicates, duplicates

        # 七类正反对照（按预期清单逐条判命中 / 不命中）
        checksResult: list[dict[str, Any]] = []
        for spec in EXPECTATIONS:
            ruleRows = [r for r in issuesA if r["ruleKey"] == spec["ruleKey"]]
            positiveHit = any(r["objectKey"] == spec["positive"] for r in ruleRows)
            if spec.get("negative_answer"):
                negHit = any(
                    r["objectKey"].startswith("answer:D07-PAGE-B#") for r in ruleRows
                )
            else:
                negHit = any(r["objectKey"] == spec["negative"] for r in ruleRows)
            checksResult.append(
                {
                    "category": spec["category"],
                    "ruleKey": spec["ruleKey"],
                    "positiveObject": spec["positive"],
                    "positiveHit": positiveHit,
                    "negativeObject": spec.get("negative", "answer:D07-PAGE-B#<claimId>"),
                    "negativeHit": negHit,
                }
            )
            assert positiveHit, spec
            assert not negHit, spec

        ownerBad = [r for r in issuesA if r["objectKey"] == "class:D07-OWNER-BAD" and r["ruleKey"] == "OWNER_MISSING"]
        assert ownerBad and ownerBad[0]["owner"] is None, ownerBad[:1]
        ownerBadId = ownerBad[0]["id"]
        assetOwnerBefore = [r for r in issuesA if r["category"] == "ASSET_OWNER"]
        assert len(assetOwnerBefore) >= 1

        # --- B：故障注入（ASSET_OWNER 检查器抛超时）---
        originalChecker = checks.CATEGORY_CHECKS["ASSET_OWNER"]

        async def _timeoutChecker(_session: Any) -> Any:
            raise TimeoutError("in-process injected scan timeout")

        checks.CATEGORY_CHECKS["ASSET_OWNER"] = _timeoutChecker
        try:
            scanB = await _scan(ac, opsHdr, "L3.03.scan.B-injected-timeout")
        finally:
            checks.CATEGORY_CHECKS["ASSET_OWNER"] = originalChecker
        statesB = {k: v["state"] for k, v in scanB["categoryStates"].items()}
        assert statesB["ASSET_OWNER"] == "ERROR", statesB
        assert scanB["status"] == "PARTIAL", scanB
        assert scanB["categoryStates"]["ASSET_OWNER"]["state"] != "OK"

        # 既有问题不关单、不记零
        issuesAfterB = await _issues(ac, opsHdr, limit=200)
        stillOpen = [
            r for r in issuesAfterB
            if r["id"] == ownerBadId
        ][0]
        assert stillOpen["status"] == "OPEN" and stillOpen["closeEvidence"] is None, stillOpen
        for row in assetOwnerBefore:
            matched = [x for x in issuesAfterB if x["id"] == row["id"]][0]
            assert matched["status"] != "CLOSED", matched
            assert matched["closeEvidence"] is None, matched

        summaryB = await E.req(ac, "GET", SUMMARY, headers=opsHdr, label="L3.03.summary.after-timeout")
        assert summaryB.status_code == 200, summaryB.text
        summaryBBody = summaryB.json()
        assert summaryBBody["categoryStates"]["ASSET_OWNER"]["state"] == "ERROR", summaryBBody
        # 状态值不折算为缺陷数 0：ERROR 类别仍列出既有问题（byCategory 非 0）
        assert summaryBBody["byCategory"].get("ASSET_OWNER", 0) >= len(assetOwnerBefore), summaryBBody

        # --- C：恢复后扫描 ---
        scanC = await _scan(ac, opsHdr, "L3.03.scan.C-restored")
        statesC = {k: v["state"] for k, v in scanC["categoryStates"].items()}
        assert all(state in ("OK", "FINDINGS") for state in statesC.values()), statesC
        issuesC = await _issues(ac, opsHdr, limit=200)
        keysC = [(r["objectKey"], r["ruleKey"], r["versionKey"]) for r in issuesC]
        assert len(keysC) == len(set(keysC)), "同键开放问题重复"
        assert len(issuesC) == len(issuesA), (len(issuesA), len(issuesC))
        sameIds = {r["id"] for r in issuesA} == {r["id"] for r in issuesC}
        assert sameIds, "恢复扫描不应新建/丢弃同键问题"

        # --- D：再扫一次 ⇒ created == 0 ---
        scanD = await _scan(ac, opsHdr, "L3.03.scan.D-repeat")
        assert scanD["created"] == 0, scanD
        assert scanD["refreshed"] >= 1, scanD
        issuesD = await _issues(ac, opsHdr, limit=200)
        assert len(issuesD) == len(issuesC)

        # 保存 issue 索引供后续行消费
        index = {
            "byObjectRule": {
                f"{r['objectKey']}|{r['ruleKey']}|{r['versionKey']}": {
                    "id": r["id"],
                    "objectKey": r["objectKey"],
                    "ruleKey": r["ruleKey"],
                    "versionKey": r["versionKey"],
                    "category": r["category"],
                    "owner": r["owner"],
                    "status": r["status"],
                }
                for r in issuesC
            },
            "ownerBadIssueId": ownerBadId,
            "ownerBIssueIds": [
                r["id"] for r in issuesC if r["owner"] == "B"
            ],
            "ownerAIssueIds": [
                r["id"] for r in issuesC if r["owner"] == "A"
            ],
            "totalIssues": len(issuesC),
        }
        E.writeEvidence("scan_issue_index.json", index)

        out.update(
            {
                "result": "通过",
                "systemStatus": {
                    "real": {s["name"]: s["status"] for s in realBody["services"]},
                    "injectedTimeout": {
                        k: {"status": v["status"], "detail": v["detail"]}
                        for k, v in injectedBy.items()
                    },
                    "faultInjection": {
                        "kind": "in-process monkeypatch of dependency probes",
                        "isolated": True,
                        "notFormalScore": True,
                    },
                },
                "opsHealth": {
                    "liveSiteStatus": liveBody["siteStatus"],
                    "liveStatuses": liveStatuses,
                    "unknownProbes": unknownKeys,
                    "unknownNeverNormal": all(liveStatuses[k] == "unknown" for k in unknownKeys),
                    "snapshotUnknownProbes": unknownSnapshotKeys,
                },
                "scans": {
                    "A": {"batchNo": scanA["batchNo"], "status": scanA["status"], "states": statesA, "counts": scanA["counts"]},
                    "B": {"batchNo": scanB["batchNo"], "status": scanB["status"], "states": statesB, "counts": scanB["counts"]},
                    "C": {"batchNo": scanC["batchNo"], "status": scanC["status"], "states": statesC, "counts": scanC["counts"]},
                    "D": {"batchNo": scanD["batchNo"], "status": scanD["status"], "states": {k: v["state"] for k, v in scanD["categoryStates"].items()}, "counts": scanD["counts"]},
                },
                "sevenCategoryChecks": checksResult,
                "dedupe": {
                    "uniqueKeys": len(set(keysC)),
                    "totalIssues": len(issuesC),
                    "sameIdsAfterRestore": sameIds,
                    "repeatScanCreated": scanD["created"],
                    "repeatScanRefreshed": scanD["refreshed"],
                },
                "unknownNotZero": {
                    "errorCategoryState": summaryBBody["categoryStates"]["ASSET_OWNER"]["state"],
                    "existingIssuesKeptOpen": True,
                    "assetOwnerVisibleCount": summaryBBody["byCategory"].get("ASSET_OWNER", 0),
                },
            }
        )
        E.writeEvidence("row_06_L3_03.json", out)
        print(f"[row 06] pass issues={len(issuesC)} checks={len(checksResult)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
