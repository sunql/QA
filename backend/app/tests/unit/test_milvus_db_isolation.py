"""Milvus 连接按 database 隔离（防测试 drop 打到生产集合）。

回归 2026-09-30：integration 的 milvusCleanClient 夹具 drop 的是**真实容器上的
本体集合**，而连接挂在默认库 = 生产库 —— 一次裸 pytest 就把线上向量删空。
现在 MILVUS_DB_NAME 决定连接挂哪个逻辑库（空 → "default"），且**配置变了要重连**，
否则被缓存的默认库连接会把「测试库」配置静默吞掉，drop 依旧打回生产。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import app.infrastructure.milvus_client as milvus_client
from app.tests import milvus_isolation


@pytest.fixture()
def fakeMilvusConn(monkeypatch: pytest.MonkeyPatch):
    """隔离 pymilvus：记录 connect/disconnect 调用，has_connection 可控。"""
    monkeypatch.setattr(milvus_client, "_connectedDbName", None)
    events: list[tuple] = []
    state = {"hasConnection": False}

    monkeypatch.setattr(
        milvus_client.connections, "has_connection", lambda alias: state["hasConnection"]
    )

    def _connect(**kwargs):
        events.append(("connect", kwargs.get("db_name")))
        state["hasConnection"] = True

    monkeypatch.setattr(milvus_client.connections, "connect", _connect)
    monkeypatch.setattr(
        milvus_client.connections, "disconnect",
        lambda alias: (events.append(("disconnect", alias)), state.update(hasConnection=False)),
    )
    monkeypatch.setattr(milvus_client.utility, "list_collections", lambda using=None: [])
    monkeypatch.setattr(milvus_client, "_getUri", lambda: "http://localhost:19530")
    return events, monkeypatch


def _setDbName(monkeypatch, value: str) -> None:
    monkeypatch.setattr(
        milvus_client, "getSettings", lambda: SimpleNamespace(milvusUri="http://x:19530", milvusDbName=value),
    )


class TestDbNameResolution:
    def test_empty_setting_means_default_database(self, fakeMilvusConn) -> None:
        events, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "")

        milvus_client._connect()

        assert events == [("connect", "default")]

    def test_named_database_is_passed_through(self, fakeMilvusConn) -> None:
        events, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "qa_test")

        milvus_client._connect()

        assert events == [("connect", "qa_test")]


class TestGuardRefusesDefaultDatabase:
    """闸门本身必须被测：它才是「不静默删生产」的最后一道防线。

    上面那组用例只覆盖 _connect 的透传/重连；即便有人把 _dropOntologyCollections
    里的 guardIsolatedDatabase() 调用删掉，它们照样全绿，而裸 pytest 会重新
    删空线上向量 —— 正是本次事故的回归类。
    """

    def test_refuses_when_database_is_default(self, fakeMilvusConn) -> None:
        _, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "")

        with pytest.raises(RuntimeError, match="默认库"):
            milvus_isolation.guardIsolatedDatabase()

    def test_refuses_when_database_is_explicitly_default(self, fakeMilvusConn) -> None:
        _, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "default")

        with pytest.raises(RuntimeError):
            milvus_isolation.guardIsolatedDatabase()

    def test_allows_isolated_database(self, fakeMilvusConn) -> None:
        """反向用例：独立库不能被闸门误拦（否则测试套件整体不可跑）。"""
        _, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "qa_test")

        milvus_isolation.guardIsolatedDatabase()  # 不抛即通过

    def test_destructive_drop_refuses_before_touching_milvus(self, fakeMilvusConn) -> None:
        """drop 入口必须自带闸门：默认库下抛错，且不发起任何连接。"""
        events, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "")

        with pytest.raises(RuntimeError):
            milvus_isolation.dropOntologyCollectionsForTest()

        assert events == [], "闸门必须拦在连接/删集合之前"


class TestTestProcessIsPinnedToIsolatedDatabase:
    """回归 2026-09-30：根 conftest 把 MILVUS_DB_NAME 钉到独立库。

    若有人把 app/tests/conftest.py 的赋值改回 os.environ.setdefault(...)，外部
    未设该变量时测试进程会落回默认库（= 生产）；本用例即为此而设。用真实
    getSettings()（不做 monkeypatch），测的就是进程实际生效的配置。
    """

    def test_pinned_database_is_not_production(self) -> None:
        from app.config import getSettings

        dbName = getSettings().milvusDbName
        assert dbName and dbName != "default", (
            f"测试进程的 Milvus database 落在了默认库（{dbName or '空'}）："
            "破坏性夹具会删生产本体向量。见 app/tests/conftest.py 的 MILVUS_DB_NAME 赋值。"
        )


class TestDocumentCollectionSsot:
    """批 3a：document 集合名进 SSOT（milvus_collections）。

    document 集合将新建 v2（版本化向量底座）；在写任何 v2 数据之前，集合名必须
    只有一处定义 —— 否则改名/双写时漏改一处 ⇒ 锁错集合 / 读错集合（本体集合
    2026-11-17 事故的同一回归类）。
    """

    def test_document_constants_registered_in_ssot(self) -> None:
        from app.infrastructure import milvus_collections

        assert milvus_collections.DOCUMENT_EMBEDDINGS_COLLECTION == "document_embeddings"
        assert milvus_collections.DOCUMENT_EMBEDDINGS_V2_COLLECTION == "document_embeddings_v2"

    def test_milvus_client_document_name_uses_ssot(self) -> None:
        from app.infrastructure import milvus_collections

        assert milvus_client._DOCUMENT_COLLECTION_NAME is (
            milvus_collections.DOCUMENT_EMBEDDINGS_COLLECTION
        )


class TestDocumentDropGate:
    """document 集合的破坏性清理必须过 ``guardIsolatedDatabase`` 闸门。

    回归面与本体集合同一类：裸 pytest 曾把线上本体向量删空，本体集合因此建闸，
    document 集合当时漏了（test_rag_clearance 直连默认库硬编码 drop）。
    """

    def test_destructive_document_drop_refuses_before_touching_milvus(
        self, fakeMilvusConn
    ) -> None:
        events, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "")

        with pytest.raises(RuntimeError):
            milvus_isolation.dropDocumentCollectionsForTest()

        assert events == [], "闸门必须拦在连接/删集合之前"

    def test_document_drop_drops_v1_and_v2_then_rebuilds_v1(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """隔离库上：drop v1（存在）+ v2（存在）→ 重建 v1 → 返回 dropped 列表。"""
        _setDbName(monkeypatch, "qa_test")
        calls: list[tuple] = []
        monkeypatch.setattr(
            milvus_isolation, "ensureIsolatedDatabase", lambda name: calls.append(("ensure_db", name))
        )
        monkeypatch.setattr(milvus_isolation, "_connect", lambda: calls.append(("connect",)))
        monkeypatch.setattr(
            milvus_isolation.utility,
            "has_collection",
            lambda name, using=None: name in ("document_embeddings", "document_embeddings_v2"),
        )

        class _FakeCollection:
            def __init__(self, name: str, using: str | None = None) -> None:
                self._name = name

            def drop(self) -> None:
                calls.append(("drop", self._name))

        monkeypatch.setattr(milvus_isolation, "Collection", _FakeCollection)
        monkeypatch.setattr(
            milvus_isolation, "ensureDocumentCollection", lambda: calls.append(("rebuild_v1",))
        )

        dropped = milvus_isolation.dropDocumentCollectionsForTest()

        assert dropped == ["document_embeddings", "document_embeddings_v2"]
        assert calls[0] == ("ensure_db", "qa_test")
        assert calls[1] == ("connect",)
        assert ("drop", "document_embeddings") in calls
        assert ("drop", "document_embeddings_v2") in calls
        assert calls[-1] == ("rebuild_v1",)


class TestRagClearanceDropGoesThroughGate:
    """源码扫描：test_rag_clearance.py 不得再直调 document 集合 drop。

    与闸门单测互补 —— 即便有人在夹具里绕过 dropDocumentCollectionsForTest，
    本用例也会红（「删掉闸门调用同样全绿」正是本模块要堵的回归类）。
    """

    def test_no_direct_document_collection_drop(self) -> None:
        from pathlib import Path

        source = (
            Path(__file__).resolve().parents[1] / "integration" / "test_rag_clearance.py"
        ).read_text(encoding="utf-8")

        assert 'Collection("document_embeddings").drop()' not in source
        # 更强的不变量：集合名字面量不得在该文件出现（硬编码 _DOC = "document_embeddings" 同样禁止）。
        assert '"document_embeddings"' not in source


class TestDbNameSwitchForcesReconnect:
    def test_reconnects_when_database_setting_changes(self, fakeMilvusConn) -> None:
        """复用连接的快路径必须比 database：配置变更后被吞掉就删回生产集合。"""
        events, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "qa_test")
        milvus_client._connect()
        events.clear()

        _setDbName(monkeypatch, "")
        milvus_client._connect()

        assert events[0][0] == "disconnect"
        assert events[-1] == ("connect", "default")

    def test_reuses_connection_when_database_unchanged(self, fakeMilvusConn) -> None:
        events, monkeypatch = fakeMilvusConn
        _setDbName(monkeypatch, "qa_test")
        milvus_client._connect()
        events.clear()

        milvus_client._connect()

        assert events == []


class TestEnsureIsolatedDatabaseForTest:
    """`ensureIsolatedDatabaseForTest` 必须按**当前配置**的库名幂等建库。

    回归（PR #116 / PR #119）：`qa_ci` 这类隔离库惰性创建，CI 分片按「排序后
    下标 mod N」切分 ⇒ 新增一个 integration 文件就把部分文件挪进一个「还没人
    建过库」的分片 ⇒ 直接撞 `database not found[qa_ci]`，在闸门上表现为净新增
    失败（假回归）。测试文件自己挂 module 级 autouse 夹具调本函数即可解耦执行顺序。
    """

    def _fakeClient(self, monkeypatch, databases: list[str], calls: list[tuple]) -> None:
        import pymilvus

        class FakeClient:
            def __init__(self, uri: str) -> None:
                calls.append(("client", uri))

            def list_databases(self) -> list[str]:
                calls.append(("list",))
                return databases

            def create_database(self, name: str) -> None:
                calls.append(("create", name))

            def close(self) -> None:
                calls.append(("close",))

        monkeypatch.setattr(pymilvus, "MilvusClient", FakeClient)

    def test_creates_database_when_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple] = []
        self._fakeClient(monkeypatch, ["default"], calls)
        _setDbName(monkeypatch, "qa_ci")

        milvus_isolation.ensureIsolatedDatabaseForTest()

        assert ("create", "qa_ci") in calls
        assert calls[-1] == ("close",)

    def test_noop_when_database_already_exists(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple] = []
        self._fakeClient(monkeypatch, ["default", "qa_ci"], calls)
        _setDbName(monkeypatch, "qa_ci")

        milvus_isolation.ensureIsolatedDatabaseForTest()

        assert not [c for c in calls if c[0] == "create"]
