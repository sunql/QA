"""回答反馈域：``answer_feedback``（CHAT-01 · V1.5.1 A 线，迁移 0227）。

一行 = 用户对**一次执行**的一次反馈。CHAT-01 只负责「反馈入口关联
``executionId``」并把这条记录交给 OPS-01（D 线）消费；本表是那个交接的落点。

## 约束（各有明确目的）

- **``execution_id`` 非空**：反馈必须挂在**某一次执行**上，否则无法回溯
  「哪一次问答被判为不对」。闲聊 / 无数据执行的轮次没有执行号 ⇒ 前端不显示
  反馈入口（而不是发一条无归属的反馈）。
- **``rating`` CHECK（``'up' / 'down'``）**：白名单制，避免「星级 / 表情 /
  自由文本」三套口径并存（OPS-01 消费时按这两个值聚合）。
- **``reason_code`` CHECK（可空）**：结构化原因码（``WRONG_METRIC`` /
  ``MISSING_EVIDENCE`` / ``SCOPE_MISMATCH`` / ``OTHER``）⇒ OPS-01 可按原因码
  分流；自由文本另存 ``comment``。
- **``(execution_id, actor, created_at)`` 普通索引**：OPS-01 的主要查询维度
  （一次执行的所有反馈 / 一个人的全部反馈）。
- **不存业务正文**：本表只存执行号、评分、原因码与一段备注 ⇒ 备注是用户输入，
  **不得**落业务数据原文（前端提示用户不要粘贴敏感内容）。

⚠️ **ORM ⇄ 迁移 0227 逐字对称**：CHECK 表达式、列注释、索引名两边必须一致。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk, _utcnow

#: 反馈评分（CHECK 与迁移 0227 逐字一致）。
RATING_UP = "up"
RATING_DOWN = "down"
RATING_CHECK = "rating IN ('up','down')"

#: 结构化原因码（可空；CHECK 与迁移 0227 逐字一致）。
REASON_CODES: tuple[str, ...] = (
    "WRONG_METRIC",
    "MISSING_EVIDENCE",
    "SCOPE_MISMATCH",
    "STALE_RESULT",
    "OTHER",
)
REASON_CHECK = (
    "reason_code IS NULL OR reason_code IN "
    "('WRONG_METRIC','MISSING_EVIDENCE','SCOPE_MISMATCH','STALE_RESULT','OTHER')"
)

#: 备注长度上限（与 API 校验同口径）。
MAX_COMMENT_LENGTH = 1000


class AnswerFeedback(Base):
    """一次执行上的一条用户反馈（CHAT-01 写，OPS-01 读）。"""

    __tablename__ = "answer_feedback"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 执行号（字符串；多步执行号 = 编排 run id，单步 = 自建 UUID）。
    execution_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 会话 id（可空：非会话来源的运行没有会话）。
    session_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 服务端消息主键（可空）。
    message_id: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    #: 评分（up / down）。
    rating: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    #: 结构化原因码（可空）。
    reason_code: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 备注（用户输入；不含业务原文）。
    comment: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: 提交人（服务端从 CurrentUser 派生，不接受客户端自报）。
    actor: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=_utcnow
    )

    __table_args__ = (
        sa.CheckConstraint(RATING_CHECK, name="ck_answer_feedback_rating"),
        sa.CheckConstraint(REASON_CHECK, name="ck_answer_feedback_reason_code"),
        sa.Index(
            "ix_answer_feedback_execution",
            "execution_id",
            "actor",
            "created_at",
        ),
    )

    def toDict(self) -> dict[str, Any]:
        """读模型（不可变新对象）。"""
        return {
            "id": self.id,
            "executionId": self.execution_id,
            "sessionId": self.session_id,
            "messageId": self.message_id,
            "rating": self.rating,
            "reasonCode": self.reason_code,
            "comment": self.comment,
            "actor": self.actor,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }
