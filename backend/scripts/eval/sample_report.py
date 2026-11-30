"""五样本逐样本提取对照（批 2b-iii-a Task 5）。

用途：对 ``scripts/eval/samples/`` 下的金标准样本做**结构验收**——逐样本
输出工作表/合并区/绘图对象/媒体/OCR 抽样，并与 ``docs/1125/...V0.2.md``
§1 适配结论逐项对照。真实栈要求：PostgreSQL + MinIO + sidecar（XLS 转换）。

流程（每样本）：

1. 读字节 → SHA-256 / 大小 / 容器格式；
2. 网格结构：XLSX 用 openpyxl、BIFF8 用 xlrd（``formatting_info=True``），
   统计**可见/隐藏**工作表与合并区数（隐藏表按 V0.2 §2 默认不进提取，但
   仍统计并单独标注）；
3. 绘图提取：``drawing_extractor.extractDrawings``（与 Worker 同一入口；
   .xls 先经 sidecar ``/convert-xls`` 转换，与生产 ``converted_xls`` 路径一致）；
4. 落表证据：按 ``document_id``（或既有重复文档编号）查 ``graphic_evidence``；
5. 媒体完整性：按 ``media_key`` 读回 MinIO 字节并核对 SHA-256；
6. （可选）``--ocr``：对每样本前 N 个媒体调 sidecar ``/ocr-image`` 抽样；
7. （可选）``--supplement``：对证据为 0 的已入库样本补提绘图证据
   （.xls 用转换件；``source_type=converted_xls``）——只在 parse_run 证据为 0
   时执行，重复运行幂等。

运行（在 ``backend/`` 下，使用项目 venv）：

    python -m scripts.eval.sample_report --ocr --supplement --json-out /tmp/samples.json

退出码：0 全部样本有结构输出；1 存在样本读取/提取失败；2 样本目录缺失。
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import io
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
_BACKEND_ROOT = _SCRIPT_DIR.parents[1]
SAMPLES_DIR = _SCRIPT_DIR / "samples"

EXIT_OK = 0
EXIT_SAMPLE_ERROR = 1
EXIT_NO_SAMPLES = 2

DEFAULT_SIDECAR_URL = "http://127.0.0.1:8100"
OCR_TEXT_EXCERPT_CHARS = 160
OCR_MAX_SECONDS_PER_IMAGE = 300


@dataclass(frozen=True)
class SampleSpec:
    """一条金标准样本的元数据（``v02`` 为 V0.2 §1 作者实测结构）。"""

    sampleId: str
    filename: str
    label: str
    v02: dict[str, Any]
    #: 已入库的重复文档编号（内容哈希命中既有 catalog 时使用；否则 None）
    existingDocumentId: str | None = None
    field_defaults: dict[str, Any] = field(default_factory=dict)


SAMPLE_SPECS: tuple[SampleSpec, ...] = (
    SampleSpec(
        sampleId="SAMPLE-EVAL-001",
        filename="1f479672-4022-46b4-b75c-134cfe937609.xlsx",
        label="冲压",
        v02={"sheets": 4, "mergedRegions": 740, "pics": 33, "shapes": 7},
    ),
    SampleSpec(
        sampleId="SAMPLE-EVAL-002",
        filename="33debbea-c447-402a-8bc2-6837f28eb9b8.xlsx",
        label="P145 充电口盖注塑",
        v02={"sheets": 2, "mergedRegionsPerSheet": 64, "pics": 19, "shapes": 40},
    ),
    SampleSpec(
        sampleId="SAMPLE-EVAL-003",
        filename="c425b55c-1026-4f54-9be0-1d60d4a2118c.xlsx",
        label="FX11 铰链注塑",
        v02={"sheets": 1, "mergedRegions": 64, "pics": 8, "shapes": 17, "media": 6},
    ),
    SampleSpec(
        sampleId="SAMPLE-EVAL-004",
        filename="a037576d-aa45-468e-b84e-855d63ff44a9.xlsx",
        label="E245-JI 限位器注塑",
        v02={"sheets": 1, "mergedRegions": 69, "pics": 14, "shapes": 22},
    ),
    SampleSpec(
        sampleId="SAMPLE-EVAL-005",
        filename="39a793a9-206f-4aec-87a9-ec1b5ce039ec.xls",
        label="前/后门限位器装配及包装（BIFF8）",
        v02={"sheets": 9, "pics": 72, "shapes": 137, "connections": 30},
    ),
    SampleSpec(
        sampleId="SAMPLE-EVAL-006",
        filename="23d840fe-553d-41b0-be50-efff6affae03.xls",
        label="额外 BIFF8 样本",
        v02={},
    ),
    SampleSpec(
        sampleId="SAMPLE-EVAL-007",
        filename="de6991cf-d9fb-4381-bb18-3214d1ca78da.xlsx",
        label="额外 XLSX 样本（内容与既有文档重复）",
        v02={},
        existingDocumentId="DOC-E1B9CCB8AADC",
    ),
    SampleSpec(
        sampleId="SAMPLE-EVAL-008",
        filename="7be1996c-6569-416b-80c6-e8cdb243519e.docx",
        label="额外 DOCX 样本（内容与既有文档重复）",
        v02={},
        existingDocumentId="DOC-F663E9E96DCE",
    ),
)

_CONTAINER_BY_SUFFIX = {"xlsx": "xlsx", "xls": "xls", "docx": "docx"}


def _loadLocalEnv() -> None:
    """本地直跑时加载 ``backend/.env``（不覆盖已有环境变量）。

    ``object_storage`` 直接读 ``os.environ``（不走 pydantic Settings），因此
    脚本补提证据（MinIO 写入）时必须把 ``.env`` 注入进程环境；容器内运行时
    环境变量已存在，``override=False`` 保证不覆盖。
    """
    envPath = _BACKEND_ROOT / ".env"
    if not envPath.is_file():
        return
    from dotenv import load_dotenv

    load_dotenv(envPath, override=False)


def _suffix(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _workbookStructure(filename: str, content: bytes) -> dict[str, Any]:
    """工作表可见性 + 合并区计数（xlsx=openpyxl，xls=xlrd）。"""
    suffix = _suffix(filename)
    if suffix == "xlsx":
        return _xlsxStructure(content)
    if suffix == "xls":
        return _xlsStructure(content)
    return {"sheets": [], "note": f"{suffix or 'unknown'} 无工作表结构"}


def _xlsxStructure(content: bytes) -> dict[str, Any]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(content), data_only=True)
    try:
        sheets = [
            {
                "name": worksheet.title,
                "visible": worksheet.sheet_state == "visible",
                "mergedRegions": len(worksheet.merged_cells.ranges),
            }
            for worksheet in workbook.worksheets
        ]
    finally:
        workbook.close()
    return _structureSummary(sheets)


def _xlsStructure(content: bytes) -> dict[str, Any]:
    import xlrd

    workbook = xlrd.open_workbook(file_contents=content, formatting_info=True)
    sheets = [
        {
            "name": sheet.name,
            # xlrd: 0=visible, 1=hidden, 2=very hidden
            "visible": sheet.visibility == 0,
            "mergedRegions": len(sheet.merged_cells),
        }
        for sheet in workbook.sheets()
    ]
    return _structureSummary(sheets)


def _structureSummary(sheets: list[dict[str, Any]]) -> dict[str, Any]:
    visible = [sheet for sheet in sheets if sheet["visible"]]
    return {
        "sheets": sheets,
        "sheetCount": len(sheets),
        "visibleSheetCount": len(visible),
        "hiddenSheetCount": len(sheets) - len(visible),
        "visibleMergedRegions": sum(s["mergedRegions"] for s in visible),
        "allMergedRegions": sum(s["mergedRegions"] for s in sheets),
    }


async def _fetchConvertedXlsx(client: Any, content: bytes) -> tuple[bytes, list[str]]:
    """BIFF8 .xls → xlsx（sidecar ``/convert-xls``，与生产 converted_xls 同路径）。"""
    response = await client.post(
        "/convert-xls",
        json={"xls_b64": base64.b64encode(content).decode("ascii")},
    )
    response.raise_for_status()
    payload = response.json()
    return (
        base64.b64decode(payload["xlsx_b64"]),
        list(payload.get("warnings") or []),
    )


def _extractDrawing(content: bytes, *, maxObjectsOverride: int | None = None) -> dict[str, Any]:
    from collections import Counter

    from app.config import getSettings
    from app.services.drawing_extractor import extractDrawings

    settings = getSettings()
    extraction = extractDrawings(
        content,
        maxObjects=(maxObjectsOverride if maxObjectsOverride is not None else settings.parseMediaMaxObjects),
        maxTotalBytes=settings.parseMediaTotalMaxBytes,
        maxSingleBytes=settings.parseMediaSingleMaxBytes,
    )
    roles = Counter(graphic.object_role for graphic in extraction.graphics)
    return {
        "objects": len(extraction.graphics),
        "roles": dict(sorted(roles.items())),
        "mediaCount": len(extraction.media),
        "mediaBytes": sum(media.media_size for media in extraction.media),
        "warnings": list(extraction.warnings),
        "extraction": extraction,  # 供 --supplement / OCR 复用（不序列化）
    }


async def _resolveEvidence(
    documentId: str | None,
    existingDocumentId: str | None,
) -> dict[str, Any] | None:
    """按业务编号（缺失时回退既有重复编号）定位 catalog/version/最新 parse_run 及证据。"""
    from sqlalchemy import text

    from app.infrastructure.database import getSessionFactory

    candidates = [value for value in (documentId, existingDocumentId) if value]
    if not candidates:
        return None
    async with getSessionFactory()() as session:
        row = None
        target = candidates[0]
        for candidate in candidates:
            target = candidate
            row = (
                await session.execute(
                    text(
                        """
                        SELECT c.id AS catalog_id, v.id AS version_id,
                               pr.id AS parse_run_id
                        FROM document_catalog c
                        LEFT JOIN document_version v ON v.catalog_id = c.id
                        LEFT JOIN document_parse_run pr ON pr.id = (
                            SELECT max(id) FROM document_parse_run
                            WHERE version_id = v.id
                        )
                        WHERE c.document_id = :document_id
                        ORDER BY v.id DESC NULLS LAST, pr.id DESC NULLS LAST
                        LIMIT 1
                        """
                    ),
                    {"document_id": candidate},
                )
            ).first()
            if row is not None:
                break
        if row is None:
            return {"documentId": target, "found": False}
        result: dict[str, Any] = {
            "documentId": target,
            "found": True,
            "catalogId": row.catalog_id,
            "versionId": row.version_id,
            "parseRunId": row.parse_run_id,
        }
        if row.parse_run_id is None:
            return {**result, "evidence": {"rows": 0}}
        evidenceRows = (
            await session.execute(
                text(
                    """
                    SELECT sheet_name, object_role, source_type, media_key,
                           media_sha256, media_size
                    FROM graphic_evidence
                    WHERE parse_run_id = :parse_run_id
                    """
                ),
                {"parse_run_id": row.parse_run_id},
            )
        ).fetchall()
    return {**result, "evidence": _summariseEvidence(evidenceRows)}


def _summariseEvidence(rows: Any) -> dict[str, Any]:
    from collections import Counter

    roleCounts = Counter(row.object_role for row in rows)
    sheetCounts = Counter(row.sheet_name for row in rows)
    sourceTypes = Counter(row.source_type for row in rows)
    mediaShas = {row.media_sha256 for row in rows if row.media_sha256}
    mediaKeys = {row.media_key for row in rows if row.media_key}
    shapeBytes: dict[str, int] = {}
    for row in rows:
        if row.media_sha256 and row.media_size is not None:
            shapeBytes.setdefault(row.media_sha256, int(row.media_size))
    totalBytes = sum(shapeBytes.values())
    return {
        "rows": len(rows),
        "byRole": dict(sorted(roleCounts.items())),
        "bySheet": dict(sorted(sheetCounts.items())),
        "sourceTypes": dict(sorted(sourceTypes.items())),
        "distinctMediaShare": len(mediaShas),
        "mediaKeys": len(mediaKeys),
        "mediaBytes": totalBytes,
    }


async def _verifyMedia(mediaKeys: set[str], expectedShaByName: dict[str, str]) -> dict[str, int]:
    from app.infrastructure.object_storage import getSourceObject

    checked = 0
    missing = 0
    shaMismatch = 0
    for key in sorted(mediaKeys):
        try:
            payload = getSourceObject(key)
        except Exception:  # noqa: BLE001 —— 缺失要计数而不是中断验收
            missing += 1
            continue
        checked += 1
        expected = expectedShaByName.get(key)
        if expected and hashlib.sha256(payload).hexdigest() != expected:
            shaMismatch += 1
    return {"checked": checked, "missing": missing, "shaMismatch": shaMismatch}


async def _ocrMedia(client: Any, media: list[Any], limit: int) -> list[dict[str, Any]]:
    """抽样 OCR：按大小升序取前 ``limit`` 个位图，保留非空文本样本。"""
    results: list[dict[str, Any]] = []
    bitmaps = [item for item in media if item.suggested_ext in ("png", "jpg", "jpeg")]
    bitmaps.sort(key=lambda item: item.media_size)
    for item in bitmaps[:limit]:
        try:
            response = await client.post(
                "/ocr-image",
                json={"image_b64": base64.b64encode(item.media_bytes).decode("ascii")},
            )
            payload = response.json()
            text = (payload.get("text") or "").strip()
            results.append(
                {
                    "ext": item.suggested_ext,
                    "size": item.media_size,
                    "status": response.status_code,
                    "ms": payload.get("ms"),
                    "error": payload.get("error"),
                    "text": text[:OCR_TEXT_EXCERPT_CHARS],
                }
            )
        except Exception as error:  # noqa: BLE001 —— OCR 失败保留证据，不中断
            results.append(
                {
                    "ext": item.suggested_ext,
                    "size": item.media_size,
                    "status": "error",
                    "error": f"{type(error).__name__}: {error}",
                    "text": "",
                }
            )
    return results


async def _supplementEvidence(
    sample: SampleSpec, resolved: dict[str, Any] | None, extraction: Any, sourceType: str
) -> bool:
    """证据为 0 时补提绘图证据（幂等：已有证据即跳过）。"""
    if not resolved or not resolved.get("found"):
        return False
    if (resolved.get("evidence") or {}).get("rows", 0) > 0:
        return False
    if not resolved.get("versionId") or not resolved.get("parseRunId"):
        return False

    from app.infrastructure.database import getSessionFactory
    from app.services.graphic_persistence import persistGraphics

    async with getSessionFactory()() as session:
        await persistGraphics(
            session,
            versionId=resolved["versionId"],
            parseRunId=resolved["parseRunId"],
            extraction=extraction,
            sourceType=sourceType,
        )
    return True


async def _analyseSample(
    spec: SampleSpec,
    *,
    sidecarClient: Any | None,
    doOcr: bool,
    ocrLimit: int,
    supplement: bool,
) -> dict[str, Any]:
    path = SAMPLES_DIR / spec.filename
    if not path.is_file():
        return {
            "sampleId": spec.sampleId,
            "label": spec.label,
            "filename": spec.filename,
            "error": "样本文件缺失",
        }
    content = path.read_bytes()
    container = _CONTAINER_BY_SUFFIX.get(_suffix(spec.filename), "unknown")
    structure = _workbookStructure(spec.filename, content)

    extractionBytes = content
    conversionWarnings: list[str] = []
    converted = False
    if container == "xls":
        if sidecarClient is None:
            conversionWarnings.append("未配置 sidecar，无法转换 XLS（绘图提取跳过）")
        else:
            extractionBytes, conversionWarnings = await _fetchConvertedXlsx(sidecarClient, content)
            converted = True

    if container == "xlsx" or container == "xls" and converted:
        drawing = _extractDrawing(extractionBytes)
    else:
        drawing = None

    resolved = await _resolveEvidence(spec.sampleId, spec.existingDocumentId)
    sourceType = "converted_xls" if container == "xls" else "native_xlsx"
    supplemented = False
    if supplement and drawing is not None and container in ("xlsx", "xls"):
        supplemented = await _supplementEvidence(spec, resolved, drawing["extraction"], sourceType)
        if supplemented:
            resolved = await _resolveEvidence(spec.sampleId, spec.existingDocumentId)

    mediaVerification = {"checked": 0, "missing": 0, "shaMismatch": 0}
    if resolved and resolved.get("evidence", {}).get("rows", 0) > 0:
        from sqlalchemy import text as _text

        from app.infrastructure.database import getSessionFactory

        async with getSessionFactory()() as session:
            keys = (
                await session.execute(
                    _text(
                        "SELECT DISTINCT media_key, media_sha256 "
                        "FROM graphic_evidence WHERE parse_run_id = :pr "
                        "AND media_key IS NOT NULL"
                    ),
                    {"pr": resolved["parseRunId"]},
                )
            ).fetchall()
        keyToSha = {row.media_key: row.media_sha256 for row in keys}
        mediaVerification = await _verifyMedia(set(keyToSha), keyToSha)

    ocr = []
    if doOcr and sidecarClient is not None and drawing is not None:
        ocr = await _ocrMedia(sidecarClient, drawing["extraction"].media, ocrLimit)

    result: dict[str, Any] = {
        "sampleId": spec.sampleId,
        "label": spec.label,
        "filename": spec.filename,
        "container": container,
        "sha256": hashlib.sha256(content).hexdigest(),
        "fileSize": len(content),
        "v02": spec.v02,
        "structure": {k: v for k, v in structure.items()},
        "converted": converted,
        "conversionWarnings": conversionWarnings,
        "drawing": (
            {k: v for k, v in drawing.items() if k != "extraction"}
            if drawing is not None
            else {"objects": 0, "note": "非绘图容器或未转换"}
        ),
        "evidence": resolved,
        "mediaVerification": mediaVerification,
        "supplemented": supplemented,
        "ocr": ocr,
    }
    if container in ("xlsx", "xls") and drawing is not None:
        # 诊断用：不设预算上限时可见绘图结构（对照 V0.2 作者实测对象数）。
        result["drawingUnbounded"] = {
            key: value
            for key, value in _extractDrawing(extractionBytes, maxObjectsOverride=1_000_000).items()
            if key != "extraction"
        }
    return result


def _markdownTable(results: list[dict[str, Any]]) -> str:
    lines = [
        "| 样本 | V0.2 §1 适配结论 | 实测结构（可见） | 绘图对象（默认预算） | 证据行 / 媒体 | 偏差说明 |",
        "|---|---|---|---|---|---|",
    ]
    for row in results:
        if row.get("error"):
            lines.append(f"| {row['sampleId']} | - | - | - | - | 读取失败：{row['error']} |")
            continue
        structure = row["structure"]
        drawing = row["drawing"]
        evidence = (row.get("evidence") or {}).get("evidence") or {}
        roles = drawing.get("roles") or {}
        measured = (
            f"表 {structure.get('visibleSheetCount', 0)} 可见"
            f"（共 {structure.get('sheetCount', 0)}，隐藏 {structure.get('hiddenSheetCount', 0)}）；"
            f"合并区 {structure.get('visibleMergedRegions', 0)}（全 {structure.get('allMergedRegions', 0)}）"
        )
        drawText = (
            f"pic {roles.get('pic', 0)} / sp {roles.get('sp', 0)}"
            f" / cxn {roles.get('cxnSp', 0)} = {drawing.get('objects', 0)}"
            f"；媒体 {drawing.get('mediaCount', 0)} 个 {drawing.get('mediaBytes', 0)} B"
        )
        evidenceText = (
            f"{evidence.get('rows', 0)} 行 / {evidence.get('distinctMediaShare', 0)} 个不同媒体"
            f"（key {evidence.get('mediaKeys', 0)}，{evidence.get('mediaBytes', 0)} B）"
        )
        notes = []
        if structure.get("hiddenSheetCount"):
            notes.append("隐藏表按 §2 跳过提取")
        if drawing.get("warnings"):
            notes.append("提取 warning " + str(len(drawing["warnings"])))
        if row["converted"]:
            notes.append("转换自 BIFF8")
        lines.append(
            f"| {row['sampleId']} {row['label']} | {row['v02']} | {measured} | "
            f"{drawText} | {evidenceText} | {'；'.join(notes) or '-'} |"
        )
    return "\n".join(lines)


async def _run(args: argparse.Namespace) -> int:
    if not SAMPLES_DIR.is_dir():
        print(f"样本目录不存在：{SAMPLES_DIR}", file=sys.stderr)
        return EXIT_NO_SAMPLES

    import httpx

    client = httpx.AsyncClient(base_url=args.sidecar_url, timeout=httpx.Timeout(400.0))
    results: list[dict[str, Any]] = []
    try:
        for spec in SAMPLE_SPECS:
            print(f"[sample_report] {spec.sampleId} {spec.filename} ...", file=sys.stderr)
            results.append(
                await _analyseSample(
                    spec,
                    sidecarClient=client,
                    doOcr=args.ocr,
                    ocrLimit=args.ocr_limit,
                    supplement=args.supplement,
                )
            )
    finally:
        await client.aclose()

    payload = {
        "samplesDir": str(SAMPLES_DIR),
        "results": results,
    }
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print("\n" + _markdownTable(results), file=sys.stderr)
    return EXIT_OK if all("error" not in row for row in results) else EXIT_SAMPLE_ERROR


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="五样本逐样本提取对照（批 2b-iii-a）")
    parser.add_argument("--sidecar-url", default=DEFAULT_SIDECAR_URL, help="qa-parse-engine 基地址")
    parser.add_argument("--json-out", default=None, help="把 JSON 结果写入该路径")
    parser.add_argument("--ocr", action="store_true", help="调 sidecar 抽样 OCR")
    parser.add_argument("--ocr-limit", type=int, default=2, help="每样本 OCR 抽样位图数（默认 2）")
    parser.add_argument(
        "--supplement",
        action="store_true",
        help="为证据为 0 的已入库样本补提绘图证据（幂等）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _loadLocalEnv()
    return asyncio.run(_run(_buildParser().parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
