"""外部依赖操作计时的**行为**守卫（T02 · B03 CI 性能专项）。

钉死的语义
----------
1. ``QA_OPS_LOG`` 未设置 ⇒ **完全 no-op**（不写文件、不改行为）。
2. 包装 SDK 方法时：**保留原返回值、参数、timeout 与异常**；``finally`` 计时；
   结束能**解除包装**。
3. ``Collection.flush``（ORM）与 ``MilvusClient.flush``（会话式客户端）是
   **两个不同的操作名** ⇒ 分开统计。
4. ``rpc_count`` 恒为 ``unknown``（SDK 内部重试不可观测；
   **一次客户端调用 ≠ 一次 RPC**）。
5. 字段固定：run / attempt / shard / case / phase / service / operation /
   collection_alias / elapsed_ms / outcome / error_class。
6. **不记录**业务值（向量、原文、SQL、参数…）——只记操作名与集合别名。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.utils import qa_perf_ops

_REQUIRED_FIELDS = {
    "run",
    "attempt",
    "shard",
    "case",
    "phase",
    "service",
    "operation",
    "collection_alias",
    "elapsed_ms",
    "outcome",
    "error_class",
}


class _FakeCollection:
    """假的 Milvus 集合（只用于验证包装语义，不碰真 Milvus）。"""

    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def flush(self, timeout: float | None = None) -> str:
        self.calls.append(((), {"timeout": timeout}))
        return "flushed"

    def insert(self, data: list[Any]) -> int:
        self.calls.append(((data,), {}))
        return len(data)

    def boom(self) -> None:
        raise RuntimeError("原始异常")


@pytest.fixture
def opsLog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """开启操作采集，返回流水文件路径。"""
    target = tmp_path / "operations.jsonl"
    monkeypatch.setenv(qa_perf_ops.OPS_LOG_ENV, str(target))
    monkeypatch.setenv("GITHUB_RUN_ID", "4242")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.setenv(qa_perf_ops.SHARD_ENV, "3")
    return target


def _readRows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_noop_without_ops_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """没开采集 ⇒ 不写文件，也不抛。"""
    monkeypatch.delenv(qa_perf_ops.OPS_LOG_ENV, raising=False)

    qa_perf_ops.recordOperation(
        service="milvus", operation="Collection.flush", elapsedMs=1.0, outcome="ok"
    )

    assert not (tmp_path / "operations.jsonl").exists()


def test_record_operation_has_all_required_fields(opsLog: Path) -> None:
    """字段齐全且取值正确。"""
    qa_perf_ops.recordOperation(
        service="milvus",
        operation="Collection.flush",
        elapsedMs=12.3456,
        outcome="ok",
        collectionAlias="document_embeddings_v2",
    )

    rows = _readRows(opsLog)
    assert len(rows) == 1
    row = rows[0]
    assert _REQUIRED_FIELDS.issubset(set(row))
    assert row["run"] == "4242"
    assert row["attempt"] == "2"
    assert row["shard"] == "3"
    assert row["service"] == "milvus"
    assert row["operation"] == "Collection.flush"
    assert row["collection_alias"] == "document_embeddings_v2"
    assert row["elapsed_ms"] == 12.346
    assert row["outcome"] == "ok"
    assert row["error_class"] is None
    assert row["rpc_count"] == "unknown"
    assert row["case"] == "unassigned"
    assert row["phase"] == "unassigned"


def test_wrapper_preserves_return_value_and_arguments(opsLog: Path) -> None:
    """包装后：返回值、位置参数、关键字参数（含 timeout）全部原样。"""
    qa_perf_ops._wrapSdkMethod(_FakeCollection, "flush", "Collection.flush")
    try:
        collection = _FakeCollection("document_embeddings")
        result = collection.flush(timeout=30.0)

        assert result == "flushed"
        assert collection.calls == [((), {"timeout": 30.0})]
        rows = _readRows(opsLog)
        assert len(rows) == 1
        assert rows[0]["operation"] == "Collection.flush"
        assert rows[0]["collection_alias"] == "document_embeddings"
        assert rows[0]["outcome"] == "ok"
    finally:
        qa_perf_ops.removeProbes()


def test_wrapper_preserves_exception(opsLog: Path) -> None:
    """原始异常**原样抛回**（不吞、不改类型），同时记录 error_class。"""
    qa_perf_ops._wrapSdkMethod(_FakeCollection, "boom", "Collection.boom")
    try:
        collection = _FakeCollection("x")
        with pytest.raises(RuntimeError, match="原始异常"):
            collection.boom()

        rows = _readRows(opsLog)
        assert len(rows) == 1
        assert rows[0]["outcome"] == "error"
        assert rows[0]["error_class"] == "RuntimeError"
    finally:
        qa_perf_ops.removeProbes()


def test_remove_probes_restores_original_methods() -> None:
    """解除包装后原方法**原样**回来（不留副作用）。"""
    original = _FakeCollection.flush
    qa_perf_ops._wrapSdkMethod(_FakeCollection, "flush", "Collection.flush")
    assert _FakeCollection.flush is not original

    qa_perf_ops.removeProbes()

    assert _FakeCollection.flush is original


def test_install_milvus_probes_distinguishes_flush_operations() -> None:
    """``Collection.flush`` 与 ``MilvusClient.flush`` 是**两个**操作名。"""
    pymilvus = pytest.importorskip("pymilvus")
    originalCollectionFlush = pymilvus.Collection.flush
    originalClientFlush = pymilvus.MilvusClient.flush
    try:
        assert qa_perf_ops.installMilvusProbes() is True
        assert pymilvus.Collection.flush.__qaPerfOperation__ == "Collection.flush"
        assert pymilvus.MilvusClient.flush.__qaPerfOperation__ == "MilvusClient.flush"
        assert pymilvus.Collection.insert.__qaPerfOperation__ == "Collection.insert"
        assert pymilvus.utility.drop_collection.__qaPerfOperation__ == "utility.drop_collection"
    finally:
        qa_perf_ops.removeProbes()

    assert pymilvus.Collection.flush is originalCollectionFlush
    assert pymilvus.MilvusClient.flush is originalClientFlush


def test_case_attribution_uses_contextvar(opsLog: Path) -> None:
    """用例归因走 contextvar（插件写入）。"""
    qa_perf_ops.setCurrentCase("app/tests/integration/test_x.py::test_y")
    qa_perf_ops.setCurrentPhase("call")
    try:
        qa_perf_ops.recordOperation(
            service="postgres", operation="pg.truncate", elapsedMs=5.0, outcome="ok"
        )
    finally:
        qa_perf_ops.setCurrentCase("unassigned")
        qa_perf_ops.setCurrentPhase("unassigned")

    rows = _readRows(opsLog)
    assert rows[0]["case"] == "app/tests/integration/test_x.py::test_y"
    assert rows[0]["phase"] == "call"


def test_timed_operation_records_error_and_reraises(opsLog: Path) -> None:
    """``timedOperation`` 记录 error_class，**并把异常原样抛回**。"""
    with (
        pytest.raises(ValueError, match="boom"),
        qa_perf_ops.timedOperation("postgres", "pg.truncate"),
    ):
        raise ValueError("boom")

    rows = _readRows(opsLog)
    assert len(rows) == 1
    assert rows[0]["operation"] == "pg.truncate"
    assert rows[0]["outcome"] == "error"
    assert rows[0]["error_class"] == "ValueError"


def test_timed_operation_records_success(opsLog: Path) -> None:
    """成功路径也记录（耗时 ≥ 0，outcome=ok）。"""
    with qa_perf_ops.timedOperation("neo4j", "neo4j.cleanup", collectionAlias="graph"):
        pass

    rows = _readRows(opsLog)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "ok"
    assert rows[0]["collection_alias"] == "graph"
    assert rows[0]["elapsed_ms"] >= 0


def test_recorded_rows_contain_no_business_payload(opsLog: Path) -> None:
    """产物里**不得**出现业务值（向量 / 原文 / 参数 / SQL）。"""
    qa_perf_ops.recordOperation(
        service="milvus",
        operation="Collection.insert",
        elapsedMs=3.0,
        outcome="ok",
        collectionAlias="document_embeddings",
    )
    raw = opsLog.read_text(encoding="utf-8")
    for forbidden in (
        "chunk_text",
        "document_id",
        "SELECT ",
        "INSERT INTO",
        "password",
        "secret",
        "embedding\":",
    ):
        assert forbidden not in raw, f"产物里出现了业务内容：{forbidden}"
    # 字段集合固定 ⇒ 不存在「顺手把 payload 也写进去」的可能。
    rows = _readRows(opsLog)
    assert set(rows[0]) == _REQUIRED_FIELDS | {"rpc_count"}
