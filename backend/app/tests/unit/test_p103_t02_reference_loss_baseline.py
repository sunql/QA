"""旧链路证据丢失基线（P1-03.T02）。

任务书：*用一条含查询数字和制度解释的回答，记录同步、流式、重试及多步下引用
何时丢失。明确不可恢复的历史数据范围。*

本文件把「引用在哪一步丢失」**钉成可执行断言**（AST / ORM 元数据层面），
让后续批次（T03 存储设计 / T04 记录事实 / T05 定位原文 / T06 适配交付）
有一个可对照的起点。

**这些断言描述的是「当前丢失点」**：T03–T06 若把某处补上（例如给答案写
结构化引用），本文件必须**同步更新**（把对应断言翻成「已不再丢失」）。

四处丢失点：

====  ==========================================  ==============================
编号  丢失点                                    影响
====  ==========================================  ==============================
L1    chat 渠道**从不写** ``session_message``      制度解释的 chunk / document id
      的 ``citations``（只有 doc_qa 渠道写）        在库里不存在 ⇒ **永久不可恢复**
L2    ``evidence`` / ``nl2sql_wiki_trace`` 只按   答案 ↔ SQL 证据只能靠
      ``session_id`` 关联，**无** ``session_message`` 「同会话 + 时间邻近」间接
      外键                                          推断 ⇒ 无法确定是哪条回答的
L3    多步汇总 ``StepAggregator.aggregate`` **没有** 多步答案阶段**根本不注入**
      文档上下文参数                               制度解释 ⇒ 这条回答的「制度
                                                    解释半边」从未存在
L4    ``_runQueryWithRetry`` 不写任何库            失败尝试的 SQL 与错误不留痕
                                                    ⇒ 不可恢复（只留最终那条）
====  ==========================================  ==============================

另：``nl2sql_wiki_trace`` 只覆盖 **NL2SQL 计划阶段**的 wiki 规则注入，**不覆盖
答案阶段**，与「制度解释」不是同一来源。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.domain.models import Nl2sqlWikiTrace, SessionMessage
from app.domain.wiki_models import Evidence

_BACKEND = Path(__file__).resolve().parents[3]
_SERVICES = _BACKEND / "app" / "services"

#: chat 渠道的编排模块（制度解释的注入点都在这里）。
_CHAT_MODULES = (
    "chat_service.py",
    "chat_stream_query.py",
    "chat_multistep.py",
    "chat_stream_multistep.py",
    "chat_usage.py",
    "chat_context.py",
    "chat_stream_entry.py",
)


def _sessionMessageCitationWriters() -> dict[str, list[int]]:
    """按文件列出「以 ``citations=`` 关键字构造 ``SessionMessage``」的位置。"""
    writers: dict[str, list[int]] = {}
    for path in sorted(_SERVICES.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            funcName = getattr(node.func, "id", None) or getattr(
                node.func, "attr", None
            )
            if funcName != "SessionMessage":
                continue
            for keyword in node.keywords:
                if keyword.arg == "citations":
                    writers.setdefault(path.name, []).append(node.lineno)
    return writers


# ---------------------------------------------------------------------------
# L1：chat 渠道没有结构化引用 ⇒ 制度解释永久不可恢复
# ---------------------------------------------------------------------------


def test_chat_modules_never_write_citations() -> None:
    """chat 编排模块里不得出现 ``SessionMessage(citations=...)``。"""
    writers = _sessionMessageCitationWriters()
    offenders = {
        name: lines for name, lines in writers.items() if name in _CHAT_MODULES
    }
    assert offenders == {}, f"chat 渠道不得写 citations（会破坏 L1 断言）：{offenders}"


#: 允许写 ``citations`` 的模块：引用型渠道（doc_qa / wiki_qa）+ 复制既有行的路径
#: （公共示例 / fork）——**不含** chat 编排模块。
_CITATION_WRITER_ALLOW_LIST = frozenset({
    "rag_qa_service.py",        # doc_qa 渠道：检索到的 chunk 即引用
    "wiki_qa_service.py",       # wiki_qa 渠道：检索到的 wiki 页即引用
    "public_example_service.py",  # 公共示例：从既有行复制
    "session_fork_service.py",  # fork：从既有行复制
})


def test_citations_only_come_from_reference_channels() -> None:
    """``citations`` 只来自引用型渠道 / 复制路径——chat 渠道的结构化引用恒为空。"""
    writers = _sessionMessageCitationWriters()
    assert set(writers) <= _CITATION_WRITER_ALLOW_LIST, (
        f"citations 的写入方超出允许集合：{sorted(set(writers) - _CITATION_WRITER_ALLOW_LIST)}"
    )
    assert {"rag_qa_service.py", "wiki_qa_service.py"} <= set(writers), (
        "两个引用型渠道都应写 citations"
    )


# ---------------------------------------------------------------------------
# L2：证据按会话关联，不按消息
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "model", [Evidence, Nl2sqlWikiTrace], ids=["evidence", "nl2sql_wiki_trace"]
)
def test_evidence_tables_have_no_session_message_foreign_key(model: type) -> None:
    """``evidence`` / ``nl2sql_wiki_trace`` 无指向 ``session_message`` 的外键。"""
    offenders = [
        column.name
        for column in model.__table__.columns
        for foreignKey in column.foreign_keys
        if foreignKey.column.table.name == "session_message"
    ]
    assert offenders == [], (
        f"{model.__tablename__} 不得按消息关联（否则 L2 断言失效）：{offenders}"
    )


def test_session_message_is_the_only_row_carrying_the_sql() -> None:
    """回答 ↔ SQL 的唯一结构化关联是 ``session_message.sql_generated``。"""
    assert "sql_generated" in SessionMessage.__table__.columns


# ---------------------------------------------------------------------------
# L3：多步答案阶段根本没有制度解释
# ---------------------------------------------------------------------------


def test_multi_step_aggregate_has_no_document_context_parameter() -> None:
    """``StepAggregator.aggregate`` 无文档上下文参数 ⇒ 多步答案不注入制度解释。"""
    source = (_SERVICES / "step_aggregator.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    aggregate = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "aggregate"
    )
    argNames = {
        arg.arg for arg in aggregate.args.args + aggregate.args.kwonlyargs
    }
    assert not any("document" in name.lower() for name in argNames), (
        f"多步汇总不应有文档上下文参数（否则 L3 断言失效）：{sorted(argNames)}"
    )


# ---------------------------------------------------------------------------
# L4：重试不留痕
# ---------------------------------------------------------------------------


def test_query_retry_writes_no_rows() -> None:
    """``_runQueryWithRetry`` 只重跑查询，不落任何行 ⇒ 失败尝试不可恢复。"""
    source = (_SERVICES / "chat_usage.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    retryFn = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_runQueryWithRetry"
    )
    calledNames = {
        getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        for node in ast.walk(retryFn)
        if isinstance(node, ast.Call)
    }
    assert "SessionMessage" not in calledNames, (
        "重试函数不得直接写消息行（重试只留最终那条 SQL）"
    )
    assert "add" not in calledNames, "重试函数不得新增 ORM 行"
    assert "add_all" not in calledNames, "重试函数不得批量新增 ORM 行"


# ---------------------------------------------------------------------------
# 四条生成链路各自的「制度解释」丢失点
# ---------------------------------------------------------------------------


def _calledNames(tree: ast.AST) -> set[str]:
    return {
        getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    }


def _hasCitationsKeyword(tree: ast.AST) -> bool:
    return any(
        keyword.arg == "citations"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
    )


#: 答案阶段会**构造**制度上下文的模块（同步与流式共用 ``chat_usage`` 的答案阶段）。
_ANSWER_STAGE_DOC_CONTEXT_MODULES = {
    "chat_service.py": "同步",
    "chat_stream_query.py": "流式",
    "chat_usage.py": "同步/流式共用的答案阶段",
}


@pytest.mark.parametrize(
    ("module", "pathName"),
    sorted(_ANSWER_STAGE_DOC_CONTEXT_MODULES.items()),
)
def test_generation_path_builds_document_context_but_never_persists(
    module: str, pathName: str
) -> None:
    """该链路**检索到了**制度上下文，却从不把它落库 ⇒ 来源永久不可恢复。"""
    tree = ast.parse((_SERVICES / module).read_text(encoding="utf-8"))
    # V1.3 A01：chat_usage 改用 ``buildDocumentContextResult``（带回实际检索结果，
    # 与旧 ``buildDocumentContext`` 同源）⇒ 两个名字都算「构造了制度上下文」。
    assert _calledNames(tree) & {"buildDocumentContext", "buildDocumentContextResult"}, (
        f"{pathName} 路径应构造制度上下文（否则本断言的前提不成立）"
    )
    assert not _hasCitationsKeyword(tree), (
        f"{pathName} 路径不得把引用写进消息行（制度解释必须另行落库）"
    )


def test_multi_step_answer_stage_never_builds_document_context() -> None:
    """多步答案阶段**根本不构造**制度上下文 ⇒ 比同步/流式丢失得更早。"""
    for module in ("chat_multistep.py", "chat_stream_multistep.py"):
        tree = ast.parse((_SERVICES / module).read_text(encoding="utf-8"))
        assert "buildDocumentContext" not in _calledNames(tree), (
            f"{module} 若开始构造制度上下文，L3 断言需同步更新"
        )
