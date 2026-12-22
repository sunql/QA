"""INT-04 · 应用只读数据集的上游刷新（源表 → ai_application_dataset_row）。

设计要点（零迁移）：
- 数据来源限定为**受控 SELECT**：``sourceTable`` 必须是严格的
  ``schema.table`` 标识符，且禁止系统 schema；每条源行固定四列
  ``org_code / row_key / payload / source_version``（payload 为 JSONB）；
- 刷新把源表全量快照同步到目标 ``dataset_key``（新增/更新/删除），只影响该
  dataset 的行，不触碰其他数据集 ⇒ 另一应用的行集与版本不变；
- 刷新记录（来源表、源版本、运行号、组织、行数、摘要、时间、操作人）写入
  既有 ``audit_outbox``（``entity_type=ai_application_dataset``），零迁移且可审计；
- 清单可声明 ``query.requireRefresh = true``：没有刷新记录的数据集视为
  「静态行」，查询以 409 ``DATASET_NOT_REFRESHED`` 拒绝，防止静态演示数据
  冒充真实接入；
- 刷新成功后按 dataset 失效查询结果缓存（不影响其他应用缓存）。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.ai_application_models import AiApplicationDatasetRow
from app.domain.ai_application_schemas import (
    AiApplicationDatasetRefreshRequest,
    DatasetRefreshRecordRead,
)
from app.domain.exceptions import ValidationError
from app.domain.models import AuditOutbox
from app.services.ai_application_resolution import requireApplicationAdmin

SOURCE_TABLE_PATTERN = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$")
FORBIDDEN_SCHEMAS = frozenset({"pg_catalog", "information_schema"})
REFRESH_ENTITY_TYPE = "ai_application_dataset"
REFRESH_EVENT_TYPE = "ai_application_dataset_refreshed"


@dataclass(frozen=True)
class SourceRow:
    orgCode: str
    rowKey: str
    payload: dict[str, Any]
    sourceVersion: str | None


def validateSourceTable(sourceTable: str) -> str:
    """校验源表标识符（只允许 schema.table，拒绝系统 schema 与引号/分号）。"""
    if not isinstance(sourceTable, str) or not SOURCE_TABLE_PATTERN.match(sourceTable):
        raise ValidationError(
            "sourceTable 必须为 schema.table 形式的只读源表标识符",
            details={"field": "sourceTable", "code": "SOURCE_TABLE_INVALID"},
        )
    schema = sourceTable.split(".", 1)[0]
    if schema in FORBIDDEN_SCHEMAS or schema.startswith("pg_"):
        raise ValidationError(
            f"拒绝系统 schema：{schema}",
            details={"field": "sourceTable", "code": "SOURCE_TABLE_FORBIDDEN"},
        )
    return sourceTable


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sourceDigestOf(rows: list[SourceRow]) -> str:
    items = [
        {
            "orgCode": row.orgCode,
            "rowKey": row.rowKey,
            "payload": row.payload,
            "sourceVersion": row.sourceVersion,
        }
        for row in sorted(rows, key=lambda item: (item.orgCode, item.rowKey))
    ]
    return hashlib.sha256(_canonical(items).encode("utf-8")).hexdigest()


async def _readSourceRows(session: AsyncSession, sourceTable: str) -> list[SourceRow]:
    stmt = text(
        "SELECT org_code::text AS org_code, row_key::text AS row_key, "
        "payload, source_version::text AS source_version "
        f"FROM {sourceTable} ORDER BY org_code::text, row_key::text"
    )
    try:
        result = await session.execute(stmt)
    except SQLAlchemyError as exc:
        raise ValidationError(
            f"数据源表不可读：{sourceTable}",
            details={"field": "sourceTable", "code": "SOURCE_TABLE_UNREADABLE"},
        ) from exc
    rows: list[SourceRow] = []
    for raw in result.mappings():
        orgCode = str(raw["org_code"] or "").strip()
        rowKey = str(raw["row_key"] or "").strip()
        payload = raw["payload"]
        if not orgCode or not rowKey or not isinstance(payload, dict):
            raise ValidationError(
                "源表行缺少 org_code/row_key 或 payload 非对象",
                details={"field": "sourceTable", "code": "SOURCE_ROW_INVALID"},
            )
        version = raw["source_version"]
        rows.append(
            SourceRow(
                orgCode=orgCode,
                rowKey=rowKey,
                payload=dict(payload),
                sourceVersion=str(version) if version is not None else None,
            )
        )
    return rows


def _recordToRead(payload: dict[str, Any]) -> DatasetRefreshRecordRead:
    return DatasetRefreshRecordRead(
        dataset_key=str(payload.get("datasetKey") or ""),
        run_no=int(payload.get("runNo") or 0),
        source_table=str(payload.get("sourceTable") or ""),
        source_version=str(payload.get("sourceVersion") or ""),
        refreshed_at=str(payload.get("refreshedAt") or ""),
        actor=str(payload.get("actor") or ""),
        organizations=[str(v) for v in (payload.get("organizations") or [])],
        row_count=int(payload.get("rowCount") or 0),
        added=int(payload.get("added") or 0),
        updated=int(payload.get("updated") or 0),
        removed=int(payload.get("removed") or 0),
        unchanged=int(payload.get("unchanged") or 0),
        source_digest=str(payload.get("sourceDigest") or ""),
    )


async def _refreshRows(
    session: AsyncSession, datasetKey: str
) -> list[AuditOutbox]:
    rows = (
        await session.execute(
            select(AuditOutbox)
            .where(
                AuditOutbox.entity_type == REFRESH_ENTITY_TYPE,
                AuditOutbox.event_type == REFRESH_EVENT_TYPE,
                AuditOutbox.payload["datasetKey"].astext == datasetKey,
            )
            .order_by(AuditOutbox.id.desc())
        )
    ).scalars().all()
    return list(rows)


async def listRefreshRecords(
    session: AsyncSession, datasetKey: str
) -> list[DatasetRefreshRecordRead]:
    rows = await _refreshRows(session, datasetKey)
    return [_recordToRead(dict(row.payload or {})) for row in rows]


async def getLatestRefreshRecord(
    session: AsyncSession, datasetKey: str
) -> dict[str, Any] | None:
    rows = (
        await session.execute(
            select(AuditOutbox)
            .where(
                AuditOutbox.entity_type == REFRESH_ENTITY_TYPE,
                AuditOutbox.event_type == REFRESH_EVENT_TYPE,
                AuditOutbox.payload["datasetKey"].astext == datasetKey,
            )
            .order_by(AuditOutbox.id.desc())
            .limit(1)
        )
    ).scalars().first()
    if rows is None:
        return None
    return dict(rows.payload or {})


async def refreshDatasetFromSource(
    session: AsyncSession,
    datasetKey: str,
    dto: AiApplicationDatasetRefreshRequest,
    actor: CurrentUser,
) -> DatasetRefreshRecordRead:
    """从隔离源表全量刷新指定 dataset_key（只读 SELECT，写入仅限该数据集）。"""
    await requireApplicationAdmin(session, actor)
    if not datasetKey or not datasetKey.strip():
        raise ValidationError("datasetKey 不能为空", details={"field": "datasetKey"})
    sourceTable = validateSourceTable(dto.source_table)

    sourceRows = await _readSourceRows(session, sourceTable)
    digest = sourceDigestOf(sourceRows)
    maxVersion = max(
        (row.sourceVersion for row in sourceRows if row.sourceVersion), default=None
    )
    sourceVersion = (dto.source_version or "").strip() or maxVersion or digest[:12]
    organizations = sorted({row.orgCode for row in sourceRows})

    existingRows = (
        await session.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == datasetKey
            )
        )
    ).scalars().all()
    existingByKey = {(row.org_code, row.row_key): row for row in existingRows}
    sourceKeys: set[tuple[str, str]] = set()
    now = datetime.now(UTC)
    added = updated = unchanged = removed = 0
    for item in sourceRows:
        key = (item.orgCode, item.rowKey)
        sourceKeys.add(key)
        current = existingByKey.get(key)
        if current is None:
            session.add(
                AiApplicationDatasetRow(
                    dataset_key=datasetKey,
                    org_code=item.orgCode,
                    row_key=item.rowKey,
                    payload=item.payload,
                    created_by=actor.userId,
                    created_time=now,
                )
            )
            added += 1
        elif _canonical(current.payload or {}) != _canonical(item.payload):
            current.payload = item.payload
            current.created_by = actor.userId
            current.created_time = now
            updated += 1
        else:
            unchanged += 1
    for key, row in existingByKey.items():
        if key not in sourceKeys:
            await session.delete(row)
            removed += 1

    prior = await _refreshRows(session, datasetKey)
    runNo = max((int((row.payload or {}).get("runNo") or 0) for row in prior), default=0) + 1
    recordPayload: dict[str, Any] = {
        "datasetKey": datasetKey,
        "runNo": runNo,
        "sourceTable": sourceTable,
        "sourceVersion": sourceVersion,
        "refreshedAt": now.isoformat(),
        "actor": actor.userId,
        "organizations": organizations,
        "rowCount": len(sourceRows),
        "added": added,
        "updated": updated,
        "removed": removed,
        "unchanged": unchanged,
        "sourceDigest": digest,
    }
    session.add(
        AuditOutbox(
            event_type=REFRESH_EVENT_TYPE,
            entity_type=REFRESH_ENTITY_TYPE,
            entity_id=None,
            actor=actor.userId,
            actor_departments=tuple(actor.departments or []),
            payload=recordPayload,
            created_at=now,
        )
    )
    await session.commit()

    from app.services.ai_application_runtime import invalidateDatasetCache

    invalidateDatasetCache(datasetKey)
    return _recordToRead(recordPayload)


async def countDatasetRows(session: AsyncSession, datasetKey: str) -> int:
    value = (
        await session.execute(
            select(func.count())
            .select_from(AiApplicationDatasetRow)
            .where(AiApplicationDatasetRow.dataset_key == datasetKey)
        )
    ).scalar_one()
    return int(value)
