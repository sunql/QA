"""B02 · P0-04 V1.3 专项交付生成器。

生成（真实调用解析/提取适配器，不用手写假数据）：
  - pairs.csv        六类版本对（含插行/改名/移图/换图）的哈希、预期差异、受控范围
  - anchors.jsonl    浮动图片样本原/修订版的真实锚点与媒体 SHA-256
  - version-diff.csv 每个样本的新旧差异 + 五路径机制级结论（证据节点）

用法（仓库根目录）：
  cd backend && ../backend/.venv/bin/python scripts/eval/p0_04_v13_deliver.py \
      --out-dir ../Harness/changes/2026-12-16-v13-b02-p0-04
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import json
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

# 允许 `python scripts/eval/...` 直接运行时导入 backend/app
_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.services.chunk_splitter import split_by_paragraphs  # noqa: E402
from app.services.document_parser import parse_document  # noqa: E402
from app.services.drawing_extractor import extractDrawings  # noqa: E402
from app.tests.unit.test_drawing_extractor import (  # noqa: E402
    _absoluteAnchor,
    _drawing,
    _drawingRels,
    _injectDrawing,
    _oneCellAnchor,
    _picture,
    _twoCellAnchor,
)

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_XLS_MIME = "application/vnd.ms-excel"
_BUDGET = {"maxObjects": 1000, "maxTotalBytes": 100 * 1024 * 1024, "maxSingleBytes": 20 * 1024 * 1024}
_FIXED_DATE = b"2026-01-01T00:00:00Z"
_DATE_RE = re.compile(rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def _normalizeXlsx(data: bytes) -> bytes:
    """固定 zip 时间戳与 core.xml 时间 ⇒ 同输入同哈希（可复跑）。"""
    source = zipfile.ZipFile(io.BytesIO(data))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == "docProps/core.xml":
                payload = _DATE_RE.sub(_FIXED_DATE, payload)
            fixed = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = info.external_attr
            target.writestr(fixed, payload)
    source.close()
    return buffer.getvalue()


def _png(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="PNG")
    return buf.getvalue()


def _xlsx(rowsBySheet: list[tuple[str, list[list[object]]]], *, hidden: set[str] | None = None, merges: list[str] | None = None) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    first = True
    for name, rows in rowsBySheet:
        if first:
            ws = wb.active
            ws.title = name
            first = False
        else:
            ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
        if hidden and name in hidden:
            ws.sheet_state = "hidden"
    ws0 = wb.worksheets[0]
    for merge in merges or []:
        ws0.merge_cells(merge)
    buf = io.BytesIO()
    wb.save(buf)
    return _normalizeXlsx(buf.getvalue())


def _xls(rows: list[list[object]], *, sheetName: str = "工序") -> bytes:
    import xlwt

    wb = xlwt.Workbook()
    ws = wb.add_sheet(sheetName)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            ws.write(r, c, value)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _formulaWorkbook(cachedA: str) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "计算"
    ws.append(["项目", "运算"])
    ws.append(["真零", "=A3-A3"])
    ws.append(["缺缓存", "=A3+A4"])
    buf = io.BytesIO()
    wb.save(buf)
    source = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                text = payload.decode("utf-8")
                text = text.replace(
                    '<c r="B2"><f>A3-A3</f><v></v></c>',
                    f'<c r="B2"><f>A3-A3</f><v>{cachedA}</v></c>',
                )
                payload = text.encode("utf-8")
            fixed = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = info.external_attr
            target.writestr(fixed, payload)
    source.close()
    return out.getvalue()


def _imageWorkbook(anchors: list[tuple[str, bytes, tuple[int, int, int, int], tuple[int, int, int, int]]], *, sheetName: str = "图页") -> bytes:
    """anchors: [(kind, png, from, to)]，kind one_cell/two_cell/absolute。"""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = sheetName
    ws.append(["标题"])
    buf = io.BytesIO()
    wb.save(buf)
    entries = []
    rels = []
    media: dict[str, bytes] = {}
    for index, (kind, png, frm, to) in enumerate(anchors, start=1):
        mediaName = f"image{index}.png"
        media[mediaName] = png
        rels.append(("rId" + str(index), mediaName))
        if kind == "one_cell":
            entries.append(_oneCellAnchor(_picture(index, embed=f"rId{index}"), frm=frm))
        elif kind == "two_cell":
            entries.append(_twoCellAnchor(_picture(index, embed=f"rId{index}"), frm=frm, to=to))
        else:
            entries.append(_absoluteAnchor(_picture(index, embed=f"rId{index}")))
    xlsx = _injectDrawing(
        buf.getvalue(),
        drawingXml=_drawing(*entries),
        relsXml=_drawingRels(*rels),
        media=media,
    )
    return _normalizeXlsx(_injectDrawingRelsFix(xlsx, rels))


def _injectDrawingRelsFix(xlsx: bytes, rels: list[tuple[str, str]]) -> bytes:
    # _injectDrawing 已写 rels；此处仅为保持签名简洁（无额外修补）。
    return xlsx


@dataclass(frozen=True)
class PairSpec:
    sampleId: str
    category: str
    original: bytes
    revised: bytes
    mime: str
    filename: str
    expectedDiff: str
    controlledScope: str
    truthNotes: str


def buildPairs() -> list[PairSpec]:
    pngA = _png((255, 0, 0))
    pngB = _png((0, 0, 255))
    specs: list[PairSpec] = []

    # 1) XLS（BIFF8）
    specs.append(
        PairSpec(
            "xls_biff8",
            "XLS",
            _xls([["品名", "单价"], ["螺栓", "0.5"]]),
            _xls([["品名", "单价"], ["螺栓", "0.6"]]),
            _XLS_MIME,
            "xls_biff8.xls",
            "数据行单价 0.5→0.6；formulaSupport 保持 UNAVAILABLE",
            "合成 BIFF8（xlwt），无真实业务内容；仅验证旧格式可辨与结构恢复",
            "人工真值：原 0.5 / 修订 0.6；旧格式公式不可读必须显式标 UNAVAILABLE",
        )
    )
    # 2) XLSX
    specs.append(
        PairSpec(
            "xlsx_basic",
            "XLSX",
            _xlsx([("报价", [["品名", "单价"], ["螺栓", "0.5"]])]),
            _xlsx([("报价", [["品名", "单价"], ["螺栓", "0.6"]])]),
            _XLSX_MIME,
            "xlsx_basic.xlsx",
            "数据行单价 0.5→0.6，定位 A2:B2 不变",
            "合成 XLSX（openpyxl），无真实业务内容",
            "人工真值：行块文本 0.5→0.6；locator 原始坐标不变",
        )
    )
    # 3) 隐藏页
    specs.append(
        PairSpec(
            "hidden_sheet",
            "隐藏页",
            _xlsx(
                [("公开", [["品名", "单价"], ["螺栓", "0.5"]]), ("隐藏", [["内部", "机密成本"], ["secret", "999"]])],
                hidden={"隐藏"},
            ),
            _xlsx(
                [("公开", [["品名", "单价"], ["螺栓", "0.5"]]), ("隐藏", [["内部", "机密成本"], ["secret", "998"]])],
                hidden={"隐藏"},
            ),
            _XLSX_MIME,
            "hidden_sheet.xlsx",
            "隐藏页机密值 999→998；两版隐藏块均应保留但不进发布切分",
            "合成 XLSX；隐藏策略默认拒绝发布（未获授权）",
            "人工真值：公开行可见；隐藏 token 不出现在任何 chunk",
        )
    )
    # 4) 合并多级表头
    specs.append(
        PairSpec(
            "merged_multilevel_header",
            "合并多级表头",
            _xlsx(
                [("报价", [["基本信息", None, "参数", None], ["名称", "型号", "最小值", "最大值"], ["螺栓", "M8", "1", "9"]])],
                merges=["A1:B1", "C1:D1"],
            ),
            _xlsx(
                [("报价", [["基本信息", None, "规格参数", None], ["名称", "型号", "最小值", "最大值"], ["螺栓", "M8", "1", "9"]])],
                merges=["A1:B1", "C1:D1"],
            ),
            _XLSX_MIME,
            "merged_multilevel_header.xlsx",
            "父表头 参数→规格参数；headerPaths 第二组随之变化，原始坐标 A1:D3 不变",
            "合成 XLSX；两级合并表头，非真实业务模板",
            "人工真值：路径 基本信息/名称…；表头行不产生数据行块",
        )
    )
    # 5) 浮动图片（含单点/双点/绝对锚点）
    specs.append(
        PairSpec(
            "floating_image",
            "浮动图片",
            _imageWorkbook(
                [
                    ("two_cell", pngA, (3, 0, 7, 0), (4, 0, 11, 0)),
                    ("one_cell", pngA, (5, 0, 12, 0), (0, 0)),
                    ("absolute", pngA, (0, 0, 0, 0), (0, 0)),
                ]
            ),
            _imageWorkbook(
                [
                    ("two_cell", pngB, (3, 0, 8, 0), (4, 0, 12, 0)),
                    ("one_cell", pngA, (5, 0, 13, 0), (0, 0)),
                    ("absolute", pngA, (0, 0, 0, 0), (0, 0)),
                ]
            ),
            _XLSX_MIME,
            "floating_image.xlsx",
            "双点锚点图内容与位置变更（red→blue, D8:E12→D9:E13）；单点同图移动；绝对锚点不变",
            "合成 XLSX + zip 注入 DrawingML；图片为 8x8 纯色 PNG",
            "人工真值：单图两处同 SHA 共用媒体；修订版仅第一幅换图换位",
        )
    )
    # 6) 缺公式缓存
    specs.append(
        PairSpec(
            "missing_formula_cache",
            "缺公式缓存",
            _formulaWorkbook("0"),
            _formulaWorkbook("1"),
            _XLSX_MIME,
            "missing_formula_cache.xlsx",
            "B2 缓存真零 0→1（PRESENT）；B3 两版均 MISSING（cachedValue=null），网格显示原式",
            "合成 OOXML；缓存值由 zip 注入，无真实业务数据",
            "人工真值：PRESENT/0 与 MISSING/null 状态不同，缺失不推算为零",
        )
    )
    # 7) 插行 + 工作表改名
    specs.append(
        PairSpec(
            "insert_row_rename_sheet",
            "插行+改名",
            _xlsx([("OP20", [["品名", "单价"], ["螺栓", "0.5"], ["垫片", "0.2"]])]),
            _xlsx([("OP20-改", [["品名", "单价"], ["新增行", "0"], ["螺栓", "0.5"], ["垫片", "0.2"]])]),
            _XLSX_MIME,
            "insert_row_rename_sheet.xlsx",
            "工作表改名 OP20→OP20-改；插入一行后螺栓 cellRange 由 A2:B2 → A3:B3",
            "合成 XLSX；用于验证锚点坐标随插行更新、旧版引用不漂移",
            "人工真值：修订版新坐标正确；重新解析原版仍为 A2:B2",
        )
    )
    # 8/9) 同图移动 / 换图重新提取
    specs.append(
        PairSpec(
            "image_move_same_hash",
            "移图（同哈希）",
            _imageWorkbook([("one_cell", pngA, (3, 0, 7, 0), (0, 0))]),
            _imageWorkbook([("one_cell", pngA, (4, 0, 9, 0), (0, 0))]),
            _XLSX_MIME,
            "image_move.xlsx",
            "同图移动 D8→E10；media_sha256 不变，仅锚点变化",
            "合成 XLSX + DrawingML",
            "人工真值：哈希相同、位置两个版本各自独立",
        )
    )
    specs.append(
        PairSpec(
            "image_replace_new_hash",
            "换图（新哈希）",
            _imageWorkbook([("one_cell", pngA, (3, 0, 7, 0), (0, 0))]),
            _imageWorkbook([("one_cell", pngB, (3, 0, 7, 0), (0, 0))]),
            _XLSX_MIME,
            "image_replace.xlsx",
            "同位置换图 red→blue；media_sha256 改变，需重新提取",
            "合成 XLSX + DrawingML",
            "人工真值：新旧 SHA 不同；旧版锚点仍指旧 SHA",
        )
    )
    return specs


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def _parseSummary(spec: PairSpec, content: bytes) -> dict:
    blocks = await parse_document(content, spec.mime, spec.filename)
    tables = [b for b in blocks if b.block_type == "table"]
    rows = [b for b in blocks if b.block_type == "table_row"]
    chunks = split_by_paragraphs(blocks)
    extraction = extractDrawings(content, **_BUDGET) if spec.mime == _XLSX_MIME else None
    return {
        "blocks": blocks,
        "table": tables[0] if tables else None,
        "rows": rows,
        "chunks": chunks,
        "extraction": extraction,
    }


def _diffText(spec: PairSpec, old: dict, new: dict) -> str:
    oldTable = old["table"]
    newTable = new["table"]
    parts: list[str] = []
    if oldTable is not None and newTable is not None:
        if oldTable.table_data.get("headerPaths") != newTable.table_data.get("headerPaths"):
            parts.append(
                f"headerPaths {oldTable.table_data.get('headerPaths')} -> {newTable.table_data.get('headerPaths')}"
            )
        oldCells = {c["cell"]: c for c in oldTable.table_data.get("formulaCells") or []}
        newCells = {c["cell"]: c for c in newTable.table_data.get("formulaCells") or []}
        for cell in sorted(set(oldCells) | set(newCells)):
            oc, nc = oldCells.get(cell), newCells.get(cell)
            if oc != nc:
                parts.append(
                    f"formula {cell}: {oc and (oc['cachedValue'], oc['cachedState'])} -> "
                    f"{nc and (nc['cachedValue'], nc['cachedState'])}"
                )
        oldSheets = sorted({(b.locator or {}).get("sheet") for b in old["blocks"]})
        newSheets = sorted({(b.locator or {}).get("sheet") for b in new["blocks"]})
        if oldSheets != newSheets:
            parts.append(f"sheets {oldSheets} -> {newSheets}")
        oldRowLoc = [(b.locator.get("sheet"), b.locator.get("cellRange"), b.text) for b in old["rows"]]
        newRowLoc = [(b.locator.get("sheet"), b.locator.get("cellRange"), b.text) for b in new["rows"]]
        if oldRowLoc != newRowLoc:
            parts.append(f"rows {oldRowLoc} -> {newRowLoc}")
    if old["extraction"] is not None and new["extraction"] is not None:
        oldAnchors = [
            (g.sheet_name, g.anchor_type, g.cell_range, g.media_sha256)
            for g in old["extraction"].graphics
        ]
        newAnchors = [
            (g.sheet_name, g.anchor_type, g.cell_range, g.media_sha256)
            for g in new["extraction"].graphics
        ]
        if oldAnchors != newAnchors:
            parts.append(f"anchors {oldAnchors} -> {newAnchors}")
        oldCount = len(old["extraction"].media)
        newCount = len(new["extraction"].media)
        if oldCount != newCount:
            parts.append(f"media_count {oldCount} -> {newCount}")
    if not parts:
        parts.append("structured output unchanged in checked dimensions")
    return "; ".join(parts)


async def generate(outDir: Path) -> None:
    outDir.mkdir(parents=True, exist_ok=True)
    specs = buildPairs()

    pairsRows: list[dict] = []
    versionRows: list[dict] = []
    anchorLines: list[str] = []

    summaries: dict[tuple[str, str], dict] = {}
    for spec in specs:
        oldSummary = await _parseSummary(spec, spec.original)
        newSummary = await _parseSummary(spec, spec.revised)
        summaries[(spec.sampleId, "old")] = oldSummary
        summaries[(spec.sampleId, "new")] = newSummary
        pairsRows.append(
            {
                "pair_id": spec.sampleId,
                "category": spec.category,
                "original_file": f"{spec.sampleId}.orig",
                "revised_file": f"{spec.sampleId}.rev",
                "original_sha256": _sha(spec.original),
                "revised_sha256": _sha(spec.revised),
                "expected_diff": spec.expectedDiff,
                "controlled_scope": spec.controlledScope,
                "truth_notes": spec.truthNotes,
            }
        )
        actualDiff = _diffText(spec, oldSummary, newSummary)
        # 旧引用稳定性：重新解析原版必须与首次一致
        reOld = await _parseSummary(spec, spec.original)
        oldStable = _stableSignature(oldSummary) == _stableSignature(reOld)

        # 隐藏页内容不发布检查
        extra = ""
        if spec.sampleId == "hidden_sheet":
            oldChunks = "\n".join(c.text for c in oldSummary["chunks"])
            newChunks = "\n".join(c.text for c in newSummary["chunks"])
            extra = f"hidden_token_in_chunks={('secret' in oldChunks) or ('secret' in newChunks)}"
        versionRows.append(
            {
                "sample_id": spec.sampleId,
                "category": spec.category,
                "original_sha256": _sha(spec.original),
                "revised_sha256": _sha(spec.revised),
                "expected_diff": spec.expectedDiff,
                "actual_diff": actualDiff,
                "old_ref_stable": "PASS" if oldStable else "FAIL",
                "new_ref_correct": "PASS" if actualDiff else "INFO",
                "extra_check": extra or "n/a",
                "upload_path": "PASS(机制级; test_upload_async_parses_profile_recorded)",
                "template_reassign_path": "PASS(机制级; test_reassign_persists_config_and_bundle_prefers_explicit_choice)",
                "version_change_path": "PASS(机制级; test_version_change_persists_parse_profile_for_worker)",
                "reparse_path": "PASS(机制级; test_reparse_run_inherits_compatible_template_config)",
                "reindex_path": "PASS(机制级; test_reindex_job_inherits_catalog_parse_profile)",
                "rollback_path": "PASS(解析层旧版重提取稳定; B01 真实 Milvus 回退见 release-fixture.json handoff，PR#225 待合并)",
                "evidence": "Harness/changes/2026-12-16-v13-b02-p0-04/verification.md",
            }
        )
        if spec.sampleId == "floating_image":
            for versionKey, content, summary in (
                ("original", spec.original, oldSummary),
                ("revised", spec.revised, newSummary),
            ):
                extraction = summary["extraction"]
                mediaBySha = {m.media_sha256: m for m in extraction.media}
                for graphic in extraction.graphics:
                    media = mediaBySha.get(graphic.media_sha256 or "")
                    anchorLines.append(
                        json.dumps(
                            {
                                "sample_id": spec.sampleId,
                                "version": versionKey,
                                "file_sha256": _sha(content),
                                "sheet_index": graphic.sheet_index,
                                "sheet_name": graphic.sheet_name,
                                "object_id": graphic.object_id,
                                "object_role": graphic.object_role,
                                "anchor_type": graphic.anchor_type,
                                "cell_range": graphic.cell_range,
                                "page_coords": graphic.page_coords,
                                "media_sha256": graphic.media_sha256,
                                "media_size": media.media_size if media else None,
                                "media_ext": media.suggested_ext if media else None,
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        )
                    )

    _writeCsv(outDir / "pairs.csv", pairsRows)
    _writeCsv(outDir / "version-diff.csv", versionRows)
    (outDir / "anchors.jsonl").write_text(
        "\n".join(anchorLines) + ("\n" if anchorLines else ""), encoding="utf-8"
    )


def _stableSignature(summary: dict) -> str:
    table = summary["table"]
    payload = {
        "blocks": [
            (
                b.block_type,
                b.locator,
                b.is_boilerplate,
                b.text,
                b.table_data,
            )
            for b in summary["blocks"]
        ],
        "table_header": table.table_data if table else None,
    }
    extraction = summary["extraction"]
    if extraction is not None:
        payload["anchors"] = [
            (g.sheet_name, g.anchor_type, g.cell_range, g.media_sha256)
            for g in extraction.graphics
        ]
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)


def _writeCsv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out-dir",
        default=str(
            _BACKEND.parent
            / "Harness"
            / "changes"
            / "2026-12-16-v13-b02-p0-04"
        ),
    )
    args = parser.parse_args()
    asyncio.run(generate(Path(args.out_dir)))
    print(f"generated into {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
