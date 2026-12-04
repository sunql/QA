"""引用锚点归一（历史引用锁定版本 + 位置，Task 1）。

Milvus 2.4 标量字段不支持 NULL ⇒ 缺失值在**写入侧**落哨兵：

- 页码/段号 ⇒ ``-1``（``milvus_document_search._locatorInt``）；
- 章节/块链 ⇒ ``""``；
- 版本/解析批次 id ⇒ ``0``（内联路径哨兵；判「无 DB 块证据」以
  ``parse_run_id == 0`` 优先，见 milvus_document_search 模块头）。

**检索层**（``rag_service``）与**引用层**（``rag_qa_service``）共用本模块 ⇒
哨兵口径单点，不会一处归一、另一处透传。引用侧只认归一后的值：``-1`` 页 /
空章节名 / ``[""]`` 伪块链进前端就是噪声（「第 -1 页」、空段名、假块 id）。

⚠️ 本模块**不改**检索层的原样透传契约：``searchDocuments`` 返回的
``page_number``/``section_name``/``paragraph_no`` 仍是哨兵原值（A5 评测按
``-1`` 解释自身口径，批 3b 的 ``test_v2_mode_passthrough_a5_fields_and_sentinels``
已钉死）；归一只发生在**引用契约**这一层。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_BLOCK_ID_SEPARATOR = ","


def normalizeVersionId(value: Any) -> int | None:
    """版本 id 归一：正整数保留；``None``/``0``/负数/非整数 ⇒ ``None``。

    ``0`` 是 Milvus 侧的「无版本」哨兵（内联路径），不是合法版本号。
    """
    return _positiveIntOrNone(value)


def normalizeParseRunId(value: Any) -> int | None:
    """解析批次 id 归一：同 :func:`normalizeVersionId`（``0`` = 内联路径哨兵）。"""
    return _positiveIntOrNone(value)


def normalizePageNumber(value: Any) -> int | None:
    """页码归一：``-1`` 哨兵/``None``/非正整数 ⇒ ``None``（页码 1-based）。"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


def normalizeParagraphNo(value: Any) -> int | None:
    """段号归一：``-1`` 哨兵/``None``/负数 ⇒ ``None``（段号允许 0 起编）。"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def normalizeSectionName(value: Any) -> str | None:
    """章节名归一：空串/纯空白/``None``/非字符串 ⇒ ``None``；否则去空白章节名。"""
    if not isinstance(value, str):
        return None
    trimmed = value.strip()
    return trimmed or None


def normalizeBlockIds(value: Any) -> list[str]:
    """块证据链归一：逗号串/列表 ⇒ ``["id", ...]``；空 ⇒ ``[]``。

    Milvus 侧块链是逗号串（``""`` = 无 DB 块证据）。纯逗号/空片段不得冒充块 id
    ——否则引用侧会拿到 ``[""]`` 这种伪 id。
    """
    if value is None:
        return []
    if isinstance(value, str):
        parts = value.split(_BLOCK_ID_SEPARATOR)
    elif isinstance(value, (list, tuple)):
        parts = [str(item) for item in value]
    else:
        return []
    return [part.strip() for part in parts if part.strip()]


def buildCitationAnchor(chunk: Mapping[str, Any]) -> dict[str, Any]:
    """从检索 chunk 构造 camelCase 引用锚点（版本 + 位置）。

    引用契约（设计稿 §①）：``versionId``/``parseRunId``/``pageNumber``/
    ``sectionName``/``paragraphNo``/``blockIds``——**加性**字段。v1 集合无版本
    维度 ⇒ ``versionId``/``parseRunId`` 恒 ``None``、``blockIds`` 恒 ``[]``；
    定位字段（页码/章节/段号）v1 同样可用（v1 chunk 已带定位符）。
    """
    return {
        "versionId": normalizeVersionId(chunk.get("version_id")),
        "parseRunId": normalizeParseRunId(chunk.get("parse_run_id")),
        "pageNumber": normalizePageNumber(chunk.get("page_number")),
        "sectionName": normalizeSectionName(chunk.get("section_name")),
        "paragraphNo": normalizeParagraphNo(chunk.get("paragraph_no")),
        "blockIds": normalizeBlockIds(chunk.get("block_ids")),
    }


def _positiveIntOrNone(value: Any) -> int | None:
    """正整数取值；``None``/``0``/负数/非整数（含 bool）⇒ ``None``。"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


__all__ = [
    "buildCitationAnchor",
    "normalizeBlockIds",
    "normalizePageNumber",
    "normalizeParagraphNo",
    "normalizeParseRunId",
    "normalizeSectionName",
    "normalizeVersionId",
]
