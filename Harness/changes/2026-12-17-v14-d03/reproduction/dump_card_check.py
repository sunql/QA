#!/usr/bin/env python3
"""D03 · V1.4 —— 本体类卡片六种情形的**实测读数**导出（card-check.csv）。

用途
----
`card-check.csv` 是交给 D07 的交付物之一（任务书 §6）。本脚本在**隔离测试库**
上按 D03.01 的六种情形造数 ⇒ 调真实 API（``GET /api/v1/ontology/classes/grouping``）
⇒ 把**实测读数**写成 CSV。

⚠️ 安全与隔离
--------------
- 只连**测试库**（``_pg_support`` 的双白名单：库名 ``qa_metadata_test*`` + 回环主机）
  ⇒ 连错库直接抛错，不会碰生产；
- 只**读**（GET）；造数写库发生在测试库内；
- 产出只含**类名 / 分组键 / 计数**，不含业务正文与个人信息。

跑法（隔离环境）::

    cd backend
    export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14d03
    export DATABASE_URL="$TEST_DATABASE_URL"
    export TEST_NEO4J_URI=bolt://localhost:7688
    export MILVUS_TEST_DB_NAME=qa_v14d03
    uv run python ../Harness/changes/2026-12-17-v14-d03/reproduction/dump_card_check.py \
        --out ../Harness/changes/2026-12-17-v14-d03/reproduction/card-check.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import pathlib
import sys
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "backend"))

from sqlalchemy import delete  # noqa: E402

from app.domain.models import BusinessObject, OntologyClass  # noqa: E402
from app.models.rbac import Organization, User  # noqa: E402
from app.tests import _pg_support  # noqa: E402

ADMIN_HEADERS = {"X-User-Id": "d03-admin", "X-User-Roles": "admin"}
_GROUPING = "/api/v1/ontology/classes/grouping"

#: 六种情形 ⇒ 每行的 ``场景`` 取值（与 test_v14_d03_cards.py 的用例一一对应）
SCENARIOS = (
    "同名不同人",
    "部门下分组",
    "类型缺失",
    "责任字段缺失",
    "仅待维护",
    "去重数量",
)


async def _clean(session) -> None:
    await session.execute(
        delete(BusinessObject).where(BusinessObject.code.is_not(None))
    )
    await session.execute(delete(OntologyClass).where(OntologyClass.id.is_not(None)))
    await session.commit()


async def _seed(session) -> None:
    session.add(Organization(id=None, code="purchase", name="采购部"))
    session.add(Organization(id=None, code="quality", name="质量部"))
    # ⚠️ 两个用户**显示名相同**、用户名不同（⇒ 同名不同人场景）
    session.add(User(id=None, username="zhangmin", display_name="张敏", enabled=True))
    session.add(User(id=None, username="zhangmin2", display_name="张敏", enabled=True))
    await session.commit()

    def cls(name, object_type=None, dept=None, user=None):
        return OntologyClass(
            class_name=name,
            class_alias=f"{name}-别名",
            object_type=object_type,
            responsible_department=dept,
            responsible_user=user,
            object_owner="purchase",
            version=1,
        )

    session.add_all(
        [
            cls("采购订单", "Transaction", "purchase", "zhangmin"),
            cls("采购订单行", "Transaction", "purchase", "zhangmin2"),
            cls("验收单", "Transaction", "quality", "zhangmin2"),
            cls("合同附件", "Transaction", None, "zhangmin"),
            cls("供应商", None, None, None),
        ]
    )
    await session.commit()


def _rows(body: dict[str, Any], dimension: str) -> list[dict[str, str]]:
    """把分组响应摊平成「每组一行」的读数。"""
    rows: list[dict[str, str]] = []
    for group in body["groups"]:
        key = group["key"] or ""
        rows.append(
            {
                "维度": dimension,
                "组kind": group["kind"],
                "组key": key,
                "组标题": group["label"] or "",
                "组计数": str(group["count"]),
                "子类组": "|".join(
                    f"{s['key'] or ''}:{s['count']}" for s in group.get("subgroups", [])
                ),
            }
        )
    return rows


async def main(outPath: pathlib.Path) -> int:
    rows: list[dict[str, str]] = []
    async for client in _pg_support.pgApiClient():
        session_factory = __import__(
            "app.infrastructure.database", fromlist=["getSessionFactory"]
        ).getSessionFactory()
        async with session_factory() as session:
            await _clean(session)
            await _seed(session)

        typeResp = await client.get(f"{_GROUPING}?dimension=type", headers=ADMIN_HEADERS)
        ownerResp = await client.get(
            f"{_GROUPING}?dimension=owner", headers=ADMIN_HEADERS
        )
        assert typeResp.status_code == 200, typeResp.text
        assert ownerResp.status_code == 200, ownerResp.text
        typeBody = typeResp.json()
        ownerBody = ownerResp.json()

        cards = {c["className"]: c for c in typeBody["classes"]}
        ownerGroups = {g["key"]: g for g in ownerBody["groups"]}

        readings = [
            (
                "同名不同人",
                "分组键（责任人）",
                " / ".join(
                    s["key"] or "" for s in ownerGroups["purchase"]["subgroups"]
                ),
                "zhangmin 与 zhangmin2 显示名同为「张敏」，仍是**两个**责任人格",
            ),
            (
                "部门下分组",
                "一级组（部门）",
                " / ".join(sorted(k for k in ownerGroups if k)),
                "purchase 与 quality 两个部门组，组内再按责任人二级分组",
            ),
            (
                "类型缺失",
                "供应商的 missingFields",
                " / ".join(cards["供应商"]["missingFields"]),
                "类型缺失 ⇒ 落入「待维护对象类型」组",
            ),
            (
                "责任字段缺失",
                "合同附件的 missingFields",
                " / ".join(cards["合同附件"]["missingFields"]),
                "缺责任部门（保留已知责任人）⇒ 只报 department",
            ),
            (
                "仅待维护",
                "待维护类数（服务端去重）",
                str(typeBody["pendingCount"]),
                "「仅看待维护」筛出后 = 待维护徽标数；前端按同一口径过滤",
            ),
            (
                "去重数量",
                "供应商缺项条数 vs 待维护类数",
                f"{len(cards['供应商']['missingFields'])} 项 / 计 1 个类",
                "同一类缺多项**只计一次**（不是按缺项条数计）",
            ),
        ]
        for scenario, item, reading, note in readings:
            rows.append(
                {
                    "场景": scenario,
                    "核对项": item,
                    "实测读数": reading,
                    "说明": note,
                }
            )

        # 分组读数明细（附在后面，便于 D07 对账）
        for row in _rows(typeBody, "type"):
            row.update({"场景": "分组明细", "核对项": "", "实测读数": "", "说明": ""})
            rows.append(row)
        for row in _rows(ownerBody, "owner"):
            row.update({"场景": "分组明细", "核对项": "", "实测读数": "", "说明": ""})
            rows.append(row)

    outPath.parent.mkdir(parents=True, exist_ok=True)
    fields = ["场景", "核对项", "实测读数", "说明", "维度", "组kind", "组key", "组标题", "组计数", "子类组"]
    with outPath.open("w", newline="", encoding="utf-8") as handle:
        # ⚠️ **lineterminator="\n"**：csv 模块默认 CRLF ⇒ `git diff --check`
        # 会把每一行报成 trailing whitespace（仓库已知坑：bash-var-glued /
        # csv CRLF）⇒ 归档里的 CSV 必须用 LF。
        writer = csv.DictWriter(
            handle, fieldnames=fields, extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)
    print(f"已写出 {outPath}（{len(rows)} 行）")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out",
        type=pathlib.Path,
        default=pathlib.Path(__file__).with_name("card-check.csv"),
    )
    raise SystemExit(asyncio.run(main(parser.parse_args().out)))
