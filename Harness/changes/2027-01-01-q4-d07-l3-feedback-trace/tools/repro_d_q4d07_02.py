"""复现缺陷 D-Q4D07-02：GET /api/v1/business-rules/{code}/diff 路由关键字参数名不匹配 → TypeError/500。"""

from __future__ import annotations

import asyncio
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402


async def main() -> int:
    record: dict = {
        "defect": "D-Q4D07-02",
        "title": "规则版本对比端点 GET /api/v1/business-rules/{code}/diff 关键字参数名不匹配（500）",
        "route": "backend/app/api/v1/business_rules.py:265-279",
        "service": "backend/app/services/business_rule/rule_catalog_service.py:618-620",
        "request": "GET /api/v1/business-rules/D07_FEEDBACK_FIX_RULE/diff?from_version=1&to_version=2",
    }
    async with E.apiClient() as ac, E.dbSession() as session:
        token = await E.signToken(session, "d07-ops")
        hdr = E.bearer(token)
        try:
            resp = await E.req(
                ac,
                "GET",
                "/api/v1/business-rules/D07_FEEDBACK_FIX_RULE/diff",
                headers=hdr,
                label="D-Q4D07-02.repro.diff",
                params={"from_version": 1, "to_version": 2},
            )
            record["status"] = resp.status_code
            record["body"] = resp.text[:500]
        except Exception as exc:  # noqa: BLE001 -- 复现记录原始异常
            record["exception"] = type(exc).__name__
            record["message"] = str(exc)
            record["traceback"] = traceback.format_exc()[-1200:]
    (E.EVIDENCE / "defect_d_q4d07_02_diff_500.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: record.get(k) for k in ("defect", "exception", "message", "status")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
