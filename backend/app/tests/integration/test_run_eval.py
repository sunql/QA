"""A5 检索评估主脚本集成测试（真实 PostgreSQL；检索用 searchFn 注入，不碰 Milvus）。

覆盖 brief 要求的五类用例：

1. 主链路：2 篇 DOC-EVAL-T* catalog + 1 正 1 负 golden；注入 searchFn；
   断言指标、恰好一行 passed=True、failures 为空。
2. 门槛失败：极高门槛 + 注入「未命中」hits ⇒ passed=False、failures.metrics
   含键名，CLI 退出码 1。
3. 语料缺失：golden 引用不存在的编号 ⇒ 退出码 2，且**不落行**。
4. 生产拒绝：APP_ENV=production 且未 --allow-prod ⇒ 退出码 4，不落行。
5. --compare：两份归档指标 → compareMetrics 输出（delta=b-a）。
6. --write-baseline：跑完后 thresholds = metrics × 0.95，退出码 0。

检索注入意味着本文件无需 embedding / Milvus；DB 走 integration conftest 的
真实 PG（Alembic upgrade head，含 0178 `retrieval_eval_run`）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import RetrievalEvalRun
from app.domain.models import DocumentCatalog
from scripts.eval.run_eval import (
    EXIT_INFRA,
    EXIT_MISSING_CORPUS,
    EXIT_OK,
    EXIT_PROD_REFUSED,
    EXIT_THRESHOLD,
    main,
    runEval,
    runMain,
)

GOLDEN_VERSION = 7


def _golden(cases: list[dict], documents: list[str] | None = None) -> dict:
    documents = documents or ["DOC-EVAL-T1", "DOC-EVAL-T2"]
    return {
        "version": GOLDEN_VERSION,
        "seed": 1,
        "documents": [
            {
                "id": docId,
                "filename": f"fixture_{index}.pdf",
                "title": docId,
                "securityLevel": "L1",
                "type": "contract",
            }
            for index, docId in enumerate(documents, start=1)
        ],
        "cases": cases,
    }


def _positive(caseId: str) -> dict:
    return {
        "id": caseId,
        "type": "contract",
        "question": "q1",
        "expectedDocuments": ["DOC-EVAL-T1"],
        "expectedPages": [1],
        "expectedParagraphs": [],
        "negative": False,
        "securityLevel": "L1",
    }


def _negative(caseId: str) -> dict:
    return {
        "id": caseId,
        "type": "negative",
        "question": "n1",
        "expectedDocuments": [],
        "expectedPages": [],
        "expectedParagraphs": [],
        "negative": True,
    }


async def _insertCatalog(session: AsyncSession, documentId: str) -> None:
    session.add(
        DocumentCatalog(
            document_id=documentId,
            document_name=documentId,
            document_type="OTHER",
            version="v1.0",
            owner="",
            security_level="L1",
        )
    )
    await session.commit()


def _writeJson(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _fakeHitSearch(records: dict[str, Any]):
    """按 query 返回固定 hits，并记录调用参数（校验 top_k/security_level/session）。"""

    async def fakeSearch(query: str, **kwargs: Any) -> list[dict]:
        records.setdefault("calls", []).append({"query": query, **kwargs})
        return {
            "q1": [{"document_id": "DOC-EVAL-T1", "score": 0.9, "page_number": 1}],
            "n1": [{"document_id": "DOC-EVAL-T2", "score": 0.2, "page_number": None}],
        }[query]

    return fakeSearch


def _missSearch(records: dict[str, Any] | None = None):
    """正例排到第 6 且页号错；负例 top1 分数过高（不构成拒绝）。

    这样五项指标全部不达标：hitAt3=hitAt5=0、mrr=1/6、pageHitRate=0、
    negativeRejectRate=0 —— 都是**已定义**的值（不是 None），才能验证门槛判定。
    """

    async def fakeSearch(query: str, **kwargs: Any) -> list[dict]:
        if records is not None:
            records.setdefault("calls", []).append({"query": query, **kwargs})
        if query == "q1":
            filler = [
                {"document_id": "DOC-EVAL-T2", "score": 0.95 - index * 0.01, "page_number": 1}
                for index in range(5)
            ]
            return [*filler, {"document_id": "DOC-EVAL-T1", "score": 0.5, "page_number": 2}]
        return [{"document_id": "DOC-EVAL-T2", "score": 0.95, "page_number": None}]

    return fakeSearch


async def _countRuns(session: AsyncSession) -> int:
    rows = (await session.execute(select(RetrievalEvalRun))).scalars().all()
    return len(rows)


async def test_run_eval_pipeline_with_injected_search(dbSession: AsyncSession, tmp_path: Path) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    records: dict[str, Any] = {}

    # Act
    result = await runEval(
        searchFn=_fakeHitSearch(records),
        goldenPath=goldenPath,
        thresholdsPath=thresholdsPath,
        resultsDir=tmp_path / "results",
    )

    # Assert
    assert result.metrics.hitAt3 == 1.0
    assert result.metrics.hitAt5 == 1.0
    assert result.metrics.mrr == 1.0
    assert result.metrics.pageHitRate == 1.0
    assert result.metrics.negativeRejectRate == 1.0
    assert result.metrics.sampleCount == 1
    assert result.passed is True
    assert result.failures is None
    assert result.caseCount == 2
    assert result.corpusDocCount == 2
    assert records["calls"][0]["top_k"] == 10
    # 默认 = 管理员/全密级口径：不按用例自带 securityLevel 过滤
    assert records["calls"][0]["security_level"] is None
    assert records["calls"][0]["session"] is not None

    rows = (await dbSession.execute(select(RetrievalEvalRun))).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.passed is True
    assert row.failures is None
    assert row.golden_version == GOLDEN_VERSION
    assert row.case_count == 2
    assert row.corpus_doc_count == 2
    assert row.metrics["hitAt3"] == 1.0
    assert row.duration_ms >= 0
    assert row.git_sha is None or len(row.git_sha) == 40

    archives = list((tmp_path / "results").glob("run-*.json"))
    assert len(archives) == 1
    archived = json.loads(archives[0].read_text(encoding="utf-8"))
    assert archived["metrics"]["hitAt3"] == 1.0
    assert archived["passed"] is True
    assert archived["engine"] is None


async def test_run_eval_engine_dimension_written(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    """引擎对决：engine 写进 retrieval_eval_run 行与归档（A5 回归为 NULL）。"""

    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})

    result = await runEval(
        searchFn=_fakeHitSearch({}),
        goldenPath=goldenPath,
        thresholdsPath=thresholdsPath,
        resultsDir=tmp_path / "results",
        engine="docling",
    )

    assert result.passed is True
    rows = (await dbSession.execute(select(RetrievalEvalRun))).scalars().all()
    assert len(rows) == 1
    assert rows[0].engine == "docling"

    archives = list((tmp_path / "results").glob("run-*-docling.json"))
    assert len(archives) == 1
    archived = json.loads(archives[0].read_text(encoding="utf-8"))
    assert archived["engine"] == "docling"


async def test_run_eval_security_level_flag_passes_explicit_filter(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    records: dict[str, Any] = {}

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--security-level",
            "L2",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch(records),
    )

    # Assert
    assert exitCode == EXIT_OK
    assert {call["security_level"] for call in records["calls"]} == {"L2"}


async def test_run_eval_search_failure_twice_exits_3_no_row(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    calls = {"count": 0}

    async def alwaysFail(query: str, **kwargs: Any) -> list[dict]:
        calls["count"] += 1
        raise RuntimeError("milvus down")

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=alwaysFail,
    )

    # Assert：每个用例最多试 2 次，首个用例即失败 ⇒ 总调用 2 次、不落行
    assert exitCode == EXIT_INFRA
    assert calls["count"] == 2
    assert await _countRuns(dbSession) == 0
    assert not list((tmp_path / "results").glob("run-*.json"))


async def test_run_eval_search_failure_once_then_retry_succeeds(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    goodSearch = _fakeHitSearch({})
    calls = {"count": 0}

    async def flakySearch(query: str, **kwargs: Any) -> list[dict]:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("transient")
        return await goodSearch(query, **kwargs)

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=flakySearch,
    )

    # Assert：首用例重试后成功，全链路通过
    assert exitCode == EXIT_OK
    assert calls["count"] == 3  # 1 次失败 + 2 个用例各 1 次成功
    assert await _countRuns(dbSession) == 1


async def test_run_eval_archive_failure_exits_3_without_row(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    # Arrange：resultsDir 指向一个普通文件 ⇒ mkdir 必然失败（写盘在 commit 之前）
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    blocker = tmp_path / "results-is-a-file"
    blocker.write_text("x", encoding="utf-8")

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(blocker),
        ],
        searchFn=_fakeHitSearch({}),
    )

    # Assert：归档失败 ⇒ 退出 3 且没有耐久行（写盘先于 commit）
    assert exitCode == EXIT_INFRA
    assert await _countRuns(dbSession) == 0


async def test_run_eval_threshold_failure_exits_1(dbSession: AsyncSession, tmp_path: Path) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(
        tmp_path / "thresholds.json",
        {key: 0.99 for key in ("hitAt3", "hitAt5", "mrr", "pageHitRate", "negativeRejectRate")},
    )

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_missSearch(),
    )

    # Assert
    assert exitCode == EXIT_THRESHOLD
    rows = (await dbSession.execute(select(RetrievalEvalRun))).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.passed is False
    assert row.failures is not None
    failedKeys = set(row.failures["metrics"])
    assert {"hitAt3", "hitAt5", "mrr", "pageHitRate", "negativeRejectRate"} <= failedKeys
    for detail in row.failures["metrics"].values():
        assert detail["threshold"] == 0.99
        assert detail["value"] < detail["threshold"]
    # 正例排在第 6（算命中，只是拉低 hitAt3/hitAt5/mrr）；负例未拒绝 ⇒ cases 明细
    assert [failure["id"] for failure in row.failures["cases"]] == ["n1"]


async def test_run_eval_missing_corpus_exits_2(dbSession: AsyncSession, tmp_path: Path) -> None:
    # Arrange：golden 引用了 DB 里不存在的 DOC-EVAL-T9
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    goldenPath = _writeJson(
        tmp_path / "golden.json",
        _golden([_positive("c1")], documents=["DOC-EVAL-T1", "DOC-EVAL-T9"]),
    )
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch({}),
    )

    # Assert
    assert exitCode == EXIT_MISSING_CORPUS
    assert await _countRuns(dbSession) == 0
    assert not (tmp_path / "results").exists() or not list((tmp_path / "results").glob("run-*.json"))


async def test_run_eval_refuses_production(dbSession: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    monkeypatch.setenv("APP_ENV", "production")

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch({}),
    )

    # Assert
    assert exitCode == EXIT_PROD_REFUSED
    assert await _countRuns(dbSession) == 0


async def test_run_eval_allow_prod_overrides_refusal(dbSession: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    monkeypatch.setenv("APP_ENV", "production")

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--allow-prod",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch({}),
    )

    # Assert
    assert exitCode == EXIT_OK
    assert await _countRuns(dbSession) == 1


async def test_run_eval_compare_outputs_delta(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Arrange：delta = b - a
    pathA = _writeJson(
        tmp_path / "a.json",
        {"metrics": {"hitAt3": 0.5, "hitAt5": 0.6, "mrr": 0.6, "pageHitRate": 0.5, "negativeRejectRate": 0.5}},
    )
    pathB = _writeJson(
        tmp_path / "b.json",
        {"metrics": {"hitAt3": 0.8, "hitAt5": 0.9, "mrr": 0.7, "pageHitRate": 0.6, "negativeRejectRate": 0.5}},
    )

    # Act
    exitCode = await runMain(["--compare", str(pathA), str(pathB)])

    # Assert
    assert exitCode == EXIT_OK
    out = capsys.readouterr().out
    assert "hitAt3" in out
    rows = json.loads(out)
    byMetric = {row["metric"]: row for row in rows}
    assert byMetric["hitAt3"]["delta"] == pytest.approx(0.3)
    assert byMetric["mrr"]["delta"] == pytest.approx(0.1)
    assert byMetric["negativeRejectRate"]["delta"] == pytest.approx(0.0)


async def test_run_eval_write_baseline_scales_metrics(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    # Arrange：故意未命中 ⇒ 多数指标为 0（mrr 非零）；仍应以 0 退出
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(
        tmp_path / "thresholds.json",
        {key: 0.99 for key in ("hitAt3", "hitAt5", "mrr", "pageHitRate", "negativeRejectRate")},
    )

    # Act
    exitCode = await runMain(
        [
            "--write-baseline",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_missSearch(),
    )

    # Assert
    assert exitCode == EXIT_OK
    written = json.loads(thresholdsPath.read_text(encoding="utf-8"))
    assert written["hitAt3"] == pytest.approx(0.0)
    assert written["hitAt5"] == pytest.approx(0.0)
    assert written["pageHitRate"] == pytest.approx(0.0)
    assert written["negativeRejectRate"] == pytest.approx(0.0)
    # 非零指标的 ×0.95 缩放：mrr = (1/6)（期望文档排第 6）
    assert written["mrr"] == pytest.approx((1 / 6) * 0.95, rel=1e-3)
    assert written["mrr"] > 0
    assert await _countRuns(dbSession) == 1


def test_main_without_action_exits_with_usage() -> None:
    with pytest.raises(SystemExit):
        main([])


async def test_purge_corpus_deletes_only_eval_documents(
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange：2 篇 DOC-EVAL-* + 1 篇非语料；Milvus 调用打桩（不连真实向量库）
    await _insertCatalog(dbSession, "DOC-EVAL-P1")
    await _insertCatalog(dbSession, "DOC-EVAL-P2")
    await _insertCatalog(dbSession, "DOC-REAL-1")
    milvusCalls: list[str] = []
    monkeypatch.setattr(
        "app.infrastructure.milvus_client.deleteDocumentChunks",
        lambda documentId: milvusCalls.append(documentId),
    )

    # Act
    exitCode = await runMain(["--purge-corpus"])

    # Assert：仅语料被删，计数 2，Milvus chunk 按编号清理，MinIO 源对象保留标记
    assert exitCode == EXIT_OK
    summary = json.loads(capsys.readouterr().out)
    assert summary["purged"] == 2
    assert summary["minioSourceRetained"] is True
    assert sorted(milvusCalls) == ["DOC-EVAL-P1", "DOC-EVAL-P2"]
    remaining = set(
        (await dbSession.execute(select(DocumentCatalog.document_id))).scalars().all()
    )
    assert remaining == {"DOC-REAL-1"}

    # 幂等：再跑一次无可清理项 ⇒ 计数 0，仍以 0 退出
    exitCodeAgain = await runMain(["--purge-corpus"])
    assert exitCodeAgain == EXIT_OK
    assert json.loads(capsys.readouterr().out)["purged"] == 0


async def test_purge_corpus_refuses_production(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-R1")
    monkeypatch.setenv("APP_ENV", "production")

    # Act
    exitCode = await runMain(["--purge-corpus"])

    # Assert：生产拒绝且语料行保留
    assert exitCode == EXIT_PROD_REFUSED
    remaining = set(
        (await dbSession.execute(select(DocumentCatalog.document_id))).scalars().all()
    )
    assert remaining == {"DOC-EVAL-R1"}


# ---------------------------------------------------------------------------
# 语料口径（--corpus-only）——批 3b Task 7 修复轮 1
#
# 背景：共享 dev 环境的 Milvus document_embeddings 集合混着历史冒烟/其它业务
# 文档（本机实测 21 篇非语料文档、1297 行），它们**抢占 top-K 窗口** ⇒ 同一份
# golden 语料在不同环境跑出不同指标 ⇒ 跨环境对差被误判为回归。
#
# 修法：检索范围在 **Milvus 侧**限定（document_id in [...]），不是命中后过滤。
# 本段钉住：① 口径开关确实把语料集合传给检索层 ② 默认口径不变（不传 = None）
# ③ thresholds.json 不变 ④ 退出码语义不变（0/1/2/3/4）。
# ---------------------------------------------------------------------------


async def test_run_eval_corpus_only_passes_corpus_scope_to_search(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    """语料口径开启 ⇒ 检索层收到**语料 document_id 集合**（业务编号）。"""
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    records: dict[str, Any] = {}

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--corpus-only",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch(records),
    )

    # Assert
    assert exitCode == EXIT_OK
    assert [call["document_ids"] for call in records["calls"]] == [
        ["DOC-EVAL-T1", "DOC-EVAL-T2"]
    ] * len(records["calls"]), "语料口径应把 golden 语料业务编号集合传给检索层"

    # 归档记录口径标记（跨环境对差必须先比这一项）
    archived = json.loads(
        next((tmp_path / "results").glob("run-*.json")).read_text(encoding="utf-8")
    )
    assert archived["corpusOnly"] is True


async def test_run_eval_default_scope_is_unrestricted(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    """默认（不传 ``--corpus-only``）⇒ 检索层收到 None（生产检索口径零变化）。"""
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    records: dict[str, Any] = {}

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch(records),
    )

    # Assert
    assert exitCode == EXIT_OK
    assert [call["document_ids"] for call in records["calls"]] == [None] * len(
        records["calls"]
    ), "默认口径不应限定检索范围（生产检索行为零变化）"

    archived = json.loads(
        next((tmp_path / "results").glob("run-*.json")).read_text(encoding="utf-8")
    )
    assert archived["corpusOnly"] is False


async def test_run_eval_corpus_only_keeps_threshold_and_exit_code_semantics(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    """语料口径**不改变**门槛判定与退出码语义（0 通过 / 1 门槛未过）。

    口径只改「检索范围」，不改指标定义、不改 thresholds.json ⇒ 门槛未过的用例
    在两种口径下都应退出 1。
    """
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    # 极高门槛 ⇒ 必不达标
    thresholdsPath = _writeJson(
        tmp_path / "thresholds.json",
        {"hitAt3": 1.0, "hitAt5": 1.0, "mrr": 1.0, "pageHitRate": 1.0, "negativeRejectRate": 1.0},
    )

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--corpus-only",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_missSearch(),
    )

    # Assert：门槛未过 ⇒ 退出码 1（与口径无关）
    assert exitCode == EXIT_THRESHOLD
    assert await _countRuns(dbSession) == 1


async def test_run_eval_corpus_only_missing_corpus_still_exits_2(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    """语料口径**不改变**「语料缺失 ⇒ 退出码 2」语义（且不落行）。"""
    # Arrange：golden 引用未入库的文档
    goldenPath = _writeJson(
        tmp_path / "golden.json",
        _golden([_positive("c1")], documents=["DOC-EVAL-MISSING"]),
    )
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--corpus-only",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch({}),
    )

    # Assert
    assert exitCode == EXIT_MISSING_CORPUS
    assert await _countRuns(dbSession) == 0


async def test_run_eval_corpus_only_infra_failure_still_exits_3(
    dbSession: AsyncSession, tmp_path: Path
) -> None:
    """语料口径**不改变**「检索连续失败 ⇒ 退出码 3」语义（且不落行）。"""
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    calls = {"count": 0}

    async def alwaysFail(query: str, **kwargs: Any) -> list[dict]:
        calls["count"] += 1
        raise RuntimeError("milvus down")

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--corpus-only",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=alwaysFail,
    )

    # Assert
    assert exitCode == EXIT_INFRA
    assert calls["count"] == 2
    assert await _countRuns(dbSession) == 0
    assert not list((tmp_path / "results").glob("run-*.json"))


async def test_run_eval_corpus_only_refuses_production(
    dbSession: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """语料口径**不改变**「生产拒绝 ⇒ 退出码 4」语义。"""
    # Arrange
    await _insertCatalog(dbSession, "DOC-EVAL-T1")
    await _insertCatalog(dbSession, "DOC-EVAL-T2")
    goldenPath = _writeJson(tmp_path / "golden.json", _golden([_positive("c1"), _negative("n1")]))
    thresholdsPath = _writeJson(tmp_path / "thresholds.json", {})
    monkeypatch.setenv("APP_ENV", "production")

    # Act
    exitCode = await runMain(
        [
            "--run",
            "--corpus-only",
            "--golden",
            str(goldenPath),
            "--thresholds",
            str(thresholdsPath),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        searchFn=_fakeHitSearch({}),
    )

    # Assert
    assert exitCode == EXIT_PROD_REFUSED
    assert await _countRuns(dbSession) == 0
