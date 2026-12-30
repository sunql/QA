"""ONT-08 · **授权范围**解析：选表 / 选列 / 选文档，并算出**版本口径键**。

为什么单独一个模块
------------------
「按授权选表和文档」（ONT-08.T02）是本包**唯一**的授权闸门 ⇒ 它必须
**独立于**抽取与评审逻辑，且**可单测**（不触库）。

三条硬约束
----------
1. **不发送无权内容**：无权表的**表名本身**都不许进入抽取输入（连名字都
   不泄露）⇒ 未授权表在**解析阶段**就被剔除，不进 ``table_names``。
2. **不复制受限原文**：文档只取**标识 + 版本**（``document_id`` + 版本号），
   **不取正文 / 不取片段文本** ⇒ 受限内容不进候选、不进事件快照。
3. **版本口径**（``scope_key``）：同一次授权范围 + 同一批版本 ⇒ 同一个键 ⇒
   **重复运行不制造同版重复候选**（唯一约束 ``(scope_key, type, target_key)``）。

数据来源
--------
- **表 / 列**：``discovery_profile``（按 ``source_id`` 过滤的剖析结果）
  —— 与「发现」域同源 ⇒ 建模候选的来源坐标与发现候选一致。
- **文档**：``document_catalog`` + ``document_version``（只取 id 与版本号）。

授权判定
--------
- **表**：``data_permission_service.resolveEffective``（用户 × 数据源 ⇒ 三主体
  并集的有效表集合）⇒ 无权表剔除。
- **文档**：``document_clearance.buildClearanceFilter``（密级）+ ``status``
  （``EXPIRED`` / ``ARCHIVED`` 视为不可用）+ ``ai_context_enabled``
  （人工关掉的文档不参与建模）。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import normalizeTableName
from app.services.document_clearance import buildClearanceFilter

#: 抽取输入里单次最多带多少张表（防 prompt 膨胀）。
MAX_SCOPE_TABLES = 20

#: 抽取输入里单次最多带多少个文档。
MAX_SCOPE_DOCUMENTS = 10

#: 抽取输入里单张表最多带多少列。
MAX_SCOPE_COLUMNS = 60


@dataclass(frozen=True, slots=True)
class ScopeColumn:
    """一列的**标识**（不含样本值 ⇒ 不复制受限原文）。

    Attributes:
        column_name: 列名。
        data_type: 列类型（``None`` ⇒ 未知）。
        is_primary_key: 是否主键。
        is_foreign_key: 是否外键。
        foreign_table: 外键指向的表（``None`` ⇒ 非外键或未标注）。
        foreign_column: 外键指向的列。
    """

    column_name: str
    data_type: str | None
    is_primary_key: bool
    is_foreign_key: bool
    foreign_table: str | None = None
    foreign_column: str | None = None


@dataclass(frozen=True, slots=True)
class ScopeTable:
    """一张**有权**的表（只带标识与列清单）。"""

    table_name: str
    columns: tuple[ScopeColumn, ...]


@dataclass(frozen=True, slots=True)
class ScopeDocument:
    """一份**有权**的文档（只带标识 + 版本号 ⇒ 无原文）。"""

    document_id: str
    version: str | None


@dataclass(frozen=True, slots=True)
class ModelingScope:
    """一次建模的**授权范围**。

    Attributes:
        source_id: 参与的数据源（发现源）id。
        tables: 有权的表（已剔除无权表 ⇒ 表名本身不泄露）。
        documents: 有权的文档（只带 id + 版本）。
        scope_key: **版本口径键**（授权范围 + 版本的摘要）。
    """

    source_id: int
    tables: tuple[ScopeTable, ...]
    documents: tuple[ScopeDocument, ...]
    scope_key: str

    def asFacts(self) -> list[dict[str, Any]]:
        """抽取事实（**只带标识** ⇒ 可安全进 prompt / 落库）。"""
        facts: list[dict[str, Any]] = []
        for table in self.tables:
            facts.append(
                {
                    "kind": "table",
                    "sourceId": self.source_id,
                    "tableName": table.table_name,
                    "columns": [
                        {
                            "columnName": column.column_name,
                            "dataType": column.data_type,
                            "isPrimaryKey": column.is_primary_key,
                            "isForeignKey": column.is_foreign_key,
                            "foreignTable": column.foreign_table,
                            "foreignColumn": column.foreign_column,
                        }
                        for column in table.columns
                    ],
                }
            )
        for document in self.documents:
            facts.append(
                {
                    "kind": "document",
                    "sourceId": self.source_id,
                    "documentId": document.document_id,
                    "version": document.version,
                }
            )
        return facts


async def resolveScope(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    sourceId: int,
    tableNames: list[str] | None = None,
    documentIds: list[str] | None = None,
) -> ModelingScope:
    """解析一次建模的授权范围。

    Args:
        session: 数据库会话。
        actor: 当前身份（表授权 + 文档密级都按它判）。
        sourceId: 发现源 id（决定数据源 ⇒ 表授权口径）。
        tableNames: 期望建模的表（``None`` ⇒ 全部有权表）。
        documentIds: 期望建模的文档（``None`` ⇒ 不带文档）。

    Returns:
        授权范围（**无权表与无权文档已被剔除**）。
    """
    from app.domain.discovery_models import DiscoverySource

    source = await session.get(DiscoverySource, sourceId)
    if source is None:
        raise ValueError(f"发现源 {sourceId} 不存在")

    authorizedTables = await _authorizedTables(
        session, userId=actor.dbUserId, datasourceId=source.datasource_id
    )
    tables = await _loadTables(
        session,
        sourceId=sourceId,
        authorizedTables=authorizedTables,
        requested=tableNames,
    )
    documents = await _loadDocuments(session, actor=actor, requested=documentIds)
    return ModelingScope(
        source_id=sourceId,
        tables=tables,
        documents=documents,
        scope_key=_scopeKey(sourceId, tables, documents),
    )


async def _authorizedTables(
    session: AsyncSession, *, userId: int, datasourceId: int
) -> frozenset[str] | None:
    """有权表集合（``None`` ⇒ 全表有权）。

    ⚠️ **失败即 fail-closed**：授权表集合读不出来（表缺失 / 权威库不可用）
    ⇒ 抛异常（**不**退化成「全表有权」）。理由：本包只把**标识**送给模型，
    但候选会进入治理面 ⇒ 无授权地看到表结构本身就是信息泄露。
    """
    try:
        access = await getDataPermissionService().resolveEffective(
            session, user_id=userId, datasource_id=datasourceId
        )
    except Exception as exc:  # noqa: BLE001 - 授权不可读 ⇒ fail-closed
        raise ValueError(f"表授权解析失败（datasource={datasourceId}）") from exc
    if access.fullAccess:
        return None
    return frozenset(access.tables)


async def _loadTables(
    session: AsyncSession,
    *,
    sourceId: int,
    authorizedTables: frozenset[str] | None,
    requested: list[str] | None,
) -> tuple[ScopeTable, ...]:
    """从 ``metadata_snapshot`` 取**有权**的表、列与主外键。

    为什么用快照而不是 ``discovery_profile``：剖析结果只有列名与统计，
    **没有主键 / 外键** ⇒ 无法产出「主外键关系」候选（任务书 T04 明确要求）
    ⇒ 用 ``metadata_snapshot.snapshot_json``（含 ``primaryKeys`` /
    ``foreignKeys``，且已按发现流程净化过标识与注释）。

    ⚠️ **先过滤授权，再限量**：无权表在**这里**就被丢掉 ⇒ 它的表名 / 列名
    不会出现在任何下游事实里（连「有几张无权表」都不泄露）。
    """
    from app.domain.discovery_models import MetadataSnapshot

    snapshots = (
        (
            await session.execute(
                select(MetadataSnapshot)
                .where(MetadataSnapshot.source_id == sourceId)
                .order_by(MetadataSnapshot.captured_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .all()
    )
    if not snapshots:
        return ()
    snapshot = snapshots[0]
    rawTables = snapshot.snapshot_json.get("tables") or []
    requestedNormalized = (
        {normalizeTableName(name) for name in requested if normalizeTableName(name)}
        if requested
        else None
    )
    tables: list[ScopeTable] = []
    for rawTable in sorted(
        rawTables, key=lambda item: str(item.get("tableName") or "")
    ):
        tableKey = normalizeTableName(rawTable.get("tableName"))
        if tableKey is None:
            continue
        if authorizedTables is not None and tableKey not in authorizedTables:
            continue
        if requestedNormalized is not None and tableKey not in requestedNormalized:
            continue
        tables.append(
            ScopeTable(
                table_name=tableKey,
                columns=_scopeColumns(rawTable),
            )
        )
        if len(tables) >= MAX_SCOPE_TABLES:
            break
    return tuple(tables)


def _scopeColumns(rawTable: dict[str, Any]) -> tuple[ScopeColumn, ...]:
    """一张表的列清单（含主外键标记 ⇒ 供「主外键关系」候选用）。"""
    primaryKeys = {
        str(name).upper() for name in (rawTable.get("primaryKeys") or [])
    }
    foreignKeyTargets = {
        str(item.get("columnName") or "").upper(): (
            normalizeTableName(item.get("refTable")),
            str(item.get("refColumn") or "") or None,
        )
        for item in (rawTable.get("foreignKeys") or [])
    }
    columns: list[ScopeColumn] = []
    for rawColumn in rawTable.get("columns") or []:
        columnName = str(rawColumn.get("columnName") or "")
        if not columnName:
            continue
        upperName = columnName.upper()
        foreignTable, foreignColumn = foreignKeyTargets.get(upperName, (None, None))
        columns.append(
            ScopeColumn(
                column_name=columnName,
                data_type=rawColumn.get("dataType"),
                is_primary_key=upperName in primaryKeys,
                is_foreign_key=upperName in foreignKeyTargets,
                foreign_table=foreignTable,
                foreign_column=foreignColumn,
            )
        )
        if len(columns) >= MAX_SCOPE_COLUMNS:
            break
    return tuple(columns)


async def _loadDocuments(
    session: AsyncSession, *, actor: CurrentUser, requested: list[str] | None
) -> tuple[ScopeDocument, ...]:
    """取**有权且可用**的文档（只带 id + 版本 ⇒ 无原文）。

    - **密级**：``buildClearanceFilter``（L3 需合规角色 / ACL）。
    - **状态**：``EXPIRED`` / ``ARCHIVED`` ⇒ 不可用（任务书「过期文档」）。
    - **AI 上下文**：``ai_context_enabled=False`` ⇒ 人工关掉 ⇒ 不参与建模。
    - **版本**：优先 ``catalog.published_version_id`` 指向的版本行，其次
      ``version_no`` 最大的版本行（**确定性**，不依赖查询返回顺序）⇒ 换版后
      ``scope_key`` 随版本变化，不会把旧版候选当成新版。
    - **解析失败 / 空文本**（C03 负例）：该版本**最新**一次解析
      （``run_no`` 最大）存在且非 ``READY``（FAILED/PENDING）⇒ 不可用；或
      ``READY`` 但没有任何非空文本块（``DocumentBlock.text`` 全空/无块）⇒
      不可用。**无解析记录**（存量/夹具）保持旧行为放行，不误杀。
    """
    if not requested:
        return ()
    clearance = await buildClearanceFilter(session, actor)
    rows = (
        (
            await session.execute(
                select(DocumentCatalog).where(
                    DocumentCatalog.document_id.in_(list(requested))
                )
            )
        )
        .scalars()
        .all()
    )
    versionsByCatalog = await _versionsByCatalog(
        session, catalogIds=[row.id for row in rows]
    )
    chosen = {
        row.id: _chosenVersion(row, versionsByCatalog.get(row.id, ()))
        for row in rows
    }
    usableVersions = await _usableVersionIds(
        session,
        versionIds=[version.id for version in chosen.values() if version is not None],
    )
    documents: list[ScopeDocument] = []
    for row in rows:
        if row.security_level not in clearance:
            continue
        if str(row.status) not in ("ACTIVE", "DocumentStatus.ACTIVE"):
            continue
        if not row.ai_context_enabled:
            continue
        version = chosen.get(row.id)
        if version is not None and version.id not in usableVersions:
            continue  # 解析失败 / 空文本 / 未就绪 ⇒ 不可作建模来源
        documents.append(
            ScopeDocument(
                document_id=row.document_id,
                version=(version.version_label if version is not None else row.version),
            )
        )
    documents.sort(key=lambda item: item.document_id)
    return tuple(documents[:MAX_SCOPE_DOCUMENTS])


async def _versionsByCatalog(
    session: AsyncSession, *, catalogIds: list[int]
) -> dict[int, tuple[DocumentVersion, ...]]:
    """按目录归组的版本行（**按 version_no/id 升序** ⇒ 选取确定性）。"""
    if not catalogIds:
        return {}
    rows = (
        (
            await session.execute(
                select(DocumentVersion)
                .where(DocumentVersion.catalog_id.in_(catalogIds))
                .order_by(DocumentVersion.version_no, DocumentVersion.id)
            )
        )
        .scalars()
        .all()
    )
    grouped: dict[int, list[DocumentVersion]] = {}
    for row in rows:
        grouped.setdefault(row.catalog_id, []).append(row)
    return {catalogId: tuple(items) for catalogId, items in grouped.items()}


def _chosenVersion(
    catalog: DocumentCatalog, versions: tuple[DocumentVersion, ...]
) -> DocumentVersion | None:
    """选定目录当前版本：发布指针优先，否则 ``version_no`` 最大（确定性）。"""
    if not versions:
        return None
    publishedId = getattr(catalog, "published_version_id", None)
    if publishedId is not None:
        for version in versions:
            if version.id == publishedId:
                return version
    return versions[-1]


async def _usableVersionIds(
    session: AsyncSession, *, versionIds: list[int]
) -> set[int]:
    """可作建模来源的版本 id 集合（解析未失败 + 有非空文本）。

    无解析记录 ⇒ 放行；最新一次解析非 ``READY`` ⇒ 不可用；``READY``
    但无非空文本块 ⇒ 不可用。
    """
    if not versionIds:
        return set()
    runs = (
        (
            await session.execute(
                select(DocumentParseRun)
                .where(DocumentParseRun.version_id.in_(versionIds))
                .order_by(
                    DocumentParseRun.version_id,
                    DocumentParseRun.run_no,
                    DocumentParseRun.id,
                )
            )
        )
        .scalars()
        .all()
    )
    latestByVersion: dict[int, DocumentParseRun] = {}
    for run in runs:
        latestByVersion[run.version_id] = run  # 升序遍历 ⇒ 后者覆盖为最新
    readyRuns = [
        run for run in latestByVersion.values() if run.quality_status == PARSE_STATUS_READY
    ]
    withText: set[int] = set()
    if readyRuns:
        runIds = [run.id for run in readyRuns]
        withText = set(
            (
                await session.execute(
                    select(DocumentBlock.parse_run_id)
                    .where(
                        DocumentBlock.parse_run_id.in_(runIds),
                        func.length(
                            func.btrim(
                                DocumentBlock.text, " \t\n\r　"
                            )
                        )
                        > 0,
                    )
                    .distinct()
                )
            )
            .scalars()
            .all()
        )
    usable: set[int] = set()
    for versionId, run in latestByVersion.items():
        if run.quality_status == PARSE_STATUS_READY and run.id in withText:
            usable.add(versionId)
    # 无解析记录的版本 ⇒ 保持旧行为放行
    for versionId in versionIds:
        if versionId not in latestByVersion:
            usable.add(versionId)
    return usable


def _scopeKey(
    sourceId: int,
    tables: tuple[ScopeTable, ...],
    documents: tuple[ScopeDocument, ...],
) -> str:
    """版本口径键（授权范围 + 版本的摘要）。

    ⚠️ **只含标识**（表名 / 列名 / 文档 id + 版本）⇒ 键本身不泄露原文。
    """
    parts = [
        f"source:{sourceId}",
        *(
            f"table:{table.table_name}:"
            + ",".join(sorted(column.column_name for column in table.columns))
            for table in tables
        ),
        *(
            f"doc:{document.document_id}:{document.version or '-'}"
            for document in documents
        ),
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


__all__ = [
    "MAX_SCOPE_COLUMNS",
    "MAX_SCOPE_DOCUMENTS",
    "MAX_SCOPE_TABLES",
    "ModelingScope",
    "ScopeColumn",
    "ScopeDocument",
    "ScopeTable",
    "resolveScope",
]
