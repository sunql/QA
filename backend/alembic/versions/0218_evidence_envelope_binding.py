"""0218：证据信封（资产 / 版本 / 片段 / 原件指针 / 定位符）+ 绑定执行号（P1-03.V1.3 A03）。

背景（A03.02「T05 文档证据绑定资产、版本、片段、原件指针」）：

存量 ``evidence`` 表只能记「这条证据来自哪条 SQL / 哪个 wiki 页」，**记不下**
「这条证据说的是哪份资产的哪一版的哪一段，原件在哪，页框/单元格在哪」。
⇒ 文档型证据无法「逐条回查原文」⇒ 换版后无法证明旧引用仍指旧版。

本迁移（**只加列，不回填、不改存量行**）：

``evidence`` 新增 6 列：

============  =====================  ==================================
列            类型                   含义
============  =====================  ==================================
asset_id      VARCHAR(128)          资产键（文档 ``document_id`` / 数据表键）
version_id    INTEGER               版本（``document_version.id``）
segment_id    VARCHAR(128)          片段（``document_block.block_id`` / chunk_id）
original_pointer VARCHAR(512)      原件指针快照（``document_version.source_key``）
step_id       VARCHAR(64)           执行内的**步骤** id（多步逐步关联）
locator       JSONB                 定位符（PDF 页框+坐标系 / Excel 页签+单元格
                                    +图片哈希+引用锚点 / 图像锚点）
============  =====================  ==================================

``claim_evidence`` 新增 2 列：

- ``execution_id``（UUID）：**绑定发生时**的执行号 —— 数字结论与规则结论
  按「执行号 + 步骤号」关联的连接键；
- ``step_id``（VARCHAR(64)）：绑定时的步骤 id（同一步重试 ⇒ 同一步覆盖语义
  由「同一对 (claim, evidence) 只绑一次」保证，不产生第二份绑定）。

⚠️ **不回填**：存量行的这 8 列恒 NULL = **未知**（不是「没有出处」）。
消费侧必须把 NULL 读作 unknown，不得默认「当前版」。

Revision ID: 0218；down_revision: "0217"（D04 · P1-07 的 ``0217_session_usage_execution_id``
先落地；本包在 D04 之后合入 main ⇒ 编号不冲突）。

Create Date: 2026-12-17
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0218"
down_revision = "0217"
branch_labels = None
depends_on = None

_EVIDENCE = "evidence"
_CLAIM_EVIDENCE = "claim_evidence"


def upgrade() -> None:
    op.add_column(
        _EVIDENCE,
        sa.Column("asset_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        _EVIDENCE,
        sa.Column("version_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        _EVIDENCE,
        sa.Column("segment_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        _EVIDENCE,
        sa.Column("original_pointer", sa.String(length=512), nullable=True),
    )
    op.add_column(
        _EVIDENCE,
        sa.Column("step_id", sa.String(length=64), nullable=True),
    )
    op.add_column(
        _EVIDENCE,
        sa.Column(
            "locator",
            postgresql.JSONB(none_as_null=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_evidence_version_id",
        _EVIDENCE,
        ["version_id"],
        postgresql_where=sa.text("version_id IS NOT NULL"),
    )
    op.create_index(
        "ix_evidence_asset_id",
        _EVIDENCE,
        ["asset_id"],
        postgresql_where=sa.text("asset_id IS NOT NULL"),
    )

    op.add_column(
        _CLAIM_EVIDENCE,
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.add_column(
        _CLAIM_EVIDENCE,
        sa.Column("step_id", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_claim_evidence_execution_id",
        _CLAIM_EVIDENCE,
        ["execution_id"],
        postgresql_where=sa.text("execution_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_claim_evidence_execution_id", table_name=_CLAIM_EVIDENCE)
    op.drop_column(_CLAIM_EVIDENCE, "step_id")
    op.drop_column(_CLAIM_EVIDENCE, "execution_id")

    op.drop_index("ix_evidence_asset_id", table_name=_EVIDENCE)
    op.drop_index("ix_evidence_version_id", table_name=_EVIDENCE)
    op.drop_column(_EVIDENCE, "locator")
    op.drop_column(_EVIDENCE, "step_id")
    op.drop_column(_EVIDENCE, "original_pointer")
    op.drop_column(_EVIDENCE, "segment_id")
    op.drop_column(_EVIDENCE, "version_id")
    op.drop_column(_EVIDENCE, "asset_id")
