"""P0-03 区域路由质量评估（T07）：CER + 页面状态覆盖 + 静默丢页。

**口径（任务书 T07）**
- 清晰扫描按人工真值计算 **1 − 字符编辑距离总和 / 真值字符总数**；
- 固定规范化规则：**不消除小数点、符号或单位差异**；空真值单列；
- 完成判据：清晰扫描准确率 ≥ 95%、页面状态覆盖 100%、静默丢页 0。

**复用既有 CER 实现**
:mod:`scripts.eval.duel_metrics` 已有 ``normalizeForCer``（NFKC + 去空白，
**保留小数点/符号/单位**）、``editDistance``、``characterErrorRate``
⇒ 本模块直接复用，**不另写一套**（避免两套口径漂移）。

⚠️ **真值口径的诚实声明**
样本真值是**构造出来的**（见 :mod:`scripts.eval.pdf_region_corpus`），不是人工
标注的真实业务值 ⇒ 本报告用于**回归与口径自证**，不代表业务 OCR 准确率
（业务准确率需真实扫描件 + 人工标注）。
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from scripts.eval.duel_metrics import characterErrorRate, normalizeForCer
from scripts.eval.pdf_region_truth import loadTruthPages

#: 清晰扫描准确率门槛（任务书 T07：≥ 95%）。
ACCURACY_THRESHOLD = 0.95


@dataclass
class PageOutcome:
    """单页评估结果。"""

    sampleId: str
    pageNo: int
    truthChars: int
    accuracy: float | None
    status: str
    note: str = ""


@dataclass
class QualityReport:
    """一份质量评估报告。"""

    outcomes: list[PageOutcome] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def totalTruthChars(self) -> int:
        """真值字符总数（准确率分母；空真值页不进分母）。"""

        return sum(outcome.truthChars for outcome in self.outcomes)

    @property
    def weightedAccuracy(self) -> float | None:
        """加权准确率 = 1 − Σ编辑距离 / Σ真值字符数。

        逐页 ``accuracy`` 是 ``1 − CER`` ⇒ 编辑距离 = ``(1 − accuracy) × 真值字符数``。
        空真值页（``accuracy is None``）不进分母。
        """

        if self.totalTruthChars <= 0:
            return None
        errorChars = sum(
            (1 - outcome.accuracy) * outcome.truthChars
            for outcome in self.outcomes
            if outcome.accuracy is not None
        )
        return max(0.0, 1 - errorChars / self.totalTruthChars)

    @property
    def emptyTruthPages(self) -> int:
        """空真值页数（单列，不计入准确率分母）。"""

        return sum(1 for outcome in self.outcomes if outcome.truthChars == 0)

    @property
    def statusCoverage(self) -> float:
        """页面状态覆盖率 = 有明确状态的页数 / 总页数。"""

        if not self.outcomes:
            return 0.0
        return sum(
            1 for outcome in self.outcomes if outcome.status != "unknown"
        ) / len(self.outcomes)

    @property
    def silentlyDroppedPages(self) -> int:
        """静默丢页数（有真值但既无状态也无内容 ⇒ 静默跳过）。"""

        return sum(
            1
            for outcome in self.outcomes
            if outcome.truthChars > 0
            and outcome.status == "unknown"
            and outcome.accuracy is None
        )


def evaluatePage(
    *,
    sampleId: str,
    pageNo: int,
    truthText: str,
    parsedText: str | None,
    status: str,
) -> PageOutcome:
    """单页评估：准确率 = 1 − CER（空真值 ⇒ ``accuracy=None``，单列）。"""

    truthChars = len(normalizeForCer(truthText))
    if truthChars == 0:
        return PageOutcome(
            sampleId=sampleId,
            pageNo=pageNo,
            truthChars=0,
            accuracy=None,
            status=status,
            note="空真值单列",
        )
    if parsedText is None:
        return PageOutcome(
            sampleId=sampleId,
            pageNo=pageNo,
            truthChars=truthChars,
            accuracy=None,
            status=status,
            note="无解析结果",
        )
    accuracy = max(0.0, 1 - characterErrorRate(truthText, parsedText))
    return PageOutcome(
        sampleId=sampleId,
        pageNo=pageNo,
        truthChars=truthChars,
        accuracy=accuracy,
        status=status,
    )


def loadManifest(manifestPath: Path) -> list[dict[str, str]]:
    """读 manifest.csv（列顺序由生成器固定）。"""

    with Path(manifestPath).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def buildReport(
    manifestPath: Path,
    truthPath: Path,
    parsedBySample: dict[str, dict[int, str | None]],
    *,
    statusBySample: dict[str, str] | None = None,
) -> QualityReport:
    """按 manifest + 逐页真值 + 解析结果出报告。

    Args:
        manifestPath: manifest.csv 路径（样本清单与汇总真值字符数）。
        truthPath: truth.json 路径（**逐页**真值）。
        parsedBySample: ``样本号 → {页号: 该页解析出的文本}``；缺页 ⇒ 该页无结果。
        statusBySample: ``样本号 → 状态``；缺省按页级结果推导。

    **真值兼容**：v1（逐页纯文本）与 v2（结构化页真值）都能读；v2 用
    :meth:`scripts.eval.pdf_region_truth.PageTruth.flatText`（正文 + 表格单元格
    + 图片区域文字）作分母 ⇒ 漏掉表格或批注都会掉准确率。
    """

    report = QualityReport()
    statusBySample = statusBySample or {}
    truthPagesBySample = loadTruthPages(Path(truthPath))
    for row in loadManifest(manifestPath):
        sampleId = row["sample_id"]
        parsedPages = parsedBySample.get(sampleId, {})
        truthPages = truthPagesBySample.get(sampleId, [])
        pageCount = int(row["page_count"])
        for pageNo in range(1, pageCount + 1):
            parsed = parsedPages.get(pageNo)
            truthText = (
                truthPages[pageNo - 1].flatText() if pageNo <= len(truthPages) else ""
            )
            pageStatus = statusBySample.get(sampleId, "parsed" if parsed else "unknown")
            report.outcomes.append(
                evaluatePage(
                    sampleId=sampleId,
                    pageNo=pageNo,
                    truthText=truthText,
                    parsedText=parsed,
                    status=pageStatus,
                )
            )
    return report


def renderReport(report: QualityReport) -> str:
    """报告文本（人读）。"""

    lines = [
        "# P0-03 区域路由质量报告（T07）",
        "",
        "## 总览",
        "",
        f"- 评估页数：{len(report.outcomes)}",
        f"- 加权准确率（1 − Σ编辑距离/Σ真值字符）：{_fmt(report.weightedAccuracy)}",
        f"- 准确率门槛：{ACCURACY_THRESHOLD:.0%}",
        f"- 页面状态覆盖率：{report.statusCoverage:.1%}",
        f"- 静默丢页数：{report.silentlyDroppedPages}",
        f"- 空真值页数（单列）：{report.emptyTruthPages}",
        "",
    ]
    if report.warnings:
        lines.extend(["## 警告", "", *[f"- {w}" for w in report.warnings], ""])
    lines.extend(
        [
            "## 逐页",
            "",
            "| 样本 | 页 | 真值字符 | 准确率 | 状态 | 备注 |",
            "|---|---|---|---|---|---|",
        ]
    )
    for outcome in report.outcomes:
        lines.append(
            f"| {outcome.sampleId} | {outcome.pageNo} | {outcome.truthChars} | "
            f"{_fmt(outcome.accuracy)} | {outcome.status} | {outcome.note} |"
        )
    return "\n".join(lines) + "\n"


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="P0-03 区域路由质量报告")
    parser.add_argument("--manifest", required=True, help="manifest.csv 路径")
    parser.add_argument("--truth", required=True, help="truth.json 路径")
    parser.add_argument("--parsed", help="解析结果 JSON（样本号→{页号: 文本}）")
    parser.add_argument("--out", help="报告输出路径")
    args = parser.parse_args(argv)

    parsedBySample: dict[str, dict[int, str | None]] = {}
    if args.parsed:
        payload = json.loads(Path(args.parsed).read_text(encoding="utf-8"))
        parsedBySample = {
            sampleId: {int(page): text for page, text in pages.items()}
            for sampleId, pages in payload.items()
        }

    report = buildReport(
        Path(args.manifest), Path(args.truth), parsedBySample
    )
    text = renderReport(report)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
