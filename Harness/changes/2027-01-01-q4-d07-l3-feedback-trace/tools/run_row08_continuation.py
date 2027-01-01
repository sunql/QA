"""Q4-D07 · 第 8 行续：D-Q4D07-02 最小修复后的整改前后差异复验 + 留档。

前置：run_rows_07_08.py 已完成 v1/v2 建草稿→四眼审批→发布（失败点仅 diff 端点 500）。
本脚本只做只读验证 + 无权零写入复验，并汇总第 8 行证据。
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

RULES = "/api/v1/business-rules"
NEW_RULE = "D07_FEEDBACK_FIX_RULE"


async def main() -> int:
    from sqlalchemy import select

    from app.domain.business_rule_models import BusinessRuleSet

    async with E.apiClient() as ac, E.dbSession() as session:
        tokens = {
            u: await E.signToken(session, u) for u in ("d07-ops", "d07-user-a", "d07-maint-rule")
        }
        ops = E.bearer(tokens["d07-ops"])
        userA = E.bearer(tokens["d07-user-a"])

        ruleRows = (
            await session.execute(
                select(BusinessRuleSet)
                .where(BusinessRuleSet.code == NEW_RULE)
                .order_by(BusinessRuleSet.version)
            )
        ).scalars().all()
        assert [int(r.version) for r in ruleRows] == [1, 2], [r.version for r in ruleRows]
        persisted = {
            int(r.version): {
                "status": r.status,
                "createdBy": r.created_by,
                "approvedBy": r.approved_by,
                "approvedAt": r.approved_at.isoformat() if r.approved_at else None,
                "publishedBy": r.published_by,
                "publishedAt": r.published_at.isoformat() if r.published_at else None,
                "digest": r.digest,
                "effectiveFrom": r.effective_from.isoformat() if r.effective_from else None,
                "effectiveTo": r.effective_to.isoformat() if r.effective_to else None,
            }
            for r in ruleRows
        }
        assert persisted[1]["approvedBy"] == "d07-maint-rule"
        assert persisted[1]["publishedBy"] == "d07-ops"
        assert persisted[2]["approvedBy"] == "d07-maint-rule"
        assert persisted[2]["publishedBy"] == "d07-ops"
        assert persisted[1]["approvedAt"] and persisted[1]["publishedAt"]
        assert persisted[2]["approvedAt"] and persisted[2]["publishedAt"]

        diff = await E.req(
            ac,
            "GET",
            f"{RULES}/{NEW_RULE}/diff",
            headers=ops,
            label="L3.04.rule.diff.after-fix",
            params={"from_version": 1, "to_version": 2},
        )
        assert diff.status_code == 200, diff.text
        diffBody = diff.json()
        assert diffBody["fromVersion"] == 1 and diffBody["toVersion"] == 2
        assert diffBody["table"], diffBody

        # 无权零写入复验（403 且版本集合不变）
        denied = {}
        denied["create"] = (
            await E.req(
                ac,
                "POST",
                RULES,
                headers=userA,
                label="L3.04.rule.create.non-admin.recheck",
                json={"definition": {"code": "D07_NON_ADMIN_TRY", "name": "x", "domain": "PROCUREMENT", "rows": []}},
            )
        ).status_code
        denied["update"] = (
            await E.req(
                ac,
                "PUT",
                f"{RULES}/{NEW_RULE}",
                headers=userA,
                label="L3.04.rule.update.non-admin.recheck",
                json={"definition": {"code": NEW_RULE}},
            )
        ).status_code
        denied["approve"] = (
            await E.req(ac, "POST", f"{RULES}/{NEW_RULE}/approve", headers=userA, label="L3.04.rule.approve.non-admin.recheck")
        ).status_code
        denied["publish"] = (
            await E.req(
                ac,
                "POST",
                f"{RULES}/{NEW_RULE}/publish",
                headers=userA,
                label="L3.04.rule.publish.non-admin.recheck",
                json={"effective_from": "2029-01-01", "effective_to": "2030-01-01"},
            )
        ).status_code
        assert all(code == 403 for code in denied.values()), denied
        ruleCount = len(
            (
                await session.execute(
                    select(BusinessRuleSet).where(BusinessRuleSet.code == NEW_RULE)
                )
            ).scalars().all()
        )
        assert ruleCount == 2, ruleCount

        payload = {
            "row": 8,
            "l3Id": "L3.04",
            "result": "通过",
            "defectResolved": {
                "defect": "D-Q4D07-02",
                "summary": "规则版本对比端点关键字参数名不匹配（to_version → toVersion）已最小修复并复验 200",
                "file": "backend/app/api/v1/business_rules.py",
                "before": "TypeError: BusinessRuleService.versionDiff() got an unexpected keyword argument 'to_version'",
                "after": "200 + 结构差异",
            },
            "ruleCode": NEW_RULE,
            "revision": persisted,
            "fourEyes": {"creator": "d07-ops", "approver": "d07-maint-rule", "publisher": "d07-ops"},
            "beforeAfterDiff": diffBody,
            "unauthorizedZeroWriteRecheck": denied,
            "ruleRowsAfter": ruleCount,
        }
        E.writeEvidence("row_08_L3_04.json", payload)
        print("[row 08] pass (after fix) diff keys=", sorted(diffBody["table"].keys()))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
