"""P0-01 旧裸名授权 → 结构化资产键 的迁移 CLI（§T04）。

用法（在 ``backend/`` 下）：

    # 只读预演（不写任何表；输出每条旧授权的消歧结论）
    python -m scripts.p0_01_asset_key_backfill dry-run

    # 影子对照（新旧口径逐条比对差异，**不写**）
    python -m scripts.p0_01_asset_key_backfill shadow

    # 落库（默认拒绝非测试库）
    python -m scripts.p0_01_asset_key_backfill apply --operator ops --i-understand

## 迁移规则（任务书 §T04）

旧裸名授权行 → 结构化资产授权：

- **唯一匹配**（该数据源目录里只有一个候选 owner/表名）⇒ 写入
  ``data_permission_asset_grant``；
- **零匹配或多匹配** ⇒ 写入 ``data_permission_asset_claim``（待认领台账），
  **不写入授权表** ⇒ 该授权在新口径下**不放行**（歧义不扩权、未映射受限对象
  拒绝）；
- 旧表 ``data_permission_grant`` **不动**（回滚 = 把数据源的
  ``table_acl_asset_mode`` 切回 ``legacy``，无需回滚数据）。

## 安全护栏

- ``dry-run`` / ``shadow`` 只读，可在任意库执行；
- ``apply`` 是写操作：默认只允许库名形如 ``qa_metadata_test*`` 的测试库；
  非测试库必须同时给 ``--i-understand`` 与 ``--allow-non-test``；
- 输出只含**结构信息**（数据源 id、owner、表名、计数），不含业务数据、
  用户名或连接串。

退出码：0 成功 / 1 运行失败 / 3 护栏拒绝。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_TEST_DB_PATTERN = re.compile(r"^qa_metadata_test($|_)")
_TEST_ASSET_PREFIX = "qa_metadata_test_p001"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 3


def _loadLocalEnv() -> None:
    envPath = _BACKEND_ROOT / ".env"
    if envPath.is_file():
        from dotenv import load_dotenv

        load_dotenv(envPath, override=False)
    import os

    if os.environ.get("TEST_DATABASE_URL"):
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        try:
            from app.config import getSettings

            getSettings.cache_clear()
        except Exception:  # noqa: BLE001 - 环境未就绪时由后续步骤 fail-fast
            pass


def _assertWritableTarget(args: argparse.Namespace) -> None:
    """apply 的写目标护栏（不配合就不写库）。"""
    from app.config import getSettings

    url = getSettings().databaseUrl
    dbName = make_url(url).database or ""
    isTestDb = bool(_TEST_DB_PATTERN.match(dbName))
    if not args.i_understand:
        raise PermissionError("写操作必须显式加 --i-understand")
    if not isTestDb and not args.allow_non_test:
        raise PermissionError(
            f"拒绝在非测试库 {dbName!r} 上执行迁移写操作；"
            "确需执行请同时提供 --allow-non-test（生产回填不在 P0-01 执行范围）"
        )


@dataclass(frozen=True)
class PlanRow:
    """一条旧授权的消歧结论（**结构信息**，不含业务数据）。"""

    datasourceId: int
    subjectType: str
    subjectId: int
    legacyName: str
    resolution: str  # resolved | zero_match | multi_match | already_claimed
    owner: str = ""
    candidates: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plan:
    """一次迁移的整体计划。"""

    datasourceId: int
    rows: tuple[PlanRow, ...]

    @property
    def resolvedCount(self) -> int:
        return sum(1 for row in self.rows if row.resolution == "resolved")

    @property
    def pendingCount(self) -> int:
        return sum(
            1
            for row in self.rows
            if row.resolution in ("zero_match", "multi_match")
        )


async def _buildPlan(session, *, datasourceId: int | None) -> Plan:
    """计算迁移计划（只读）。"""
    from sqlalchemy import select

    from app.domain.models import DataPermissionAssetClaim, DataPermissionGrant
    from app.services.data_asset_catalog import loadDatasourceAssetCatalog

    conditions = []
    if datasourceId is not None:
        conditions.append(DataPermissionGrant.datasource_id == datasourceId)
    legacyRows = (
        (
            await session.execute(
                select(DataPermissionGrant).where(*conditions)
                if conditions
                else select(DataPermissionGrant)
            )
        )
        .scalars()
        .all()
    )
    claimedKeys = {
        (row.subject_type, row.subject_id, row.datasource_id, row.legacy_name)
        for row in (
            await session.execute(select(DataPermissionAssetClaim))
        )
        .scalars()
        .all()
    }

    rows: list[PlanRow] = []
    catalogCache: dict[int, object] = {}
    for legacy in legacyRows:
        if legacy.table_name is None:
            continue  # 全表授权：资产口径下同样按全表处理，无需迁移
        claimKey = (
            legacy.subject_type,
            legacy.subject_id,
            legacy.datasource_id,
            legacy.table_name,
        )
        if claimKey in claimedKeys:
            rows.append(
                PlanRow(
                    datasourceId=legacy.datasource_id,
                    subjectType=legacy.subject_type,
                    subjectId=legacy.subject_id,
                    legacyName=legacy.table_name,
                    resolution="already_claimed",
                )
            )
            continue
        catalog = catalogCache.get(legacy.datasource_id)
        if catalog is None:
            catalog = await loadDatasourceAssetCatalog(
                session, datasourceId=legacy.datasource_id
            )
            catalogCache[legacy.datasource_id] = catalog
        candidates = catalog.distinctOwnersFor(legacy.table_name)
        if not candidates:
            rows.append(
                PlanRow(
                    datasourceId=legacy.datasource_id,
                    subjectType=legacy.subject_type,
                    subjectId=legacy.subject_id,
                    legacyName=legacy.table_name,
                    resolution="zero_match",
                    candidates=(),
                )
            )
            continue
        if len(candidates) > 1:
            rows.append(
                PlanRow(
                    datasourceId=legacy.datasource_id,
                    subjectType=legacy.subject_type,
                    subjectId=legacy.subject_id,
                    legacyName=legacy.table_name,
                    resolution="multi_match",
                    candidates=tuple(sorted(candidates)),
                )
            )
            continue
        owner = next(iter(candidates))
        rows.append(
            PlanRow(
                datasourceId=legacy.datasource_id,
                subjectType=legacy.subject_type,
                subjectId=legacy.subject_id,
                legacyName=legacy.table_name,
                resolution="resolved",
                owner=owner,
            )
        )
    return Plan(datasourceId=datasourceId or 0, rows=tuple(rows))


async def _applyPlan(session, plan: Plan) -> dict[str, int]:
    """落库（结构化授权 + 待认领台账）。返回写入计数。"""
    from sqlalchemy import select

    from app.domain.models import (
        DataPermissionAssetClaim,
        DataPermissionAssetGrant,
        DataSource,
    )
    from app.services.data_asset_key import AssetKey, canonicalAssetKey

    # 资产键的 database 段必须与判定核心（resolveAssetDecision）同口径：
    # 取数据源 ``database_name``（Oracle THBI / PG·MySQL 库名），不能写空串
    # —— 否则迁移落库的授权在新口径下永远命中不了（resolved 也被拒）。
    datasourceIds = sorted({row.datasourceId for row in plan.rows})
    databaseById: dict[int, str] = {}
    if datasourceIds:
        rows = (
            await session.execute(
                select(DataSource.id, DataSource.database_name).where(
                    DataSource.id.in_(datasourceIds)
                )
            )
        ).all()
        databaseById = {int(dsId): (name or "") for dsId, name in rows}

    writtenGrants = 0
    writtenClaims = 0
    for row in plan.rows:
        if row.resolution == "already_claimed":
            continue
        if row.resolution == "resolved":
            key = canonicalAssetKey(
                AssetKey(
                    datasourceId=row.datasourceId,
                    database=databaseById.get(row.datasourceId, ""),
                    owner=row.owner,
                    objectType="UNKNOWN",
                    name=row.legacyName,
                )
            )
            existing = (
                await session.execute(
                    select(DataPermissionAssetGrant).where(
                        DataPermissionAssetGrant.subject_type == row.subjectType,
                        DataPermissionAssetGrant.subject_id == row.subjectId,
                        DataPermissionAssetGrant.datasource_id == row.datasourceId,
                        DataPermissionAssetGrant.asset_key == key,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                session.add(
                    DataPermissionAssetGrant(
                        subject_type=row.subjectType,
                        subject_id=row.subjectId,
                        datasource_id=row.datasourceId,
                        asset_key=key,
                        object_type="UNKNOWN",
                        owner_name=row.owner,
                        object_name=row.legacyName,
                    )
                )
                writtenGrants += 1
            continue
        # zero_match / multi_match ⇒ 待认领（不放行）
        session.add(
            DataPermissionAssetClaim(
                subject_type=row.subjectType,
                subject_id=row.subjectId,
                datasource_id=row.datasourceId,
                legacy_name=row.legacyName,
                reason=row.resolution,
                candidates=list(row.candidates) or None,
                status="pending",
            )
        )
        writtenClaims += 1
    if writtenGrants or writtenClaims:
        # P0-07 T02：批量维护入口同样推进统一权限版本（与单条写入口一致）。
        from app.services.policy_version_service import bumpPolicyVersion

        datasourceIds = sorted({row.datasourceId for row in plan.rows})
        await bumpPolicyVersion(
            session,
            datasourceIds=datasourceIds,
            reason="asset_grant:backfill",
        )
    await session.commit()
    return {"grants": writtenGrants, "claims": writtenClaims}


async def _shadowCompare(session, plan: Plan) -> dict[str, object]:
    """新旧口径逐条对照（**不写**）：差异逐项列出，供人工复核。

    对照口径（迁移**后**的稳态）：

    - ``resolved``（唯一匹配）⇒ 旧放行、新放行 —— **无差异**；
    - ``zero_match`` / ``multi_match`` / ``already_claimed`` ⇒ 旧裸名口径**放行**，
      新口径落待认领台账、**不放行** —— 这是**收紧**（「歧义不扩权」的直接证据）。

    ⚠️ 旧口径对同名表是「裸名命中即放行」，因此多匹配行在旧口径下同样放行；
    把这些行登记为 ``tightened`` 才是任务书 §T04「新旧差异逐项解释」要求的证据。
    """
    from sqlalchemy import select

    from app.domain.models import DataPermissionAssetGrant

    differences: list[dict[str, object]] = []
    for row in plan.rows:
        # 旧口径：裸名授权对同名表一律放行（歧义也放行 ⇒ 漏权）。
        # 新口径：只有唯一匹配（resolved）才写入授权 ⇒ 其余一律不放行。
        newAllowed = row.resolution == "resolved"
        if newAllowed:
            continue  # 唯一匹配：新旧一致放行，不算差异
        differences.append(
            {
                "datasourceId": row.datasourceId,
                "subjectType": row.subjectType,
                "subjectId": row.subjectId,
                "legacyName": row.legacyName,
                "resolution": row.resolution,
                "candidates": list(row.candidates),
                "oldAllowed": True,
                "newAllowed": False,
                "note": "旧口径放行、新口径拒绝（"
                + ("零匹配：目录无此对象" if row.resolution == "zero_match" else "多匹配：歧义不扩权")
                + "）",
            }
        )
    existingAssets = (
        (
            await session.execute(select(DataPermissionAssetGrant))
        )
        .scalars()
        .all()
    )
    return {
        "plannedResolved": plan.resolvedCount,
        "plannedPending": plan.pendingCount,
        "existingAssetGrants": len(existingAssets),
        "differenceCount": len(differences),
        "differences": differences,
    }


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="P0-01 旧裸名授权 → 结构化资产键迁移"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    dry = sub.add_parser("dry-run", help="只读预演（不写库）")
    dry.add_argument("--datasource-id", type=int, default=None)
    dry.add_argument("--output", type=str, default=None, help="把 JSON 写入文件")

    shadow = sub.add_parser("shadow", help="新旧口径影子对照（不写库）")
    shadow.add_argument("--datasource-id", type=int, default=None)
    shadow.add_argument("--output", type=str, default=None)

    applyP = sub.add_parser("apply", help="落库")
    applyP.add_argument("--datasource-id", type=int, default=None)
    applyP.add_argument("--operator", type=str, default=None)
    applyP.add_argument("--i-understand", action="store_true")
    applyP.add_argument("--allow-non-test", action="store_true")
    applyP.add_argument("--output", type=str, default=None)
    return parser


async def _run(args: argparse.Namespace) -> int:
    from app.infrastructure.database import getSessionFactory

    factory = getSessionFactory()
    async with factory() as session:
        plan = await _buildPlan(session, datasourceId=args.datasource_id)
        if args.command == "dry-run":
            payload = {
                "mode": "dry-run",
                "datasourceId": plan.datasourceId,
                "resolved": plan.resolvedCount,
                "pending": plan.pendingCount,
                "rows": [asdict(row) for row in plan.rows],
            }
        elif args.command == "shadow":
            comparison = await _shadowCompare(session, plan)
            payload = {"mode": "shadow", **comparison}
        else:
            counts = await _applyPlan(session, plan)
            payload = {
                "mode": "apply",
                "datasourceId": plan.datasourceId,
                "resolved": plan.resolvedCount,
                "pending": plan.pendingCount,
                **counts,
            }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    _loadLocalEnv()
    args = _buildParser().parse_args(argv)
    try:
        if args.command == "apply":
            _assertWritableTarget(args)
        return asyncio.run(_run(args))
    except PermissionError as exc:
        print(f"拒绝执行：{exc}")
        return EXIT_REFUSED
    except Exception as exc:  # noqa: BLE001 - CLI 顶层：失败即非零退出
        logger.error("执行失败：%s", exc, exc_info=True)
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
