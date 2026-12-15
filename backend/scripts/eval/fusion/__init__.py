"""P1-09 融合评测题库（首批 40 题 + 300 题名册 + 四模式计划）。

本包（纯离线、**零 DB / 零 Milvus / 零模型调用**）提供：

- ``schema``：题目的**数据契约**（必填字段、状态词表、四模式编号）与**离线校验**；
- ``procurement_fixture``：采购 D1～D7 模拟夹具与确定性聚合（业务真值唯一来源）；
- ``cases.jsonl``：首批 40 道融合题（金标，按 ``case_id`` 唯一）；
- ``roster.jsonl``：300 题名册（含首批 40 题 + 260 道待补真值候选，按题目去重）；
- ``plans.jsonl``：四模式（00 / 10 / 01 / 11）运行清单，40 题 × 4 = 160 唯一计划行。

**口径纪律**（P1-09 V1.2 任务书）：
- 题目**不得改写数字** —— 期望值只能来自夹具事实（``procurement_fixture``）或待补真值；
- 未获业务确认 ⇒ ``review_status=candidate``，**不计入已批准**；
- 负例（``expected_decision=deny``）**不得携带敏感真值**；
- 校验器**只读**：不导入、不清理、不触发模型调用。
"""

from __future__ import annotations

__all__ = ["schema", "procurement_fixture"]
