"""OPS-01 · V1.5.1 D 线 —— AI 运营指标服务包。

对外入口：

- ``vocabulary``：口径字典（粒度 / 维度 / 失败分类 / 指标定义）—— **SSOT**；
- ``facts``：事实读取（只读三张来源表，归并成不可变执行事实）；
- ``aggregate``：纯聚合（零分母 ⇒ 无数据；可复算）；
- ``service``：权限范围 + 脱敏 + 组装负载。
"""

from __future__ import annotations

from app.services.ops_metrics.aggregate import (
    GroupMetrics,
    MetricEntry,
    aggregate,
    classifyExecution,
)
from app.services.ops_metrics.service import (
    OpsScope,
    buildExecutionList,
    buildSummary,
    loadFacts,
    normalizeDimension,
)
from app.services.ops_metrics.vocabulary import (
    DIMENSIONS,
    EXECUTION_CLASS_ORDER,
    FAILURE_CLASSES,
    METRIC_DEFINITIONS,
    metricDictionary,
)

__all__ = [
    "DIMENSIONS",
    "EXECUTION_CLASS_ORDER",
    "FAILURE_CLASSES",
    "METRIC_DEFINITIONS",
    "GroupMetrics",
    "MetricEntry",
    "OpsScope",
    "aggregate",
    "buildExecutionList",
    "buildSummary",
    "classifyExecution",
    "loadFacts",
    "metricDictionary",
    "normalizeDimension",
]
