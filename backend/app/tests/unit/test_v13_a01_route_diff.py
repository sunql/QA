"""V1.3 A01 · P1-02：**三入口对照测量**的自动化节点（A01.05）。

判据：
1. **同用户、同版本、同时点**下对照三入口 × 两条路径（旧路径 / 统一编排）；
2. **扩召前后排名可对比**：只命中第 4 条的用例上，旧路径取不到、统一路径取得到；
3. 产出 `route-diff.csv` + `recall.jsonl` 两个专项文件（交 A02 / A03 / A05）。

⚠️ 本文件用**替身召回**（合成语料 + 真实过滤闸）⇒ 验的是**入口接线与取数窗口**，
**不是**真实向量召回质量（真实向量结论等 B01 有效版本语料）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import v13_a01_route_diff as harness

_CASES_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "v13_a01_entry_cases.json"


def _cases() -> list[harness.Case]:
    raw = json.loads(_CASES_PATH.read_text(encoding="utf-8"))
    return [harness._parseCase(item) for item in raw["cases"]]


@pytest.mark.asyncio
async def test_unifiedPathReachesTheFourthRelatedDocument(monkeypatch) -> None:
    """C01：只命中第 4 条 ⇒ 旧路径取不到，统一路径**取得到**。"""
    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    cases = [case for case in _cases() if case.id == "C01-ONLY-4TH"]
    assert cases

    routeRows, _recallRows = await harness.runComparison(cases)

    byKey = {(row["entry"], row["path"]): row for row in routeRows}
    assert byKey[("chat", "legacy")]["ranking"] == ""
    assert byKey[("chat", "unified")]["ranking"] == "DOC-4"
    assert byKey[("api", "legacy")]["ranking"] == ""
    assert byKey[("api", "unified")]["ranking"] == "DOC-4"


@pytest.mark.asyncio
async def test_expiredDocumentNeverEntersAuthorizedResult(monkeypatch) -> None:
    """C02：过期版本（旧版）**不得**进入授权结果（两条路径都不许）。"""
    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    cases = [case for case in _cases() if case.id == "C02-OLD-VERSION"]
    assert cases

    routeRows, _ = await harness.runComparison(cases)

    for row in routeRows:
        assert "DOC-1" not in row["ranking"], "过期版本不得进入授权结果"


@pytest.mark.asyncio
async def test_invisibleObjectDoesNotFallBackToUnfiltered(monkeypatch) -> None:
    """X02：点名了不可见对象 ⇒ 空结果（**不许**回落成「不按对象过滤」）。"""
    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    cases = [case for case in _cases() if case.id == "X02-EMPTY-AUTH"]
    assert cases

    routeRows, _ = await harness.runComparison(cases)

    for row in routeRows:
        if row["entry"] in {"chat", "api"}:
            assert row["ranking"] == ""


@pytest.mark.asyncio
async def test_sameUserVersionAndTimepointForAllEntries(monkeypatch) -> None:
    """三入口必须是**同一**身份、**同一**时点（否则对照不成立）。"""
    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    cases = [case for case in _cases() if case.id == "C01-ONLY-4TH"]
    assert cases

    routeRows, _ = await harness.runComparison(cases)

    identities = {row["identity"] for row in routeRows}
    timepoints = {row["effectiveAt"] for row in routeRows}
    assert len(identities) == 1
    assert timepoints == {"2026-12-14"}


@pytest.mark.asyncio
async def test_specialFilesAreProduced(monkeypatch, tmp_path: Path) -> None:
    """两个专项文件可产出（列头与行数可核对）。"""
    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    cases = _cases()

    routeRows, recallRows = await harness.runComparison(cases)
    harness._writeRouteDiff(routeRows, tmp_path / "route-diff.csv")
    harness._writeRecall(recallRows, tmp_path / "recall.jsonl")

    csvText = (tmp_path / "route-diff.csv").read_text(encoding="utf-8")
    assert "caseId,entry,path,retrievalMode" in csvText
    assert csvText.count("\n") == len(routeRows) + 1

    lines = (tmp_path / "recall.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == len(recallRows)
    first = json.loads(lines[0])
    assert {"id", "entry", "path", "expectedRefs", "hitRefs", "recall"} <= set(first)
    # 替身召回必须**自证**（不许被误读成真实向量结论）
    assert first["retrievalMode"] == "stub"


@pytest.mark.asyncio
async def test_agentEntryHasNoObjectNarrowing(monkeypatch) -> None:
    """**X02 的 agent 行**：Agent 工具**没有对象收窄入参** ⇒ 返回 DOC-1。

    ⚠️ 这条用例**锁住一个已知缺口**（不是「全过」）：Agent 工具的入参里没有
    `entityKeys` ⇒ 文档路按**请求侧零收窄**执行 ⇒ 「点名了不可见对象」在
    Agent 入口**不成立**（文档层也没有组织维度 ⇒ 跨组织不可分辨，L-A01-3 / R2）。

    ⇒ 归档（`verification.md` §3 / `route-diff.csv`）**必须列出这一行**，
    不许只列 chat/api ⇒ 否则会让人误判「X02 三入口全过」。
    """
    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    cases = [case for case in _cases() if case.id == "X02-EMPTY-AUTH"]
    assert cases

    routeRows, recallRows = await harness.runComparison(cases)

    agentRows = [row for row in routeRows if row["entry"] == "agent"]
    assert agentRows
    for row in agentRows:
        assert row["ranking"] == "DOC-1", "Agent 入口无对象收窄 ⇒ 命中未点名对象的文档"
    agentRecall = [row for row in recallRows if row["entry"] == "agent"]
    assert agentRecall and agentRecall[0]["recall"] == 0.0
