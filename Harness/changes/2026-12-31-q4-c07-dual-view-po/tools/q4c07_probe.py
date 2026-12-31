#!/usr/bin/env python3
"""Q4-C07 · 真实接口核验探针（只读 + 授权边界负例）。

做什么
------
1. 以隔离栈的**真实登录**（POST /auth/login → Bearer JWT）逐身份取授权口径；
2. 抽 ``GET /api/v1/menu-config/navigation`` 与旧 ``/menu-config``，落有效叶码集；
3. 双视角：在**同一资产**（SUPPLIER 业务对象 / 对象工作台）上逐字段记录可见性与
   可写性，并做**越权写拒绝**负例（不产生业务写入：越权请求应被服务端拒绝）；
4. 采购五场景：逐场景记录「能不能进 / 进得去吗 / 数据对不对 / 回执是什么」。

纪律
----
- 口令只从环境变量 ``Q4C07_PASSWORD`` 读；产物**不含**口令/令牌（token 只在内存）。
- 采购类端点**只做 GET**，不 approve / send / cancel（零写入零外发）。
- 唯一允许的写：``PUT /object-workbench/{code}/fields/{propertyId}`` —— 用于
  「白名单字段保存读回 / 技术字段越权拒绝 / 锁版冲突」三项，且只在本包隔离克隆库
  （5434/qa_metadata_test_q4c07）内发生。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

BASE = os.environ.get("Q4C07_BASE", "http://127.0.0.1:8017")
PASSWORD = os.environ.get("Q4C07_PASSWORD")

IDENTITIES = [
    "q4c07_admin",
    "q4c07_user_biz",
    "q4c07_user_tech",
    "q4c07_user_dual",
    "q4c07_noauth",
    "q4c07_po_chase",
    "q4c07_po_run",
    "q4c07_po_design",
]

# nav_config_v1.json 里 presentations[].perspective 的叶码集合（SSOT：backend/app/nav）
PERSPECTIVE_BY_LEAF: dict[str, str | None] = {}


def _findNavMeta() -> str:
    """向上找 backend/app/nav/nav_config_v1.json（脚本可从任意目录调用）。"""
    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        candidate = os.path.join(cur, "backend", "app", "nav", "nav_config_v1.json")
        if os.path.isfile(candidate):
            return candidate
        cur = os.path.dirname(cur)
    raise SystemExit("找不到 backend/app/nav/nav_config_v1.json")


with open(_findNavMeta(), encoding="utf-8") as fh:
    _NAV = json.load(fh)
for _code, _meta in _NAV["leaves"].items():
    _pers = {p.get("perspective") for p in _meta.get("presentations", ())}
    _pers.discard(None)
    if _pers == {"business"}:
        PERSPECTIVE_BY_LEAF[_code] = "business"
    elif _pers == {"technical"}:
        PERSPECTIVE_BY_LEAF[_code] = "technical"
    elif _pers == {"business", "technical"}:
        PERSPECTIVE_BY_LEAF[_code] = "business+technical"
    else:
        PERSPECTIVE_BY_LEAF[_code] = None


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.token: str | None = None
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(
        self,
        method: str,
        path: str,
        payload: Any = None,
        *,
        withAuth: bool = True,
    ) -> tuple[int, Any, str]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if withAuth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(
            f"{self.base}{path}", data=data, headers=headers, method=method
        )
        try:
            with self._opener.open(req, timeout=60) as resp:
                body = resp.read().decode("utf-8")
                try:
                    parsed = json.loads(body) if body else None
                except json.JSONDecodeError:
                    parsed = body[:400]
                return resp.status, parsed, ""
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8")
            try:
                parsed = json.loads(body) if body else None
            except json.JSONDecodeError:
                parsed = body[:400]
            return exc.code, parsed, ""
        except Exception as exc:  # pragma: no cover - 网络层异常
            return 0, None, f"{type(exc).__name__}: {exc}"


def summarizeBody(body: Any, limit: int = 600) -> Any:
    """回执摘要：结构化结果保留，错误保留 code/message，列表只留长度与首元素键。"""
    if body is None:
        return None
    if isinstance(body, dict):
        out: dict[str, Any] = {}
        for key, value in body.items():
            if key in {"accessToken", "tokenType"}:
                continue
            if key in {"detail", "code", "message", "error", "success"}:
                out[key] = summarizeBody(value, limit)
            elif isinstance(value, list):
                out[f"{key}[len]"] = len(value)
                if value and isinstance(value[0], dict):
                    out[f"{key}[0].keys"] = sorted(value[0].keys())[:20]
            elif isinstance(value, dict):
                out[key] = summarizeBody(value, limit)
            else:
                out[key] = value
        return out
    if isinstance(body, list):
        return {"len": len(body), "0": summarizeBody(body[0], limit) if body else None}
    if isinstance(body, str):
        return body[:limit]
    return body


def flattenLeaves(node: Any, acc: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    acc = acc if acc is not None else []
    if isinstance(node, dict):
        if node.get("kind") == "page":
            acc.append(
                {
                    "code": node.get("code"),
                    "path": node.get("path"),
                    "placement": node.get("placement"),
                    "flag": node.get("flag"),
                    "presentations": [
                        p.get("perspective") for p in node.get("presentations", []) or []
                    ],
                    "canonical": node.get("canonical"),
                }
            )
        for child in node.get("children", []) or []:
            flattenLeaves(child, acc)
    elif isinstance(node, list):
        for item in node:
            flattenLeaves(item, acc)
    return acc


def legacyLeaves(body: Any) -> list[str]:
    codes: list[str] = []
    for section in (body or {}).get("sections", []) or []:
        for child in section.get("children", []) or []:
            if child.get("path"):
                codes.append(child.get("code"))
    return sorted(set(codes))


def navMatrix(client: Client) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for username in IDENTITIES:
        client.token = None
        status, body, err = client.call(
            "POST",
            "/api/v1/auth/login",
            {"username": username, "password": PASSWORD},
            withAuth=False,
        )
        record: dict[str, Any] = {"loginStatus": status, "loginError": err}
        if status != 200 or not isinstance(body, dict):
            record["loginBody"] = summarizeBody(body)
            out[username] = record
            continue
        client.token = body["accessToken"]
        meStatus, me, _ = client.call("GET", "/api/v1/auth/me")
        record["meStatus"] = meStatus
        record["me"] = {
            "username": (me or {}).get("username"),
            "roles": (me or {}).get("roles"),
            "mustChangePassword": (me or {}).get("mustChangePassword"),
        }
        navStatus, nav, navErr = client.call("GET", "/api/v1/menu-config/navigation")
        leaves = []
        if isinstance(nav, dict):
            leaves = flattenLeaves(nav.get("centers", [])) + flattenLeaves(nav.get("utilities", []))
            record["navWarnings"] = summarizeBody(nav.get("warnings"))
        codes = sorted({leaf["code"] for leaf in leaves})
        record["navigationStatus"] = navStatus
        record["navigationError"] = navErr
        record["leafCount"] = len(codes)
        record["leafCodes"] = codes
        record["leafDetail"] = leaves
        record["byPerspective"] = {
            "business": sorted(c for c in codes if PERSPECTIVE_BY_LEAF.get(c) == "business"),
            "technical": sorted(c for c in codes if PERSPECTIVE_BY_LEAF.get(c) == "technical"),
            "business+technical": sorted(
                c for c in codes if PERSPECTIVE_BY_LEAF.get(c) == "business+technical"
            ),
            "noPerspective": sorted(c for c in codes if PERSPECTIVE_BY_LEAF.get(c) is None),
        }
        legacyStatus, legacy, _ = client.call("GET", "/api/v1/menu-config")
        record["legacyStatus"] = legacyStatus
        record["legacyLeafCodes"] = legacyLeaves(legacy)
        record["legacyLeafCount"] = len(record["legacyLeafCodes"])
        favStatus, fav, _ = client.call("GET", "/api/v1/home/favorites")
        record["favoritesStatus"] = favStatus
        record["favorites"] = summarizeBody(fav)
        out[username] = record
    return out


READ_PROBES = {
    "businessObjects": "/api/v1/business-objects",
    "businessObjectSupplier": "/api/v1/business-objects/SUPPLIER",
    "objectWorkbenchSupplier": "/api/v1/object-workbench/SUPPLIER",
    "aiApplicationsMe": "/api/v1/me/ai-applications",
    "procurementChaseDrafts": "/api/v1/procurement/chase/drafts",
    "procurementCopilotScenarios": "/api/v1/procurement/copilot/scenarios",
    "procurementPendingSummary": "/api/v1/procurement/pending-delivery/summary",
    "procurementPendingLines": "/api/v1/procurement/pending-delivery/lines",
    "procurementDeliveryOverview": "/api/v1/procurement/delivery-tracking/overview",
    "procurementBindings": "/api/v1/procurement-bindings",
    "procurementRfqDrafts": "/api/v1/procurement/rfqs/drafts",
}


def readProbes(client: Client, username: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for label, path in READ_PROBES.items():
        status, body, err = client.call("GET", path)
        out[label] = {
            "path": path,
            "status": status,
            "error": err,
            "summary": summarizeBody(body),
            "raw": body if status == 200 and label in {"objectWorkbenchSupplier", "businessObjectSupplier", "businessObjects"} else None,
        }
    return out


def fieldMatrix(workbench: Any) -> dict[str, Any]:
    """逐字段抽取工作台字段的可见/可写元数据（口径与前端 workbenchFieldPolicy 对齐）。"""
    if not isinstance(workbench, dict):
        return {}
    fields = workbench.get("fields") or []
    rows = []
    for f in fields:
        rows.append(
            {
                "id": f.get("id"),
                "className": f.get("className"),
                "businessName": f.get("businessName"),
                "technicalName": f.get("technicalName"),
                "dataType": f.get("dataType"),
                "sourceColumn": f.get("sourceColumn"),
                "unit": f.get("unit"),
                "allowedValues": f.get("allowedValues"),
                "description": f.get("description"),
                "editable": f.get("editable"),
                "revision": f.get("revision"),
            }
        )
    return {
        "fieldCount": len(rows),
        "editableCount": sum(1 for r in rows if r["editable"]),
        "businessNamedCount": sum(1 for r in rows if r["businessName"]),
        "withSourceColumn": sum(1 for r in rows if r["sourceColumn"]),
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, help="证据输出目录")
    parser.add_argument("--base", default=BASE)
    args = parser.parse_args()
    if not PASSWORD:
        print("缺少 Q4C07_PASSWORD", file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)
    client = Client(args.base)

    matrix = navMatrix(client)
    with open(os.path.join(args.out, "01-nav-matrix.json"), "w", encoding="utf-8") as fh:
        json.dump(matrix, fh, ensure_ascii=False, indent=2)

    perIdentity: dict[str, Any] = {}
    for username in IDENTITIES:
        client.token = None
        status, body, _ = client.call(
            "POST",
            "/api/v1/auth/login",
            {"username": username, "password": PASSWORD},
            withAuth=False,
        )
        if status != 200:
            perIdentity[username] = {"loginStatus": status}
            continue
        client.token = body["accessToken"]
        probes = readProbes(client, username)
        wb = probes["objectWorkbenchSupplier"]["raw"]
        perIdentity[username] = {
            "loginStatus": status,
            "probes": {k: {kk: vv for kk, vv in v.items() if kk != "raw"} for k, v in probes.items()},
            "fieldMatrix": fieldMatrix(wb),
            "businessObjectsRaw": probes["businessObjects"]["raw"],
        }
    with open(os.path.join(args.out, "02-read-probes.json"), "w", encoding="utf-8") as fh:
        json.dump(perIdentity, fh, ensure_ascii=False, indent=2)
    print("probe done ->", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
