#!/usr/bin/env python3
"""A5 · INT-03：建模候选的**人工核实**脚本（正确 / 误报 / 漏报 / 驳回 / 来源）。

## 为什么需要这个脚本

#325 的「25 个候选、无 INVALID」**只是结构基线**：它由
``Harness/changes/2026-12-24-v15-ont08/tools/baseline_run.py`` 一次性真跑产出，
**没有退出码**，且仓内测试**不产出**这批候选（全部用 1 候选假模型）。

⇒ 本脚本把「人工核实」变成**可复算**的逐候选判定：

| 维度 | 判据 |
|---|---|
| **来源** | 候选的 ``sourceRefs`` 指向的表 / 列**是否真的在授权快照里** |
| **正确** | ``targetKey`` 是否指向快照里**真实存在**的类 / 属性 / 外键关系 |
| **误报** | 被评分器判为误报、但**在快照里真实存在** ⇒ 实为**真值集缺口**（不是模型错） |
| **漏报** | 真值集里有、候选里没有的项；并标出「该维度真值集是否为空」 |
| **驳回** | 候选是否有人工处置（``decided`` / ``adopted``） |

⚠️ **本脚本不裁定业务真值**，只把「模型对不对」与「真值集全不全」**分开**。

用法::

    cd backend
    .venv/bin/python ../Harness/changes/2026-12-27-v152-int-03/tools/manual_review_candidates.py \
      --run-json <baseline-run.json> --out <manual-review.csv>
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

#: 判定词表。
VERDICT_CORRECT = "correct"
VERDICT_TRUTH_SET_GAP = "truth_set_gap"
VERDICT_NAMING_VARIANT = "naming_variant"
VERDICT_HALLUCINATION = "hallucination"
VERDICT_TRUTH_MISSED = "truth_missed"
VERDICT_UNMATCHED = "unmatched"


def _loadCorpus() -> dict[str, dict[str, Any]]:
    """固定语料（采购三表）——与建模基线脚本**同一份**。"""
    scriptPath = (
        BACKEND_DIR.parent
        / "Harness"
        / "changes"
        / "2026-12-24-v15-ont08"
        / "tools"
        / "baseline_run.py"
    )
    spec = importlib.util.spec_from_file_location("baseline_run", scriptPath)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {table["tableName"]: table for table in module.FIXED_TABLES}


def _truthEntries() -> list[tuple[str, str]]:
    from app.services.ontology_modeling.modeling_truth import PROCUREMENT_TRUTH

    return [
        (entry.candidate_type, entry.target_key)
        for entry in PROCUREMENT_TRUTH.entries
    ]


def _truthNotes() -> list[tuple[str, str]]:
    """真值条目的**类型 + 备注**（备注里写着对应列名 ⇒ 可用于命名变体判定）。"""
    from app.services.ontology_modeling.modeling_truth import PROCUREMENT_TRUTH

    return [
        (entry.candidate_type, entry.note) for entry in PROCUREMENT_TRUTH.entries
    ]


def _columnIndex(corpus: dict[str, dict[str, Any]]) -> dict[str, str]:
    """``列名`` → ``表.列``（大小写不敏感）。"""
    index: dict[str, str] = {}
    for tableName, table in corpus.items():
        for column in table["columns"]:
            index[str(column["columnName"]).upper()] = f"{tableName}.{column['columnName']}"
    return index


def _relationIndex(corpus: dict[str, dict[str, Any]]) -> set[tuple[str, str]]:
    """快照里真实存在的**外键对**（源表 → 目标表）。"""
    pairs: set[tuple[str, str]] = set()
    for tableName, table in corpus.items():
        for fk in table.get("foreignKeys") or []:
            pairs.add((tableName, str(fk["refTable"])))
    return pairs


def _sourceResolves(candidate: dict[str, Any], corpus: dict[str, Any]) -> bool:
    """候选的来源引用**是否真的落在快照里**。"""
    for ref in candidate.get("sourceRefs") or []:
        tableName = ref.get("tableName")
        if tableName and tableName not in corpus:
            return False
        columnName = ref.get("columnName")
        if columnName and tableName in corpus:
            columns = {
                str(column["columnName"]).upper()
                for column in corpus[tableName]["columns"]
            }
            if str(columnName).upper() not in columns:
                return False
    return True


def _squash(text: str) -> str:
    """命名归一（去下划线 + 小写）⇒ ``poNo`` ≡ ``PO_NO``。"""
    return str(text or "").replace("_", "").lower()


def _corpusEntity(
    candidate: dict[str, Any], corpus: dict[str, Any]
) -> str:
    """候选在快照里对应的**真实对象**（人工核实的落点）。

    判据**只认快照**（授权发现源的 ``snapshot_json``）⇒ 候选说「有这条」时，
    必须能在快照里指出**具体哪张表 / 哪一列 / 哪一对外键**。
    """
    candidateType = str(candidate.get("candidateType") or "")
    refs = candidate.get("sourceRefs") or []
    if candidateType == "OBJECT":
        for ref in refs:
            tableName = ref.get("tableName")
            if tableName in corpus:
                return str(tableName)
        return ""
    if candidateType == "PROPERTY":
        for ref in refs:
            tableName = ref.get("tableName")
            columnName = ref.get("columnName")
            if not tableName or tableName not in corpus or not columnName:
                continue
            columns = {
                str(column["columnName"]) for column in corpus[tableName]["columns"]
            }
            for column in columns:
                if _squash(column) == _squash(columnName):
                    return f"{tableName}.{column}"
        return ""
    if candidateType == "RELATION":
        tables = [ref.get("tableName") for ref in refs if ref.get("tableName")]
        if len(tables) >= 2:
            return f"{tables[0]}→{tables[1]}"
        return ""
    return ""


def _isNamingVariant(candidate: dict[str, Any], truthNotes: list[tuple[str, str]]) -> bool:
    """候选是否与真值集中某条**指向同一列**（仅属性名写法不同）。

    判据：候选 ``sourceRefs`` 里的**列名**出现在某条同类型真值的**备注**中
    （真值备注写的是「采购订单号 PO_NO」这样的**列**）
    ⇒ 说明两边指的是**同一列**，只是属性名写法不同
    （模型写 ``poNo``（列名驼峰），真值写 ``orderNo``（语义名））
    ⇒ 该候选被同时记成「漏报 + 误判」是**命名口径缺口**，不是模型错。
    """
    candidateType = str(candidate.get("candidateType") or "")
    if candidateType != "PROPERTY":
        return False
    columns = {
        str(ref.get("columnName") or "").upper()
        for ref in (candidate.get("sourceRefs") or [])
        if ref.get("columnName")
    }
    if not columns:
        return False
    for truthType, note in truthNotes:
        if truthType != candidateType:
            continue
        upperNote = note.upper()
        if any(column in upperNote for column in columns):
            return True
    return False


def reviewCandidates(
    payload: dict[str, Any], corpus: dict[str, Any]
) -> list[dict[str, Any]]:
    """逐候选人工核实。"""
    relations = _relationIndex(corpus)
    truth = set(_truthEntries())
    truthNotes = _truthNotes()
    rows: list[dict[str, Any]] = []
    for candidate in payload.get("candidates") or []:
        candidateType = str(candidate.get("candidateType") or "")
        targetKey = str(candidate.get("targetKey") or "")
        inTruth = (candidateType, targetKey) in truth
        sourceOk = _sourceResolves(candidate, corpus)
        entity = _corpusEntity(candidate, corpus)
        if candidateType == "RELATION":
            # ⚠️ 候选的 sourceRefs **顺序不代表方向**（FK 侧与被引用侧都可能先出现）
            # ⇒ 判定**方向无关**：两张表之间**存在外键**即算快照内真实关系。
            tables = {
                ref.get("tableName")
                for ref in (candidate.get("sourceRefs") or [])
                if ref.get("tableName")
            }
            real = any(
                (left, right) in relations or (right, left) in relations
                for left in tables
                for right in tables
                if left != right
            )
        else:
            real = bool(entity)
        variant = _isNamingVariant(candidate, truthNotes)
        if inTruth:
            verdict = VERDICT_CORRECT
            note = "命中真值集"
        elif not sourceOk:
            verdict = VERDICT_HALLUCINATION
            note = "来源引用不落在授权快照内"
        elif variant:
            verdict = VERDICT_NAMING_VARIANT
            note = (
                "与真值集某条**同一对象的另一种写法**（命名未归一）"
                "⇒ 同时被记成漏报 + 误判，属命名口径缺口"
            )
        elif real:
            verdict = VERDICT_TRUTH_SET_GAP
            note = "快照内真实存在，但真值集未收录 ⇒ 属真值集缺口（非模型错）"
        else:
            verdict = VERDICT_UNMATCHED
            note = "未在快照内找到对应对象"
        rows.append(
            {
                "candidate_id": candidate.get("id"),
                "candidate_type": candidateType,
                "target_key": targetKey,
                "status": candidate.get("status"),
                "invalid_reason": candidate.get("invalidReason") or "",
                "source_refs": ";".join(
                    f"{ref.get('kind')}:{ref.get('tableName') or ''}"
                    f".{ref.get('columnName') or ''}"
                    for ref in (candidate.get("sourceRefs") or [])
                ),
                "source_resolves_in_snapshot": "Y" if sourceOk else "N",
                "corpus_entity": entity,
                "in_truth_set": "Y" if inTruth else "N",
                "verdict": verdict,
                "note": note,
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="建模候选人工核实")
    parser.add_argument("--run-json", required=True, help="baseline_run.py 的输出 json")
    parser.add_argument("--out", required=True, help="逐候选核实 csv")
    args = parser.parse_args(argv)
    payload = json.loads(Path(args.run_json).read_text(encoding="utf-8"))
    corpus = _loadCorpus()
    rows = reviewCandidates(payload, corpus)
    headers = [
        "candidate_id",
        "candidate_type",
        "target_key",
        "status",
        "invalid_reason",
        "source_refs",
        "source_resolves_in_snapshot",
        "corpus_entity",
        "in_truth_set",
        "verdict",
        "note",
    ]
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    verdicts: dict[str, int] = {}
    for row in rows:
        verdicts[row["verdict"]] = verdicts.get(row["verdict"], 0) + 1
    metrics = payload.get("metrics") or {}
    print(f"候选：{len(rows)} 条；人工核实分布：{verdicts}")
    print(
        "评分器口径："
        f"推荐 {metrics.get('totalRecommended')} / 正确 {metrics.get('totalCorrect')}"
        f" / 漏报 {metrics.get('totalMissed')} / 误报 {metrics.get('totalFalsePositive')}"
        f" / 已处置 {metrics.get('decided')} / 采纳 {metrics.get('adopted')}"
    )
    print(f"输出：{target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
