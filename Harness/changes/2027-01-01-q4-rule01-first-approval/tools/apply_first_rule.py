"""首批业务规则批准 —— 走真实服务链路：建草稿 → 四眼审批 → 发布（admin 授权）。

用法（从 ``backend/`` 目录）::

    .venv/bin/python ../Harness/changes/2027-01-01-q4-rule01-first-approval/tools/apply_first_rule.py \
        --db-url "$DATABASE_URL" [--effective-from 2027-01-01 --effective-to 2028-01-01]

口径（2027-01-01 用户裁定 / D-04）：
- 首批业务规则 = 采购订单行判定决策表（``PROCUREMENT_RULE_TEMPLATE``，
  code ``PROCUREMENT_LINE_JUDGEMENT``，domain ``procurement``）—— 与 Q2～Q5 裁定一致；
- 四眼：``created_by="admin"`` ≠ ``approved_by="sunql"``（业务负责人 孙启琳）；
- D-12：审批人（sunql）≠ 发布人（``platuser`` 平台管理员）；
- 生效区间 UTC 左闭右开：``effective_from=2027-01-01``、``effective_to=2028-01-01``；
- 幂等：已 PUBLISHED ⇒ 直接报告不重复写；已有 DRAFT/APPROVED ⇒ 沿用到发布。

⚠️ 不直接拼 SQL 写表：全部走 ``business_rule_service``（校验 / 摘要 / 审计 outbox 同链路）。
⚠️ 不打印任何口令/连接串（连接串只做脱敏摘要）。
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import sys
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.domain.business_rule_models import BusinessRuleSet
from app.services.business_rule.procurement_rules import (
    PROCUREMENT_RULE_CODE,
    PROCUREMENT_RULE_TEMPLATE,
)
from app.services.business_rule.rule_catalog_service import business_rule_service
from app.services.business_rule.rule_review import rule_candidate_review_service

DEFAULT_CREATE_ACTOR = "admin"
DEFAULT_APPROVE_ACTOR = "sunql"
DEFAULT_PUBLISH_ACTOR = "platuser"


def _masked(url: str) -> str:
    """脱敏显示（去掉口令部分）。"""
    if "@" in url and "://" in url:
        head, _, tail = url.partition("://")
        creds, _, host = tail.partition("@")
        user = creds.split(":", 1)[0]
        return f"{head}://{user}:***@{host}"
    return "<url>"


async def _latestRow(session: AsyncSession, code: str) -> BusinessRuleSet | None:
    rows = (
        await session.execute(
            select(BusinessRuleSet)
            .where(BusinessRuleSet.code == code)
            .order_by(BusinessRuleSet.version.desc())
        )
    ).scalars().all()
    return rows[0] if rows else None


async def apply(
    dbUrl: str,
    *,
    createActor: str = DEFAULT_CREATE_ACTOR,
    approveActor: str = DEFAULT_APPROVE_ACTOR,
    publishActor: str = DEFAULT_PUBLISH_ACTOR,
    effectiveFrom: date,
    effectiveTo: date,
) -> int:
    engine = create_async_engine(dbUrl)
    factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    code = PROCUREMENT_RULE_CODE
    try:
        async with factory() as session:
            existing = await _latestRow(session, code)
            if existing is not None and existing.status == "PUBLISHED":
                print(
                    f"已存在 PUBLISHED 版本：{code} v{existing.version} "
                    f"approved_by={existing.approved_by} "
                    f"published_by={existing.published_by} "
                    f"effective={existing.effective_from}..{existing.effective_to}"
                )
                return 0

            definition = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
            if existing is None:
                row = await business_rule_service.createDraft(
                    session, definition=definition, actor=createActor
                )
                print(f"createDraft → {row.code} v{row.version} status={row.status} created_by={row.created_by}")
            else:
                row = existing
                print(f"复用既有 {row.status} 草稿：{code} v{row.version} created_by={row.created_by}")

            if row.status == "DRAFT":
                row = await business_rule_service.approve(
                    session, code=code, actor=approveActor
                )
                print(f"approve → status={row.status} approved_by={row.approved_by}")

            row = await business_rule_service.publish(
                session,
                code=code,
                actor=publishActor,
                effectiveFrom=effectiveFrom,
                effectiveTo=effectiveTo,
            )
            print(
                f"publish → status={row.status} v{row.version} "
                f"published_by={row.published_by} "
                f"effective={row.effective_from}..{row.effective_to} digest={row.digest[:12]}…"
            )

        async with factory() as session:
            approved = await rule_candidate_review_service.listApproved(session)
            print(f"GET /business-rules/approved → {len(approved)} 条")
            for item in approved:
                print(
                    "  -",
                    item["code"],
                    f"v{item['version']}",
                    f"approvedBy={item['approvedBy']}",
                    f"publishedBy={item['publishedBy']}",
                    f"effectiveFrom={item['effectiveFrom']}",
                    f"effectiveTo={item['effectiveTo']}",
                )
        return 0
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="首批业务规则批准（草稿→审批→发布）")
    parser.add_argument("--db-url", required=True, help="目标库连接串（勿在输出打印）")
    parser.add_argument("--effective-from", default="2027-01-01")
    parser.add_argument("--effective-to", default="2028-01-01")
    parser.add_argument("--create-actor", default=DEFAULT_CREATE_ACTOR)
    parser.add_argument("--approve-actor", default=DEFAULT_APPROVE_ACTOR)
    parser.add_argument("--publish-actor", default=DEFAULT_PUBLISH_ACTOR)
    args = parser.parse_args(argv)
    print(f"目标库：{_masked(args.db_url)}")
    fromDate = date.fromisoformat(args.effective_from)
    toDate = date.fromisoformat(args.effective_to)
    if not (fromDate < toDate):
        print("effective_from 必须早于 effective_to（左闭右开）", file=sys.stderr)
        return 2
    return asyncio.run(
        apply(
            args.db_url,
            createActor=args.create_actor,
            approveActor=args.approve_actor,
            publishActor=args.publish_actor,
            effectiveFrom=fromDate,
            effectiveTo=toDate,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
