#!/usr/bin/env python3
"""V1.5.1 ONT-08 · **效果基线**真跑脚本（首轮基线口径）。

为什么要有这个脚本
------------------
「首轮用于**建立基线**，**不虚设准确率**」⇒ 基线数字必须来自**真跑**：
固定语料（采购三表 + 两份制度）+ 固定真值集（``modeling_truth``）+ 真实模型
⇒ 推荐 / 正确 / 遗漏 / 误判 / 采纳率 / 耗时**全部可复算**。

⚠️ **脚本不写死任何数字**：跑出什么就是什么 ⇒ 模型差就显示差。

用法
----
    cd backend
    DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v153d" \
    MODEL_API_BASE="http://127.0.0.1:8888/v1" \
    MODEL_API_KEY="..." \
    MODEL_NAME="Qwen4-35B-A3B-4bit" \
      python ../Harness/changes/2026-12-24-v15-ont08/tools/baseline_run.py

输出：JSON（``metrics`` + ``candidates`` + ``run``）⇒ 可直接贴进 ``baseline.md``。

⚠️ **只跑隔离测试库**（脚本会写库）。
⚠️ 首次运行前目标库须已 ``alembic upgrade head``（**空库无版本号 ⇒ 直接
   downgrade / 建表会报非法目标**——RULE-01 踩过）。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

#: **固定语料**：采购三表（结构快照 ⇒ 抽取输入只带标识）。
FIXED_TABLES: list[dict[str, Any]] = [
    {
        "tableName": "T_PO",
        "primaryKeys": ["PO_NO"],
        "foreignKeys": [
            {"columnName": "SUPPLIER_CODE", "refTable": "T_SUPPLIER"},
        ],
        "columns": [
            {"columnName": "PO_NO", "dataType": "VARCHAR"},
            {"columnName": "SUPPLIER_CODE", "dataType": "VARCHAR"},
            {"columnName": "ORDER_DATE", "dataType": "DATE"},
            {"columnName": "ORDER_AMOUNT", "dataType": "NUMBER"},
            {"columnName": "ORDER_STATUS", "dataType": "VARCHAR"},
        ],
    },
    {
        "tableName": "T_PO_ITEM",
        "primaryKeys": ["ITEM_ID"],
        "foreignKeys": [
            {"columnName": "PO_NO", "refTable": "T_PO"},
        ],
        "columns": [
            {"columnName": "ITEM_ID", "dataType": "VARCHAR"},
            {"columnName": "PO_NO", "dataType": "VARCHAR"},
            {"columnName": "ITEM_CODE", "dataType": "VARCHAR"},
            {"columnName": "QUANTITY", "dataType": "NUMBER"},
            {"columnName": "UNIT_PRICE", "dataType": "NUMBER"},
        ],
    },
    {
        "tableName": "T_SUPPLIER",
        "primaryKeys": ["SUPPLIER_CODE"],
        "foreignKeys": [],
        "columns": [
            {"columnName": "SUPPLIER_CODE", "dataType": "VARCHAR"},
            {"columnName": "SUPPLIER_NAME", "dataType": "VARCHAR"},
            {"columnName": "CONTACT", "dataType": "VARCHAR"},
        ],
    },
]

#: **固定制度语料**（只带 id + 版本 ⇒ 不复制正文）。
FIXED_DOCUMENTS: list[dict[str, str]] = [
    {"documentId": "PROC-POLICY-2026", "documentName": "采购管理制度", "version": "v1.0"},
    {"documentId": "PROC-SUPPLIER-EVAL-2026", "documentName": "供应商评价办法", "version": "v1.0"},
]

ADMIN_USERNAME = "ont08-baseline-admin"

#: 固定语料的数据源 / 发现源名（复跑时复用同名行 ⇒ 幂等）。
SOURCE_NAME = "ONT-08 基线源"


async def _seed(session: Any) -> dict[str, int]:
    """种固定语料 + 管理员 + 数据源 + 发现源 + 快照 + 模型配置。

    ⚠️ **幂等**：复跑时**复用**同名行（用户名 / 源名 / 文档 id 都有唯一约束）
    ⇒ 脚本可反复跑，不会因「第二次插不进去」而炸。
    """
    from sqlalchemy import select

    from app.domain.discovery_models import DiscoverySource, MetadataSnapshot
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import (
        DataSource,
        DocumentCatalog,
        LlmConfig,
    )
    from app.infrastructure.security.crypto import encryptApiKey
    from app.models.rbac import Role, User, UserRole

    role = (
        await session.execute(select(Role).where(Role.code == "admin"))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code="admin", name="admin")
        session.add(role)
        await session.flush()
    user = (
        await session.execute(select(User).where(User.username == ADMIN_USERNAME))
    ).scalar_one_or_none()
    if user is None:
        user = User(username=ADMIN_USERNAME, display_name=ADMIN_USERNAME)
        session.add(user)
        await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))

    datasource = (
        await session.execute(
            select(DataSource).where(DataSource.name == SOURCE_NAME)
        )
    ).scalar_one_or_none()
    if datasource is None:
        datasource = DataSource(
            name=SOURCE_NAME,
            type="oracle",
            host="127.0.0.1",
            port=1521,
            database_name="baseline",
            username="baseline",
            password_encrypted="x",
            is_active=True,
            is_default=False,
        )
        session.add(datasource)
        await session.flush()

    source = (
        await session.execute(
            select(DiscoverySource).where(DiscoverySource.name == SOURCE_NAME)
        )
    ).scalar_one_or_none()
    if source is None:
        source = DiscoverySource(
            name=SOURCE_NAME,
            datasource_id=datasource.id,
            owner="baseline",
            access_policy={"mode": "READ_ONLY"},
        )
        session.add(source)
        await session.flush()

    schemaHash = hashlib.sha256(
        json.dumps(FIXED_TABLES, sort_keys=True).encode()
    ).hexdigest()
    snapshot = (
        await session.execute(
            select(MetadataSnapshot)
            .where(MetadataSnapshot.source_id == source.id)
            .order_by(MetadataSnapshot.captured_at.desc())
            .limit(1)
        )
    ).scalars().first()
    if snapshot is None:
        snapshot = MetadataSnapshot(source_id=source.id, schema_hash=schemaHash)
        session.add(snapshot)
    snapshot.schema_hash = schemaHash
    snapshot.snapshot_json = {"schemaVersion": "v2", "tables": FIXED_TABLES}
    snapshot.table_count = len(FIXED_TABLES)
    snapshot.column_count = sum(len(t["columns"]) for t in FIXED_TABLES)

    for doc in FIXED_DOCUMENTS:
        catalog = (
            await session.execute(
                select(DocumentCatalog).where(
                    DocumentCatalog.document_id == doc["documentId"]
                )
            )
        ).scalar_one_or_none()
        if catalog is None:
            catalog = DocumentCatalog(
                document_id=doc["documentId"],
                document_name=doc["documentName"],
                document_type="POLICY",
                version=doc["version"],
                status="ACTIVE",
                security_level="L1",
                ai_context_enabled=True,
            )
            session.add(catalog)
            await session.flush()
        else:
            catalog.status = "ACTIVE"
            catalog.security_level = "L1"
            catalog.ai_context_enabled = True
        version = (
            await session.execute(
                select(DocumentVersion).where(
                    DocumentVersion.catalog_id == catalog.id,
                    DocumentVersion.version_label == doc["version"],
                )
            )
        ).scalars().first()
        if version is None:
            session.add(
                DocumentVersion(
                    catalog_id=catalog.id,
                    version_no=1,
                    version_label=doc["version"],
                    source_key=f"{doc['documentId']}/{doc['version']}",
                )
            )

    # ⚠️ **隔离模型**：其余 active 的 LlmConfig（测试库里常残留别的行的假配置）
    # 会被 ``_resolveConfig`` 按 id 最小先选中 ⇒ 拿到不可解密的密文 ⇒ 整轮 500。
    # ⇒ 本脚本**停用**其它 active 配置（不改它们的密文，只改 is_active）。
    modelName = os.environ.get("MODEL_NAME", "Qwen4-35B-A3B-4bit")
    others = (
        (
            await session.execute(
                select(LlmConfig).where(LlmConfig.is_active.is_(True))
            )
        )
        .scalars()
        .all()
    )
    for other in others:
        other.is_active = False
    # ⚠️ ``model_name`` 有唯一约束 ⇒ 复跑时**复用**同名行（改端点 / 密文），
    # 而不是插第二条。
    existing = (
        await session.execute(
            select(LlmConfig).where(LlmConfig.model_name == modelName)
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            LlmConfig(
                model_name=modelName,
                provider="openai_compatible_proxy",
                api_endpoint=os.environ.get(
                    "MODEL_API_BASE", "http://127.0.0.1:8888/v1"
                ),
                api_key_encrypted=encryptApiKey(os.environ.get("MODEL_API_KEY", "")),
                cost_per_1k_input=Decimal("0"),
                cost_per_1k_output=Decimal("0"),
                is_active=True,
                capability_type="chat",
            )
        )
    else:
        existing.provider = "openai_compatible_proxy"
        existing.api_endpoint = os.environ.get(
            "MODEL_API_BASE", "http://127.0.0.1:8888/v1"
        )
        existing.api_key_encrypted = encryptApiKey(os.environ.get("MODEL_API_KEY", ""))
        existing.is_active = True
        existing.capability_type = "chat"
    await session.commit()
    await session.refresh(user)
    return {"userId": user.id, "sourceId": source.id}


async def main() -> int:  # noqa: C901 - 脚本线性流程
    from sqlalchemy import select

    from app.dependencies import CurrentUser
    from app.domain.ontology_modeling_models import ModelingCandidate
    from app.infrastructure.database import getSessionFactory
    from app.services.ontology_modeling.modeling_baseline import buildBaseline
    from app.services.ontology_modeling.modeling_scope import resolveScope
    from app.services.ontology_modeling.modeling_service import OntologyModelingService

    factory = getSessionFactory()
    async with factory() as session:
        ids = await _seed(session)
        actor = CurrentUser(
            userId=ADMIN_USERNAME,
            roles=("user", "admin"),
            departments=(),
            dbUserId=ids["userId"],
        )
        scope = await resolveScope(
            session,
            actor=actor,
            sourceId=ids["sourceId"],
            tableNames=None,
            documentIds=[doc["documentId"] for doc in FIXED_DOCUMENTS],
        )
        service = OntologyModelingService()
        result = await service.extractCandidates(
            session, scope=scope, actor=ADMIN_USERNAME, modelId=None
        )
        metrics = await buildBaseline(session, scopeKey=result.scope_key)
        rows = (
            (
                await session.execute(
                    select(ModelingCandidate)
                    .where(ModelingCandidate.scope_key == result.scope_key)
                    .order_by(ModelingCandidate.id)
                )
            )
            .scalars()
            .all()
        )
        payload = {
            "run": {
                "runId": result.run_id,
                "scopeKey": result.scope_key,
                "status": result.status,
                "candidateCount": result.candidate_count,
                "invalidCount": result.invalid_count,
                "promptTokens": result.prompt_tokens,
                "completionTokens": result.completion_tokens,
                "cost": str(result.cost),
                "elapsedMs": result.elapsed_ms,
                "errorDetail": result.error_detail,
            },
            "metrics": metrics.asDict(),
            "candidates": [
                {
                    "id": row.id,
                    "candidateType": row.candidate_type,
                    "targetKey": row.target_key,
                    "status": row.status,
                    "reason": row.reason,
                    "sourceRefs": list(row.source_refs or []),
                    "conflicts": list(row.conflicts or []),
                    "similarObjects": list(row.similar_objects or []),
                    "invalidReason": row.invalid_reason,
                }
                for row in rows
            ],
        }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
