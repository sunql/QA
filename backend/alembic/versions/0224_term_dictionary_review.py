"""0224：术语字典候选 / 待审状态机 + 版本 / 生效日 / 回滚 / 评测编号（V1.4 缺口修复线 2）。

背景（ONT-06 ``gap-ticket.md`` · T07/E10 登记的缺口 C11）
------------------------------------------------------
``term_dictionary`` 此前只有「admin 直接建 / 删」一条路：``POST /api/v1/term-dictionary``
挂 ``requireAdmin``，写入**即**进 NL2SQL 计划 prompt ⇒ 等于「未经确认即发布」。
缺口登记原文：「没有 ``candidate/draft → 待审 → 授权人确认 → 发布`` 状态机；
没有 版本/生效日/回滚 与评测编号绑定」。

本迁移只补**技术底座**（不代签、不发布任何术语）：

- ``status``：``APPROVED`` / ``PENDING_REVIEW`` / ``REJECTED`` / ``SUPERSEDED``；
  存量行一律 ``APPROVED``（**旧语义不变**：存量词条仍照旧进 prompt）。
- ``version``：同一术语的版本号（配合唯一键 ``(term, version)``）。
- ``effective_from`` / ``effective_to``：生效窗口（回滚 = 关掉当前版本、恢复上一版）。
- ``evaluation_ref``：**评测编号**（确认发布时必须绑定 ⇒ 发布与评测留痕同生）。
- ``submitted_by/at`` / ``reviewed_by/at`` / ``review_note``：候选提交与授权确认留痕。
- ``superseded_by_id``：被顶替的版本指向新版本（回滚链）。

唯一键：``uq_term_dictionary_term`` → ``uq_term_dictionary_term_version``。
理由：**回滚必须有历史版本可回**（同一术语的多版本要能并存）⇒ 唯一键必须含版本。
旧数据的 ``(term, version=1)`` 仍然唯一 ⇒ **旧数据兼容、零数据改写**。

可逆性：downgrade 逆序删列 / 删约束，并把唯一键还原成 ``uq_term_dictionary_term``。
⚠️ 若届时同一术语存在**多版本**（只有走过「确认新版本」才会出现），还原唯一键会因
重复而失败 —— 这是**有意的**：downgrade **不静默删数据**，需要业务先裁决保留哪一版。

Revision ID: 0224；down_revision: "0223"。

⚠️ **迁移号编排**（2026-12-21 修订）：本迁移**不是** 0222 —— 0222 归 P1-08
（PR #270，`0222_ai_applications.py`）、0223 归接线消费线
（`fix/v14-batch47-wiring`，`0223_v14_wiring_execution_context.py`）。
合并后的链：``0224 → 0223 → 0222 → 0221``（**单 head**）。
⇒ 本迁移的**前置条件**是那两条线先合入 main；在此之前本地链缺号，
`alembic upgrade head` 会因找不到 0223 而失败（**编排顺序问题，不是本迁移缺陷**）。

Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0224"
down_revision = "0223"
branch_labels = None
depends_on = None

_TABLE = "term_dictionary"


def upgrade() -> None:
    # 1) 状态与版本（存量行 = APPROVED / version=1 ⇒ 旧语义逐字不变）。
    op.add_column(
        _TABLE,
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'APPROVED'"),
            comment="术语状态：APPROVED/PENDING_REVIEW/REJECTED/SUPERSEDED",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
            comment="同一术语的版本号（唯一键含版本 ⇒ 可并存历史版本）",
        ),
    )
    # 2) 生效窗口（回滚 = 当前版本 effective_to 关闭 + 上一版恢复）。
    op.add_column(
        _TABLE,
        sa.Column(
            "effective_from",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="生效起始时刻（NULL = 立即生效）",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "effective_to",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="生效截止时刻（NULL = 仍在生效；非空 = 已失效/被顶替）",
        ),
    )
    # 3) 评测编号绑定（发布与评测留痕同生）。
    op.add_column(
        _TABLE,
        sa.Column(
            "evaluation_ref",
            sa.String(length=128),
            nullable=True,
            comment="评测编号（确认发布时必填：发布必须有评测留痕）",
        ),
    )
    # 4) 候选提交与授权确认留痕。
    op.add_column(
        _TABLE,
        sa.Column(
            "submitted_by",
            sa.String(length=64),
            nullable=True,
            comment="候选提交人",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="候选提交时刻",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "reviewed_by",
            sa.String(length=64),
            nullable=True,
            comment="授权确认人（谁有权确认 = 待业务裁决）",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="授权确认时刻",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "review_note",
            sa.Text(),
            nullable=True,
            comment="确认 / 拒绝 / 回滚的说明",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "superseded_by_id",
            sa.BigInteger(),
            nullable=True,
            comment="顶替本版本的新版本 id（回滚链）",
        ),
    )
    op.create_foreign_key(
        "fk_term_dictionary_superseded_by",
        _TABLE,
        _TABLE,
        ["superseded_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # 5) 唯一键：term → (term, version)（回滚要能并存历史版本）。
    op.drop_constraint("uq_term_dictionary_term", _TABLE, type_="unique")
    op.create_unique_constraint(
        "uq_term_dictionary_term_version", _TABLE, ["term", "version"]
    )
    # 6) 约束（状态机 + 生效窗口 + 留痕完整性）。
    op.create_check_constraint(
        "ck_term_dictionary_status",
        _TABLE,
        "status IN ('APPROVED','PENDING_REVIEW','REJECTED','SUPERSEDED')",
    )
    op.create_check_constraint(
        "ck_term_dictionary_version", _TABLE, "version >= 1"
    )
    op.create_check_constraint(
        "ck_term_dictionary_reviewed",
        _TABLE,
        "reviewed_by IS NULL OR reviewed_at IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_term_dictionary_effective_range",
        _TABLE,
        "effective_to IS NULL OR effective_from IS NULL "
        "OR effective_to > effective_from",
    )
    op.create_check_constraint(
        "ck_term_dictionary_pending_review",
        _TABLE,
        "status <> 'PENDING_REVIEW' OR submitted_at IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint("ck_term_dictionary_pending_review", _TABLE, type_="check")
    op.drop_constraint("ck_term_dictionary_effective_range", _TABLE, type_="check")
    op.drop_constraint("ck_term_dictionary_reviewed", _TABLE, type_="check")
    op.drop_constraint("ck_term_dictionary_version", _TABLE, type_="check")
    op.drop_constraint("ck_term_dictionary_status", _TABLE, type_="check")
    # 还原 term 唯一键：若同一术语已有多版本 ⇒ 此处**响亮失败**（不静默删数据）。
    op.drop_constraint("uq_term_dictionary_term_version", _TABLE, type_="unique")
    op.create_unique_constraint("uq_term_dictionary_term", _TABLE, ["term"])
    op.drop_constraint("fk_term_dictionary_superseded_by", _TABLE, type_="foreignkey")
    op.drop_column(_TABLE, "superseded_by_id")
    op.drop_column(_TABLE, "review_note")
    op.drop_column(_TABLE, "reviewed_at")
    op.drop_column(_TABLE, "reviewed_by")
    op.drop_column(_TABLE, "submitted_at")
    op.drop_column(_TABLE, "submitted_by")
    op.drop_column(_TABLE, "evaluation_ref")
    op.drop_column(_TABLE, "effective_to")
    op.drop_column(_TABLE, "effective_from")
    op.drop_column(_TABLE, "version")
    op.drop_column(_TABLE, "status")
