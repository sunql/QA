"""解析产物清单 / coverage / 标准化 JSON + 产物落盘（批 5b）。

本模块是**解析产物服务**：给定块字典与逐页证据，产出确定性 JSON 字节、coverage
统计与清单/条目哈希校验（纯计算），并在 ``persistParseArtifacts`` 里编排**写对象
存储**（唯一的 I/O 出口）。DB 落列仍由 ``document_parse_persistence`` 在**同一事务**
内完成（本模块不碰 DB）。

**权威关系**：PG ``document_block`` 仍是生效内容与检索/重建的唯一权威；本模块产出
的 MinIO 产物是**解析时点的不可变快照**（审计 / 导出 / 灾备 / 校验）。快照的
``text`` / ``originalText`` 都取不可变的 ``original_text``（复核只改 ``text``）
⇒ 复核后快照仍可确定性重建、``artifact_hash`` 稳定。

**确定性**：``canonicalJsonBytes`` 固定 ``sort_keys=True`` + 紧凑分隔符 + UTF-8；
``generatedAt`` / ``computedAt`` 由调用方传 DB 时间（``run.created_time``），**不用
墙钟** ⇒ 同输入重建得到逐字节相同的 JSON 与相同 ``artifact_hash``。

**源件回验**：在 ``document_source_service.verifySourceBytes``（源件完整性域），
本模块只消费其结论（``source.verified``）。
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Any

from app.infrastructure.object_storage import ObjectStorageError
from app.services.document_parse_source_methods import (
    SOURCE_METHOD_ENGINE_OCR,
    SOURCE_METHOD_FAILED,
    SOURCE_METHOD_TESSERACT_FALLBACK,
    SOURCE_METHOD_TEXT_LAYER,
    SOURCE_METHODS,
)

logger = logging.getLogger(__name__)

#: 清单 / 标准化输出的格式标识与 schema 版本（与设计稿 §4 示例一致）
ARTIFACT_FORMAT_MANIFEST = "qa-parse-artifact/v1"
ARTIFACT_FORMAT_STANDARDIZED = "qa-parse-standardized/v1"
ARTIFACT_SCHEMA_VERSION = 1

#: 解析器名（与 ``document_parse_run.parser_name`` 同值 ⇒ 清单与运行行自洽）
ARTIFACT_PARSER_NAME = "text-blocks"

#: 清单文件名、条目名与角色
ARTIFACT_MANIFEST_NAME = "manifest.json"
ARTIFACT_STANDARDIZED_NAME = "parse.json"
ARTIFACT_ROLE_STANDARDIZED = "standardized"
ARTIFACT_MEDIA_TYPE_JSON = "application/json"

#: 产物字节硬上限（64 MiB）：超过即**不写、不截断**（截断会让产物谎称完整）
MAX_ARTIFACT_BYTES = 64 * 1024 * 1024

#: 对象键前缀（与 sources/ previews/ media/ 均不冲突）
ARTIFACT_KEY_PREFIX = "documents"

#: 块类型四态（与 ck_document_block_type 一致）
BLOCK_TYPES: tuple[str, ...] = ("text", "table", "table_row", "image")

#: 产物侧的派生取值（不是逐页四态的一部分，只用于块级 sourceMethod）
SOURCE_METHOD_IMAGE_OCR = "image_ocr"
SOURCE_METHOD_DERIVED = "derived"
SOURCE_METHOD_UNKNOWN = "unknown"

#: coverage 来源口径
COVERAGE_SOURCE_PER_PAGE = "per_page_summary"
COVERAGE_SOURCE_BLOCKS = "blocks"

#: 页覆盖率保留小数位
_COVERAGE_RATIO_DIGITS = 4


class ArtifactError(Exception):
    """产物相关错误基类。"""


class ArtifactHashMismatchError(ArtifactError):
    """清单 / 条目字节哈希与登记值不符（读取侧必须 409，不返回可疑字节）。"""


class ArtifactNameNotAllowedError(ArtifactError):
    """请求的条目名不在清单允许列表内（含 `..` / 绝对路径 / 反斜杠）。"""


class ArtifactTooLargeError(ArtifactError):
    """序列化后的产物超过 MAX_ARTIFACT_BYTES（跳过，不截断）。"""


def canonicalJsonBytes(payload: dict[str, Any]) -> bytes:
    """确定性 JSON 字节（sort_keys + 紧凑分隔符 + UTF-8）。"""
    text = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return text.encode("utf-8")


def sha256Hex(data: bytes) -> str:
    """字节 SHA-256（十六进制小写；与 ck_document_parse_run_artifact_hash 同形态）。"""
    return hashlib.sha256(data).hexdigest()


def serializeArtifact(payload: dict[str, Any]) -> bytes:
    """确定性序列化 + 体积守卫；超上限抛 ArtifactTooLargeError（**不截断**）。"""
    data = canonicalJsonBytes(payload)
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ArtifactTooLargeError(
            f"产物超上限：{len(data)} > {MAX_ARTIFACT_BYTES}（跳过，不截断）"
        )
    return data


def artifactPrefix(*, catalogId: int, versionId: int, parseRunId: int) -> str:
    """run 级产物目录前缀（不含尾斜杠）。"""
    return f"{ARTIFACT_KEY_PREFIX}/{catalogId}/{versionId}/{parseRunId}"


def artifactObjectKey(
    *, catalogId: int, versionId: int, parseRunId: int, name: str
) -> str:
    """run 级产物对象键（清单与条目同前缀）。"""
    prefix = artifactPrefix(
        catalogId=catalogId, versionId=versionId, parseRunId=parseRunId
    )
    return f"{prefix}/{name}"


def indexPerPage(perPage: list[dict[str, Any]] | None) -> dict[int, dict[str, Any]]:
    """逐页证据 → ``{page: entry}``（页号非整数的条目跳过，不猜）。"""
    indexed: dict[int, dict[str, Any]] = {}
    for entry in perPage or []:
        if not isinstance(entry, dict):
            continue
        try:
            indexed[int(entry["page"])] = entry
        except (KeyError, TypeError, ValueError):
            continue
    return indexed


def normalizeLocator(locator: dict[str, Any] | None) -> dict[str, Any]:
    """locator **加法归一**：补 ``type`` / ``bbox``，已有同名键不覆盖、原始键不删。

    - 有 ``pdfRegion`` ⇒ ``type='pdf_region'``；有 ``sheet`` ⇒ ``type='xlsx_cell'``；
      否则 ``type='text'``。
    - ``bbox`` 缺失且有 ``pdfRegion`` ⇒ 由 ``pdfRegion`` 复制。
    """
    normalized: dict[str, Any] = dict(locator or {})
    if "type" not in normalized:
        if normalized.get("pdfRegion") is not None:
            normalized["type"] = "pdf_region"
        elif normalized.get("sheet") is not None:
            normalized["type"] = "xlsx_cell"
        else:
            normalized["type"] = "text"
    if "bbox" not in normalized and normalized.get("pdfRegion") is not None:
        normalized["bbox"] = list(normalized["pdfRegion"])
    return normalized


def resolveBlockSourceMethod(
    *, blockType: str, page: int | None, perPageByPage: dict[int, dict[str, Any]]
) -> str:
    """块级 sourceMethod（**不伪造**逐块置信度）。

    - ``image`` 块固定 ``image_ocr``（图片管线产出）；
    - 其余优先取同页 ``per_page_summary`` 的 ``sourceMethod``；
    - ``table_row`` 缺证据 ⇒ ``derived``；其余缺证据 ⇒ ``unknown``。
    """
    if blockType == "image":
        return SOURCE_METHOD_IMAGE_OCR
    entry = perPageByPage.get(page) if page is not None else None
    method = str((entry or {}).get("sourceMethod") or "")
    if method:
        return method
    return SOURCE_METHOD_DERIVED if blockType == "table_row" else SOURCE_METHOD_UNKNOWN


def buildStandardizedBlock(
    *,
    blockId: str,
    order: int,
    blockType: str,
    sectionPath: list[str] | None,
    locator: dict[str, Any] | None,
    originalText: str,
    sourceMethod: str,
    tableData: dict[str, Any] | None,
    isBoilerplate: bool,
) -> dict[str, Any]:
    """块行 → 标准化块字典（``text`` / ``originalText`` 都取不可变 ``original_text``）。"""
    normalized = normalizeLocator(locator)
    return {
        "blockId": blockId,
        "order": order,
        "type": blockType,
        "sectionPath": list(sectionPath) if sectionPath else None,
        # 条款语义属批 5a 候选层；本批只透传 locator 已有值
        "clauseNumber": normalized.get("clauseNumber"),
        "text": originalText,
        "originalText": originalText,
        "sourceMethod": sourceMethod,
        "locator": normalized,
        "tableData": tableData,
        "isBoilerplate": bool(isBoilerplate),
    }


def buildStandardizedPayload(
    *,
    catalogId: int,
    versionId: int,
    parseRunId: int,
    parserName: str,
    parserConfigHash: str,
    engine: str | None,
    pages: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
) -> dict[str, Any]:
    """标准化输出（``parse.json``）：解析时点快照。"""
    return {
        "artifactFormat": ARTIFACT_FORMAT_STANDARDIZED,
        "schemaVersion": ARTIFACT_SCHEMA_VERSION,
        "catalogId": catalogId,
        "documentVersionId": versionId,
        "parseRunId": parseRunId,
        "parser": {
            "name": parserName,
            "configHash": parserConfigHash,
            "engine": engine,
        },
        "pages": [
            {
                "page": entry.get("page"),
                "sourceMethod": entry.get("sourceMethod"),
                "chars": entry.get("chars"),
                "ms": entry.get("ms"),
            }
            for entry in pages
        ],
        "blocks": blocks,
    }


def _blockStats(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """块级计数：类型分布 / 空文本 / 样板 / 表格。"""
    typeCounts = {name: 0 for name in BLOCK_TYPES}
    emptyTextBlocks = 0
    boilerplateBlocks = 0
    tableBlocks = 0
    for block in blocks:
        blockType = str(block.get("type") or "text")
        typeCounts[blockType] = typeCounts.get(blockType, 0) + 1
        if not str(block.get("originalText") or "").strip():
            emptyTextBlocks += 1
        if block.get("isBoilerplate"):
            boilerplateBlocks += 1
        if block.get("tableData") is not None:
            tableBlocks += 1
    return {
        "blockCount": len(blocks),
        "blockTypeCounts": typeCounts,
        "emptyTextBlocks": emptyTextBlocks,
        "boilerplateBlocks": boilerplateBlocks,
        "tableBlocks": tableBlocks,
    }


def _ratio(numerator: int, denominator: int | None) -> float | None:
    """覆盖率（保留 4 位小数）；分母未知 / 为 0 ⇒ None（不冒充 0）。"""
    if not denominator:
        return None
    return round(numerator / denominator, _COVERAGE_RATIO_DIGITS)


def _perPageCoverage(
    perPage: list[dict[str, Any]],
    *,
    totalPageCount: int | None,
    pageLimitTruncated: bool,
    blocksMaxPage: int | None,
) -> dict[str, Any]:
    """有逐页证据（PDF 路由路径）的 coverage 口径。"""
    counts = {
        SOURCE_METHOD_TEXT_LAYER: 0,
        SOURCE_METHOD_ENGINE_OCR: 0,
        SOURCE_METHOD_TESSERACT_FALLBACK: 0,
        SOURCE_METHOD_FAILED: 0,
    }
    pagesWithText = 0
    imageOnlyPages = 0
    for entry in perPage:
        method = str(entry.get("sourceMethod") or "")
        if method not in SOURCE_METHODS:
            # 未知来源既不冒充已交付也不冒充成功 ⇒ 归入 failed（四态之和 == 页数）
            method = SOURCE_METHOD_FAILED
        counts[method] += 1
        chars = int(entry.get("chars") or 0)
        if chars > 0:
            pagesWithText += 1
        elif method == SOURCE_METHOD_ENGINE_OCR:
            imageOnlyPages += 1
    pageCount = totalPageCount if totalPageCount is not None else len(perPage)
    pagesDelivered = (
        counts[SOURCE_METHOD_TEXT_LAYER]
        + counts[SOURCE_METHOD_ENGINE_OCR]
        + counts[SOURCE_METHOD_TESSERACT_FALLBACK]
    )
    return {
        "source": COVERAGE_SOURCE_PER_PAGE,
        "pageCount": pageCount,
        "blocksMaxPage": blocksMaxPage,
        "pagesDelivered": pagesDelivered,
        "pagesWithText": pagesWithText,
        "pagesTextLayer": counts[SOURCE_METHOD_TEXT_LAYER],
        "pagesEngineOcr": counts[SOURCE_METHOD_ENGINE_OCR],
        "pagesFallback": counts[SOURCE_METHOD_TESSERACT_FALLBACK],
        "pagesFailed": counts[SOURCE_METHOD_FAILED],
        "imageOnlyPages": imageOnlyPages,
        "pageCoverage": _ratio(pagesDelivered, pageCount),
        "pageLimitTruncated": bool(pageLimitTruncated),
    }


def _blockPages(blocks: list[dict[str, Any]], *, requireText: bool) -> set[Any]:
    """块 locator 中的不同页号（``requireText`` 时只数有非空文本的块）。"""
    pages: set[Any] = set()
    for block in blocks:
        locator = block.get("locator")
        if not isinstance(locator, dict) or locator.get("page") is None:
            continue
        if requireText and not str(block.get("originalText") or "").strip():
            continue
        pages.add(locator["page"])
    return pages


def _blocksOnlyCoverage(
    blocks: list[dict[str, Any]],
    *,
    totalPageCount: int | None,
    pageLimitTruncated: bool,
    blocksMaxPage: int | None,
) -> dict[str, Any]:
    """无逐页证据（非 PDF / 同步路径 / 旧 run）的 coverage 口径。

    **下界**：看不到空白页 ⇒ ``pagesWithText`` 是已交付页数的下界；来源计数一律 0，
    不冒充。

    **页数**：物理总页数已知（``totalPageCount``）⇒ 用它；未知 ⇒ 回落块内最大页码，
    而块内最大页码**只是下界**（块可能来自被截断的子集）⇒ 另列 ``blocksMaxPage``
    字段说明，不让读者把它误当物理页数。

    **截断标志**：透传调用方的 ``pageLimitTruncated`` —— 截断是**运行级**事实，
    与本档是否有逐页证据无关；本分支早期版本硬编码 ``False`` 会把「页数上限截断」
    悄悄吞掉（块内最大页码冒充物理页数）。
    """
    textPages = _blockPages(blocks, requireText=True)
    pageCount = totalPageCount if totalPageCount is not None else blocksMaxPage
    return {
        "source": COVERAGE_SOURCE_BLOCKS,
        "pageCount": pageCount,
        "blocksMaxPage": blocksMaxPage,
        "pagesDelivered": len(textPages),
        "pagesWithText": len(textPages),
        "pagesTextLayer": 0,
        "pagesEngineOcr": 0,
        "pagesFallback": 0,
        "pagesFailed": 0,
        "imageOnlyPages": 0,
        "pageCoverage": _ratio(len(textPages), pageCount),
        "pageLimitTruncated": bool(pageLimitTruncated),
    }


def buildCoverage(
    *,
    blocks: list[dict[str, Any]],
    perPage: list[dict[str, Any]] | None,
    totalPageCount: int | None,
    pageLimitTruncated: bool,
    computedAt: str,
) -> dict[str, Any]:
    """解析覆盖统计（解析时点算一次，复核不重算）。

    ``pageCount`` 口径：有逐页证据 ⇒ 物理总页数（``totalPageCount``）优先，
    未知则用逐页证据条数；无逐页证据 ⇒ 物理总页数优先，未知才回落块内最大页码。
    两条分支都另列 ``blocksMaxPage``（块内最大页码，**仅下界**），避免读者把
    「块覆盖到的最后一页」误当物理页数。
    """
    allBlockPages = _blockPages(blocks, requireText=False)
    blocksMaxPage = max(allBlockPages) if allBlockPages else None
    pagePart = (
        _perPageCoverage(
            perPage,
            totalPageCount=totalPageCount,
            pageLimitTruncated=pageLimitTruncated,
            blocksMaxPage=blocksMaxPage,
        )
        if perPage
        else _blocksOnlyCoverage(
            blocks,
            totalPageCount=totalPageCount,
            pageLimitTruncated=pageLimitTruncated,
            blocksMaxPage=blocksMaxPage,
        )
    )
    return {**pagePart, **_blockStats(blocks), "computedAt": computedAt}


def buildManifest(
    *,
    catalogId: int,
    versionId: int,
    parseRunId: int,
    runNo: int,
    generatedAt: str,
    parserName: str,
    parserConfigHash: str,
    engine: str | None,
    sourceKey: str | None,
    sourceSha256: str | None,
    sourceVerified: bool | None,
    blockCount: int,
    pageCount: int | None,
    coverage: dict[str, Any],
    standardizedBytes: bytes,
) -> dict[str, Any]:
    """产物清单（``manifest.json``）；``artifact_hash`` = 其存储字节的 SHA-256。"""
    return {
        "artifactFormat": ARTIFACT_FORMAT_MANIFEST,
        "schemaVersion": ARTIFACT_SCHEMA_VERSION,
        "catalogId": catalogId,
        "documentVersionId": versionId,
        "parseRunId": parseRunId,
        "runNo": runNo,
        "generatedAt": generatedAt,
        "parser": {
            "name": parserName,
            "configHash": parserConfigHash,
            "engine": engine,
            # 现状无持久化来源 ⇒ null，不臆造
            "version": None,
            "profile": None,
        },
        "source": {
            "key": sourceKey,
            "sha256": sourceSha256,
            "verified": sourceVerified,
        },
        "counts": {"blocks": blockCount, "pages": pageCount},
        "coverage": coverage,
        "artifacts": [
            {
                "role": ARTIFACT_ROLE_STANDARDIZED,
                "path": ARTIFACT_STANDARDIZED_NAME,
                "mediaType": ARTIFACT_MEDIA_TYPE_JSON,
                "sha256": sha256Hex(standardizedBytes),
                "sizeBytes": len(standardizedBytes),
                "blockCount": blockCount,
            }
        ],
    }


def verifyManifest(manifestBytes: bytes, expectedHash: str) -> dict[str, Any]:
    """清单字节哈希校验 + 解析；不符 ⇒ ArtifactHashMismatchError（不返回可疑字节）。"""
    actual = sha256Hex(manifestBytes)
    if actual != expectedHash:
        raise ArtifactHashMismatchError(
            f"manifest 哈希不符：expected={expectedHash} actual={actual}"
        )
    try:
        manifest = json.loads(manifestBytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArtifactHashMismatchError(f"manifest 不是合法 JSON：{exc}") from exc
    if not isinstance(manifest, dict):
        raise ArtifactHashMismatchError("manifest 顶层必须是对象")
    return manifest


def resolveArtifactEntry(manifest: dict[str, Any], name: str) -> dict[str, Any]:
    """按**允许列表**解析条目名：必须命中 ``artifacts[].path``。

    拒绝 ``..`` / 绝对路径 / 反斜杠 / 未登记名 ⇒ ArtifactNameNotAllowedError（不读对象）。
    """
    if ".." in name or name.startswith("/") or "\\" in name:
        raise ArtifactNameNotAllowedError(f"非法条目名：{name!r}")
    for entry in manifest.get("artifacts") or []:
        if isinstance(entry, dict) and entry.get("path") == name:
            return entry
    raise ArtifactNameNotAllowedError(f"清单未登记条目：{name!r}")


def verifyArtifactEntry(entry: dict[str, Any], content: bytes) -> None:
    """条目字节哈希校验；不符 ⇒ ArtifactHashMismatchError。"""
    expected = str(entry.get("sha256") or "")
    actual = sha256Hex(content)
    if not expected or actual != expected:
        raise ArtifactHashMismatchError(
            f"条目哈希不符：path={entry.get('path')!r} "
            f"expected={expected} actual={actual}"
        )


def buildStandardizedBlocks(
    *,
    rows: list[dict[str, Any]],
    perPage: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """块行字段 → 标准化块字典（``parse.json`` 的 ``blocks``）。

    **同源保证**：``rows`` 由落库层按**同一份字段**构造（见
    ``document_parse_persistence``），因此产物里的 ``type`` / ``originalText``
    与块行逐条相等 —— 产物是块行的快照，不是另写一套 JSON。

    ``sourceMethod`` 按**同页**逐页证据推导（无证据 ⇒ ``unknown`` /
    ``derived``，**不伪造**）。
    """
    perPageByPage = indexPerPage(perPage)
    return [
        buildStandardizedBlock(
            blockId=row["block_id"],
            order=row["block_no"],
            blockType=row["block_type"],
            sectionPath=row["section_path"],
            locator=row["locator"],
            originalText=row["original_text"],
            sourceMethod=resolveBlockSourceMethod(
                blockType=row["block_type"],
                page=(row["locator"] or {}).get("page"),
                perPageByPage=perPageByPage,
            ),
            tableData=row["table_data"],
            isBoilerplate=bool(row["is_boilerplate"]),
        )
        for row in rows
    ]


@dataclass(frozen=True)
class ArtifactContext:
    """一次产物落盘的**全部输入**（不可变 ⇒ 编排层不依赖调用方后续改动）。"""

    catalogId: int
    versionId: int
    parseRunId: int
    runNo: int
    blocks: list[dict[str, Any]]
    perPage: list[dict[str, Any]] | None
    totalPageCount: int | None
    pageLimitTruncated: bool
    parserConfigHash: str
    engine: str | None
    sourceKey: str | None
    sourceSha256: str | None
    sourceVerified: bool | None
    generatedAt: str | None


async def persistParseArtifacts(
    session_factory: Any = None,
    *,
    catalogId: int,
    versionId: int,
    parseRunId: int,
    runNo: int,
    blocks: list[dict[str, Any]],
    perPage: list[dict[str, Any]] | None,
    totalPageCount: int | None,
    pageLimitTruncated: bool,
    parserConfigHash: str,
    engine: str | None,
    sourceKey: str | None,
    sourceSha256: str | None,
    sourceVerified: bool | None = None,
    generatedAt: str | None = None,
) -> dict[str, Any]:
    """写 ``manifest.json`` + ``parse.json``；返回三列取值（**写失败不抛**）。

    ``generatedAt`` 必须是 DB 时间（``run.created_time``）⇒ 重建产物逐字节
    相同、``artifact_hash`` 稳定（设计 §D2）。传 ``generatedAt`` 或
    ``session_factory`` 之一；都无 ⇒ ``ValueError``（不落墙钟时间戳）。
    """
    return await _persistArtifactPair(
        session_factory,
        context=ArtifactContext(
            catalogId=catalogId,
            versionId=versionId,
            parseRunId=parseRunId,
            runNo=runNo,
            blocks=blocks,
            perPage=perPage,
            totalPageCount=totalPageCount,
            pageLimitTruncated=pageLimitTruncated,
            parserConfigHash=parserConfigHash,
            engine=engine,
            sourceKey=sourceKey,
            sourceSha256=sourceSha256,
            sourceVerified=sourceVerified,
            generatedAt=generatedAt,
        ),
    )


async def _persistArtifactPair(
    session_factory: Any, *, context: ArtifactContext
) -> dict[str, Any]:
    """落盘编排：造载荷 → 写两个对象 → 返回三列取值。

    返回 ``{"artifactKey", "artifactHash", "coverage", "skipped"}``：

    - 写成功 ⇒ ``artifactKey`` / ``artifactHash`` 非空、``coverage`` 为 dict、
      ``skipped`` 为 None；
    - 写失败（对象存储不可用 / 超上限 / 序列化异常）⇒ 三者皆 None、
      ``skipped`` 为原因串。

    **降级语义**（设计 §D4）：写产物失败**不得**让解析失败 —— 调用方据此把
    run 仍置 READY、产物列留 NULL；检索与重建只依赖块行，不受影响。
    """
    timestamp = await _resolveGeneratedAt(session_factory, context=context)
    try:
        payloads = _buildArtifactPayloads(context=context, generatedAt=timestamp)
    except ArtifactError as exc:
        logger.warning("artifact skipped: %s", exc)
        return _skippedArtifacts(exc)

    manifestKey, standardizedKey = _artifactKeys(context)
    try:
        _putArtifactObjects(
            manifestKey=manifestKey,
            manifestBytes=payloads["manifestBytes"],
            standardizedKey=standardizedKey,
            standardizedBytes=payloads["standardizedBytes"],
        )
    except ObjectStorageError as exc:
        logger.warning("artifact write failed (degraded to NULL columns): %s", exc)
        return _skippedArtifacts(exc)

    return {
        "artifactKey": manifestKey,
        "artifactHash": sha256Hex(payloads["manifestBytes"]),
        "coverage": payloads["coverage"],
        "skipped": None,
    }


async def _resolveGeneratedAt(
    session_factory: Any, *, context: ArtifactContext
) -> str:
    """解析产物时间戳：显式 ``generatedAt`` ⇒ 回查 DB ⇒ 都没有则报错。

    宁可显式报错，也不落一个墙钟时间戳 —— 那会让重建产物哈希漂移、
    破坏 §D2 的确定性。
    """
    if context.generatedAt is not None:
        return context.generatedAt
    if session_factory is not None:
        createdAt = await _loadRunCreatedAt(
            session_factory, parseRunId=context.parseRunId
        )
        if createdAt is not None:
            return createdAt
    raise ValueError(
        "persistParseArtifacts 需要 generatedAt 或 session_factory 之一"
        "（产物时间戳必须取 DB 时间，否则重建哈希漂移）"
    )


def _artifactKeys(context: ArtifactContext) -> tuple[str, str]:
    """两个产物对象的对象键（清单键、标准化键）。"""
    keyArgs = {
        "catalogId": context.catalogId,
        "versionId": context.versionId,
        "parseRunId": context.parseRunId,
    }
    return (
        artifactObjectKey(name=ARTIFACT_MANIFEST_NAME, **keyArgs),
        artifactObjectKey(name=ARTIFACT_STANDARDIZED_NAME, **keyArgs),
    )


async def _loadRunCreatedAt(session_factory: Any, *, parseRunId: int) -> str | None:
    """回查 run 行的 ``created_time``（DB 时间）⇒ 产物时间戳的第二个取法。"""
    from sqlalchemy import select

    from app.domain.document_pipeline_models import DocumentParseRun

    async with session_factory() as session:
        run = (
            await session.execute(
                select(DocumentParseRun).where(DocumentParseRun.id == parseRunId)
            )
        ).scalars().first()
        if run is None:
            return None
        return run.created_time.isoformat()


def _buildArtifactPayloads(
    *, context: ArtifactContext, generatedAt: str
) -> dict[str, Any]:
    """构造并序列化两个产物载荷（``parse.json`` 字节 + ``manifest.json`` 字节）。

    序列化失败 ⇒ ``ArtifactError``（由调用方降级为三列 NULL）。
    """
    standardized = buildStandardizedPayload(
        catalogId=context.catalogId,
        versionId=context.versionId,
        parseRunId=context.parseRunId,
        parserName=ARTIFACT_PARSER_NAME,
        parserConfigHash=context.parserConfigHash,
        engine=context.engine,
        pages=context.perPage or [],
        blocks=context.blocks,
    )
    coverage = buildCoverage(
        blocks=standardized["blocks"],
        perPage=context.perPage or None,
        totalPageCount=context.totalPageCount,
        pageLimitTruncated=context.pageLimitTruncated,
        computedAt=generatedAt,
    )
    standardizedBytes = serializeArtifact(standardized)
    manifest = buildManifest(
        catalogId=context.catalogId,
        versionId=context.versionId,
        parseRunId=context.parseRunId,
        runNo=context.runNo,
        generatedAt=generatedAt,
        parserName=ARTIFACT_PARSER_NAME,
        parserConfigHash=context.parserConfigHash,
        engine=context.engine,
        sourceKey=context.sourceKey,
        sourceSha256=context.sourceSha256,
        sourceVerified=context.sourceVerified,
        blockCount=len(standardized["blocks"]),
        pageCount=context.totalPageCount,
        coverage=coverage,
        standardizedBytes=standardizedBytes,
    )
    return {
        "standardizedBytes": standardizedBytes,
        "manifestBytes": serializeArtifact(manifest),
        "coverage": coverage,
    }


def _putArtifactObjects(
    *,
    manifestKey: str,
    manifestBytes: bytes,
    standardizedKey: str,
    standardizedBytes: bytes,
) -> None:
    """写两个对象到内容寻址桶；失败 ⇒ ``ObjectStorageError``（由调用方降级）。"""
    from app.infrastructure.object_storage import putSourceObject

    putSourceObject(manifestKey, manifestBytes, ARTIFACT_MEDIA_TYPE_JSON)
    putSourceObject(standardizedKey, standardizedBytes, ARTIFACT_MEDIA_TYPE_JSON)


def _skippedArtifacts(reason: Exception) -> dict[str, Any]:
    """产物写失败的返回形状：三列皆 None + 原因串（调用方据此降级）。"""
    return {
        "artifactKey": None,
        "artifactHash": None,
        "coverage": None,
        "skipped": str(reason),
    }
