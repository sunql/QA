"""``sample_rows`` 工具的 SQL 构造与 ``limit`` 归一（Agent 工具层）。

为什么单独成模块（而不是塞进 ``agent_tools_nl2sql.py``）：

1. **``limit`` 来自 LLM 入参**，原样插进执行的 SQL 就等于把 LLM 的字符串当
   SQL 片段执行（``FETCH FIRST 1; DROP TABLE ...``）。必须先归一成 int。
2. **边界校验串必须与执行串是同一份**。此前边界校验的是
   ``SELECT * FROM {table}``（不含 limit），执行的是
   ``SELECT * FROM {table} FETCH FIRST {limit} ROWS ONLY`` ⇒ 校验的不是
   被执行的东西（``limit`` 里塞的表名根本不在校验范围内）。因此 SQL 只能
   在**一处**构造（``buildSampleRowsSql``），两处使用。
"""

from __future__ import annotations

from typing import Any

#: ``sample_rows`` 默认行数（与 ``TOOL_SCHEMAS`` 里的 default 一致）。
SAMPLE_ROWS_DEFAULT_LIMIT = 5

#: ``sample_rows`` 行数上限：LLM 可控入参必须封顶（与 ``L4_TOOL_ROW_CAP``
#: 同量级 —— 一次最多把 100 行拉进 LLM 上下文）。
SAMPLE_ROWS_MAX_LIMIT = 100


def normalizeSampleRowsLimit(raw: Any) -> int:
    """把 LLM 给的 ``limit`` 归一成有界 int（非法值 ⇒ 回落默认值）。

    - ``bool``（``True``/``False``）不是合法行数 ⇒ 默认值；
    - 非数字 / 数字字符串 / ``None`` ⇒ 默认值（**绝不**把原值插进 SQL）；
    - ``<= 0`` ⇒ 默认值（0 行 / 负数无意义）；
    - ``> SAMPLE_ROWS_MAX_LIMIT`` ⇒ 截到上限。
    """
    if isinstance(raw, bool):
        return SAMPLE_ROWS_DEFAULT_LIMIT
    try:
        value = int(raw)
    except (TypeError, ValueError, OverflowError):
        return SAMPLE_ROWS_DEFAULT_LIMIT
    if value <= 0:
        return SAMPLE_ROWS_DEFAULT_LIMIT
    return min(value, SAMPLE_ROWS_MAX_LIMIT)


def buildSampleRowsSql(tableName: str, limit: int) -> str:
    """构造 ``sample_rows`` 的执行 SQL —— **边界校验与执行共用这一份**。

    ``limit`` 必须是已归一的 int（``normalizeSampleRowsLimit`` 的产物）；
    这里不做二次归一，避免"两处各自归一 ⇒ 归一结果可能不同"的漂移。
    """
    return f"SELECT * FROM {tableName} FETCH FIRST {limit} ROWS ONLY"
