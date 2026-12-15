"""P0-03 区域路由实跑（T07）：对样本集跑区域路由，出解析结果 JSON。

**用途**
把 :mod:`scripts.eval.pdf_region_corpus` 生成的样本集跑一遍**真实的**区域
路由（sidecar 走 ``PARSE_ENGINE_URL``），产出逐页解析文本 JSON，交给
:mod:`scripts.eval.pdf_region_metrics` 出质量报告。

⚠️ **sidecar 不可达时**：脚本**不静默降级** ⇒ 退出码非 0 并打印原因
（任务书 C06：禁止静默跳过）。

用法::

    PARSE_ENGINE_URL=http://parse-engine:8100 \
      python scripts/eval/run_pdf_region_eval.py \
        --corpus scripts/eval/pdf_region_corpus \
        --out /tmp/p003_parsed.json
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from app.services.document_parser import parsePdfRouted
from app.services.parse_engine_client import EngineUnavailableError


async def runCorpus(corpusDir: Path, outPath: Path) -> int:
    """跑样本集 ⇒ 逐页解析文本 JSON。"""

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

    import csv

    with manifestPath.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    parsed: dict[str, dict[int, str]] = {}
    failures: list[str] = []
    for row in rows:
        sampleId = row["sample_id"]
        pdfPath = corpusDir / row["file_name"]
        try:
            result = await parsePdfRouted(
                pdfPath.read_bytes(),
                "application/pdf",
                pdfPath.name,
                settings=settings,
            )
        except EngineUnavailableError as exc:
            failures.append(f"{sampleId}: engine unavailable: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 —— 单样本失败不中断整批
            failures.append(f"{sampleId}: {type(exc).__name__}: {exc}")
            continue
        pages: dict[int, str] = {}
        for block in result.blocks:
            if block.page_number is None:
                continue
            pages[block.page_number] = (
                pages.get(block.page_number, "") + "\n" + block.text
            ).strip()
        parsed[sampleId] = pages

    outPath.write_text(
        json.dumps(parsed, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"样本 {len(rows)} 份，解析成功 {len(parsed)} 份 ⇒ {outPath}")
    if failures:
        print(f"失败 {len(failures)} 份：")
        for failure in failures[:20]:
            print(f"  - {failure}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="P0-03 区域路由样本实跑")
    parser.add_argument("--corpus", required=True, help="样本目录")
    parser.add_argument("--out", required=True, help="解析结果 JSON 输出路径")
    args = parser.parse_args(argv)

    return asyncio.run(runCorpus(Path(args.corpus), Path(args.out)))


if __name__ == "__main__":
    raise SystemExit(main())
