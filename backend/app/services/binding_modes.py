"""V1.4 A03 的**分流模式**（单一真源，零重依赖）。

为什么单独一个模块
------------------
模式判定被三处消费：结论绑定（``evidence_binding_pipeline``）、导出件引用块
（``export_citation_lines``）、文档问答证据落库（``rag_qa_service``）。
其中导出件渲染层**刻意不依赖 ORM**（``pdf_export_service`` 的模块约定：
「不接触 DB / ORM / FastAPI」）⇒ 模式判定必须能脱离 ORM 单独 import。

三档
----
- ``legacy``（**默认**）：旧行为，**上线等价**；
- ``shadow``：只记录意图，不写库；
- ``candidate``：真写。

逐入口覆盖：``V14_A03_BINDING_MODE_<SCOPE>``（``CHAT`` / ``DOC_QA`` /
``WIKI``）优先于总闸 ``V14_A03_BINDING_MODE``。

未知取值 ⇒ ``legacy``（安全默认：宁可不绑，不可乱绑）。
"""

from __future__ import annotations

import os

__all__ = [
    "BINDING_MODE_CANDIDATE",
    "BINDING_MODE_LEGACY",
    "BINDING_MODE_SHADOW",
    "BINDING_SCOPE_CHAT",
    "BINDING_SCOPE_DOC_QA",
    "BINDING_SCOPE_WIKI",
    "FLAG_BINDING_MODE",
    "VALID_BINDING_MODES",
    "bindingModeFor",
    "bindingModeOf",
    "exportCitationsEnabled",
]

#: 不写（旧行为）。
BINDING_MODE_LEGACY = "legacy"
#: 只记录意图，不写库。
BINDING_MODE_SHADOW = "shadow"
#: 真写。
BINDING_MODE_CANDIDATE = "candidate"

VALID_BINDING_MODES = frozenset(
    {BINDING_MODE_LEGACY, BINDING_MODE_SHADOW, BINDING_MODE_CANDIDATE}
)

#: Chat（同步 / 流式 / 多步）。
BINDING_SCOPE_CHAT = "CHAT"
#: 文档问答（doc_qa）。
BINDING_SCOPE_DOC_QA = "DOC_QA"
#: 页学习链（wiki 编译 / 结论抽取）。
BINDING_SCOPE_WIKI = "WIKI"

#: 总闸环境变量。
FLAG_BINDING_MODE = "V14_A03_BINDING_MODE"

#: 逐入口环境变量（优先于总闸）。
_SCOPE_FLAG_ENV: dict[str, str] = {
    BINDING_SCOPE_CHAT: "V14_A03_BINDING_MODE_CHAT",
    BINDING_SCOPE_DOC_QA: "V14_A03_BINDING_MODE_DOC_QA",
    BINDING_SCOPE_WIKI: "V14_A03_BINDING_MODE_WIKI",
}


def _normalizeMode(raw: str | None) -> str:
    """环境变量取值 ⇒ 合法模式（未知 ⇒ ``legacy``）。"""
    value = (raw or "").strip().lower()
    return value if value in VALID_BINDING_MODES else BINDING_MODE_LEGACY


def bindingModeOf(scope: str | None = None) -> str:
    """该入口当前的绑定模式。

    逐入口开关优先于总闸；都没有 ⇒ ``legacy``。
    """
    if scope is not None:
        envName = _SCOPE_FLAG_ENV.get(scope)
        if envName is not None:
            raw = os.environ.get(envName)
            if raw is not None and raw.strip():
                return _normalizeMode(raw)
    return _normalizeMode(os.environ.get(FLAG_BINDING_MODE))


def bindingModeFor(scope: str) -> str:
    """``bindingModeOf`` 的别名（语义更清楚：按入口取模式）。"""
    return bindingModeOf(scope)


def exportCitationsEnabled() -> bool:
    """导出件是否带「引用」块（序号 + 版本 + 授权回查入口）。

    与结论绑定**同一把开关**：``candidate`` 才开 ⇒ 默认（``legacy``）的导出
    PDF 与 V1.3 **逐字节一致**（不引入未签核的排版变更）。
    """
    return bindingModeOf(None) == BINDING_MODE_CANDIDATE


def stepIdScopeEnabled() -> bool:
    """证据行的**步骤号**是否写真值（chat 多步逐步执行时）。

    ``legacy``（默认）⇒ **不设**上下文步骤号 ⇒ 证据行 ``step_id`` 仍恒 NULL
    （= 旧行为 ⇒ 上线等价）。``shadow`` / ``candidate`` ⇒ 逐步写入真步骤号
    （多步的数值证据终于能对上是哪一步）。

    ⚠️ 与 ``exportCitationsEnabled`` 分开：导出件的排版变更与证据行的诊断列
     enrichment 是两件不同的事，**不应被同一个开关绑死**。
    """
    return bindingModeOf(None) != BINDING_MODE_LEGACY
