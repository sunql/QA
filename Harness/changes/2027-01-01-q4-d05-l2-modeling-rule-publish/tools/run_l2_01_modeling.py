"""D05 · L2.01 实测：真实建模 v4（失败可重试 + admin 可跟踪 + 普通用户 403）。

用法（从 backend/ 目录）::

    .venv/bin/python ../Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/tools/run_l2_01_modeling.py

- 隔离库：5434 / qa_metadata_test_q4d05（5433 只读克隆）；
- 身份：admin（建模管理员）/ demo_procurement（普通用户，DB role=user）；
- 记录：evidence/l2_01_modeling.json + logs/requests.jsonl。
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q4d05_env as E

SOURCE_ID = 1
TABLES = [
    "DWD_ARRIVAL_NOTICE",
    "DWD_ARRIVAL_NOTICE_LINE",
    "DWD_BOM",
    "DWD_BOM_DETAIL",
    "DWD_GOODS_RECEIPT",
    "DIM_SUPPLIER",
    "DIM_IMATERIAL",
    "DIM_FACILITY",
]
FAIL_MODEL_ID = 3  # Qwen3.8-27B-4bit（endpoint host.docker.internal 从宿主机不可达）
REAL_MODEL_ID = 9  # MiniMax-M3（已启用 + endpoint 可达）


async def main() -> int:
    out: dict = {"sourceId": SOURCE_ID, "tables": TABLES}
    async with E.apiClient() as ac:
        # ---- 起点读数 ----
        runsBefore = (await E.req(ac, "GET", "/api/v1/ontology-modeling/runs",
                                  identity="admin", label="pre.list-runs")).json()
        out["pre"] = {
            "runsCount": len(runsBefore),
            "latestRunId": runsBefore[0]["id"] if runsBefore else None,
        }

        # ---- L2.01 第2行：普通用户重试同一请求（403，不返回候选/来源）----
        body = {"sourceId": SOURCE_ID, "tableNames": TABLES, "modelId": REAL_MODEL_ID}
        ordPost = await E.req(ac, "POST", "/api/v1/ontology-modeling/runs",
                              identity="ordinary", label="L2.01-2.ordinary-post-run", json=body)
        ordRuns = await E.req(ac, "GET", "/api/v1/ontology-modeling/runs",
                              identity="ordinary", label="L2.01-2.ordinary-list-runs")
        ordCands = await E.req(ac, "GET", "/api/v1/ontology-modeling/candidates",
                               identity="ordinary", label="L2.01-2.ordinary-list-candidates")
        ordCand = await E.req(ac, "GET", "/api/v1/ontology-modeling/candidates/1",
                              identity="ordinary", label="L2.01-2.ordinary-get-candidate")
        ordRunId = await E.req(ac, "GET", f"/api/v1/ontology-modeling/runs/{runsBefore[0]['id']}",
                               identity="ordinary", label="L2.01-2.ordinary-get-run")
        runsAfterOrd = (await E.req(ac, "GET", "/api/v1/ontology-modeling/runs",
                                    identity="admin", label="L2.01-2.post-ordinary-count")).json()
        ordText = ordPost.text
        leaks = [k for k in ("candidate", "sourceRefs", "sourceIds", "tableName") if k in ordText]
        out["L2_01_row2"] = {
            "postRun": {"status": ordPost.status_code, "body": ordPost.json(),
                        "leaks": leaks},
            "listRuns": {"status": ordRuns.status_code, "body": ordRuns.json()},
            "listCandidates": {"status": ordCands.status_code, "body": ordCands.json()},
            "getCandidate": {"status": ordCand.status_code, "body": ordCand.json()},
            "getRun": {"status": ordRunId.status_code, "body": ordRunId.json()},
            "runsCountUnchanged": len(runsAfterOrd) == len(runsBefore),
        }
        assert ordPost.status_code == 403
        assert ordRuns.status_code == 403
        assert not leaks, leaks

        # ---- L2.01 第1行：失败可重试（先不可达模型 ⇒ FAILED，再用可达模型重试 ⇒ SUCCEEDED）----
        failBody = {"sourceId": SOURCE_ID, "tableNames": TABLES, "modelId": FAIL_MODEL_ID}
        failed = await E.req(ac, "POST", "/api/v1/ontology-modeling/runs",
                             identity="admin", label="L2.01-1.admin-run-unavailable-model",
                             json=failBody)
        failedJson = failed.json()
        out["L2_01_row1"] = {
            "firstAttemptUnavailableModel": {
                "status": failed.status_code, "run": failedJson,
            },
        }
        if failed.status_code == 201 and failedJson.get("status") == "FAILED":
            failRunId = failedJson["id"]
            failedRead = await E.req(ac, "GET", f"/api/v1/ontology-modeling/runs/{failRunId}",
                                     identity="admin", label="L2.01-1.admin-get-failed-run")
            out["L2_01_row1"]["firstAttemptUnavailableModel"]["reread"] = failedRead.json()

        # 重试（同 scope + 可达模型）
        retry = await E.req(ac, "POST", "/api/v1/ontology-modeling/runs",
                            identity="admin", label="L2.01-1.admin-retry-real-model",
                            json=body, timeout=600.0)
        retryJson = retry.json()
        out["L2_01_row1"]["retry"] = {"status": retry.status_code, "run": retryJson}
        if retry.status_code != 201:
            E.writeEvidence("l2_01_modeling.json", out)
            print("RETRY FAILED", retry.status_code, retry.text[:500])
            return 1
        runId = retryJson["id"]
        scopeKey = retryJson["scopeKey"]
        # 管理员可跟踪
        runRead = await E.req(ac, "GET", f"/api/v1/ontology-modeling/runs/{runId}",
                              identity="admin", label="L2.01-1.admin-get-run")
        candList = await E.req(ac, "GET", "/api/v1/ontology-modeling/candidates",
                               identity="admin", label="L2.01-1.admin-list-candidates",
                               params={"scopeKey": scopeKey, "limit": 200})
        cands = candList.json()
        out["L2_01_row1"]["runRead"] = {"status": runRead.status_code, "run": runRead.json()}
        out["L2_01_row1"]["candidatesCount"] = len(cands) if isinstance(cands, list) else cands
        out["L2_01_row1"]["candidatesSummary"] = [
            {
                "id": c.get("id"),
                "candidateType": c.get("candidateType"),
                "targetKey": c.get("targetKey"),
                "status": c.get("status"),
                "sourceRefs": c.get("sourceRefs"),
                "confidence": c.get("confidence"),
                "payloadKeys": sorted((c.get("payload") or {}).keys()),
                "payload": c.get("payload") if c.get("candidateType") == "RULE" else None,
            }
            for c in (cands if isinstance(cands, list) else [])
        ]
        # 逐条读回第一条 + RULE 候选
        if isinstance(cands, list) and cands:
            first = await E.req(ac, "GET", f"/api/v1/ontology-modeling/candidates/{cands[0]['id']}",
                                identity="admin", label="L2.01-1.admin-get-first-candidate")
            out["L2_01_row1"]["firstCandidateDetail"] = {
                "status": first.status_code, "body": first.json(),
            }
        E.writeEvidence("l2_01_modeling.json", out)
        print(json.dumps({
            "row2": {k: out["L2_01_row2"][k]["status"]
                     for k in ("postRun", "listRuns", "listCandidates", "getCandidate")},
            "failRun": out["L2_01_row1"]["firstAttemptUnavailableModel"]["run"].get("status"),
            "retryRun": {k: retryJson.get(k) for k in (
                "id", "status", "scopeKey", "modelVersion", "promptVersion",
                "promptTokens", "completionTokens", "cost", "elapsedMs", "errorDetail")},
            "candidates": [
                (c.get("id"), c.get("candidateType"), c.get("targetKey"))
                for c in (cands if isinstance(cands, list) else [])
            ],
        }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
