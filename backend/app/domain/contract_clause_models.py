"""抽取候选域：``contract_clause_candidate``（批 4a 图谱试点，迁移 0192）。

一行 = 一次 LLM 抽取出的合同条款候选。闭环：**抽取 → 候选落表 → 人工复核 →
只 ACCEPTED 入图**。候选可以「看起来有结论」，但复核通过前绝不进业务图。

## 约束（各有明确目的）

- **``catalog_id`` / ``version_id`` → RESTRICT**：证据链不悬空。版本行被删时
  必须先清候选 ⇒ ``document_service.deleteDocument`` 的级联序已补本表
  （按 ``catalog_id`` 删——两把 FK 都是 RESTRICT，按 catalog 删最稳）。
- **五态 CHECK**（``CANDIDATE / NEEDS_EVIDENCE / ACCEPTED / REJECTED / MERGED``）：
  绕过 ORM 的写入只能落进「看起来有状态、其实没人知道状态」的坏行。
- **``evidence_refs`` 非空**：空证据的候选 = 不可复核的结论 ⇒ 库层拒绝
  （照 G3/G4 的 ``ck_discovery_candidate_evidence_nonempty``）。
- **幂等唯一键** ``(version_id, COALESCE(clause_no, ''), content_hash)``：
  ``COALESCE`` 不可省——PG 的 UNIQUE 把 NULL 当互不相等，``clause_no`` 为
  NULL 的重抽取会无限重复落行（同 ``uq_discovery_profile_scope`` 的坑）。
- **四眼**：``reviewed_by != extracted_by`` 是跨列约束，CHECK 表达不了
  ⇒ 服务层拒绝（Task 5）；本表提供 ``extracted_by``（抽取触发人）与
  ``reviewed_by``（复核人）两列作为判定输入。

⚠️ **ORM ⇄ 迁移 0192 逐字对称**：CHECK 表达式、列注释、索引名、FK 名两边
必须一致（``alembic check`` 只比约束名不比式/注释 ⇒ 由
``test_contract_clause_migration.py`` 钉住）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin

#: 候选状态机常量（CHECK 与迁移 0192 逐字一致；0192 起五态）。
#: ⚠️ 改这里必须同步改迁移 0192 的 ``_STATUS_CHECK``——两处字符串逐字对称。
CANDIDATE_STATUS_CANDIDATE = "CANDIDATE"
CANDIDATE_STATUS_NEEDS_EVIDENCE = "NEEDS_EVIDENCE"
CANDIDATE_STATUS_ACCEPTED = "ACCEPTED"
CANDIDATE_STATUS_REJECTED = "REJECTED"
CANDIDATE_STATUS_MERGED = "MERGED"

#: CHECK 表达式（迁移 0192 逐字复刻）。
CANDIDATE_STATUS_CHECK = (
    "status IN ('CANDIDATE','NEEDS_EVIDENCE','ACCEPTED','REJECTED','MERGED')"
)
EVIDENCE_NONEMPTY_CHECK = (
    "jsonb_typeof(evidence_refs) = 'array' AND jsonb_array_length(evidence_refs) > 0"
)
CONFIDENCE_RANGE_CHECK = (
    "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)"
)
BLOCK_IDS_ARRAY_CHECK = "jsonb_typeof(block_ids) = 'array'"

# 列注释（迁移 0192 逐字复刻；单测 test_column_comments_match_orm 钉住）。
STATUS_COMMENT = (
    "0192，批 4a 图谱试点：候选状态（CANDIDATE / NEEDS_EVIDENCE / ACCEPTED / "
    "REJECTED / MERGED）"
)
BLOCK_IDS_COMMENT = "0192，批 4a 图谱试点：锚点 block id 数组（JSON 数组）"
EVIDENCE_COMMENT = (
    "0192，批 4a 图谱试点：证据引用（JSON 数组；引用抽取当时版本的证据；不得为空）"
)
EXTRACTED_BY_COMMENT = (
    "0192，批 4a 图谱试点：抽取触发人（四眼：reviewed_by != extracted_by）"
)
REVIEWED_BY_COMMENT = (
    "0192，批 4a 图谱试点：复核人（四眼：必须与 extracted_by 不同）"
)
CONTENT_HASH_COMMENT = (
    "0192，批 4a 图谱试点：条款内容 SHA-256（幂等唯一键成员）"
)


class ContractClauseCandidate(Base, TimestampMixin):
    """合同条款抽取候选（批 4a）；只 ACCEPTED 入图。"""

    __tablename__ = "contract_clause_candidate"

    __table_args__ = (
        # 幂等：同版本 + 同条款号 + 同内容只允许一行。`COALESCE` 不可省 ——
        # clause_no 可空，PG 的 UNIQUE 把 NULL 当互不相等 ⇒ 直建唯一索引等于没建
        # （同 uq_discovery_profile_scope 的坑）。ORM 与迁移 0192 双向一致。
        sa.Index(
            "uq_contract_clause_candidate_scope",
            "version_id",
            sa.text("COALESCE(clause_no, '')"),
            "content_hash",
            unique=True,
        ),
        sa.CheckConstraint(CANDIDATE_STATUS_CHECK, name="ck_contract_clause_candidate_status"),
        sa.CheckConstraint(
            EVIDENCE_NONEMPTY_CHECK,
            name="ck_contract_clause_candidate_evidence_nonempty",
        ),
        sa.CheckConstraint(
            CONFIDENCE_RANGE_CHECK,
            name="ck_contract_clause_candidate_confidence_range",
        ),
        sa.CheckConstraint(
            BLOCK_IDS_ARRAY_CHECK,
            name="ck_contract_clause_candidate_block_ids_array",
        ),
        sa.ForeignKeyConstraint(
            ["catalog_id"],
            ["document_catalog.id"],
            name="fk_contract_clause_candidate_catalog",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_contract_clause_candidate_version",
            ondelete="RESTRICT",
        ),
        sa.Index("ix_contract_clause_candidate_catalog", "catalog_id"),
        sa.Index("ix_contract_clause_candidate_version", "version_id"),
        sa.Index("ix_contract_clause_candidate_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 所属文档目录（RESTRICT：删目录前必须先清候选）
    catalog_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 抽取当时的业务版本（RESTRICT：候选证据锚定该版本）
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 候选状态（五态；复核通过前不入图）
    status: Mapped[str] = mapped_column(
        sa.String(20),
        nullable=False,
        default=CANDIDATE_STATUS_CANDIDATE,
        server_default=sa.text("'CANDIDATE'"),
        comment=STATUS_COMMENT,
    )
    #: 条款号（如 5.2；可空——部分条款无编号）
    clause_no: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 条款类型（obligation / penalty / payment / date / other）
    clause_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    #: 条款标题
    title: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    #: 条款正文（抽取原文）
    content: Mapped[str] = mapped_column(sa.Text, nullable=False)
    #: 金额（抽取原文；不解析为数值，保留原始表述）
    amount: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 日期（抽取原文；不解析为 date，保留原始表述）
    effective_date: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 供应商（抽取原文，与 BusinessEntity key 对照）
    counterparty: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    #: 合同编号（抽取所得；批 5a：跨文档识别同一事实的稳定标识；可空）
    contract_no: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 页码锚点（NULL = 无页概念/未定位）
    page_number: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    #: 锚点 block id 数组（JSON 数组；空数组允许 = 尚未定位块）
    block_ids: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB,
        nullable=False,
        default=list,
        server_default=sa.text("'[]'::jsonb"),
        comment=BLOCK_IDS_COMMENT,
    )
    #: LLM 置信度 [0, 1]（NULL = 模型未给出）
    confidence: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    #: 抽取模型标识
    llm_model: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 证据引用（JSON 数组，不得为空；引用抽取当时版本的证据）
    evidence_refs: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB,
        nullable=False,
        comment=EVIDENCE_COMMENT,
    )
    #: 抽取触发人（四眼判定输入：reviewed_by != extracted_by）
    extracted_by: Mapped[str | None] = mapped_column(
        sa.String(64), nullable=True, comment=EXTRACTED_BY_COMMENT
    )
    #: 复核人（四眼判定输入：必须与 extracted_by 不同）
    reviewed_by: Mapped[str | None] = mapped_column(
        sa.String(64), nullable=True, comment=REVIEWED_BY_COMMENT
    )
    #: 复核时间（NULL = 未复核）
    reviewed_time: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    #: 条款内容 SHA-256（幂等唯一键成员）
    content_hash: Mapped[str] = mapped_column(
        sa.String(64), nullable=False, comment=CONTENT_HASH_COMMENT
    )

    def __repr__(self) -> str:
        return (
            f"<ContractClauseCandidate id={self.id} catalog={self.catalog_id} "
            f"clause={self.clause_no or '*'} status={self.status}>"
        )
