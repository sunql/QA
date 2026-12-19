"""V1.4 · B01 —— HNSW 调用清点（静态守卫，AST 口径）。

任务书 B01.01：「列出全部 HNSW 调用，已走统一函数只登记证据」。

## 为什么是守卫而不是一次性清单

Milvus 服务端硬校验 ``ef >= k``（``ef`` 写死 64 而 ``limit`` 更大 ⇒ code=65535
直接拒搜）。仓库把这条约束收敛在**唯一**的统一函数
``app/infrastructure/milvus_client.py::hnswSearchParams``（``ef=max(64, limit)``）。

⇒ 风险不在「统一函数算错」，而在**有人绕过它**直接 ``collection.search(...)``
写死 ``param``。本守卫用 **AST**（不是正则）把这类绕过挡住，并把新增调用点
逼进下面的清单里登记。

## 清单（2026-12-19 实测，基线 ``b1c0e5a7``）

| # | 位置 | 集合 | 用途 |
|---|---|---|---|
| 1 | ``milvus_client.py::searchQueryEmbedding`` | ``query_embeddings`` | 相似问法检索 |
| 2 | ``milvus_client.py::queryWikiPageChunks`` | ``wiki_page_embeddings`` | Wiki 页面 chunk 检索 |
| 3 | ``milvus_search.py::_searchCollection`` | 本体知识集合 | 知识条目召回 |
| 4 | ``milvus_registry_v2.py::_searchV2Collection`` | 语义发布注册表 | 发布态语义检索 |
| 5 | ``milvus_document_search.py::searchDocumentChunks`` | ``document_embeddings``（v1 现役） | 文档语义检索（v1） |
| 6 | ``milvus_document_search.py::searchDocumentChunksV2`` | ``document_embeddings_v2``（v2 底座） | 文档语义检索（v2） |

新增调用点 ⇒ 本守卫失败 ⇒ 必须在清单里登记（登记即「只登记证据，不改统一
函数」）。

⚠️ 本文件是**单元测试**（无 DB / 无网络）⇒ 只读源码，不触达 Milvus。
"""

from __future__ import annotations

import ast
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_APP_ROOT = _BACKEND_ROOT / "app"

#: 允许出现的 HNSW 检索调用点（``相对路径::函数名``）。
#: 新增/改名 ⇒ 本守卫失败 ⇒ 先登记再改。
_EXPECTED_CALL_SITES: tuple[str, ...] = (
    "infrastructure/milvus_client.py::searchQueryEmbedding",
    "infrastructure/milvus_client.py::searchWikiPageChunks",
    "infrastructure/milvus_search.py::_searchCollection",
    "infrastructure/milvus_registry_v2.py::_searchV2Collection",
    "infrastructure/milvus_document_search.py::searchDocumentChunks",
    "infrastructure/milvus_document_search.py::searchDocumentChunksV2",
)


def _isCollectionReceiver(node: ast.AST) -> bool:
    """接收者是不是「集合句柄」变量（``collection`` / ``xxxCollection``）。

    只认**变量名**（不是任意 ``.search``）：``re.search`` / ``pattern.search``
    等正则用法与 Milvus 无关，不能混进清单。
    """
    if not isinstance(node, ast.Name):
        return False
    return node.id.lower().endswith("collection")


def _isUnifiedFactory(node: ast.AST) -> bool:
    """表达式是否调用了 ``hnswSearchParams``。"""
    if not isinstance(node, ast.Call):
        return False
    target = node.func
    if isinstance(target, ast.Name):
        return target.id == "hnswSearchParams"
    if isinstance(target, ast.Attribute):
        return target.attr == "hnswSearchParams"
    return False


class _SearchCallCollector(ast.NodeVisitor):
    """收集 Milvus 集合检索调用及其 ``param`` 来源。"""

    def __init__(self, relative: str) -> None:
        self.relative = relative
        #: ``(行号, 所在函数名, param 表达式或 None)``
        self.calls: list[tuple[int, str, ast.AST | None]] = []
        self._functionStack: list[str] = []
        #: 每层作用域里「变量名 → 字典字面量」的映射（用于 ``**kwargs`` 展开）
        self._dictStack: list[dict[str, ast.Dict]] = []

    # -- 作用域 -------------------------------------------------------------
    def _enterFunction(self, name: str) -> None:
        self._functionStack.append(name)
        self._dictStack.append({})

    def _leaveFunction(self) -> None:
        self._functionStack.pop()
        self._dictStack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        self._enterFunction(node.name)
        self.generic_visit(node)
        self._leaveFunction()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
        self._enterFunction(node.name)
        self.generic_visit(node)
        self._leaveFunction()

    def visit_Assign(self, node: ast.Assign) -> None:  # noqa: N802
        if self._dictStack and isinstance(node.value, ast.Dict):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self._dictStack[-1][target.id] = node.value
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:  # noqa: N802
        # 带注解的赋值（``searchKwargs: dict[str, Any] = {...}``）同样是字典来源
        if (
            self._dictStack
            and isinstance(node.value, ast.Dict)
            and isinstance(node.target, ast.Name)
        ):
            self._dictStack[-1][node.target.id] = node.value
        self.generic_visit(node)

    # -- 调用点 -------------------------------------------------------------
    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "search"
            and _isCollectionReceiver(func.value)
        ):
            self.calls.append(
                (
                    node.lineno,
                    self._functionStack[-1] if self._functionStack else "",
                    self._resolveParam(node),
                )
            )
        self.generic_visit(node)

    def _resolveParam(self, call: ast.Call) -> ast.AST | None:
        """取 ``param`` 的来源表达式。

        两种写法都要认：

        - 直接关键字：``collection.search(..., param=hnswSearchParams(k))``；
        - 字典展开：``searchKwargs = {..., "param": hnswSearchParams(k)}`` +
          ``collection.search(**searchKwargs)``（v1/v2 文档检索走这条）。
        """
        for keyword in call.keywords:
            if keyword.arg == "param":
                return keyword.value
            if keyword.arg is None and isinstance(keyword.value, ast.Name):
                scope = self._dictStack[-1] if self._dictStack else {}
                dictNode = scope.get(keyword.value.id)
                if dictNode is None:
                    return None
                for key, value in zip(dictNode.keys, dictNode.values, strict=False):
                    if isinstance(key, ast.Constant) and key.value == "param":
                        return value
        return None


def _collectSearchCalls() -> list[tuple[str, int, str, ast.AST | None]]:
    """扫 ``app/`` 下所有集合检索调用 ⇒ ``(相对路径, 行号, 函数名, param 表达式)``。"""
    found: list[tuple[str, int, str, ast.AST | None]] = []
    for path in sorted(_APP_ROOT.rglob("*.py")):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        collector = _SearchCallCollector(str(path.relative_to(_APP_ROOT)))
        collector.visit(tree)
        for lineNo, functionName, paramNode in collector.calls:
            found.append((collector.relative, lineNo, functionName, paramNode))
    return found


def test_every_milvus_search_goes_through_unified_hnsw_params() -> None:
    """全部 Milvus 集合检索必须走 ``hnswSearchParams``（统一函数）。"""
    offenders: list[str] = []
    for relative, lineNo, _function, paramNode in _collectSearchCalls():
        if paramNode is None or not _isUnifiedFactory(paramNode):
            offenders.append(f"{relative}:{lineNo}")
    assert not offenders, (
        "以下 Milvus 检索绕过统一 HNSW 参数构造（ef 写死会触发 Milvus code=65535）："
        f"{offenders}"
    )


def test_hnsw_call_sites_match_registered_inventory() -> None:
    """调用点清单与登记一致（新增/改名 ⇒ 先登记再改）。"""
    actual = {
        f"{relative}::{functionName}"
        for relative, _lineNo, functionName, _paramNode in _collectSearchCalls()
    }
    assert actual == set(_EXPECTED_CALL_SITES), (
        f"HNSW 调用点清单漂移：实际={sorted(actual)} 登记={sorted(_EXPECTED_CALL_SITES)}"
    )
