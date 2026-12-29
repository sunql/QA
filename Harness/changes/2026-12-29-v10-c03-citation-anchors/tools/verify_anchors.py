"""C03 · 文档引用锚点映射与 R17 ``anchors.csv`` 复核（只读工具，不造锚点）。

用法（在仓库根运行）::

    PYTHONPATH=backend backend/.venv/bin/python \
      Harness/changes/2026-12-29-v10-c03-citation-anchors/tools/verify_anchors.py \
      --out-dir Harness/changes/2026-12-29-v10-c03-citation-anchors/deliverables

产出（全部为**实测重算**结果，不写业务真值、不补造页码）：

- ``document-anchor-map.csv``：55 篇语料 → 文档/内容哈希/密级/可定位锚点；
- ``case-anchor-map.csv``：85 个 golden 用例 → 期望页/段/定位串 → 实际命中\
  → 页级锚点 ``DOC#pN`` / 段落锚点 ``DOC#paraN`` / 单元格锚点\
  ``DOC#cell=<sheet>!<range>`` → verified；
- ``r17-anchors-recheck.csv`` + ``r17-anchors-recheck.json``：逐行复核 R17\
  ``anchors.csv``（013/014 可核；015～020 不可核且 L2 未授权/未播种）；
- ``d03-modeling-source-list.csv``：D03 建模来源清单（明确标\
  ``BUSINESS_AUTHORIZATION=BLOCKED``，现有语料仅技术夹具）。

边界：现有语料是仓内 A5 评测夹具（``backend/scripts/eval/corpus``），
**不是**业务授权原件；业务授权项（A-04 PDF 锚点真值 / A-05 Excel 锚点授权）
一律保持 BLOCKED（见 D01 审批清单），本工具**不补造**任何锚点。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

_WS_RE = re.compile(r"\s+")

#: 默认身份（普通用户）密级口径（与 ``document_clearance.CLEARANCE_DEFAULT`` 一致）。
DEFAULT_CLEARANCE = ("L0", "L1")

#: 015～020 的原件事实复核口径（与 R17 ``anchors.csv`` 的 detail 一致）。
_CLAUSE_CASE_CHECKS: dict[str, dict[str, Any]] = {
    "FUSION-015": {
        "absentTokens": ("总监", "3000"),
        "note": "原件无「总监/3000」审批阈值",
    },
    "FUSION-016": {
        "wrongClause": {"anchorClause": "第三条", "factClause": "第六条"},
        "note": "罚则前提在第六条 6.1；#clause-3 指向第三条（错条款）",
    },
    "FUSION-017": {
        "absentTokens": ("质量异议", "7天"),
        "note": "第五条质量标准无「质量异议期限/7 天」",
    },
    "FUSION-018": {
        "wrongClause": {"anchorClause": "第七条", "factClause": "第三条"},
        "note": "3 个付款节点在第三条；#clause-7 指向第七条（错条款）",
    },
    "FUSION-019": {
        "absentTokens": ("第九条", "冲突"),
        "note": "原件仅七条，无第九条；无冲突优先条款",
    },
    "FUSION-020": {
        "absentTokens": ("第十一条", "免责"),
        "note": "原件仅七条，无第十一条；无免责情形清单",
    },
}


def _normalize(text: str) -> str:
    return _WS_RE.sub("", text or "")


def _sha256File(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _pdfPages(path: Path) -> list[str]:
    import pypdf

    reader = pypdf.PdfReader(str(path))
    return [_normalize(page.extract_text() or "") for page in reader.pages]


def _blocksFor(path: Path) -> list[Any]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return []
    if suffix == ".docx":
        from app.services.office_adapters import _parseDocx

        return list(_parseDocx(path.read_bytes()))
    if suffix == ".xlsx":
        from app.services.office_adapters import _parseXlsx

        return list(_parseXlsx(path.read_bytes()))
    if suffix == ".pptx":
        from app.services.pptx_adapter import _parsePptx

        return list(_parsePptx(path.read_bytes()))
    raise ValueError(f"不支持的语料后缀：{path.name}")


def _anchorTargetsForCase(
    case: dict[str, Any],
    docId: str,
    doc: dict[str, Any],
    path: Path,
) -> dict[str, Any]:
    """单个 golden 用例 × 单个文档 → 命中页/段/单元格 + 锚点目标。"""
    anchors = [str(item) for item in (case.get("locatorAnchors") or [])]
    normalizedAnchors = [_normalize(anchor) for anchor in anchors]
    expectedPages = [int(item) for item in (case.get("expectedPages") or [])]
    expectedParagraphs = [int(item) for item in (case.get("expectedParagraphs") or [])]
    suffix = path.suffix.lower()
    targets: list[str] = []
    hitPages: list[int] = []
    hitParagraphs: list[int] = []
    cellRanges: list[str] = []
    formatKind = str(doc.get("type") or suffix.lstrip("."))

    if suffix == ".pdf":
        pages = _pdfPages(path)
        hitPages = [
            index + 1
            for index, text in enumerate(pages)
            if any(anchor in text for anchor in normalizedAnchors)
        ]
        targets = [f"{docId}#p{page}" for page in hitPages]
    else:
        blocks = _blocksFor(path)
        matched = [
            block
            for block in blocks
            if any(anchor in _normalize(block.text) for anchor in normalizedAnchors)
        ]
        if suffix == ".pptx":
            hitPages = sorted(
                {block.page_number for block in matched if block.page_number is not None}
            )
            targets = [f"{docId}#p{page}" for page in hitPages]
        else:
            if suffix == ".xlsx":
                rowBlocks = [
                    block for block in matched if block.block_type == "table_row"
                ]
                if rowBlocks:
                    matched = rowBlocks
            hitParagraphs = sorted(
                {
                    block.paragraph_no
                    for block in matched
                    if block.paragraph_no is not None
                }
            )
            targets = [f"{docId}#para{no}" for no in hitParagraphs]
            if suffix == ".xlsx":
                for block in matched:
                    locator = block.locator if isinstance(block.locator, dict) else {}
                    sheet = str(locator.get("sheet") or "")
                    cellRange = str(locator.get("cellRange") or "")
                    if sheet and cellRange:
                        cellRanges.append(f"{sheet}!{cellRange}")
                        targets.append(f"{docId}#cell={sheet}!{cellRange}")

    expectedPageHit = all(page in hitPages for page in expectedPages)
    expectedParagraphHit = all(no in hitParagraphs for no in expectedParagraphs)
    if suffix == ".pdf" or suffix == ".pptx":
        verified = bool(expectedPages) and expectedPageHit
    else:
        verified = bool(expectedParagraphs) and expectedParagraphHit
    return {
        "caseId": str(case.get("id")),
        "format": formatKind,
        "documentId": docId,
        "filename": path.name,
        "securityLevel": str(doc.get("securityLevel") or ""),
        "expectedPages": ";".join(str(p) for p in expectedPages),
        "expectedParagraphs": ";".join(str(p) for p in expectedParagraphs),
        "locatorAnchors": ";".join(anchors),
        "hitPages": ";".join(str(p) for p in hitPages),
        "hitParagraphs": ";".join(str(p) for p in hitParagraphs),
        "cellRanges": ";".join(sorted(set(cellRanges))),
        "anchorTargets": ";".join(sorted(set(targets))),
        "verified": verified,
    }


def _buildGoldenMaps(
    golden: dict[str, Any], corpusDir: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    docsById = {str(doc["id"]): doc for doc in golden.get("documents") or []}
    caseRows: list[dict[str, Any]] = []
    docRows: dict[str, dict[str, Any]] = {}

    for docId, doc in docsById.items():
        filename = str(doc.get("filename") or "")
        path = corpusDir / filename
        row = {
            "documentId": docId,
            "filename": filename,
            "format": str(doc.get("type") or ""),
            "title": str(doc.get("title") or ""),
            "securityLevel": str(doc.get("securityLevel") or ""),
            "documentVersion": f"corpus-snapshot-v{golden.get('version')}",
            "goldenVersion": str(golden.get("version")),
            "versionBasis": (
                "golden.json version（仓内语料快照；文件无 DB 版本行；"
                "生产引用以 document_version.version_label/versionId 为准）"
            ),
            "contentSha256": _sha256File(path) if path.is_file() else "",
            "anchorTargets": [],
            "verifiedTargets": [],
            "authorizedForDefaultUser": (
                str(doc.get("securityLevel") or "") in DEFAULT_CLEARANCE
            ),
            "businessAuthorization": "BLOCKED (A-04/A-05; 仓内夹具，非业务授权原件)",
        }
        docRows[docId] = row

    for case in golden.get("cases") or []:
        caseId = str(case.get("id"))
        docIds = [str(item) for item in (case.get("expectedDocuments") or [])]
        if not docIds:
            caseRows.append(
                {
                    "caseId": caseId,
                    "format": str(case.get("type") or ""),
                    "documentId": "",
                    "filename": "",
                    "securityLevel": str(case.get("securityLevel") or ""),
                    "expectedPages": "",
                    "expectedParagraphs": "",
                    "locatorAnchors": "",
                    "hitPages": "",
                    "hitParagraphs": "",
                    "cellRanges": "",
                    "anchorTargets": "",
                    "verified": "negative_no_document_expected",
                }
            )
            continue
        for docId in docIds:
            doc = docsById.get(docId)
            if doc is None:
                caseRows.append(
                    {
                        "caseId": caseId,
                        "format": str(case.get("type") or ""),
                        "documentId": docId,
                        "filename": "",
                        "securityLevel": "",
                        "expectedPages": ";".join(
                            str(p) for p in (case.get("expectedPages") or [])
                        ),
                        "expectedParagraphs": ";".join(
                            str(p) for p in (case.get("expectedParagraphs") or [])
                        ),
                        "locatorAnchors": ";".join(
                            str(a) for a in (case.get("locatorAnchors") or [])
                        ),
                        "hitPages": "",
                        "hitParagraphs": "",
                        "cellRanges": "",
                        "anchorTargets": "",
                        "verified": "missing_document",
                    }
                )
                continue
            path = corpusDir / str(doc.get("filename") or "")
            result = _anchorTargetsForCase(case, docId, doc, path)
            caseRows.append(result)
            docRow = docRows[docId]
            for target in result["anchorTargets"].split(";"):
                if target and target not in docRow["anchorTargets"]:
                    docRow["anchorTargets"].append(target)
            if result["verified"] is True:
                for target in result["anchorTargets"].split(";"):
                    if target and target not in docRow["verifiedTargets"]:
                        docRow["verifiedTargets"].append(target)
            else:
                docRow.setdefault("unverifiedCases", []).append(caseId)

    resultDocs: list[dict[str, Any]] = []
    for docId in sorted(docRows):
        row = docRows[docId]
        resultDocs.append(
            {
                **row,
                "anchorTargets": ";".join(sorted(row["anchorTargets"])),
                "verifiedTargets": ";".join(sorted(row["verifiedTargets"])),
                "unverifiedCases": ";".join(row.get("unverifiedCases", [])),
            }
        )
    return caseRows, resultDocs


def _goldenDocMap(golden: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(doc["id"]): doc for doc in golden.get("documents") or []}


def _recheckR17(
    anchorsCsv: Path, golden: dict[str, Any], corpusDir: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    docsById = _goldenDocMap(golden)
    goldenCases = {str(case.get("id")): case for case in golden.get("cases") or []}
    goldenRaw = json.dumps(golden, ensure_ascii=False)
    goldenContainsClauseAnchor = "#clause-" in goldenRaw or "clause-" in goldenRaw

    pdfTexts: dict[str, list[str]] = {}

    def _pages(filename: str) -> list[str]:
        if filename not in pdfTexts:
            pdfTexts[filename] = _pdfPages(corpusDir / filename)
        return pdfTexts[filename]

    rows: list[dict[str, Any]] = []
    with anchorsCsv.open("r", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            caseId = raw["case_id"]
            docId = raw["document_id"]
            anchor = raw["anchor"]
            r17Status = raw["anchor_status"]
            doc = docsById.get(docId, {})
            filename = str(doc.get("filename") or "")
            securityLevel = str(doc.get("securityLevel") or "")
            allowed = securityLevel in DEFAULT_CLEARANCE
            catalogSeeded = docId == "DOC-EVAL-001"  # contract_fixture 仅播种该文档
            goldenCaseIds = [item for item in raw["golden_case_ids"].split(";") if item]
            goldenHits: list[dict[str, Any]] = []
            for goldenCaseId in goldenCaseIds:
                goldenCase = goldenCases.get(goldenCaseId) or {}
                goldenExpectedDocs = [
                    str(item) for item in (goldenCase.get("expectedDocuments") or [])
                ]
                goldenExpectedPages = [
                    int(item) for item in (goldenCase.get("expectedPages") or [])
                ]
                locators = [
                    _normalize(str(item))
                    for item in (goldenCase.get("locatorAnchors") or [])
                ]
                pages = _pages(filename) if filename else []
                hitPages = [
                    index + 1
                    for index, text in enumerate(pages)
                    if locators and any(anchor in text for anchor in locators)
                ]
                goldenHits.append(
                    {
                        "goldenCaseId": goldenCaseId,
                        "expectedDocuments": goldenExpectedDocs,
                        "expectedPages": goldenExpectedPages,
                        "locatorAnchors": locators,
                        "hitPages": hitPages,
                    }
                )

            isClauseAnchor = anchor.startswith("clause-")
            factCheck = "n/a"
            recheckStatus = ""
            anchorInGolden = False
            if not isClauseAnchor:
                expectedPages = {p for hit in goldenHits for p in hit["expectedPages"]}
                hitPages = {p for hit in goldenHits for p in hit["hitPages"]}
                pageOk = bool(expectedPages) and expectedPages <= hitPages
                docOk = all(
                    docId in hit["expectedDocuments"] for hit in goldenHits
                )
                pageMatch = re.fullmatch(r"p(\d+)", anchor)
                if pageMatch and docOk:
                    anchorInGolden = int(pageMatch.group(1)) in expectedPages
                if pageOk and docOk and allowed:
                    recheckStatus = "verified_anchor_truth_pending"
                    factCheck = (
                        f"金标页 {sorted(expectedPages)} 命中语料页 {sorted(hitPages)}；"
                        f"定位串命中；授权 {securityLevel} ∈ {DEFAULT_CLEARANCE}"
                    )
                else:
                    recheckStatus = "blocked_anchor_unverifiable"
                    factCheck = (
                        f"pageOk={pageOk} docOk={docOk} allowed={allowed}；"
                        f"金标页 {sorted(expectedPages)} 命中页 {sorted(hitPages)}"
                    )
            else:
                anchorInGolden = anchor in goldenRaw
                pages = _pages(filename) if filename else []
                joined = "".join(pages)
                check = _CLAUSE_CASE_CHECKS.get(caseId, {})
                absent = check.get("absentTokens", ())
                absentHit = [token for token in absent if _normalize(token) in joined]
                wrong = check.get("wrongClause") or {}
                clauseOk = True
                if wrong:
                    clauseOk = (
                        _normalize(str(wrong.get("factClause") or "")) in joined
                        and _normalize(str(wrong.get("anchorClause") or "")) in joined
                    )
                factsOk = not absentHit and clauseOk
                factCheck = (
                    f"goldenContainsClauseAnchor={goldenContainsClauseAnchor}；"
                    f"pages={len(pages)}；absentTokensHit={absentHit}；"
                    f"wrongClause={wrong or '-'}；{check.get('note', '')}"
                ).strip()
                if factsOk and goldenContainsClauseAnchor:
                    recheckStatus = "verified_anchor_truth_pending"
                else:
                    recheckStatus = "blocked_anchor_unverifiable"
            rows.append(
                {
                    "case_id": caseId,
                    "evidence_ref": raw["evidence_ref"],
                    "document_id": docId,
                    "anchor": anchor,
                    "r17_anchor_status": r17Status,
                    "recheck_status": recheckStatus,
                    "status_match": r17Status == recheckStatus,
                    "anchor_in_golden": anchorInGolden,
                    "authorization": (
                        f"allowed: {securityLevel} ∈ {DEFAULT_CLEARANCE}"
                        if allowed
                        else f"denied: {securityLevel} ∉ {DEFAULT_CLEARANCE}"
                    ),
                    "catalog_seeded": catalogSeeded,
                    "original_fact_check": factCheck,
                    "owner": raw.get("owner", ""),
                    "retest_condition": raw.get("retest_condition", ""),
                }
            )
    summary = {
        "total": len(rows),
        "verified_anchor_truth_pending": sum(
            1 for row in rows if row["recheck_status"] == "verified_anchor_truth_pending"
        ),
        "blocked_anchor_unverifiable": sum(
            1 for row in rows if row["recheck_status"] == "blocked_anchor_unverifiable"
        ),
        "status_matches_r17": all(row["status_match"] for row in rows),
        "goldenContainsClauseAnchor": goldenContainsClauseAnchor,
    }
    return rows, summary


def _writeCsv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="C03 锚点映射与 R17 anchors 复核")
    parser.add_argument(
        "--repo-root",
        default=str(Path(__file__).resolve().parents[4]),
        help="仓库根（默认按脚本位置推导）",
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        help="交付物输出目录（deliverables）",
    )
    parser.add_argument(
        "--r17-anchors",
        default="Harness/changes/2026-12-27-v152-r17/anchors.csv",
        help="R17 anchors.csv 路径（相对仓库根）",
    )
    args = parser.parse_args(argv)

    repoRoot = Path(args.repo_root).resolve()
    backendDir = repoRoot / "backend"
    if str(backendDir) not in sys.path:
        sys.path.insert(0, str(backendDir))
    goldenPath = backendDir / "scripts" / "eval" / "golden.json"
    corpusDir = backendDir / "scripts" / "eval" / "corpus"
    golden = json.loads(goldenPath.read_text(encoding="utf-8"))

    caseRows, docRows = _buildGoldenMaps(golden, corpusDir)
    r17Rows, r17Summary = _recheckR17(
        repoRoot / args.r17_anchors, golden, corpusDir
    )

    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)
    _writeCsv(outDir / "case-anchor-map.csv", caseRows)
    _writeCsv(outDir / "document-anchor-map.csv", docRows)
    _writeCsv(outDir / "r17-anchors-recheck.csv", r17Rows)
    (outDir / "r17-anchors-recheck.json").write_text(
        json.dumps(r17Summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    modelingRows = [
        {
            "documentId": row["documentId"],
            "filename": row["filename"],
            "format": row["format"],
            "securityLevel": row["securityLevel"],
            "documentVersion": row["documentVersion"],
            "contentSha256": row["contentSha256"],
            "anchorTargets": row["anchorTargets"],
            "usableForModelingSource": "technical_fixture_only",
            "businessAuthorization": row["businessAuthorization"],
            "note": (
                "仓内评测语料（非业务授权）；D03 需业务批准原件/目录/版本后"
                "替换为真实授权来源"
            ),
        }
        for row in docRows
    ]
    _writeCsv(outDir / "d03-modeling-source-list.csv", modelingRows)

    blockers = [
        {
            "id": "A-04",
            "item": "PDF 锚点与条款真值（R17 anchors）",
            "status": "BLOCKED",
            "approved": "2/8",
            "owner": "C 线 + 法务/合同负责人（Q9）+ A04",
            "pending": "法务确认 013～015 真值与量纲；C 线为 015～020 提供含条款锚点的授权原件；不补造页码",
            "source": "D01 approval-checklist.csv",
        },
        {
            "id": "A-05",
            "item": "Excel/表格可定位锚点授权（C03）",
            "status": "BLOCKED",
            "approved": "0/0",
            "owner": "C 线 + 业务/文档提供方",
            "pending": "业务方提供授权 Excel 样本及目录/版本/可见范围；C03 建立可定位锚点并核对（不补造）",
            "source": "D01 approval-checklist.csv",
        },
        {
            "id": "A-11",
            "item": "真实模型凭据与模型配置（v4 真实来源发现）",
            "status": "BLOCKED",
            "approved": "0/1",
            "owner": "环境方 / A 线",
            "pending": "提供获准模型端点与凭据（环境变量注入，不落库明文）后重跑真实 v4 建模",
            "source": "D01 approval-checklist.csv",
        },
    ]
    _writeCsv(outDir / "business-authorization-blockers.csv", blockers)

    summary = {
        "goldenCases": len(caseRows),
        "goldenDocuments": len(docRows),
        "casesVerified": sum(1 for row in caseRows if row.get("verified") is True),
        "casesNotVerified": [
            row["caseId"] for row in caseRows if row.get("verified") is not True
        ],
        "documentsWithAnchors": sum(1 for row in docRows if row["anchorTargets"]),
        "r17": r17Summary,
    }
    (outDir / "anchor-map-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
