"""引擎对决的纯判定函数（无 I/O、无外部依赖，供单测直接调用）。

批 2b-i 对决（Task 5）两个口径：

- **CER**（字符错误率）：引擎 OCR 文本对原文字层金标的编辑距离 / 金标长度。
  归一化先做 NFKC（全角/半角统一）、去空白；大小写敏感不作额外折算
  （中文语料为主，英文表头大小写差异应计入误差）。
- **平局规则（语义事先写死）**：
  1. ``hit@3`` 差 **> 2pp** ⇒ 高者胜；
  2. 差 **≤ 2pp** 视为检索打平，看 CER：低者胜（差 > 0.5pp 才判胜）；
  3. CER 也打平 ⇒ 看页均耗时，低者胜；
  4. 耗时不可比（如 Paddle 在 Rosetta/amd64 仿真下测得的数字）或也打平
     ⇒ 判平，交由人工裁决。

边界刻意写成 ``≤``：brief 的验收用例是「0.02 差刚好打平进 CER」。
浮点相减会引入尾差（0.982-0.962 = 0.020000000000000018），比较前先
``round`` 到 6 位，避免边界用例随机翻转。

**A5 基线门槛裁决**（``decideDuel``）叠在平局规则之上：两引擎 hit@3 都低于
``thresholds.hitAt3`` ⇒ 结论「都不用」，路由开关不指向新引擎（保留现状
pytesseract 路径）；单引擎模式也可直接出结论。

**现役基线（incumbent）裁决**（终审 F5）：``thresholds.hitAt3`` 是 **A5 原文字层
语料**的边际阈值（0.9821 × 0.95），而对决跑的是**栅格语料**（更难，按构造）。
拿它当 spec 说的「现有基线」是**跨语料比大小**，不成立。故当归档里带
现役基线臂（``legacy_pytesseract``，同一份栅格语料、同一 golden 跑出来的
现状路径）时，「都不用」按**同语料**口径判定：

    两引擎 hit@3 均低于现役基线臂的 hit@3 ⇒ 都不用（保留现状路径）

没带现役臂时（单引擎模式 / 旧归档）退回门槛口径，并在结论里说明用的是
哪一种口径。
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from pathlib import Path

from scripts.eval.duel_report import DocQuality
from scripts.eval.duel_types import (
    INCUMBENT_ENGINE_LABEL,
    OCR_PAGE_SOURCE_METHODS,
    DuelError,
)

#: hit@3 差 ≤ 2pp 视为检索打平（严格大于才直接定胜）。
HIT_AT3_TIE_PP = 0.02
#: CER 差 ≤ 0.5pp 视为打平。
CER_TIE_EPS = 0.005
#: 页均耗时差 ≤ 1ms 视为打平。
TIMING_TIE_EPS_MS = 1.0
#: 浮点比较保留位数（吸收相减尾差）。
_FLOAT_ROUND = 6


def _stripWhitespace(text: str) -> str:
    return "".join(str(text).split())


def normalizeForCer(text: str) -> str:
    """CER 归一化：NFKC 统一全/半角，删除所有空白（排版差异不计入错误）。"""

    return _stripWhitespace(unicodedata.normalize("NFKC", str(text)))


def normalizeCell(text: object) -> str:
    """表格单元格归一化：NFKC + 去空白 + casefold（表头仅用于命中判定）。"""

    return _stripWhitespace(unicodedata.normalize("NFKC", "" if text is None else str(text))).casefold()


def editDistance(reference: str, hypothesis: str) -> int:
    """Levenshtein 编辑距离（两行滚动数组，O(n*m) 时间、O(min) 空间）。

    CER 金标一页通常几百字，纯 Python 实现足够；不引入额外依赖。
    完全相同时提前返回 0（绝大多数页）。
    """

    if reference == hypothesis:
        return 0
    # 公共前后缀直接剔除：OCR 与原文字层共同的首尾占绝大多数。
    while reference and hypothesis and reference[0] == hypothesis[0]:
        reference = reference[1:]
        hypothesis = hypothesis[1:]
    while reference and hypothesis and reference[-1] == hypothesis[-1]:
        reference = reference[:-1]
        hypothesis = hypothesis[:-1]
    if not reference:
        return len(hypothesis)
    if not hypothesis:
        return len(reference)
    if len(reference) < len(hypothesis):
        reference, hypothesis = hypothesis, reference
    previous = list(range(len(hypothesis) + 1))
    for i, refChar in enumerate(reference, start=1):
        current = [i]
        for j, hypChar in enumerate(hypothesis, start=1):
            cost = 0 if refChar == hypChar else 1
            current.append(
                min(
                    previous[j] + 1,  # 删除
                    current[j - 1] + 1,  # 插入
                    previous[j - 1] + cost,  # 替换
                )
            )
        previous = current
    return previous[-1]


def characterErrorRate(reference: str, hypothesis: str) -> float:
    """CER = 编辑距离 / 金标长度；金标为空时：两边都空 ⇒ 0，否则 1。"""

    normalizedReference = normalizeForCer(reference)
    normalizedHypothesis = normalizeForCer(hypothesis)
    if not normalizedReference:
        return 0.0 if not normalizedHypothesis else 1.0
    return editDistance(normalizedReference, normalizedHypothesis) / len(normalizedReference)


def scoreTableStructure(
    goldTables: list[list[list[str | None]]],
    engineTables: list[dict],
) -> dict:
    """表格结构还原评分（跨表聚合）。

    Args:
        goldTables: 原文表格，每表为行列表（首行视为表头，来自 pdfplumber）
        engineTables: 引擎 ``tableData`` 列表，形状 ``{"header": [...], "rows": [[...]]}``

    Returns:
        ``{"goldCells","engineCells","matchedCells","cellRecall",
           "goldHeaderCells","headerHits","headerHitRate","score"}``
        —— 无金标表格时三项比例均为 ``None``（不是 0 分）。
    """

    goldHeaderTexts: list[str] = []
    goldCellTexts: list[str] = []
    for table in goldTables:
        rows = [row for row in table if row]
        if not rows:
            continue
        header = [normalizeCell(cell) for cell in rows[0]]
        goldHeaderTexts.extend(text for text in header if text)
        for row in rows:
            goldCellTexts.extend(text for text in (normalizeCell(cell) for cell in row) if text)

    engineHeaderTexts: list[str] = []
    engineCellTexts: list[str] = []
    for table in engineTables:
        header = table.get("header") if isinstance(table, dict) else None
        rows = table.get("rows") if isinstance(table, dict) else None
        if isinstance(header, (list, tuple)):
            engineHeaderTexts.extend(text for text in (normalizeCell(cell) for cell in header) if text)
            engineCellTexts.extend(text for text in (normalizeCell(cell) for cell in header) if text)
        if isinstance(rows, (list, tuple)):
            for row in rows:
                if isinstance(row, (list, tuple)):
                    engineCellTexts.extend(
                        text for text in (normalizeCell(cell) for cell in row) if text
                    )

    goldCells = len(goldCellTexts)
    engineCells = len(engineCellTexts)
    if goldCells == 0:
        return {
            "goldCells": 0,
            "engineCells": engineCells,
            "matchedCells": 0,
            "cellRecall": None,
            "goldHeaderCells": 0,
            "headerHits": 0,
            "headerHitRate": None,
            "score": None,
        }

    goldCounts = Counter(goldCellTexts)
    engineCounts = Counter(engineCellTexts)
    matchedCells = sum(min(count, engineCounts.get(text, 0)) for text, count in goldCounts.items())
    cellRecall = matchedCells / goldCells

    goldHeaderCells = len(goldHeaderTexts)
    engineHeaderSet = set(engineHeaderTexts)
    headerHits = sum(1 for text in goldHeaderTexts if text in engineHeaderSet)
    headerHitRate = headerHits / goldHeaderCells if goldHeaderCells else None
    score = cellRecall if headerHitRate is None else (cellRecall + headerHitRate) / 2.0
    return {
        "goldCells": goldCells,
        "engineCells": engineCells,
        "matchedCells": matchedCells,
        "cellRecall": round(cellRecall, 6),
        "goldHeaderCells": goldHeaderCells,
        "headerHits": headerHits,
        "headerHitRate": None if headerHitRate is None else round(headerHitRate, 6),
        "score": round(score, 6),
    }


def verdict(metricsA: dict, metricsB: dict, *, engineA: str = "A", engineB: str = "B") -> dict:
    """按事先写死的平局规则裁决 A/B 两引擎。

    Args:
        metricsA / metricsB: 至少含 ``hitAt3``、``cer``；耗时判定时需要
            ``msPerPage`` 与 ``timingComparable``（缺省视为可比）。

    Returns:
        ``{"winner": engineA|engineB|"tie", "decidedBy": ..., "reason": str}``
    """

    hitA = float(metricsA.get("hitAt3") or 0.0)
    hitB = float(metricsB.get("hitAt3") or 0.0)
    hitDiff = round(hitA - hitB, _FLOAT_ROUND)

    if abs(hitDiff) > HIT_AT3_TIE_PP:
        winner = engineA if hitDiff > 0 else engineB
        return {
            "winner": winner,
            "decidedBy": "hitAt3",
            "reason": f"hit@3 差 {abs(hitDiff):.4f} > {HIT_AT3_TIE_PP:.2f}，高者胜",
        }

    cerA = float(metricsA.get("cer") if metricsA.get("cer") is not None else 1.0)
    cerB = float(metricsB.get("cer") if metricsB.get("cer") is not None else 1.0)
    cerDiff = round(cerA - cerB, _FLOAT_ROUND)
    if abs(cerDiff) > CER_TIE_EPS:
        winner = engineA if cerDiff < 0 else engineB
        return {
            "winner": winner,
            "decidedBy": "cer",
            "reason": (
                f"hit@3 差 {abs(hitDiff):.4f} ≤ {HIT_AT3_TIE_PP:.2f} 视为打平；"
                f"CER 差 {abs(cerDiff):.4f} > {CER_TIE_EPS:.3f}，低者胜"
            ),
        }

    timingComparableA = bool(metricsA.get("timingComparable", True))
    timingComparableB = bool(metricsB.get("timingComparable", True))
    if not (timingComparableA and timingComparableB):
        return {
            "winner": "tie",
            "decidedBy": "timing_non_comparable",
            "reason": (
                f"hit@3 与 CER 均打平，但耗时不可比"
                f"（{engineA} comparable={timingComparableA}，"
                f"{engineB} comparable={timingComparableB}）⇒ 判平交人工"
            ),
        }

    msA = float(metricsA.get("msPerPage") or 0.0)
    msB = float(metricsB.get("msPerPage") or 0.0)
    msDiff = round(msA - msB, _FLOAT_ROUND)
    if abs(msDiff) <= TIMING_TIE_EPS_MS:
        return {
            "winner": "tie",
            "decidedBy": "all_tie",
            "reason": (
                f"hit@3、CER 与页均耗时均打平"
                f"（{msA:.1f}ms vs {msB:.1f}ms）⇒ 判平交人工"
            ),
        }
    winner = engineA if msDiff < 0 else engineB
    return {
        "winner": winner,
        "decidedBy": "timing",
        "reason": (
            f"hit@3 与 CER 均打平；页均耗时 {msA:.1f}ms vs {msB:.1f}ms，低者胜"
        ),
    }


def _hitAt3(engineResults: dict[str, dict], engine: str) -> float:
    return float(engineResults[engine]["metrics"]["hitAt3"])


# ---------------------------------------------------------------------------
# 质量证据（CER / 表格结构）—— 三个臂共用同一口径
# ---------------------------------------------------------------------------


def goldPageTexts(sourcePdf: Path) -> dict[int, str]:
    """金标：原文字层 PDF 的逐页文本（页号 1-based）。"""

    import pypdf

    reader = pypdf.PdfReader(str(sourcePdf))
    return {
        index + 1: page.extract_text() or "" for index, page in enumerate(reader.pages)
    }


def goldTables(sourcePdf: Path) -> list[list[list[str | None]]]:
    """金标表格（pdfplumber 抽取，首行视为表头）。"""

    import pdfplumber

    tables: list[list[list[str | None]]] = []
    with pdfplumber.open(str(sourcePdf)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables() or []:
                if table:
                    tables.append(table)
    return tables


def blocksPageText(blocks: object, pageNo: int) -> str:
    return "".join(
        block.text for block in blocks if block.page_number == pageNo and block.text
    )


def blocksTables(blocks: object) -> list[dict]:
    """块里的结构化表格（``table_data``）——现役路径没有 ⇒ 恒为空列表。"""

    tables: list[dict] = []
    for block in blocks:
        if getattr(block, "block_type", None) == "table" and getattr(block, "table_data", None):
            tables.append(block.table_data)
    return tables


def computeDocQuality(
    *,
    parsedBlocks: object,
    perPage: list[dict],
    sourcePdf: Path,
    documentId: str,
    filename: str,
    sourceDocumentId: str,
    wallMs: int,
    diagnostic: bool,
    variant: str | None,
) -> DocQuality:
    """单篇文档的质量证据（CER / 表格结构 / 页数 / 失败页）。

    三个臂共用本函数 ⇒ CER 与表格分的口径完全一致，差异只来自解析器。
    """

    goldTexts = goldPageTexts(sourcePdf)
    goldChars = 0
    edits = 0
    for pageNo, goldText in goldTexts.items():
        normalizedGold = normalizeForCer(goldText)
        if not normalizedGold:
            continue
        hypothesis = normalizeForCer(blocksPageText(parsedBlocks, pageNo))
        goldChars += len(normalizedGold)
        edits += editDistance(normalizedGold, hypothesis)
    table = scoreTableStructure(goldTables(sourcePdf), blocksTables(parsedBlocks))
    ocrPages = len(
        [
            entry
            for entry in perPage
            if entry.get("sourceMethod") in OCR_PAGE_SOURCE_METHODS
        ]
    )
    failedPages = len([entry for entry in perPage if entry.get("sourceMethod") == "failed"])
    return DocQuality(
        documentId=documentId,
        filename=filename,
        sourceDocumentId=sourceDocumentId,
        pageCount=len(goldTexts),
        ocrPages=ocrPages,
        failedPages=failedPages,
        goldChars=goldChars,
        editDistance=edits,
        perPageMs=sum(int(entry.get("ms") or 0) for entry in perPage),
        wallMs=wallMs,
        table=table,
        diagnostic=diagnostic,
        variant=variant,
    )


def _incumbentBaseline(
    engineResults: dict[str, dict]
) -> tuple[str | None, float | None]:
    """取归档里的现役基线臂（若有）与其 hit@3。

    现役臂是**基线**，不是候选：不参与平局裁决，只用于「都不用」判定的
    同语料口径（见模块 docstring）。
    """

    if INCUMBENT_ENGINE_LABEL not in engineResults:
        return None, None
    return INCUMBENT_ENGINE_LABEL, _hitAt3(engineResults, INCUMBENT_ENGINE_LABEL)


def decideDuel(engineResults: dict[str, dict], thresholds: dict[str, float]) -> dict:
    """按「都不用」门槛 + 平局规则裁决，并给出路由开关建议（纯函数）。

    Args:
        engineResults: 各臂的结果行（键 = 臂标签）。可含现役基线臂
            ``legacy_pytesseract``（它只作基线，不参与平局裁决）。
        thresholds: 检索门槛（``hitAt3`` 等）。**只有没带现役臂时**才用作
            「都不用」的判据（那时它是跨语料的 A5 边际阈值）。
    """

    a5Floor = float(thresholds.get("hitAt3", 0.0))
    engineNames = list(engineResults)
    incumbentName, incumbentHit = _incumbentBaseline(engineResults)
    candidateNames = [name for name in engineNames if name != incumbentName]

    if len(candidateNames) == 1:
        only = candidateNames[0]
        hit = _hitAt3(engineResults, only)
        if incumbentHit is None:
            belowFloor = hit < a5Floor
            recommendation = {
                "parseEngineName": None if belowFloor else only,
                "reason": (
                    f"单引擎模式（{only}）：hit@3={hit:.4f} "
                    f"vs 基线门槛 {a5Floor:.3f}"
                ),
            }
        else:
            belowIncumbent = hit < incumbentHit
            recommendation = {
                "parseEngineName": None if belowIncumbent else only,
                "reason": (
                    f"单引擎模式（{only}）：hit@3={hit:.4f} vs 同语料现役基线"
                    f"（{incumbentName}）hit@3={incumbentHit:.4f}"
                ),
            }
        return {
            "winner": "single",
            "decidedBy": "single_engine",
            "reason": f"只跑了 {only}，未进行对决",
            "a5HitAt3Floor": a5Floor,
            "bothBelowA5Floor": hit < a5Floor,
            "incumbentEngine": incumbentName,
            "incumbentHitAt3": incumbentHit,
            "recommendation": recommendation,
        }
    if len(candidateNames) != 2:
        raise DuelError(
            f"裁决需要 1 或 2 个候选引擎结果（现役基线臂不计入），实际 {engineNames}"
        )
    a, b = candidateNames

    def flat(engine: str) -> dict:
        result = engineResults[engine]
        return {
            **result,
            "hitAt3": float(result["metrics"]["hitAt3"]),
        }

    qualityVerdict = verdict(flat(a), flat(b), engineA=a, engineB=b)
    bothBelowFloor = all(
        _hitAt3(engineResults, name) < a5Floor for name in candidateNames
    )
    if incumbentHit is None:
        # 无现役臂 ⇒ 只能用门槛口径（跨语料，弱口径，结论里标明）。
        bothBelowBaseline = bothBelowFloor
        baselineLabel = f"A5 基线门槛 {a5Floor:.3f}（跨语料边际阈值，弱口径）"
    else:
        bothBelowBaseline = all(
            _hitAt3(engineResults, name) < incumbentHit for name in candidateNames
        )
        baselineLabel = (
            f"同语料现役基线（{incumbentName}）hit@3={incumbentHit:.4f}"
        )

    if bothBelowBaseline:
        recommendation = {
            "parseEngineName": None,
            "reason": (
                f"两引擎 hit@3 均低于{baselineLabel} ⇒ 结论「都不用」，"
                "保留现状 pytesseract 路径（PARSE_ENGINE_URL 留空）"
            ),
        }
    elif qualityVerdict["winner"] in (a, b):
        recommendation = {
            "parseEngineName": qualityVerdict["winner"],
            "reason": f"对决胜者 {qualityVerdict['winner']}，路由开关 PARSE_ENGINE_NAME 指向它",
        }
    else:
        recommendation = {
            "parseEngineName": None,
            "reason": "质量打平且耗时不可比（或全平）⇒ 不下路由结论，保持现状并交人工复测",
        }
    return {
        **qualityVerdict,
        "a5HitAt3Floor": a5Floor,
        "bothBelowA5Floor": bothBelowFloor,
        "baselineBasis": "incumbent_same_corpus" if incumbentHit is not None else "a5_floor",
        "incumbentEngine": incumbentName,
        "incumbentHitAt3": incumbentHit,
        "bothBelowBaseline": bothBelowBaseline,
        "recommendation": recommendation,
    }
