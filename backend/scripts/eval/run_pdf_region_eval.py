"""P0-03 区域路由实跑（V1.3 · T07/T08）：跑样本集 ⇒ 解析结果 + 新旧差异。

**产物**
- ``parsed.json``（v2）：逐样本 ``{pages, tables, statuses}``；
- ``parsed-baseline.json``：**旧策略**（关闭表格恢复）的同口径结果 ⇒ 差异对照；
- ``page-diff.csv``：逐页新旧差异（块数 / 字符数 / 表格数 / 状态）。

⚠️ **sidecar 不可达时**：脚本**不静默降级** ⇒ 退出码非 0 并打印原因
（任务书 C06：禁止静默跳过）。替身结果**不得**冒充真实引擎质量。

用法::

    PARSE_ENGINE_URL=http://parse-engine:8100 \
      python -m scripts.eval.run_pdf_region_eval \
        --corpus scripts/eval/pdf_region_corpus \
        --out /tmp/p003/parsed.json \
        --baseline-out /tmp/p003/parsed-baseline.json \
        --page-diff /tmp/p003/page-diff.csv
"""

from __future__ import annotations

import asyncio
import csv
import json
from pathlib import Path

from app.services.document_parser import parsePdfRouted
from app.services.parse_engine_client import EngineUnavailableError


def _composePageText(blocks: list) -> str:
    """逐页文本（**按内容**而非 markdown 拼接）。

    表格块用 ``table_data`` 的表头 + 单元格还原 ⇒ markdown 的 ``|`` 与
    分隔线**不计入**编辑距离（否则格式噪声会被当成识别错误）。
    """

    parts: list[str] = []
    for block in blocks:
        tableData = getattr(block, "table_data", None)
        if getattr(block, "block_type", "text") == "table" and isinstance(
            tableData, dict
        ):
            parts.extend(str(cell) for cell in (tableData.get("header") or []))
            for row in tableData.get("rows") or []:
                parts.extend(str(cell) for cell in row)
            continue
        text = (block.text or "").strip()
        if text:
            parts.append(text)
    return " ".join(parts)


def _collect(result: object) -> dict:
    """一次解析结果 ⇒ ``{pages, tables, statuses, blockCounts, chars}``。"""

    blocksByPage: dict[str, list] = {}
    tables: dict[str, list[dict]] = {}
    for block in result.blocks:  # type: ignore[attr-defined]
        pageNo = block.page_number
        if pageNo is None:
            continue
        key = str(pageNo)
        blocksByPage.setdefault(key, []).append(block)
        if block.block_type == "table" and isinstance(block.table_data, dict):
            tables.setdefault(key, []).append(block.table_data)
    pages = {
        key: _composePageText(pageBlocks) for key, pageBlocks in blocksByPage.items()
    }
    statuses = {
        str(entry.get("page")): str(entry.get("status") or "unknown")
        for entry in result.perPage  # type: ignore[attr-defined]
    }
    return {
        "pages": pages,
        "tables": tables,
        "statuses": statuses,
        "blockCounts": {key: len(value) for key, value in blocksByPage.items()},
        "chars": {key: len(value) for key, value in pages.items()},
    }


async def _runOnce(
    corpusDir: Path,
    *,
    engineUrl: str,
    tableRecovery: bool,
) -> tuple[dict, list[str]]:
    """跑一遍样本集 ⇒ (结果 JSON, 失败列表)。"""

    from app.config import getSettings

    settings = getSettings()
    manifestPath = corpusDir / "manifest.csv"
    with manifestPath.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    parsed: dict[str, dict] = {}
    failures: list[str] = []
    for row in rows:
        sampleId = row["sample_id"]
        pdfPath = corpusDir / row["file_name"]
        effectiveSettings = _settingsWith(
            settings, engineUrl=engineUrl, tableRecovery=tableRecovery
        )
        try:
            result = await parsePdfRouted(
                pdfPath.read_bytes(),
                "application/pdf",
                pdfPath.name,
                settings=effectiveSettings,
            )
        except EngineUnavailableError as exc:
            failures.append(f"{sampleId}: engine unavailable: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 —— 单样本失败不中断整批
            failures.append(f"{sampleId}: {type(exc).__name__}: {exc}")
            continue
        parsed[sampleId] = _collect(result)
    return parsed, failures


def _settingsWith(settings: object, *, engineUrl: str, tableRecovery: bool):
    """派生 settings（只改引擎地址与表格恢复开关）。

    pydantic settings 用 ``model_copy``（不改全局缓存 ⇒ 同进程里新旧策略
    可以各跑一遍做对照）。
    """

    updates = {
        "parseEngineUrl": engineUrl,
        "parseTableRecoveryEnabled": tableRecovery,
    }
    copier = getattr(settings, "model_copy", None)
    if copier is not None:
        return copier(update=updates)
    from dataclasses import replace

    try:
        return replace(settings, **updates)
    except TypeError:  # pragma: no cover —— 非 dataclass settings 的兜底
        return settings


def _pageDiffRows(
    manifestRows: list[dict[str, str]],
    newParsed: dict[str, dict],
    oldParsed: dict[str, dict],
) -> list[dict[str, str]]:
    """逐页新旧差异。"""

    groupOf = {row["sample_id"]: row["group"] for row in manifestRows}
    rows: list[dict[str, str]] = []
    for sampleId in sorted(set(newParsed) | set(oldParsed)):
        newEntry = newParsed.get(sampleId, {})
        oldEntry = oldParsed.get(sampleId, {})
        pageNos = sorted(
            set(newEntry.get("pages", {})) | set(oldEntry.get("pages", {})),
            key=lambda value: int(value),
        )
        for pageNo in pageNos:
            newBlocks = newEntry.get("blockCounts", {}).get(pageNo, 0)
            oldBlocks = oldEntry.get("blockCounts", {}).get(pageNo, 0)
            newChars = newEntry.get("chars", {}).get(pageNo, 0)
            oldChars = oldEntry.get("chars", {}).get(pageNo, 0)
            newTables = len(newEntry.get("tables", {}).get(pageNo, []))
            oldTables = len(oldEntry.get("tables", {}).get(pageNo, []))
            newStatus = newEntry.get("statuses", {}).get(pageNo, "unknown")
            oldStatus = oldEntry.get("statuses", {}).get(pageNo, "unknown")
            rows.append(
                {
                    "sample_id": sampleId,
                    "page": pageNo,
                    "group": groupOf.get(sampleId, ""),
                    "old_blocks": str(oldBlocks),
                    "new_blocks": str(newBlocks),
                    "old_chars": str(oldChars),
                    "new_chars": str(newChars),
                    "old_tables": str(oldTables),
                    "new_tables": str(newTables),
                    "old_status": oldStatus,
                    "new_status": newStatus,
                    "diff": "changed" if (oldChars, oldBlocks, oldTables, oldStatus)
                    != (newChars, newBlocks, newTables, newStatus) else "same",
                }
            )
    return rows


async def runCorpus(
    corpusDir: Path,
    outPath: Path,
    *,
    baselinePath: Path | None = None,
    pageDiffPath: Path | None = None,
) -> int:
    """跑样本集 ⇒ 逐页解析结果 JSON（可选基线对照与差异表）。"""

    from app.config import getSettings

    settings = getSettings()
    engineUrl = (settings.parseEngineUrl or "").strip()
    if not engineUrl:
        print("PARSE_ENGINE_URL 未配置 ⇒ 不跑（禁止用替身结果冒充真实引擎质量）")
        return 2

    manifestPath = corpusDir / "manifest.csv"
    if not manifestPath.exists():
        print(f"样本 manifest 不存在：{manifestPath}")
        return 2

    parsed, failures = await _runOnce(
        corpusDir, engineUrl=engineUrl, tableRecovery=True
    )
    outPath.parent.mkdir(parents=True, exist_ok=True)
    outPath.write_text(
        json.dumps(parsed, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"样本 {len(parsed)} 份（新策略），解析结果 ⇒ {outPath}")

    exitCode = 0
    if failures:
        print(f"失败 {len(failures)} 份：")
        for failure in failures[:20]:
            print(f"  - {failure}")
        exitCode = 1

    if baselinePath is not None or pageDiffPath is not None:
        baseline, baselineFailures = await _runOnce(
            corpusDir, engineUrl=engineUrl, tableRecovery=False
        )
        if baselinePath is not None:
            baselinePath.write_text(
                json.dumps(baseline, ensure_ascii=False, indent=2, sort_keys=True)
                + "\n",
                encoding="utf-8",
            )
            print(f"基线（旧策略）{len(baseline)} 份 ⇒ {baselinePath}")
        if pageDiffPath is not None:
            with manifestPath.open(encoding="utf-8", newline="") as handle:
                manifestRows = list(csv.DictReader(handle))
            rows = _pageDiffRows(manifestRows, parsed, baseline)
            pageDiffPath.parent.mkdir(parents=True, exist_ok=True)
            with pageDiffPath.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            changed = sum(1 for row in rows if row["diff"] == "changed")
            print(f"页差异 {len(rows)} 行（变化 {changed} 行）⇒ {pageDiffPath}")
        if baselineFailures:
            print(f"基线失败 {len(baselineFailures)} 份（不计入退出码）")

    return exitCode


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="P0-03 区域路由样本实跑")
    parser.add_argument("--corpus", required=True, help="样本目录")
    parser.add_argument("--out", required=True, help="解析结果 JSON 输出路径")
    parser.add_argument("--baseline-out", help="旧策略（关闭表格恢复）结果路径")
    parser.add_argument("--page-diff", help="新旧逐页差异 CSV 路径")
    args = parser.parse_args(argv)

    return asyncio.run(
        runCorpus(
            Path(args.corpus),
            Path(args.out),
            baselinePath=Path(args.baseline_out) if args.baseline_out else None,
            pageDiffPath=Path(args.page_diff) if args.page_diff else None,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
