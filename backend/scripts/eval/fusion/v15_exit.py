"""V1.5 INT-03 的**退出码与任务号**（单一事实；命令层与运行器共用）。

| 码 | 含义 |
|---|---|
| ``0`` | 通过 |
| ``1`` | 失败（期望 vs 实测不符 / 退化未被阻断 / 模式对照出现差异） |
| ``2`` | 拒绝执行（生产配置 / 非测试库 / 非法模式 / 拒绝覆盖既有结果） |
| ``3`` | 业务批准为空（正式集合阻塞；候选预检口径） |
| ``4`` | 依赖不可用 / 模型不可用（**只计预跑，不得计正式得分**） |
"""

from __future__ import annotations

__all__ = [
    "EXIT_OK",
    "EXIT_FAIL",
    "EXIT_REFUSED",
    "EXIT_NO_APPROVAL",
    "EXIT_BLOCKED",
    "TASK_ID",
]

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
EXIT_NO_APPROVAL = 3
EXIT_BLOCKED = 4

#: 任务书编号（写进主记录，便于对账）。
TASK_ID = "INT-03"
