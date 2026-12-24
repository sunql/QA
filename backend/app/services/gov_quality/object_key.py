"""GOV-01 · **统一对象标识**（复用 ONT-07 的 ``ontology_object_key`` 口径）。

为什么不是「另造一把键」
----------------------
GOV-01 的问题台账要跨**数据 / 本体 / 知识**三域串联同一个对象 ⇒ 键必须与
ONT-07 画布用的 ``ontology_object_key`` **逐字一致**，否则「同一个类」在
画布里是 ``class:X``、在质量台账里是别的写法 ⇒ 跨视图联动与去重都失效。

⇒ 本模块**直接复用** ``app.services.ontology_object_key`` 的构造函数，
**不重写、不复制**它的键格式（``"<kind>:<code>"`` + 同一个 ``SEPARATOR``）。

补的三种 kind
-------------
ONT-07 的键集覆盖**本体域**（class / object / property / join / relation /
inheritance / binding），但 GOV-01 还要给**文档 / 指标 / 回答**三类知识对象
当键。⚠️ 这三种**不是**另起炉灶：它们沿用**同一个** ``"<kind>:<code>"``
格式与**同一个**分隔符，只是 kind 前缀是本包新增的三个 ⇒
「同一把键」的判定（``kind:code`` 逐字比较）在全仓仍然成立。

⚠️ **为什么不用显示名做 code**：与 ONT-07 同理 —— 显示名可重复
（``class_alias`` / 文档名 / 指标名都能重名）⇒ 用显示名当键会让两个不同
对象撞成同一个键 ⇒ 去重与「跳回有权维护页」都指错对象。
"""

from __future__ import annotations

from app.services.ontology_object_key import (
    KIND_CLASS,
    KIND_INHERITANCE,
    KIND_JOIN,
    KIND_OBJECT,
    KIND_PROPERTY,
    KIND_RELATION,
    businessObjectKey,
    classObjectKey,
    inheritanceObjectKey,
    joinObjectKey,
    objectKeyCode,
    objectKeyKind,
    propertyObjectKey,
    relationObjectKey,
)

#: GOV-01 新增的三种 kind（**沿用同一 ``"<kind>:<code>"`` 格式**）。
#:
#: ⚠️ 这三个 kind **不属于** ONT-07 的本体键集（画布不画文档/指标/回答）
#: ⇒ 不改 ONT-07 的模块（那会动到 C 线的交付物），而是**同格式扩展**。
KIND_DOCUMENT = "document"
KIND_METRIC = "metric"
KIND_ANSWER = "answer"

#: 本包新增 kind 的全集（供守卫测试断言「格式一致」）。
GOV_QUALITY_KINDS: frozenset[str] = frozenset(
    {KIND_DOCUMENT, KIND_METRIC, KIND_ANSWER}
)


def documentObjectKey(documentId: str) -> str:
    """文档的 GOV-01 键（``document:<document_id>``）。

    ⚠️ ``document_id`` 是**业务稳定标识**（``document_catalog.document_id``），
    不是数据库主键 ⇒ 跨环境稳定。
    """
    return f"{KIND_DOCUMENT}:{documentId}"


def metricObjectKey(metricName: str) -> str:
    """指标的 GOV-01 键（``metric:<metric_name>``）。

    ⚠️ ``metric_name`` 是 ``ontology_metric.metric_name``（全局唯一）
    ⇒ 不是显示名的自由文本，但**是**业务名（改名会换键）⇒ 键随改名变化，
    与本体类的 ``class_name`` 口径一致。
    """
    return f"{KIND_METRIC}:{metricName}"


def answerObjectKey(answerId: str) -> str:
    """回答的 GOV-01 键（``answer:<answer_id>``）。

    ⚠️ ``answer_id`` 用**执行号 / 消息 id** 这类稳定引用，不含正文。
    """
    return f"{KIND_ANSWER}:{answerId}"


__all__ = [
    "GOV_QUALITY_KINDS",
    "KIND_ANSWER",
    "KIND_CLASS",
    "KIND_DOCUMENT",
    "KIND_INHERITANCE",
    "KIND_JOIN",
    "KIND_METRIC",
    "KIND_OBJECT",
    "KIND_PROPERTY",
    "KIND_RELATION",
    "answerObjectKey",
    "businessObjectKey",
    "classObjectKey",
    "documentObjectKey",
    "inheritanceObjectKey",
    "joinObjectKey",
    "metricObjectKey",
    "objectKeyCode",
    "objectKeyKind",
    "propertyObjectKey",
    "relationObjectKey",
]
