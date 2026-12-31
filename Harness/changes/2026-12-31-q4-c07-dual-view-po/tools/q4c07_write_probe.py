#!/usr/bin/env python3
"""Q4-C07 · 双视角写面核验（白名单保存读回 / 越权拒绝 / 锁版冲突 / 回滚）。

范围
----
只在**本包隔离克隆库**（5434/qa_metadata_test_q4c07）内发生，且只碰一个字段
（SUPPLIER 工作台里 ``DWD_AP_INVOICE_DTL.SUPPLIER_NAME``，propertyId=3702）。
四项：
1. 白名单业务字段保存并读回（admin）；
2. 业务/技术越权写入被拒（非 admin）；
3. 锁版冲突（stale expectedRevision ⇒ 409 REVISION_CONFLICT）；
4. 回滚：把业务名还原为原值并复核。

另记录：服务端是否强制「业务白名单」（传技术键 sourceColumn 是否被拒）。
口令只从环境变量读；产物不含口令/令牌。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

PASSWORD = os.environ.get("Q4C07_PASSWORD")
CODE = "SUPPLIER"
PROPERTY_ID = 3702
ORIGINAL_BUSINESS_NAME = "供应商名称"


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.token: str | None = None
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(
        self, method: str, path: str, payload: Any = None, *, withAuth: bool = True
    ) -> tuple[int, Any]:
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
                return resp.status, (json.loads(body) if body else None)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8")
            try:
                return exc.code, (json.loads(body) if body else None)
            except json.JSONDecodeError:
                return exc.code, body[:400]
        except Exception as exc:  # pragma: no cover
            return 0, {"transportError": f"{type(exc).__name__}: {exc}"}


def login(base: str, username: str) -> Client:
    client = Client(base)
    status, body = client.call(
        "POST",
        "/api/v1/auth/login",
        {"username": username, "password": PASSWORD},
        withAuth=False,
    )
    if status == 200 and isinstance(body, dict):
        client.token = body["accessToken"]
    return client


def findField(workbench: dict[str, Any], propertyId: int) -> dict[str, Any] | None:
    for f in workbench.get("fields", []) or []:
        if f.get("id") == propertyId:
            return f
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--base", default=os.environ.get("Q4C07_BASE", "http://127.0.0.1:8017"))
    args = parser.parse_args()
    if not PASSWORD:
        print("缺少 Q4C07_PASSWORD", file=sys.stderr)
        return 2

    result: dict[str, Any] = {"propertyId": PROPERTY_ID, "code": CODE, "steps": []}

    admin = login(args.base, "q4c07_admin")
    biz = login(args.base, "q4c07_user_biz")
    tech = login(args.base, "q4c07_user_tech")
    noauth = login(args.base, "q4c07_noauth")

    wbStatus, wb = admin.call("GET", f"/api/v1/object-workbench/{CODE}")
    field = findField(wb or {}, PROPERTY_ID) if isinstance(wb, dict) else None
    result["workbenchGetStatus"] = wbStatus
    result["capabilities"] = (wb or {}).get("capabilities")
    result["originalField"] = field
    if not field:
        print("找不到目标字段，终止")
        return 3
    originalRevision = field["revision"]

    def step(name: str, client: Client, payload: dict[str, Any], note: str) -> None:
        status, body = client.call(
            "PUT", f"/api/v1/object-workbench/{CODE}/fields/{PROPERTY_ID}", payload
        )
        result["steps"].append(
            {
                "step": name,
                "identity": "admin" if client is admin else (
                    "user_biz" if client is biz else ("user_tech" if client is tech else "noauth")
                ),
                "request": payload,
                "status": status,
                "response": body if status >= 400 else {
                    "revision": (body or {}).get("revision"),
                    "field.businessName": ((body or {}).get("field") or {}).get("businessName"),
                    "field.sourceColumn": ((body or {}).get("field") or {}).get("sourceColumn"),
                },
                "note": note,
            }
        )

    # 1) 白名单业务字段保存（admin，技术视角：payload 只含业务键）
    newName = f"{ORIGINAL_BUSINESS_NAME}-Q4C07"
    step(
        "S1-whitelist-save-admin",
        admin,
        {
            "expectedRevision": originalRevision,
            "businessName": newName,
            "description": field.get("description"),
            "unit": field.get("unit"),
            "allowedValues": field.get("allowedValues"),
        },
        "白名单业务字段保存（businessName/description/unit/allowedValues）",
    )
    # 1b) 读回
    _, wb2 = admin.call("GET", f"/api/v1/object-workbench/{CODE}")
    f2 = findField(wb2 or {}, PROPERTY_ID) if isinstance(wb2, dict) else None
    result["readBack"] = {
        "businessName": (f2 or {}).get("businessName"),
        "sourceColumn": (f2 or {}).get("sourceColumn"),
        "revision": (f2 or {}).get("revision"),
        "matchesExpected": (f2 or {}).get("businessName") == newName,
    }
    currentRevision = (f2 or {}).get("revision") or originalRevision

    # 1c) 服务端是否强制业务白名单：同值带技术键 sourceColumn（不改值，仅证明可被接受）
    step(
        "S2-technical-key-accepted-check",
        admin,
        {
            "expectedRevision": currentRevision,
            "businessName": newName,
            "sourceColumn": field.get("sourceColumn"),
            "dataType": field.get("dataType"),
        },
        "同值技术键（sourceColumn/dataType）随白名单一起提交：观察服务端是否强制业务白名单",
    )
    _, wb3 = admin.call("GET", f"/api/v1/object-workbench/{CODE}")
    f3 = findField(wb3 or {}, PROPERTY_ID) if isinstance(wb3, dict) else None
    currentRevision = (f3 or {}).get("revision") or currentRevision

    # 2) 越权写入被拒（非 admin：仅业务 / 仅技术 / 无权）
    for label, client in (("user_biz", biz), ("user_tech", tech), ("noauth", noauth)):
        step(
            f"S3-overwrite-denied-{label}",
            client,
            {
                "expectedRevision": currentRevision,
                "businessName": f"{newName}-X",
                "sourceColumn": field.get("sourceColumn"),
            },
            "非 admin 越权写（业务字段+技术字段同时提交）",
        )

    # 3) 锁版冲突（admin，stale expectedRevision）
    step(
        "S4-revision-conflict-admin",
        admin,
        {"expectedRevision": originalRevision, "businessName": f"{newName}-Y"},
        "stale expectedRevision ⇒ 期望 409 REVISION_CONFLICT",
    )

    # 4) 回滚：还原业务名
    step(
        "S5-rollback-admin",
        admin,
        {
            "expectedRevision": currentRevision,
            "businessName": ORIGINAL_BUSINESS_NAME,
            "description": field.get("description"),
            "unit": field.get("unit"),
            "allowedValues": field.get("allowedValues"),
        },
        "回滚：业务名还原为原值",
    )
    _, wb4 = admin.call("GET", f"/api/v1/object-workbench/{CODE}")
    f4 = findField(wb4 or {}, PROPERTY_ID) if isinstance(wb4, dict) else None
    result["afterRollback"] = {
        "businessName": (f4 or {}).get("businessName"),
        "sourceColumn": (f4 or {}).get("sourceColumn"),
        "restored": (f4 or {}).get("businessName") == ORIGINAL_BUSINESS_NAME,
    }

    # 各身份的 editable 统计（同一资产）
    for label, client in (("admin", admin), ("user_biz", biz), ("user_tech", tech), ("noauth", noauth)):
        s, w = client.call("GET", f"/api/v1/object-workbench/{CODE}")
        if s != 200 or not isinstance(w, dict):
            result.setdefault("perIdentityWorkbench", {})[label] = {"status": s}
            continue
        fields = w.get("fields") or []
        result.setdefault("perIdentityWorkbench", {})[label] = {
            "status": s,
            "fieldCount": len(fields),
            "editableCount": sum(1 for f in fields if f.get("editable")),
            "businessNamedCount": sum(1 for f in fields if f.get("businessName")),
            "capabilities": w.get("capabilities"),
            "revision": w.get("revision"),
        }

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps(
        {k: v for k, v in result.items() if k in {"readBack", "afterRollback", "capabilities"}},
        ensure_ascii=False,
        indent=2,
    ))
    for s in result["steps"]:
        print(s["step"], s["identity"], s["status"], json.dumps(s["response"], ensure_ascii=False)[:160])
    return 0


if __name__ == "__main__":
    sys.exit(main())
