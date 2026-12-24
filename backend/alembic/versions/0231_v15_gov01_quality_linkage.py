"""0231：V1.5.1 GOV-01 · 数据、本体与知识质量联查的质量问题台账。

背景
----
GOV-01（B 线第三批）把**数据 / 本体 / 知识**三域的质量问题联成一张台账：
同一**统一对象标识**（ONT-07 的 ``ontology_object_key`` 口径）上的问题，
按「对象 + 规则 + 版本」去重，可认领、可整改、可复检关闭、可追溯复发。

三张新表
--------
- ``gov_quality_scan_batch``
  一次**扫描批次**一行：批次号、起止、发起人、终态、**逐类检查状态**。
  ⚠️ 它是「**检查未运行**与**零问题**分开显示」的唯一依据 ——
  只看问题表无法区分「该类跑了且零问题」与「该类根本没跑」。

- ``gov_quality_issue``
  一行 = **一个对象在一个规则上的一个版本**上的质量问题。
  ⚠️ 唯一约束 ``(object_key, rule_key, version_key)`` ⇒ **同一对象同规则同版本
  重复扫描不产生第二条问题、也不重复派发**（这是「无重复派发」的 DB 层保证）。

- ``gov_quality_issue_event``
  问题**状态流水**（追加写）⇒ 「**关闭有证明**」与「**问题复发可追溯**」。

⚠️ **只保存必要标识**
--------------------
本迁移的表只存**标识级**信息：对象键 / 规则键 / 版本键 / 责任归属 / 证据标识
（类名、文档 id、规则码……）。

**不存任何受限原文**（文档正文、答案正文、指标公式、连接串一律不入库）。

⚠️ **迁移号编排**
----------------
本迁移 ``down_revision = "0230"`` ⇒ 链为
``0231 → 0230 → 0229 → 0228 → 0227 → 0226``（**单 head**）。

⚠️ **存量行零改写**：只新建三张表，不动任何既有表 / 行。

downgrade
---------
删三张新表。

⚠️ **不静默删数据**：这三张表里有行 ⇒ 拒绝降级（响亮失败）；
空表才正常降级（本包不在生产启用 ⇒ 生产为空表）。

Revision ID: 0231；down_revision: "0230"

Create Date: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0231"
down_revision = "0230"
branch_labels = None
depends_on = None

_JSONB = postgresql.JSONB(astext_type=postgresql.TEXT())

#: downgrade 守卫：这三张表里有行 ⇒ 拒绝降级（不静默删人工决定）。
_GUARDED_TABLES = ("gov_quality_issue_event", "gov_quality_issue", "gov_quality_scan_batch")


def upgrade() -> None:
    op.create_table(
        "gov_quality_scan_batch",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("batch_no", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="COMPLETED",
            comment="COMPLETED / PARTIAL / FAILED",
        ),
        sa.Column(
            "category_states",
            _JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment=(
                "逐类检查状态：{category: {state: OK|FINDINGS|NOT_RUN|ERROR, "
                "issueCount, detail}}"
            ),
        ),
        sa.Column(
            "issue_counts",
            _JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="本批次问题对账：{created, updated, closed, reopened}",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_gov_quality_scan_batch"),
        sa.UniqueConstraint("batch_no", name="uq_gov_quality_scan_batch_no"),
        sa.CheckConstraint(
            "status IN ('COMPLETED','PARTIAL','FAILED')",
            name="ck_gov_quality_scan_batch_status",
        ),
    )
    op.create_index(
        "ix_gov_quality_scan_batch_started",
        "gov_quality_scan_batch",
        ["started_at"],
    )

    op.create_table(
        "gov_quality_issue",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("object_key", sa.String(length=200), nullable=False),
        sa.Column("object_kind", sa.String(length=24), nullable=False),
        sa.Column("rule_key", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("version_key", sa.String(length=64), nullable=False),
        sa.Column(
            "severity",
            sa.String(length=10),
            nullable=False,
            server_default="MEDIUM",
            comment="HIGH / MEDIUM / LOW / INFO",
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("owner", sa.String(length=100), nullable=True),
        sa.Column("responsible_user", sa.String(length=100), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="OPEN",
            comment="OPEN / IN_PROGRESS / RESOLVED / CLOSED",
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "occurrence_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("first_batch_no", sa.String(length=64), nullable=False),
        sa.Column("last_batch_no", sa.String(length=64), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("close_evidence", _JSONB, nullable=True),
        sa.Column("evidence", _JSONB, nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_gov_quality_issue"),
        sa.UniqueConstraint(
            "object_key",
            "rule_key",
            "version_key",
            name="uq_gov_quality_issue_object_rule_version",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN','IN_PROGRESS','RESOLVED','CLOSED')",
            name="ck_gov_quality_issue_status",
        ),
        sa.CheckConstraint(
            "severity IN ('HIGH','MEDIUM','LOW','INFO')",
            name="ck_gov_quality_issue_severity",
        ),
    )
    op.create_index(
        "ix_gov_quality_issue_status", "gov_quality_issue", ["status"]
    )
    op.create_index(
        "ix_gov_quality_issue_category", "gov_quality_issue", ["category"]
    )
    op.create_index("ix_gov_quality_issue_owner", "gov_quality_issue", ["owner"])

    op.create_table(
        "gov_quality_issue_event",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("issue_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=24), nullable=False),
        sa.Column("batch_no", sa.String(length=64), nullable=True),
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column("detail", _JSONB, nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_gov_quality_issue_event"),
        sa.ForeignKeyConstraint(
            ["issue_id"],
            ["gov_quality_issue.id"],
            name="fk_gov_quality_event_issue",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "event_type IN ('DETECTED','ACKNOWLEDGED','IN_PROGRESS','RESOLVED',"
            "'RECHECK_CLOSED','REOPENED','REVIEWED')",
            name="ck_gov_quality_issue_event_type",
        ),
    )
    op.create_index(
        "ix_gov_quality_issue_event_issue",
        "gov_quality_issue_event",
        ["issue_id", "created_time"],
    )


def downgrade() -> None:
    for table in _GUARDED_TABLES:
        count = op.get_bind().execute(
            sa.text(f"SELECT count(*) FROM {table}")  # noqa: S608 -- 常量表名
        ).scalar_one()
        if count:
            raise RuntimeError(
                f"拒绝降级：{table} 里还有 {count} 行 —— "
                "先导出并人工确认（不静默删数据）"
            )
    op.drop_index(
        "ix_gov_quality_issue_event_issue", table_name="gov_quality_issue_event"
    )
    op.drop_table("gov_quality_issue_event")
    op.drop_index("ix_gov_quality_issue_owner", table_name="gov_quality_issue")
    op.drop_index("ix_gov_quality_issue_category", table_name="gov_quality_issue")
    op.drop_index("ix_gov_quality_issue_status", table_name="gov_quality_issue")
    op.drop_table("gov_quality_issue")
    op.drop_index(
        "ix_gov_quality_scan_batch_started", table_name="gov_quality_scan_batch"
    )
    op.drop_table("gov_quality_scan_batch")
