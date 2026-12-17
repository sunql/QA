"""外部依赖操作计时（T02 · B03 CI 性能专项）。

用途
----
CI 集成测试的耗时到底花在哪？本模块提供**进程内**的计时采集点：

- **Milvus**：包装 ``pymilvus.Collection`` / ``pymilvus.MilvusClient`` /
  ``pymilvus.utility`` 的实际 SDK 方法（insert / upsert / delete / flush / load /
  search / query / create_index / 建删集合 …），记录每次调用的耗时。
- **PG / Neo4j 夹具**：对清表、种子、应用装配、图清理、建图分段计时。

输出
----
``operations.jsonl``（每行一条 JSON），字段固定为：

``run`` / ``attempt`` / ``shard`` / ``case`` / ``phase`` / ``service`` /
``operation`` / ``collection_alias`` / ``elapsed_ms`` / ``outcome`` /
``error_class``（另加 ``rpc_count``，恒为 ``unknown``）。

隐私红线（不可放宽）
--------------------
- **不记录**测试参数、原文、SQL、模型输入、连接信息、原始向量与业务值。
  本模块只写「操作名 + 集合别名 + 耗时」三类信息。
- 集合别名只取代码里的**常量集合名**（如 ``document_embeddings_v2``），
  不取任何运行时入参里的业务标识。
- 用**单调时钟**（``time.monotonic``）计时，不用墙钟。

归因口径
--------
- ``case``：当前 pytest 节点（由插件写入 contextvar）；**异步后台任务**无法
  可靠归因 ⇒ 记 ``unassigned``。
- ``phase``：当前 pytest 阶段（setup / call / teardown / session / unassigned）。
- **SDK 内部重试不可观测** ⇒ ``rpc_count`` 恒写 ``unknown``；
  **一次客户端调用 ≠ 一次 RPC**（不要把 ``elapsed_ms`` 当成服务端耗时）。
- ``session.flush``（MilvusClient）与 ``Collection.flush``（ORM）是**两个不同**
  的操作名 ⇒ 分开统计。

无操作时是 no-op
----------------
``QA_OPS_LOG`` 未设置 ⇒ 所有写入直接返回 ⇒ 生产运行零开销、零副作用。
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

#: 操作流水文件的环境变量（未设置 ⇒ 全模块 no-op）。
OPS_LOG_ENV = "QA_OPS_LOG"

#: 分片号（由 CI 步骤导出）；本地运行 ⇒ ``unknown``。
SHARD_ENV = "QA_SHARD_INDEX"

#: 无法可靠归因时的占位值。
UNASSIGNED = "unassigned"
UNKNOWN = "unknown"

#: 当前 pytest 节点（插件写入）；无上下文 ⇒ ``unassigned``。
currentCase: ContextVar[str] = ContextVar("qaPerfCurrentCase", default=UNASSIGNED)

#: 当前 pytest 阶段（插件写入）；无上下文 ⇒ ``unassigned``。
currentPhase: ContextVar[str] = ContextVar("qaPerfCurrentPhase", default=UNASSIGNED)

_writeLock = threading.Lock()

#: 采集自身的写盘耗时累计（秒）——用于「采集开销 ≤3%」的**自证**。
_spentSeconds = 0.0


# ---------------------------------------------------------------------------
# 基础写入
# ---------------------------------------------------------------------------


def opsLogPath() -> str | None:
    """操作流水文件路径；未开启采集 ⇒ ``None``（调用方据此 no-op）。"""
    target = os.environ.get(OPS_LOG_ENV)
    if not target:
        return None
    return target


def runIdentifier() -> str:
    """CI run 标识；本地运行 ⇒ ``local``。"""
    return os.environ.get("GITHUB_RUN_ID") or "local"


def attemptIdentifier() -> str:
    """CI attempt 标识；本地运行 ⇒ ``1``。"""
    return os.environ.get("GITHUB_RUN_ATTEMPT") or "1"


def shardIdentifier() -> str:
    """分片号；未导出 ⇒ ``unknown``（**不写 0** —— 0 是合法分片号）。"""
    return os.environ.get(SHARD_ENV) or UNKNOWN


def setCurrentCase(caseId: str) -> None:
    """由 pytest 插件设置当前节点 id。"""
    currentCase.set(caseId or UNASSIGNED)


def setCurrentPhase(phase: str) -> None:
    """由 pytest 插件设置当前阶段。"""
    currentPhase.set(phase or UNASSIGNED)


def _errorClass(exc: BaseException | None) -> str | None:
    """异常类名（**不含消息** —— 消息里可能有业务值）。"""
    if exc is None:
        return None
    return type(exc).__name__


def recordOperation(
    *,
    service: str,
    operation: str,
    elapsedMs: float,
    outcome: str,
    errorClass: str | None = None,
    collectionAlias: str | None = None,
    caseId: str | None = None,
    phase: str | None = None,
) -> None:
    """写一条操作计时记录。

    采集未开启（``QA_OPS_LOG`` 未设置）⇒ 直接返回（no-op）。
    写盘失败**不得**影响被测代码 ⇒ 异常一律吞掉（只记一次 warning 级别的计数）。
    """
    target = opsLogPath()
    if not target:
        return
    row = {
        "run": runIdentifier(),
        "attempt": attemptIdentifier(),
        "shard": shardIdentifier(),
        "case": caseId or currentCase.get(),
        "phase": phase or currentPhase.get(),
        "service": service,
        "operation": operation,
        "collection_alias": collectionAlias,
        "elapsed_ms": round(float(elapsedMs), 3),
        "outcome": outcome,
        "error_class": errorClass,
        # SDK 内部重试不可观测 ⇒ unknown；一次客户端调用 ≠ 一次 RPC。
        "rpc_count": UNKNOWN,
    }
    global _spentSeconds
    start = time.monotonic()
    try:
        line = json.dumps(row, ensure_ascii=False)
        with _writeLock, Path(target).open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError:
        # 采集是「旁路」：写不进去也不能让被测代码失败。
        return
    finally:
        _spentSeconds += time.monotonic() - start


def spentSeconds() -> float:
    """采集自身累计耗时（秒）——用于开销自证。"""
    return _spentSeconds


@contextmanager
def timedOperation(
    service: str,
    operation: str,
    *,
    collectionAlias: str | None = None,
) -> Iterator[None]:
    """给一段**代码块**计时（用于夹具里的清表 / 种子 / 装配等分段）。

    与 SDK 包装不同，这里记录的是**应用层**动作（例：TRUNCATE 全库、
    构造 FastAPI 应用），不是单次 RPC。
    """
    start = time.monotonic()
    outcome = "ok"
    errorClass: str | None = None
    try:
        yield
    except BaseException as exc:  # noqa: BLE001 —— 计时器不得吞掉业务异常
        outcome = "error"
        errorClass = _errorClass(exc)
        raise
    finally:
        recordOperation(
            service=service,
            operation=operation,
            elapsedMs=(time.monotonic() - start) * 1000.0,
            outcome=outcome,
            errorClass=errorClass,
            collectionAlias=collectionAlias,
        )


# ---------------------------------------------------------------------------
# Milvus SDK 包装
# ---------------------------------------------------------------------------

#: 已安装的包装：(owner, attrName, originalFn)
_installedProbes: list[tuple[Any, str, Any]] = []
_probesInstalled = False


def _collectionAliasOf(owner: Any, name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str | None:
    """取集合别名（只取**代码里的常量集合名**，不取业务入参）。"""
    if name in {"drop_collection", "has_collection", "list_collections"}:
        alias = kwargs.get("collection_name")
        return str(alias) if isinstance(alias, str) else None
    if name in {"insert", "upsert", "delete", "flush", "load", "release", "search",
                "query", "hybrid_search", "create_index"}:
        alias = kwargs.get("collection_name")
        if isinstance(alias, str):
            return alias
    # ORM Collection 实例：``self.name`` 是常量集合名。
    instanceName = getattr(owner, "name", None)
    if isinstance(instanceName, str) and instanceName:
        return instanceName
    return None


def _wrapSdkMethod(owner: Any, attrName: str, operation: str, service: str = "milvus") -> None:
    """包装一个 SDK 方法：保留返回值 / 参数 / timeout / 异常，finally 计时。"""
    original = getattr(owner, attrName, None)
    if original is None or getattr(original, "__qaPerfProbed__", False):
        return

    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        start = time.monotonic()
        outcome = "ok"
        errorClass: str | None = None
        try:
            return original(self, *args, **kwargs)
        except BaseException as exc:  # noqa: BLE001 —— 原样抛回，不改语义
            outcome = "error"
            errorClass = _errorClass(exc)
            raise
        finally:
            alias = _collectionAliasOf(self, attrName, args, kwargs)
            recordOperation(
                service=service,
                operation=operation,
                elapsedMs=(time.monotonic() - start) * 1000.0,
                outcome=outcome,
                errorClass=errorClass,
                collectionAlias=alias,
            )

    wrapper.__qaPerfProbed__ = True  # type: ignore[attr-defined]
    wrapper.__qaPerfOriginal__ = original  # type: ignore[attr-defined]
    wrapper.__qaPerfOperation__ = operation  # type: ignore[attr-defined]
    setattr(owner, attrName, wrapper)
    _installedProbes.append((owner, attrName, original))


def _wrapSdkFunction(module: Any, attrName: str, operation: str, service: str = "milvus") -> None:
    """包装一个**模块级函数**（``pymilvus.utility`` 的 drop_collection 等）。"""
    original = getattr(module, attrName, None)
    if original is None or getattr(original, "__qaPerfProbed__", False):
        return

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = time.monotonic()
        outcome = "ok"
        errorClass: str | None = None
        try:
            return original(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001
            outcome = "error"
            errorClass = _errorClass(exc)
            raise
        finally:
            alias = _collectionAliasOf(module, attrName, args, kwargs)
            recordOperation(
                service=service,
                operation=operation,
                elapsedMs=(time.monotonic() - start) * 1000.0,
                outcome=outcome,
                errorClass=errorClass,
                collectionAlias=alias,
            )

    wrapper.__qaPerfProbed__ = True  # type: ignore[attr-defined]
    wrapper.__qaPerfOriginal__ = original  # type: ignore[attr-defined]
    wrapper.__qaPerfOperation__ = operation  # type: ignore[attr-defined]
    setattr(module, attrName, wrapper)
    _installedProbes.append((module, attrName, original))


#: ORM Collection 的方法 → 操作名。
_COLLECTION_OPERATIONS: dict[str, str] = {
    "insert": "Collection.insert",
    "upsert": "Collection.upsert",
    "delete": "Collection.delete",
    "flush": "Collection.flush",
    "load": "Collection.load",
    "release": "Collection.release",
    "search": "Collection.search",
    "query": "Collection.query",
    "hybrid_search": "Collection.hybrid_search",
    "create_index": "Collection.create_index",
}

#: MilvusClient（会话式客户端）的方法 → 操作名。
_CLIENT_OPERATIONS: dict[str, str] = {
    "insert": "MilvusClient.insert",
    "upsert": "MilvusClient.upsert",
    "delete": "MilvusClient.delete",
    "flush": "MilvusClient.flush",
    "load": "MilvusClient.load",
    "release": "MilvusClient.release",
    "search": "MilvusClient.search",
    "query": "MilvusClient.query",
    "create_collection": "MilvusClient.create_collection",
    "drop_collection": "MilvusClient.drop_collection",
}

#: utility 的模块级函数 → 操作名。
_UTILITY_OPERATIONS: dict[str, str] = {
    "drop_collection": "utility.drop_collection",
    "has_collection": "utility.has_collection",
    "list_collections": "utility.list_collections",
    "wait_for_loading_complete": "utility.wait_for_loading_complete",
}


def installMilvusProbes() -> bool:
    """包装 Milvus SDK 方法。已安装 ⇒ 直接返回 True。

    返回 False 表示 pymilvus 不可用（此时不采集，不影响其它逻辑）。
    """
    global _probesInstalled
    if _probesInstalled:
        return True
    try:
        import pymilvus
    except Exception:  # noqa: BLE001 —— pymilvus 缺失时只是没有 Milvus 采集
        return False

    collection = getattr(pymilvus, "Collection", None)
    if collection is not None:
        for attrName, operation in _COLLECTION_OPERATIONS.items():
            _wrapSdkMethod(collection, attrName, operation)
        # ⚠️ 名字是 ``init`` 不是 ``create``：``Collection(...)`` 既用于**新建**
        # 也用于**挂接已有集合**（``_ensureCollection`` 两种都走它）⇒ 用
        # ``create_index`` 作为「真的建了索引」的信号，两个一起看才准。
        _wrapSdkMethod(collection, "__init__", "Collection.init")

    client = getattr(pymilvus, "MilvusClient", None)
    if client is not None:
        for attrName, operation in _CLIENT_OPERATIONS.items():
            _wrapSdkMethod(client, attrName, operation)

    utility = getattr(pymilvus, "utility", None)
    if utility is not None:
        for attrName, operation in _UTILITY_OPERATIONS.items():
            _wrapSdkFunction(utility, attrName, operation)

    _probesInstalled = True
    return True


def removeProbes() -> None:
    """解除**所有**包装（恢复原方法）。用于「采集结束」与测试清理。"""
    global _probesInstalled
    while _installedProbes:
        owner, attrName, original = _installedProbes.pop()
        setattr(owner, attrName, original)
    _probesInstalled = False


def installAllProbes() -> bool:
    """安装全部 SDK 包装（Milvus + Neo4j）。"""
    milvusOk = installMilvusProbes()
    installNeo4jProbes()
    return milvusOk


def probesInstalled() -> bool:
    """当前是否已安装 Milvus 包装。"""
    return _probesInstalled


# ---------------------------------------------------------------------------
# Neo4j 包装（建图 / 图清理）
# ---------------------------------------------------------------------------


def _wrapNeo4jSession(session: Any) -> Any:
    """包装一个 Neo4j session 的 ``run``（保留返回值 / 参数 / 异常）。"""
    originalRun = getattr(session, "run", None)
    if originalRun is None or getattr(originalRun, "__qaPerfProbed__", False):
        return session

    def run(*args: Any, **kwargs: Any) -> Any:
        start = time.monotonic()
        outcome = "ok"
        errorClass: str | None = None
        try:
            return originalRun(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001
            outcome = "error"
            errorClass = _errorClass(exc)
            raise
        finally:
            recordOperation(
                service="neo4j",
                operation="neo4j.run",
                elapsedMs=(time.monotonic() - start) * 1000.0,
                outcome=outcome,
                errorClass=errorClass,
                collectionAlias="graph",
            )

    run.__qaPerfProbed__ = True  # type: ignore[attr-defined]
    run.__qaPerfOriginal__ = originalRun  # type: ignore[attr-defined]
    try:
        session.run = run
    except AttributeError:
        # 某些 session 实现不允许实例属性赋值 ⇒ 放弃包装（不影响功能）。
        return session
    return session


def installNeo4jProbes() -> bool:
    """包装 ``neo4j.Driver.session`` ⇒ 每次拿到的 session 的 ``run`` 都被计时。

    ⚠️ 计时口径：``session.run`` 返回**惰性 Result** ⇒ 这里量到的是
    「查询提交往返」而不是「全量行消费」；报告里按 ``neo4j.run`` 解读。
    """
    global _probesInstalled
    try:
        from neo4j import Driver
    except Exception:  # noqa: BLE001 —— neo4j 缺失时只是没有图采集
        return False

    originalSession = getattr(Driver, "session", None)
    if originalSession is None or getattr(originalSession, "__qaPerfProbed__", False):
        return True

    def session(self: Any, *args: Any, **kwargs: Any) -> Any:
        return _wrapNeo4jSession(originalSession(self, *args, **kwargs))

    session.__qaPerfProbed__ = True  # type: ignore[attr-defined]
    session.__qaPerfOriginal__ = originalSession  # type: ignore[attr-defined]
    Driver.session = session  # type: ignore[method-assign]
    _installedProbes.append((Driver, "session", originalSession))
    return True
