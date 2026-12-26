"""OPS-01 · V1.5.1 D 线 —— AI 运营指标**口径字典**（SSOT）。

本模块是「运营指标怎么算」的唯一事实来源：服务层只按这里的定义算，前端只呈现，
归档文档只引用。**指标定义、口径、分母、去重键、失败分类**全部写死在这里，
避免出现「同一个指标两个口径」的静默分叉（V1.4 的教训：口径分散在多处 ⇒
对不上时无法判定谁对）。

## 1. 粒度（T02）

| 粒度 | 含义 | 载体 |
|---|---|---|
| 请求 request | 一次用户提问 | ``session_message`` 中 ``role='user'`` 的一行 |
| 执行 execution | 一次问答执行（**去重键 = ``execution_id``**） | ``session_message.execution_id`` / ``session_token_usage.execution_id`` |
| 尝试 attempt | 一次真实 LLM 调用 | ``session_token_usage`` 的一行 |
| 步骤 step | 多步执行的一个子步 | ``multi_step_step`` 的一行 |

**问答量去重口径**：一次回答可能触发**多次**真实模型调用（计划 + 生成 + 反思 +
重试）⇒ 问答量按 **执行**计数（``COUNT(DISTINCT execution_id)``），
**不是**按 ``session_token_usage`` 行数计数。Token / 成本则按**尝试**逐次计量
（每一次真实调用都要计费，不能因为同属一次执行就合并）。

## 2. 执行分类（互斥；判定优先级自上而下，T02/T03）

| 分类 | 判定依据（可从明细行复算） |
|---|---|
| ``CANCELLED`` | 有 assistant 行且 ``interrupted = true``（客户端断连兜底） |
| ``NO_ANSWER`` | 有 assistant 行但正文为空（空回答） |
| ``REJECTED`` | **无** assistant 行，但**有**模型调用（消耗了 Token 却没交付回答：权限 / 守卫 / 异常） |
| ``DEGRADED`` | 执行侧**显式**降级契约 ``runContract.degradation`` 判定 ``known=true`` 且 ``degraded=true`` |
| ``ANSWERED`` | 其余（有回答且非空、未中断） |
| ``UNKNOWN`` | 既无回答也无模型调用的孤立行（理论上不会出现，保留以便自检） |

⚠️ **降级只认显式契约（V1.5.2 起）**：来源是 A1 的 ``ai_application_run.result.
runContract.degradation``（``degraded`` / ``reasons`` / ``known``）。缺显式契约
（历史运行、无契约的旧数据、非应用执行）一律记 **``degradationUnknownCount``
（历史未知单列）**，**不再**用 ``semantic_release_id IS NULL`` 推断降级 —— 旧代理
口径把「存量行 / 没走快照 / 降级直读」混在一起，会**高估**降级量。

## 3. 维度

``application``（应用）/ ``version``（应用版本）/ ``model``（模型）/ ``period``
（自然日）/ ``none``（不分组）。

- 应用与应用版本取自 ``ai_application_run``（``application_id`` / ``version_no``）；
  没有应用运行的执行归入 ``unknown``（**不编造**）。
- 模型维度以**尝试**为准：一次执行可能用多个模型 ⇒ 归属到「调用次数最多」的
  模型（并列时按模型名升序取第一个），保证「按模型分组后的执行数之和 = 执行总数」。
- 期间维度按执行的**发生时间**（assistant 行 ``created_time``；只有模型调用的
  执行取最早一次调用的 ``request_time``）的自然日。

## 4. 零分母

分母为 0 的比率型指标一律返回 ``value = null`` 且 ``state = "NO_DATA"``，
**不返回 0**（0 会被读成「成功率 0%」，是静默失真）。计数型指标分母为 0 时
``value`` 就是 0（确实是 0 条），但比率仍是 ``null``。
"""

from __future__ import annotations

from typing import Any

# ===== 粒度 =====

GRANULARITY_REQUEST = "request"
GRANULARITY_EXECUTION = "execution"
GRANULARITY_ATTEMPT = "attempt"
GRANULARITY_STEP = "step"

GRANULARITIES: tuple[str, ...] = (
    GRANULARITY_REQUEST,
    GRANULARITY_EXECUTION,
    GRANULARITY_ATTEMPT,
    GRANULARITY_STEP,
)

# ===== 维度 =====

DIMENSION_NONE = "none"
DIMENSION_APPLICATION = "application"
DIMENSION_VERSION = "version"
DIMENSION_MODEL = "model"
DIMENSION_PERIOD = "period"

#: 可分组的维度（``none`` 之外的）。
DIMENSIONS: tuple[str, ...] = (
    DIMENSION_APPLICATION,
    DIMENSION_VERSION,
    DIMENSION_MODEL,
    DIMENSION_PERIOD,
)

#: 维度取值缺失时的占位（**未知就是未知**，不编造）。
UNKNOWN_VALUE = "unknown"

# ===== 执行分类 =====

CLASS_ANSWERED = "ANSWERED"
CLASS_CANCELLED = "CANCELLED"
CLASS_NO_ANSWER = "NO_ANSWER"
CLASS_REJECTED = "REJECTED"
CLASS_DEGRADED = "DEGRADED"
CLASS_UNKNOWN = "UNKNOWN"

#: 分类的**判定优先级**（自上而下，命中即停 ⇒ 分类互斥）。
EXECUTION_CLASS_ORDER: tuple[str, ...] = (
    CLASS_CANCELLED,
    CLASS_NO_ANSWER,
    CLASS_REJECTED,
    CLASS_DEGRADED,
    CLASS_ANSWERED,
    CLASS_UNKNOWN,
)

#: 失败 / 异常分类（``ANSWERED`` 与 ``UNKNOWN`` 不算失败）。
FAILURE_CLASSES: tuple[str, ...] = (
    CLASS_CANCELLED,
    CLASS_NO_ANSWER,
    CLASS_REJECTED,
    CLASS_DEGRADED,
)

# ===== 指标状态 =====

METRIC_STATE_OK = "OK"
METRIC_STATE_NO_DATA = "NO_DATA"

# ===== 比率的百分比精度 =====
RATIO_PRECISION = 2


class MetricDefinition:
    """一个指标的**不可变**定义（口径字典的一行）。

    ``numerator`` / ``denominator`` 用可读的表达式描述，而不是代码引用 ⇒
    指标字典能原样下发给前端与归档文档（口径与实现同源，不会漂移）。
    """

    __slots__ = (
        "key",
        "label",
        "numerator",
        "denominator",
        "unit",
        "kind",
        "definition",
    )

    def __init__(
        self,
        key: str,
        label: str,
        numerator: str,
        denominator: str,
        unit: str | None,
        kind: str,
        definition: str,
    ) -> None:
        self.key = key
        self.label = label
        self.numerator = numerator
        self.denominator = denominator
        self.unit = unit
        self.kind = kind
        self.definition = definition

    def toDict(self) -> dict[str, Any]:
        """读模型（不可变新对象）。"""
        return {
            "key": self.key,
            "label": self.label,
            "numerator": self.numerator,
            "denominator": self.denominator,
            "unit": self.unit,
            "kind": self.kind,
            "definition": self.definition,
        }


#: 指标字典（顺序即前端展示顺序）。
METRIC_DEFINITIONS: tuple[MetricDefinition, ...] = (
    MetricDefinition(
        key="questionCount",
        label="问答量",
        numerator="去重执行数（execution_id 去重）",
        denominator="—",
        unit="次",
        kind="count",
        definition="按执行号去重后的问答次数；同一次回答的多次模型调用只计一次。",
    ),
    MetricDefinition(
        key="activeUsers",
        label="活跃用户",
        numerator="去重用户数（user_id）",
        denominator="—",
        unit="人",
        kind="count",
        definition="期间内有执行的用户数（按会话归属的用户标识去重）。",
    ),
    MetricDefinition(
        key="answeredCount",
        label="已回答",
        numerator="ANSWERED / DEGRADED 类执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="产出了非空回答的执行数（含降级直读）。",
    ),
    MetricDefinition(
        key="noAnswerCount",
        label="无答案",
        numerator="NO_ANSWER 类执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="有 assistant 行但正文为空的执行数。",
    ),
    MetricDefinition(
        key="cancelledCount",
        label="取消",
        numerator="CANCELLED 类执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="客户端断连兜底写入（interrupted=true）的执行数，独立统计。",
    ),
    MetricDefinition(
        key="rejectedCount",
        label="拒绝",
        numerator="REJECTED 类执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="消耗了模型调用但没有交付回答的执行数。",
    ),
    MetricDefinition(
        key="degradedCount",
        label="降级",
        numerator="显式降级（degradation.known=true 且 degraded=true）执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="执行侧显式契约判定为降级的执行数；无显式契约的历史执行不推断为降级（单列 degradationUnknownCount）。",
    ),
    MetricDefinition(
        key="degradationKnownCount",
        label="降级状态已知",
        numerator="有显式降级契约（degradation.known=true）的执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="执行结果携带显式降级契约的执行数（可判定是否降级）。",
    ),
    MetricDefinition(
        key="degradationUnknownCount",
        label="降级状态未知",
        numerator="缺显式降级契约的执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="历史运行 / 无显式契约的执行数；单列而不推断为降级（不误报）。",
    ),
    MetricDefinition(
        key="retrievalHitRate",
        label="检索命中率",
        numerator="带引用（citations）的执行数",
        denominator="执行总数",
        unit="%",
        kind="ratio",
        definition="产出了引用证据的执行占比；分母为 0 时无数据（null）。",
    ),
    MetricDefinition(
        key="sqlSuccessRate",
        label="SQL 成功率",
        numerator="产出 SQL 且交付了回答的执行数",
        denominator="产出过 SQL 的执行数",
        unit="%",
        kind="ratio",
        definition="产出 SQL 的执行里最终交付回答的占比；分母为 0 时无数据（null）。",
    ),
    MetricDefinition(
        key="responseTimeP50Ms",
        label="响应时间 P50",
        numerator="耗时中位数",
        denominator="有耗时样本的执行数",
        unit="ms",
        kind="percentile",
        definition="有 latency_ms 样本的执行耗时中位数；无样本时无数据（null）。",
    ),
    MetricDefinition(
        key="responseTimeP95Ms",
        label="响应时间 P95",
        numerator="耗时分位数",
        denominator="有耗时样本的执行数",
        unit="ms",
        kind="percentile",
        definition="有 latency_ms 样本的执行耗时分位数；无样本时无数据（null）。",
    ),
    MetricDefinition(
        key="modelCallCount",
        label="模型调用次数",
        numerator="Token 流水行数（逐次计量）",
        denominator="—",
        unit="次",
        kind="count",
        definition="真实 LLM 调用次数（每次都单独计量，不按执行合并）。",
    ),
    MetricDefinition(
        key="retriedExecutionCount",
        label="多次调用执行数",
        numerator="模型调用数 > 1 的执行数",
        denominator="执行总数",
        unit="次",
        kind="count",
        definition="一次执行里发生多次模型调用（含重试）的执行数。",
    ),
    MetricDefinition(
        key="totalTokens",
        label="Token 合计",
        numerator="所有调用的 total_tokens 之和",
        denominator="—",
        unit="tokens",
        kind="count",
        definition="按调用逐次累加的 Token 总量。",
    ),
    MetricDefinition(
        key="totalCost",
        label="成本合计",
        numerator="所有调用的 cost 之和",
        denominator="—",
        unit="USD",
        kind="count",
        definition="按调用逐次累加的成本（Decimal，不四舍五入成 0）。",
    ),
)

METRIC_KEYS: tuple[str, ...] = tuple(m.key for m in METRIC_DEFINITIONS)


def metricDictionary() -> list[dict[str, Any]]:
    """指标字典（对外下发；口径与实现同源）。"""
    return [m.toDict() for m in METRIC_DEFINITIONS]


def metricDefinition(key: str) -> MetricDefinition | None:
    """按 key 取指标定义。"""
    for definition in METRIC_DEFINITIONS:
        if definition.key == key:
            return definition
    return None
