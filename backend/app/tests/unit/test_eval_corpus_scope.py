"""A5 语料口径（``--corpus-only``）表达式构造回归测试。

**背景（批 3b Task 7 修复轮 1）**：共享 dev 环境的 Milvus ``document_embeddings``
集合里混着历史冒烟/其它业务文档（本机实测 21 篇非语料文档、1297 行），它们会
**抢占 top-K 窗口** ⇒ 同一份 golden 语料在不同环境跑出不同指标 ⇒ 跨环境对差
被误判为回归。

**修法**：检索范围在 **Milvus 侧**限定（``document_id in [...]``），不是命中后
过滤——命中后过滤时非语料文档已占满 top-K，语料文档被挤出窗口，指标依旧漂移。

本文件钉住三件事：
1. 语料口径 expr 的构造语义（含与密级 expr 的合并）；
2. **注入防护**：document_id 必须过白名单（Milvus expr 是字符串拼接）；
3. **默认口径不变**：``documentIds`` 缺省时 expr 与现状逐字一致（生产检索零变化）。
"""

from __future__ import annotations

import pytest

# ⚠️ 导入顺序：`milvus_document_search` 顶部从 `milvus_client` 取共享 helper，
# 而 `milvus_client` 文件尾又 re-export 本模块的名字 ⇒ **必须先 import
# milvus_client**（直接先 import 本模块会触发 partially-initialized 循环导入）。
# 见 `milvus_document_search` 模块头「导入顺序约束」。
import app.infrastructure.milvus_client  # noqa: F401 —— 先导入以打破循环依赖
from app.infrastructure.milvus_document_search import (
    _combineExprs,
    _documentIdsExpr,
    _securityExpr,
)


class TestDocumentIdsExpr:
    def test_none_returns_none(self) -> None:
        """缺省（生产检索路径）⇒ 语料口径 expr 为 None（不过滤）。"""
        assert _documentIdsExpr(None) is None

    def test_empty_list_returns_none(self) -> None:
        """空集合 ⇒ 不过滤（与 None 同义，避免产出 `in []` 这种非法 expr）。"""
        assert _documentIdsExpr([]) is None

    def test_single_id(self) -> None:
        assert _documentIdsExpr(["DOC-EVAL-001"]) == 'document_id in ["DOC-EVAL-001"]'

    def test_multiple_ids(self) -> None:
        expr = _documentIdsExpr(["DOC-EVAL-001", "DOC-EVAL-002"])
        assert expr == 'document_id in ["DOC-EVAL-001", "DOC-EVAL-002"]'

    def test_order_is_preserved(self) -> None:
        """顺序即调用方给定顺序（``_corpusScope`` 已排过序 ⇒ 归档可复现）。"""
        assert _documentIdsExpr(["B", "A"]) == 'document_id in ["B", "A"]'

    @pytest.mark.parametrize(
        "badId",
        [
            'DOC" or security_level == "L1',
            "DOC-EVAL'; DROP",
            "DOC EVAL",
            "DOC-EVAL\x00",
            "",
            "D" * 51,
        ],
    )
    def test_rejects_non_whitelisted_ids(self, badId: str) -> None:
        """白名单外的 id ⇒ ValueError（防 Milvus expr 注入）。

        ``document_id`` 列的 ``max_length=50`` ⇒ 超长 id 同样拒绝。
        """
        with pytest.raises(ValueError, match="非法 document_id"):
            _documentIdsExpr([badId])

    def test_rejects_when_any_id_invalid(self) -> None:
        """只要有一个 id 非法就整体拒绝（不部分放行）。"""
        with pytest.raises(ValueError, match="非法 document_id"):
            _documentIdsExpr(["DOC-EVAL-001", 'BAD"ID'])


class TestCombineExprs:
    def test_all_none(self) -> None:
        assert _combineExprs(None, None) is None

    def test_single_active(self) -> None:
        """只有一个条件 ⇒ **不加括号**（与现状 expr 逐字一致）。"""
        assert _combineExprs(None, 'document_id in ["A"]') == 'document_id in ["A"]'

    def test_two_active_are_parenthesized(self) -> None:
        """两个条件 ⇒ 各自加括号 ⇒ `and` 优先级无歧义。"""
        expr = _combineExprs(
            'security_level == "L1"',
            'document_id in ["A"]',
        )
        assert expr == '(security_level == "L1") and (document_id in ["A"])'

    def test_three_active(self) -> None:
        expr = _combineExprs('a == 1', "b == 2", 'c == 3')
        assert expr == "(a == 1) and (b == 2) and (c == 3)"


class TestDefaultScopeUnchanged:
    """默认口径零变化：生产检索（不传 documentIds）的 expr 与现状逐字一致。"""

    def test_security_only_expr_unchanged(self) -> None:
        """只有密级条件 ⇒ expr 与改动前完全一致（无多余括号）。"""
        security = _securityExpr("L1", None)
        assert _combineExprs(security, None) == security
        assert _combineExprs(security, None) == 'security_level == "L1"'

    def test_clearance_expr_unchanged(self) -> None:
        clearance = _securityExpr(None, ["L1", "L2"])
        assert _combineExprs(clearance, None) == clearance
        assert _combineExprs(clearance, None) == 'security_level in ["L1", "L2"]'

    def test_no_filters_yields_none(self) -> None:
        """无任何过滤 ⇒ expr 为 None（Milvus 侧不过滤，现状行为）。"""
        assert _combineExprs(_securityExpr(None, None), None) is None
