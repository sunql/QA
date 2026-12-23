"""0229：服务健康采样与告警周期表（OPS-02 · V1.5.1 D 线）。

背景
----
OPS-02 要在既有 ``/api/v1/system/status``（三态、单次探测、无历史）之上补
「最近成功时间 / 告警去重 / 恢复记录」。这三件事都**需要历史**：最近成功时间
要翻历史采样，告警去重要知道「这个探针是否已经在一个打开的故障周期里」，
恢复记录要能回答「哪一次异常、什么时候恢复的」⇒ 本迁移加两张**只增**的表。

``service_health_probe_sample``
--------------------------------
一行 = 一次探针采样。

- ``probe_key`` + ``checked_at`` 联合支撑「最近成功时间」与「历史探针过期」；
- ``detail`` 只存**脱敏后**的摘要（无密码、无连接串、无敏感正文）；
- ``status`` CHECK 白名单（五态）⇒ 不会混进别的词汇。

``service_health_alert_episode``
--------------------------------
一行 = 一个探针的一次**故障周期**。

- ``(probe_key, episode_no)`` 唯一 ⇒ 同一探针的周期号不重复；
- ``alert_count`` / ``recovery_count`` ⇒ 去重证据（周期内多次异常只记 1 次告警）；
- ``external_delivery_count`` ⇒ **外发**次数（未获准外发 ⇒ 恒为 0）；
- ``alert_notified_at`` / ``recovery_notified_at`` ⇒ 通知**不重复**的证据。

⚠️ **存量行零改写**：本迁移只建表，不 UPDATE / DELETE 任何既有行。

⚠️ **迁移号编排（2026-12-23 顺延接线）**：``0228`` 已被 RULE-01 占用 ⇒ 本迁移
``down_revision = "0228"`` ⇒ 链为 ``0229 → 0228 → 0227 → 0226 → …``（单 head）。
（开发期曾用 ``down_revision="0227"`` 以避开未合入的 0228；0228 合并后**必须**接上，
否则 0228 与 0229 同从 0227 分叉 ⇒ **双 head**。）

downgrade
---------
删表。⚠️ **不静默删数据**：历史采样与告警周期会随表删除 ⇒ **回退前须先导出**
（导出责任在回退执行人）。

Revision ID: 0229；down_revision: "0228"

Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0229"
down_revision = "0228"
branch_labels = None
depends_on = None

_SAMPLE_TABLE = "service_health_probe_sample"
_EPISODE_TABLE = "service_health_alert_episode"
_SAMPLE_STATUS_CHECK = "ck_service_health_sample_status"
_EPISODE_STATUS_CHECK = "ck_service_health_episode_status"


def upgrade() -> None:
    op.create_table(
        _SAMPLE_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("probe_key", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_service_health_probe_sample"),
        sa.CheckConstraint(
            "status IN ('normal','abnormal','unknown','not_configured','disabled')",
            name=_SAMPLE_STATUS_CHECK,
        ),
    )
    op.create_index(
        "ix_service_health_probe_sample_probe_key",
        _SAMPLE_TABLE,
        ["probe_key"],
        unique=False,
    )
    op.create_index(
        "ix_service_health_probe_sample_checked_at",
        _SAMPLE_TABLE,
        ["checked_at"],
        unique=False,
    )

    op.create_table(
        _EPISODE_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("probe_key", sa.String(length=64), nullable=False),
        sa.Column("episode_no", sa.Integer(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sample_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(length=32), nullable=True),
        sa.Column("last_detail", sa.Text(), nullable=True),
        sa.Column("alert_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("recovery_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "external_delivery_count", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("alert_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recovery_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_service_health_alert_episode"),
        sa.UniqueConstraint(
            "probe_key", "episode_no", name="uq_service_health_episode_probe_no"
        ),
        sa.CheckConstraint(
            "last_status IS NULL OR last_status IN "
            "('normal','abnormal','unknown','not_configured','disabled')",
            name=_EPISODE_STATUS_CHECK,
        ),
    )
    op.create_index(
        "ix_service_health_alert_episode_probe_key",
        _EPISODE_TABLE,
        ["probe_key"],
        unique=False,
    )


def downgrade() -> None:
    # ⚠️ **不静默删数据**：历史采样与告警周期会随表删除 ⇒ 回退前须先导出。
    op.drop_index("ix_service_health_alert_episode_probe_key", table_name=_EPISODE_TABLE)
    op.drop_table(_EPISODE_TABLE)
    op.drop_index("ix_service_health_probe_sample_checked_at", table_name=_SAMPLE_TABLE)
    op.drop_index("ix_service_health_probe_sample_probe_key", table_name=_SAMPLE_TABLE)
    op.drop_table(_SAMPLE_TABLE)
