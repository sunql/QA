"""OPS-02 服务健康采样与告警周期（V1.5.1 · D 线）。

两张表：

``service_health_probe_sample``
    每次探测一行（**追加写**）⇒ 「最近成功时间」「历史探针过期」都从它推导。
    采样只保留摘要级信息：状态、耗时、观测值、**脱敏后**的详情。

``service_health_alert_episode``
    一个探针的一次**故障周期**一行 ⇒ 告警去重（周期内只告警一次）与
    恢复通知（只发一次）都靠它；``external_delivery_count`` 记录**外发**
    次数（未获准外发 ⇒ 恒为 0）。

⚠️ 两张表都**不含**密码、连接串、Bearer 令牌或业务敏感正文。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    CheckConstraint,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk

#: 状态取值（与 ``app.services.ops_health.vocabulary`` 一致）。
_STATUS_VALUES = ("normal", "abnormal", "unknown", "not_configured", "disabled")


class ServiceHealthProbeSample(Base):
    """一次探针采样（追加写）。"""

    __tablename__ = "service_health_probe_sample"
    # ⚠️ **ORM ⇄ 迁移 0229 逐字对称**：CHECK 表达式、约束名两边必须一致
    # （守卫 `test_orm_check_constraints` 断言 DB 有 ⇒ ORM 必须声明，
    #  否则 alembic autogenerate 会提议 DROP）。
    __table_args__ = (
        CheckConstraint(
            "status IN ('normal','abnormal','unknown','not_configured','disabled')",
            name="ck_service_health_sample_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    probe_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<ServiceHealthProbeSample probe={self.probe_key!r} "
            f"status={self.status!r} at={self.checked_at!r}>"
        )


class ServiceHealthAlertEpisode(Base):
    """一个探针的一次故障周期（告警去重 + 恢复记录）。"""

    __tablename__ = "service_health_alert_episode"
    __table_args__ = (
        UniqueConstraint(
            "probe_key", "episode_no", name="uq_service_health_episode_probe_no"
        ),
        # ⚠️ **ORM ⇄ 迁移 0229 逐字对称**（见上）。
        CheckConstraint(
            "last_status IS NULL OR last_status IN "
            "('normal','abnormal','unknown','not_configured','disabled')",
            name="ck_service_health_episode_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    probe_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    episode_no: Mapped[int] = mapped_column(Integer, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_sample_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    alert_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recovery_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    external_delivery_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    alert_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    recovery_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<ServiceHealthAlertEpisode probe={self.probe_key!r} "
            f"no={self.episode_no} open={self.is_open!r}>"
        )
