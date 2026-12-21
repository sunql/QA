"""seed 之后建本体向量集合并回填向量（部署流程必跑步骤）。

为什么必须有这一步
------------------
本体是 **seed 直插 PG** 的（``seed_ontology.py`` 全是 ``session.add``，**零处**
Milvus 调用）⇒ seed 不触发任何向量同步 ⇒ Milvus 里的本体向量集合
（``ontology_class_embeddings`` / ``ontology_property_embeddings`` /
``ontology_metric_embeddings``，以及 v2 的 ``*_v2``）**从不被创建**。

后果是确定性的，不是偶发：读路径对这三个集合是「缺失即抛」严格语义
（``Collection(name)`` 抛 ``SchemaNotReadyException``）⇒ 每次提问的本体类召回
都走降级路径 ⇒ 前端固定显示「数据表智能召回暂不可用」。本地与生产同病。

本脚本复用 ``OntologyService.syncMissingClassEmbeddings``（``app/services/ontology_service.py``）：

1. **先 ensure 集合**（``_ensureCoreEmbeddingCollections``）——集合缺失时读路径
   严格抛错，不先建集合直接 500，永远走不到写路径的自愈；
2. 以 **PG 为唯一真源**对账（类/属性/指标），缺失的批量生成 embedding 并整批写入。

⚠️ 为什么回填要**整批**插入：逐条 syncEmbedding 在当前 Milvus 部署下单条可达
10-25s，批量场景逐条会把 flush 令牌桶（0.1 qps）打满并拖垮调用方。

⚠️ 生产闸门：Milvus **无自动备份**，误写不可逆 ⇒ 写生产库 ``default`` 必须显式
``--allow-prod``（与 ``scripts/backfill_registry_v2.py`` 同款闸门）。

幂等：缺失判定以 PG vs Milvus 对账为准，重复跑安全（已存在的不重写）。

用法::

    # 本地/测试（默认拒绝写生产库 default）
    uv run python scripts/sync_ontology_vectors.py --dry-run
    uv run python scripts/sync_ontology_vectors.py

    # 生产（先完成当日 PG 备份）
    uv run python scripts/sync_ontology_vectors.py --allow-prod

``--dry-run`` 只 ensure 集合并统计缺失量，**不调 embedding**（不产生费用）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

# 闸门必须 import 到模块级（测试要直接断言它的行为）。
from scripts.milvus_write_target_guard import assertSafeMilvusTarget

# 摘要口径：与后端 EmbeddingSyncMissingResult 同名字段，前端 toast 直接消费。
SUMMARY_FIELDS: tuple[str, ...] = (
    "totalClasses",
    "missingCount",
    "syncedCount",
    "failedCount",
    "totalProperties",
    "missingPropertyCount",
    "syncedPropertyCount",
    "failedPropertyCount",
    "totalMetrics",
    "missingMetricCount",
    "syncedMetricCount",
    "failedMetricCount",
    "totalKpis",
    "missingKpiCount",
)


def resolveTargetDb(dbName: str, *, allowProdWrite: bool) -> str:
    """写目标闸门（生产库 ``default`` 必须显式 opt-in）。

    ⚠️ 为什么本地开发也要 ``--allow-prod``：本地 compose 与生产 compose **用同一个
    Milvus 服务名**（``milvus-standalone``，见 ``docker/docker-compose.yml`` 与
    ``docker/docker-compose.centos.yml``），库名也都是 ``default``
    ⇒ **库名与主机名都无法区分「本地实例」与「生产实例」**。
    唯一可靠的区分信号是**操作者自己知道在哪台机器上** ⇒ 保持 default deny，
    由操作者显式放行；脚本在放行前会打印实际目标 ``host:port/db`` 供核对。
    """
    try:
        return assertSafeMilvusTarget(dbName, allowProdWrite=allowProdWrite)
    except SystemExit as exc:
        raise SystemExit(
            f"{exc}\n"
            "  ⚠️ 本地开发实例的 Milvus 库名同样是 default（库名/服务名都无法区分实例）"
            "⇒ 本地同样需要显式 --allow-prod；放行前请核对脚本打印的目标 host:port/db，"
            "确认那不是生产实例。"
        ) from None


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    """抽取摘要字段（缺字段补 0，避免下游 KeyError）。

    只回传**计数**，不回传实体内容（失败详情可能含类名/描述，不宜进日志）。
    """
    return {field: int(result.get(field) or 0) for field in SUMMARY_FIELDS}


def renderSummary(summary: dict[str, Any], *, dryRun: bool) -> str:
    """人读摘要（脚本 stdout + 部署记录用）。"""
    lines = [
        "【本体向量回填】" + ("dry-run（未生成向量）" if dryRun else "已执行"),
        f"  类     总数={summary['totalClasses']} 缺失={summary['missingCount']} "
        f"已同步={summary['syncedCount']} 失败={summary['failedCount']}",
        f"  属性   总数={summary['totalProperties']} 缺失={summary['missingPropertyCount']} "
        f"已同步={summary['syncedPropertyCount']} 失败={summary['failedPropertyCount']}",
        f"  指标   总数={summary['totalMetrics']} 缺失={summary['missingMetricCount']} "
        f"已同步={summary['syncedMetricCount']} 失败={summary['failedMetricCount']}",
        f"  KPI    总数={summary['totalKpis']} 缺失={summary['missingKpiCount']}",
    ]
    failed = (
        summary["failedCount"]
        + summary["failedPropertyCount"]
        + summary["failedMetricCount"]
    )
    if failed:
        lines.append(
            f"  ⚠️ 有 {failed} 条失败 ⇒ 集合已建但向量不全 ⇒ 召回仍是降级态"
            "（查 embedding 供应商可达性与维度：必须与 Milvus _DIM=1024 一致）"
        )
    else:
        lines.append("  ✅ 无失败")
    return "\n".join(lines)


async def run(args: argparse.Namespace) -> dict[str, Any]:
    """执行（``--dry-run`` 时不生成向量，只 ensure 集合 + 统计缺失）。"""
    from app.infrastructure import milvus_client as milvus
    from scripts.milvus_write_target_guard import describeMilvusTarget

    targetDb = resolveTargetDb(milvus.getDbName(), allowProdWrite=bool(args.allow_prod))
    # 放行前先打印实际目标：库名/服务名都区分不了本地与生产，操作者只能靠这一行核对。
    print(f"写目标：{describeMilvusTarget(milvus._getUri(), targetDb)}")

    from app.infrastructure.database import getSessionFactory
    from app.services.ontology_service import OntologyService

    service = OntologyService()
    async with getSessionFactory()() as session:
        if args.dry_run:
            # dry-run 也 ensure 集合：这一步不产生 embedding 费用，且能让
            # 「集合到底在不在」变成一个可观测的事实（而不是问答时才暴露）。
            import asyncio as _asyncio

            from app.services.ontology_service import _ensureCoreEmbeddingCollections

            await _asyncio.to_thread(_ensureCoreEmbeddingCollections)
            totalClasses = len(await service.listClasses(session))
            summary = summarize(
                {
                    "totalClasses": totalClasses,
                    "missingCount": -1,  # dry-run 不对账 ⇒ 用 -1 表示「未统计」
                    "missingPropertyCount": -1,
                    "missingMetricCount": -1,
                    "missingKpiCount": -1,
                }
            )
        else:
            result = await service.syncMissingClassEmbeddings(session)
            summary = summarize(result)

    print(renderSummary(summary, dryRun=bool(args.dry_run)))
    print(
        json.dumps(
            {"targetDb": targetDb, "dryRun": bool(args.dry_run), "summary": summary},
            ensure_ascii=False,
        )
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="seed 后建本体向量集合并回填向量")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只 ensure 集合并统计缺失量，不调 embedding（不产生费用）",
    )
    parser.add_argument(
        "--allow-prod",
        action="store_true",
        help="显式放行写生产 Milvus 库 default（默认拒绝）",
    )
    args = parser.parse_args(argv)

    asyncio.run(run(args))
    return 0


if __name__ == "__main__":
    sys.exit(main())
