"""Q4-D07 · 第 8 行补强：v3 结构修订 → 审批/发布 → 版本差异含真实 changedRows。"""

from __future__ import annotations

import asyncio
import copy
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
        tokens = {u: await E.signToken(session, u) for u in ("d07-ops", "d07-maint-rule", "d07-user-a")}
        ops = E.bearer(tokens["d07-ops"])
        maint = E.bearer(tokens["d07-maint-rule"])
        userA = E.bearer(tokens["d07-user-a"])

        v2 = (
            await session.execute(
                select(BusinessRuleSet).where(
                    BusinessRuleSet.code == NEW_RULE, BusinessRuleSet.version == 2
                )
            )
        ).scalars().first()
        assert v2 is not None
        definition3 = copy.deepcopy(dict(v2.definition))
        definition3["name"] = "D07 反馈整改规则 v3（结构修订）"
        definition3["description"] = "D07 隔离整改演练：v3 修订 overdue 行的解释文案（结构差异可查）。"
        changed = False
        for row in definition3.get("rows", []):
            if row.get("rowId") == "overdue":
                row["explanation"] = "（整改后）承诺日早于当天、未关闭且未交量 > 0 ⇒ 逾期（口径不变，文案修订）"
                changed = True
        assert changed, "未找到 overdue 行"

        deniedCreate = await E.req(
            ac, "POST", RULES, headers=userA, label="L3.04.rule.v3.non-admin", json={"definition": definition3}
        )
        assert deniedCreate.status_code == 403, deniedCreate.text

        created = await E.req(ac, "POST", RULES, headers=ops, label="L3.04.rule.create.v3", json={"definition": definition3})
        assert created.status_code == 201, created.text
        assert created.json()["version"] == 3
        approved = await E.req(ac, "POST", f"{RULES}/{NEW_RULE}/approve", headers=maint, label="L3.04.rule.approve.v3")
        assert approved.status_code == 200, approved.text
        published = await E.req(
            ac,
            "POST",
            f"{RULES}/{NEW_RULE}/publish",
            headers=ops,
            label="L3.04.rule.publish.v3",
            json={"effective_from": "2029-01-01", "effective_to": "2030-01-01"},
        )
        assert published.status_code == 200, published.text
        p3 = published.json()
        assert p3["version"] == 3 and p3["approvedBy"] == "d07-maint-rule" and p3["publishedBy"] == "d07-ops"

        diff23 = await E.req(
            ac,
            "GET",
            f"{RULES}/{NEW_RULE}/diff",
            headers=ops,
            label="L3.04.rule.diff.2-3",
            params={"from_version": 2, "to_version": 3},
        )
        assert diff23.status_code == 200, diff23.text
        diffBody = diff23.json()
        assert diffBody["table"]["changedRows"], diffBody
        assert "overdue" in diffBody["table"]["changedRows"], diffBody

        rows = (
            await session.execute(
                select(BusinessRuleSet)
                .where(BusinessRuleSet.code == NEW_RULE)
                .order_by(BusinessRuleSet.version)
            )
        ).scalars().all()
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
            for r in rows
        }
        assert [int(r.version) for r in rows] == [1, 2, 3]

        row8Path = E.EVIDENCE / "row_08_L3_04.json"
        row8 = json.loads(row8Path.read_text(encoding="utf-8"))
        row8["revision"] = persisted
        row8["structuralDiff"] = diffBody
        row8["note"] = "v1→v2 文案修订（结构不变）；v2→v3 结构修订（changedRows 含 overdue），整改前后差异可查"
        row8Path.write_text(json.dumps(row8, ensure_ascii=False, indent=2), encoding="utf-8")
        E.writeEvidence("rule_diff_v2_v3.json", diffBody)
        print("[row 08 strengthen] pass changedRows=", diffBody["table"]["changedRows"])
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
