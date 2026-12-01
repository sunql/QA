"""扩展问题代码枚举：``workbook_issue.issue_code`` 加 ``UNKNOWN_TEMPLATE``（0186）。

批 2b-iii-b Task 4：版式识别失败/低置信（UNKNOWN / AMBIGUOUS）或关联异常时，
若不留持久信号，复核 API（Task 5）无法区分「AUTO 从未跑」与「跑了但版式未知」。
五个业务问题代码不足以表达「模板未知」，故扩 CHECK 枚举并允许 run 级行
（``block_id=NULL``）。

实现：drop 旧 CHECK → create 新 CHECK（PostgreSQL 约束名不变
``ck_workbook_issue_code``，ORM `WORKBOOK_ISSUE_CHECK` 同步）。

降级注意：downgrade 会把 CHECK 收回五类枚举。若库中仍存在
``issue_code = 'UNKNOWN_TEMPLATE'`` 的行，新增 CHECK 校验失败，降级整体
回滚（事务干净，不留半成品状态），即降级会被拒绝而非悄悄丢数据。
运维必须先处理这些行（删除问题、或按实际语义改判为五类之一）再降级。

Revision ID: 0186；down_revision: 0185。
"""

from __future__ import annotations

from alembic import op

revision = "0186"
down_revision = "0185"
branch_labels = None
depends_on = None

_OLD_CHECK = (
    "issue_code IN ('MISSING_FIELD','IMAGE_MISMATCH','PARAM_CONFLICT',"
    "'POSSIBLE_MISSING_PAGE','DUPLICATE_PAGE')"
)
_NEW_CHECK = (
    "issue_code IN ('MISSING_FIELD','IMAGE_MISMATCH','PARAM_CONFLICT',"
    "'POSSIBLE_MISSING_PAGE','DUPLICATE_PAGE','UNKNOWN_TEMPLATE')"
)


def upgrade() -> None:
    op.drop_constraint(
        "ck_workbook_issue_code", "workbook_issue", type_="check"
    )
    op.create_check_constraint(
        "ck_workbook_issue_code", "workbook_issue", _NEW_CHECK
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_workbook_issue_code", "workbook_issue", type_="check"
    )
    op.create_check_constraint(
        "ck_workbook_issue_code", "workbook_issue", _OLD_CHECK
    )
