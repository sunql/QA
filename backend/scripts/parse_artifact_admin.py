"""解析产物管理 CLI（批 5b T5）：rebuild / verify / prune。

产物对象键：``documents/{catalogId}/{versionId}/{parseRunId}/{manifest.json,parse.json}``
（MinIO，内容寻址，**不随文档删除** ⇒ 需要显式回收/重建）。

用法（容器内或本地）::

    cd backend
    python -m scripts.parse_artifact_admin rebuild --catalog-id 318
    python -m scripts.parse_artifact_admin verify  --catalog-id 318
    python -m scripts.parse_artifact_admin prune   --catalog-id 318

- ``rebuild``：按 DB 块行重建该文档各 run 的产物（``generatedAt`` 取
  ``run.created_time`` ⇒ **逐字节相同**、``artifact_hash`` 稳定）；
- ``verify``：校验清单/条目哈希；任一不符 ⇒ 打印差异并**非零退出**；
- ``prune``：**只删 FAILED run** 的产物前缀（READY 的保留）。

退出码：0 = 全部成功；1 = 有失败/不一致（CI 与运维可据此判定）。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import sys
from typing import Any

from sqlalchemy import select

from app.domain.document_pipeline_models import (
    PARSE_STATUS_FAILED,
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure.database import getSessionFactory
from app.infrastructure.object_storage import ObjectStorageError, getSourceObject
from app.services.document_artifact_service import (
    artifactObjectKey,
    artifactPrefix,
    buildStandardizedBlocks,
    persistParseArtifacts,
    resolveArtifactEntry,
    verifyManifest,
)

EXIT_OK = 0
EXIT_FAILED = 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="解析产物管理（rebuild/verify/prune）")
    parser.add_argument(
        "action", choices=("rebuild", "verify", "prune"), help="操作"
    )
    parser.add_argument("--catalog-id", type=int, required=True, help="文档目录 id")
    parser.add_argument(
        "--version-id", type=int, default=None, help="只处理该版本（默认全部）"
    )
    return parser


async def _runsOf(
    session: Any, *, catalogId: int, versionId: int | None
) -> list[tuple[int, int, int]]:
    """返回 ``[(versionId, parseRunId, runNo)]``（该目录的解析运行）。"""
    stmt = (
        select(
            DocumentParseRun.version_id,
            DocumentParseRun.id,
            DocumentParseRun.run_no,
        )
        .join(DocumentVersion, DocumentParseRun.version_id == DocumentVersion.id)
        .where(DocumentVersion.catalog_id == catalogId)
        .order_by(DocumentParseRun.id)
    )
    if versionId is not None:
        stmt = stmt.where(DocumentVersion.id == versionId)
    return list((await session.execute(stmt)).all())


async def _blockRowsOf(session: Any, parseRunId: int) -> list[dict[str, Any]]:
    """块行 → ``buildStandardizedBlocks`` 的输入形状（**与落盘层同源**）。

    ⚠️ 必须复用落盘层同一份构造（`document_parse_persistence` 的 rows 形状）
    ⇒ 重建产物才**逐字节相同**（`artifact_hash` 稳定）。自造块结构会让
    重建结果与原产物不一致 ⇒ DB 哈希陈旧 ⇒ verify 失败、读端点 409。
    """
    rows = (
        (
            await session.execute(
                select(DocumentBlock)
                .where(DocumentBlock.parse_run_id == parseRunId)
                .order_by(DocumentBlock.block_no)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "block_id": row.block_id,
            "block_no": row.block_no,
            "block_type": row.block_type,
            "section_path": row.section_path,
            "locator": row.locator or {},
            "original_text": row.original_text,
            "table_data": row.table_data,
            "is_boilerplate": bool(row.is_boilerplate),
        }
        for row in rows
    ]


async def _rebuild(session_factory: Any, *, catalogId: int, versionId: int | None) -> int:
    failures = 0
    async with session_factory() as session:
        runs = await _runsOf(session, catalogId=catalogId, versionId=versionId)
        for runVersionId, parseRunId, runNo in runs:
            run = await session.get(DocumentParseRun, parseRunId)
            version = await session.get(DocumentVersion, runVersionId)
            rows = await _blockRowsOf(session, parseRunId)
            blocks = buildStandardizedBlocks(
                rows=rows, perPage=run.per_page_summary
            )
            result = await persistParseArtifacts(
                session_factory,
                catalogId=catalogId,
                versionId=runVersionId,
                parseRunId=parseRunId,
                runNo=runNo,
                blocks=blocks,
                perPage=run.per_page_summary,
                totalPageCount=run.page_count,
                pageLimitTruncated=False,
                parserConfigHash=run.parser_config_hash,
                engine=run.engine,
                sourceKey=version.source_key if version else None,
                sourceSha256=version.sha256 if version else None,
                sourceVerified=None,
                generatedAt=run.created_time.isoformat(),
            )
            if result.get("skipped"):
                failures += 1
                print(f"run {parseRunId}: 重建失败（{result['skipped']}）")
                continue
            # 回填三列（`persistParseArtifacts` 只写对象；列回填在落盘层的事务里）
            async with session_factory() as writeSession:
                target = await writeSession.get(DocumentParseRun, parseRunId)
                if target is not None:
                    target.artifact_key = result["artifactKey"]
                    target.artifact_hash = result["artifactHash"]
                    if isinstance(result.get("coverage"), dict):
                        target.coverage = result["coverage"]
                    await writeSession.commit()
            print(f"run {parseRunId}: 已重建 {result['artifactKey']}")
    return failures


async def _verify(session_factory: Any, *, catalogId: int, versionId: int | None) -> int:
    failures = 0
    async with session_factory() as session:
        runs = await _runsOf(session, catalogId=catalogId, versionId=versionId)
        for runVersionId, parseRunId, _runNo in runs:
            run = await session.get(DocumentParseRun, parseRunId)
            if not run.artifact_key or not run.artifact_hash:
                print(f"run {parseRunId}: 无产物（三列为 NULL）")
                continue
            try:
                content = getSourceObject(run.artifact_key)
            except ObjectStorageError as exc:
                failures += 1
                print(f"run {parseRunId}: 读取失败（{exc}）")
                continue
            runFailed = False
            try:
                manifest = verifyManifest(content, run.artifact_hash)
            except Exception as exc:  # noqa: BLE001 - 校验失败即不一致
                failures += 1
                runFailed = True
                print(f"run {parseRunId}: 清单校验失败（{exc}）")
                continue
            for entry in manifest.get("artifacts", []):
                key = artifactObjectKey(
                    catalogId=catalogId,
                    versionId=runVersionId,
                    parseRunId=parseRunId,
                    name=entry.get("path", ""),
                )
                try:
                    entryBytes = getSourceObject(key)
                    resolveArtifactEntry(manifest, entry.get("path", ""))
                except Exception as exc:  # noqa: BLE001 - 条目缺失/不登记即不一致
                    failures += 1
                    runFailed = True
                    print(f"run {parseRunId}: 条目异常（{exc}）")
                    continue
                expected = entry.get("sha256")
                if expected and expected != hashlib.sha256(entryBytes).hexdigest():
                    failures += 1
                    runFailed = True
                    print(f"run {parseRunId}: 条目哈希不符（{key}）")
                    continue
            if not runFailed:
                print(f"run {parseRunId}: 校验通过")
    return failures


async def _prune(session_factory: Any, *, catalogId: int, versionId: int | None) -> int:
    from app.infrastructure.object_storage import deleteObjectsByPrefix

    failures = 0
    async with session_factory() as session:
        runs = await _runsOf(session, catalogId=catalogId, versionId=versionId)
        for runVersionId, parseRunId, _runNo in runs:
            run = await session.get(DocumentParseRun, parseRunId)
            # 只删 **FAILED**（PENDING 是解析进行中，删它会与解析竞态）
            if run.quality_status != PARSE_STATUS_FAILED:
                continue
            try:
                deleted = deleteObjectsByPrefix(
                    # ⚠️ 必须带尾斜杠：否则 `documents/1/2/1` 会连带删
                    # `documents/1/2/10/...`（其它 run 的产物）。
                    f"{artifactPrefix(catalogId=catalogId, versionId=runVersionId, parseRunId=parseRunId)}/"
                )
                print(f"run {parseRunId}: 已删除 {deleted} 个对象（状态 {run.quality_status}）")
            except ObjectStorageError as exc:
                failures += 1
                print(f"run {parseRunId}: 删除失败（{exc}）")
    return failures


async def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    session_factory = getSessionFactory()
    async with session_factory() as session:
        catalog = await session.get(DocumentCatalog, args.catalog_id)
    if catalog is None:
        print(f"目录不存在：catalog_id={args.catalog_id}")
        return EXIT_FAILED
    if args.action == "rebuild":
        failures = await _rebuild(
            session_factory, catalogId=args.catalog_id, versionId=args.version_id
        )
    elif args.action == "verify":
        failures = await _verify(
            session_factory, catalogId=args.catalog_id, versionId=args.version_id
        )
    else:
        failures = await _prune(
            session_factory, catalogId=args.catalog_id, versionId=args.version_id
        )
    return EXIT_FAILED if failures else EXIT_OK


def run() -> int:
    return asyncio.run(main())


if __name__ == "__main__":
    sys.exit(run())
