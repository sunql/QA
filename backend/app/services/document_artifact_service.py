"""解析产物清单 / coverage / 标准化 JSON（批 5b，纯函数，无 I/O）。

本模块只做**纯计算**：给定块字典与逐页证据，产出确定性 JSON 字节、coverage 统计
与清单/条目哈希校验。对象存储读写与 DB 落列在 ``document_parse_persistence``、
``app/api/v1/document_artifacts.py``、``document_artifact_rebuild``。

**权威关系**：PG ``document_block`` 仍是生效内容与检索/重建的唯一权威；本模块产出
的 MinIO 产物是**解析时点的不可变快照**（审计 / 导出 / 灾备 / 校验）。快照的
``text`` / ``originalText`` 都取不可变的 ``original_text``（复核只改 ``text``）
⇒ 复核后快照仍可确定性重建、``artifact_hash`` 稳定。

**确定性**：``canonicalJsonBytes`` 固定 ``sort_keys=True`` + 紧凑分隔符 + UTF-8；
``generatedAt`` / ``computedAt`` 由调用方传 DB 时间（``run.created_time``），**不用
墙钟** ⇒ 同输入重建得到逐字节相同的 JSON 与相同 ``artifact_hash``。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.services.document_parse_source_methods import (
    SOURCE_METHOD_ENGINE_OCR,
    SOURCE_METHOD_FAILED,
    SOURCE_METHOD_TESSERACT_FALLBACK,
    SOURCE_METHOD_TEXT_LAYER,
    SOURCE_METHODS,
)

#: 清单 / 标准化输出的格式标识与 schema 版本（与设计稿 §4 示例一致）
ARTIFACT_FORMAT_MANIFEST = "qa-parse-artifact/v1"
ARTIFACT_FORMAT_STANDARDIZED = "qa-parse-standardized/v1"
ARTIFACT_SCHEMA_VERSION = 1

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
