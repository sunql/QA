"""五真实样本金标准验收对照（批 2b-iii-b Task 6b）。

逐样本驱动完整链路：upload-async（``parseProfile=WORK_INSTRUCTION``）→ Worker
``runOnce``（真实解析/绘图提取/模板识别/关联落表）→ 回读 ``process_step`` /
``inspection_item`` / ``graphic_relation`` / ``workbook_issue`` /
``graphic_evidence``，按 V0.2 §1/§4 断言并输出 JSON + 可读对照表。

真实栈：PostgreSQL（``qa_metadata_test_sdd``）+ 真实 MinIO + sidecar
（``/convert-xls``）。只打桩 embedding（固定向量）、Milvus 写入（no-op）、
OCR（返回空串；属 2b-iii-a Task 5 验收面，图号来自绘图形状文字）。

判决口径：001–005 金标准用 ``实证/未验证/失败`` 驱动退出码；006–008 只发
``记录``，不参与判决。BIFF8 转换需 sidecar 暴露 ``/convert-xls``（用
``qa-parse-engine:2biii``；``qa-parse-engine:latest`` 只有 ``/parse``）。

运行（在 ``backend/`` 下）::

    .venv/bin/python -m scripts.eval.sample_association_report --json-out /tmp/a.json

退出码：0 金标准全过；1 金标准有失败/未验证；2 样本目录缺失；3 引导失败。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
_BACKEND_ROOT = _SCRIPT_DIR.parents[1]
#: 复用 sample_report 的 .env 加载器（该模块顶层仅 stdlib，可在导入 app 前加载）。
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))
SAMPLES_DIR = _SCRIPT_DIR / "samples"

EXIT_OK, EXIT_CHECK_FAILED, EXIT_NO_SAMPLES, EXIT_INFRA_ERROR = 0, 1, 2, 3
DEFAULT_TEST_DB = "qa_metadata_test_sdd"
DEFAULT_SIDECAR_URL = "http://127.0.0.1:8100"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
XLS_MIME = "application/vnd.ms-excel"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
STATUS_OBSERVED, STATUS_UNVERIFIED = "实证", "未验证"
STATUS_FAILED, STATUS_RECORDED = "失败", "记录"
#: 金标准样本（001–005）：只有它们的检查驱动 pass/fail；006–008 只记录。
GOLDEN_KINDS = frozenset({"stamping", "injection", "assembly"})

#: 三版式种子（与迁移 0185 逐字一致；pgApiClient 会 TRUNCATE 全库后补种）。
TEMPLATE_SEEDS: tuple[tuple[str, str, list[str]], ...] = (
    ("stamping", "冲压", ["作业顺序", "图片说明", "控制重点"]),
    ("injection", "注塑", ["操作步骤", "制品常见缺陷"]),
    ("assembly_packaging", "装配包装", ["工步内容", "工序特性规范", "控制方法", "反应计划"]),
)


@dataclass(frozen=True)
class SampleCase:
    """一条金标准样本 + 本样本的检查族。"""

    sampleId: str
    filename: str
    mime: str
    label: str
    kind: str  # stamping / injection / assembly / extra / duplicate
    duplicateProbe: bool = False


SAMPLE_CASES: tuple[SampleCase, ...] = (
    SampleCase("SAMPLE-EVAL-001", "1f479672-4022-46b4-b75c-134cfe937609.xlsx", XLSX_MIME, "冲压", "stamping"),
    SampleCase(
        "SAMPLE-EVAL-002",
        "33debbea-c447-402a-8bc2-6837f28eb9b8.xlsx",
        XLSX_MIME,
        "P145 充电口盖注塑",
        "injection",
    ),
    SampleCase(
        "SAMPLE-EVAL-003",
        "c425b55c-1026-4f54-9be0-1d60d4a2118c.xlsx",
        XLSX_MIME,
        "FX11 铰链注塑",
        "injection",
    ),
    SampleCase(
        "SAMPLE-EVAL-004",
        "a037576d-aa45-468e-b84e-855d63ff44a9.xlsx",
        XLSX_MIME,
        "E245-JI 限位器注塑",
        "injection",
    ),
    SampleCase(
        "SAMPLE-EVAL-005",
        "39a793a9-206f-4aec-87a9-ec1b5ce039ec.xls",
        XLS_MIME,
        "前/后门限位器装配及包装（BIFF8）",
        "assembly",
    ),
    SampleCase(
        "SAMPLE-EVAL-006", "23d840fe-553d-41b0-be50-efff6affae03.xls", XLS_MIME, "额外 BIFF8 样本", "extra"
    ),
    SampleCase(
        "SAMPLE-EVAL-007",
        "de6991cf-d9fb-4381-bb18-3214d1ca78da.xlsx",
        XLSX_MIME,
        "额外 XLSX（内容哈希重复探测）",
        "duplicate",
        duplicateProbe=True,
    ),
    SampleCase(
        "SAMPLE-EVAL-008",
        "7be1996c-6569-416b-80c6-e8cdb243519e.docx",
        DOCX_MIME,
        "额外 DOCX（内容哈希重复探测）",
        "duplicate",
        duplicateProbe=True,
    ),
)


def _bootstrapEnvironment(sidecarUrl: str) -> str:
    """加载 .env、把 DATABASE_URL 切到独立测试库，返回最终测试库 URL。

    ``assertTestDatabase``（库名 + 回环主机双白名单）在此 fail-fast：
    绝不允许脚本把 TRUNCATE 打到非测试库。
    """
    from scripts.eval.sample_report import _loadLocalEnv

    _loadLocalEnv()
    dbUrl = os.environ.get("DATABASE_URL", "")
    if not dbUrl.startswith("postgresql"):
        raise RuntimeError("backend/.env 缺少 PostgreSQL DATABASE_URL；禁止 sqlite 降级")
    testUrl = os.environ.get("TEST_DATABASE_URL") or re.sub(r"/[^/]*$", f"/{DEFAULT_TEST_DB}", dbUrl)
    os.environ["TEST_DATABASE_URL"] = testUrl
    # 与 conftest 同口径：应用侧 DATABASE_URL 对齐测试库，避免夹具/被测代码分叉。
    os.environ["DATABASE_URL"] = testUrl
    os.environ.setdefault("APP_ENV", "test")
    os.environ.update(
        RATE_LIMIT_ENABLED="false",
        KPI_SYNC_ENABLED="false",
        DOCUMENT_ASYNC_ENABLED="true",
        PARSE_ENGINE_URL=sidecarUrl,
    )
    os.environ.setdefault("TEST_NEO4J_URI", "bolt://localhost:7688")
    os.environ.setdefault("MILVUS_DB_NAME", os.environ.get("MILVUS_TEST_DB_NAME", "qa_test"))
    if not os.environ.get("SECRET_KEY"):
        raise RuntimeError("backend/.env 缺少 SECRET_KEY（上传链路需要签名密钥）")

    from app.tests._pg_support import assertTestDatabase

    assertTestDatabase(testUrl)
    return testUrl


def _stubExternalWorld() -> dict[str, str]:
    """打桩 embedding / Milvus / OCR（关联验收不消费它们），返回说明。"""

    import app.infrastructure.milvus_client as milvus
    import app.services.graphic_persistence as graphics
    import app.services.rag_service as rag

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str) -> list[float]:
            return [0.1, 0.2]

    async def _skipOcr(imageBytes: bytes, *, url: str, timeoutS: float) -> str:
        return ""

    rag._getEmbeddingService = lambda: _FixedEmbedding()  # type: ignore[assignment]
    graphics.ocrImage = _skipOcr  # type: ignore[assignment]
    milvus.queryDocumentChunks = lambda documentId: []  # type: ignore[assignment]
    milvus.deleteDocumentChunks = lambda documentId: None  # type: ignore[assignment]
    milvus.insertDocumentChunks = lambda records: None  # type: ignore[assignment]
    return {
        "embedding": "固定向量（不访问外部模型）",
        "milvus": "查询/删除/写入均 no-op",
        "ocr": "graphic_persistence.ocrImage 返回空串（2b-iii-a Task 5 已另评）",
    }


async def _upload(client: Any, *, key: str, content: bytes, mime: str, filename: str) -> Any:
    """upload-async（WORK_INSTRUCTION）。返回 httpx.Response（202/409 由调用方判）。"""

    return await client.post(
        "/api/v1/documents/upload-async",
        files={"file": (filename, content, mime)},
        data={"documentType": "SOP", "processingMode": "INDEX", "parseProfile": "WORK_INSTRUCTION"},
        headers={"Idempotency-Key": key},
    )


async def _seedTemplates(factory: Any) -> None:
    """TRUNCATE 后补种三版式（若迁移种子仍在则跳过）。"""

    from sqlalchemy import select

    from app.domain.document_pipeline_models import WorkbookTemplate

    async with factory() as session:
        if (await session.execute(select(WorkbookTemplate))).scalars().first():
            return
        for key, name, phrases in TEMPLATE_SEEDS:
            session.add(
                WorkbookTemplate(
                    template_key=key,
                    template_name=name,
                    locate_phrases=phrases,
                    column_map={"version": 1},
                    step_band_rule={"version": 1},
                    figure_pattern=None,
                    enabled=True,
                )
            )
        await session.commit()


async def _driveWorker(factory: Any) -> str:
    from app.workers.document_worker import runOnce

    return await runOnce(factory, workerId=f"acceptance-{uuid.uuid4().hex[:8]}")


async def _collect(factory: Any, catalogId: int) -> dict[str, Any]:
    """回读该 catalog 最新 run 的全部分析产物。"""

    from sqlalchemy import select

    from app.domain import document_pipeline_models as m

    async with factory() as session:
        version = (
            (
                await session.execute(
                    select(m.DocumentVersion)
                    .where(m.DocumentVersion.catalog_id == catalogId)
                    .order_by(m.DocumentVersion.id.desc())
                    .limit(1)
                )
            )
            .scalars()
            .one()
        )
        run = (
            (
                await session.execute(
                    select(m.DocumentParseRun)
                    .where(m.DocumentParseRun.version_id == version.id)
                    .order_by(m.DocumentParseRun.run_no.desc())
                    .limit(1)
                )
            )
            .scalars()
            .one()
        )

        async def rows(model: Any, order: Any) -> list[Any]:
            stmt = select(model).where(model.parse_run_id == run.id).order_by(order)
            return list((await session.execute(stmt)).scalars())

        blocks = list(
            (
                await session.execute(
                    select(m.DocumentBlock)
                    .where(m.DocumentBlock.parse_run_id == run.id)
                    .order_by(m.DocumentBlock.block_no)
                )
            ).scalars()
        )
        templates = list((await session.execute(select(m.WorkbookTemplate))).scalars())
        steps = await rows(m.ProcessStep, m.ProcessStep.id)
        inspections = await rows(m.InspectionItem, m.InspectionItem.id)
        relations = await rows(m.GraphicRelation, m.GraphicRelation.id)
        issues = await rows(m.WorkbookIssue, m.WorkbookIssue.id)
        evidence = await rows(m.GraphicEvidence, m.GraphicEvidence.id)
    return {
        "catalogId": catalogId,
        "versionId": version.id,
        "parseRunId": run.id,
        "blocks": blocks,
        "templates": templates,
        "steps": steps,
        "inspections": inspections,
        "relations": relations,
        "issues": issues,
        "evidence": evidence,
    }


def _check(
    checkId: str, desc: str, status: str, *, expected: Any, actual: Any, note: str | None = None
) -> dict[str, Any]:
    return {
        "id": checkId,
        "desc": desc,
        "status": status,
        "expected": expected,
        "actual": actual,
        "note": note,
    }


def _observed(
    checkId: str, desc: str, ok: bool, *, expected: Any, actual: Any, note: str | None = None
) -> dict[str, Any]:
    return _check(
        checkId, desc, STATUS_OBSERVED if ok else STATUS_FAILED, expected=expected, actual=actual, note=note
    )


def _stepSheetMap(collected: dict[str, Any]) -> dict[int, str]:
    blockSheet = {b.id: str((b.locator or {}).get("sheet") or "") for b in collected["blocks"]}
    return {s.id: blockSheet.get(s.step_block_id or -1, "") for s in collected["steps"]}


def _relationCounts(relations: list[Any]) -> dict[str, int]:
    return dict(Counter(f"{r.figure_no or '-'}|{r.role}|{r.match_basis}" for r in relations))


def _identify(collected: dict[str, Any]) -> Any:
    from app.services.workbook_association import identifyTemplate

    return identifyTemplate(collected["blocks"], collected["templates"])


def _inspectionCountByParent(inspections: list[Any]) -> dict[int, int]:
    return dict(Counter(row.process_step_id for row in inspections))


def _templateCheck(prefix: str, label: str, ident: Any) -> dict[str, Any]:
    return _observed(
        f"{prefix}.template",
        f"{label}版式识别（score ≥ 0.6）",
        ident.status == "MATCHED" and float(ident.score) >= 0.6,
        expected="MATCHED 且 score>=0.6",
        actual={"status": ident.status, "score": ident.score},
    )


def _stampingChecks(collected: dict[str, Any], ident: Any) -> list[dict[str, Any]]:
    checks = [_templateCheck("001", "冲压", ident)]
    stepRows = [s for s in collected["steps"] if s.step_block_id is not None]
    perProcess = dict(Counter(s.process_name for s in stepRows))
    bandsOk = (
        len(stepRows) >= 6 and len(perProcess) >= 3 and all((s.step_text or "").strip() for s in stepRows)
    )
    checks.append(
        _observed(
            "001.step_bands",
            "§4.1 三锚点行带：≥3 工序且每工序有非空作业顺序步文",
            bandsOk,
            expected="≥3 工序 × ≥2 工步行（实测 OP20/OP30/OP40 各 3），步文非空",
            actual={
                "stepRows": len(stepRows),
                "perProcess": perProcess,
                "carriers": len(collected["steps"]) - len(stepRows),
            },
        )
    )
    processRegion = [
        r for r in collected["relations"] if r.role == "process_photo" and r.match_basis == "process_region"
    ]
    checks.append(
        _observed(
            "001.process_evidence",
            "前后对照图区作为工序级证据（process_photo）",
            len(processRegion) >= 1,
            expected="≥1 条 role=process_photo 且 basis=process_region 的候选关系",
            actual={
                "processPhoto": sum(1 for r in collected["relations"] if r.role == "process_photo"),
                "processRegion": len(processRegion),
            },
            note="结构证据：落在「实物对比照片」合并列内即工序级；非人工确认配对",
        )
    )
    return checks


def _p145Checks(collected: dict[str, Any], ident: Any) -> list[dict[str, Any]]:
    checks = [_templateCheck("002", "注塑", ident)]
    weighs = []
    for issue in collected["issues"]:
        detail = issue.detail if isinstance(issue.detail, dict) else {}
        values = [str(item.get("value") or "") for item in detail.get("values") or []]
        if issue.issue_code == "PARAM_CONFLICT" and any("称" in value for value in values):
            weighs.append(
                {
                    "kind": detail.get("kind"),
                    "figure_no": detail.get("figure_no"),
                    "sheets": detail.get("sheets"),
                }
            )
    checks.append(
        _observed(
            "002.weigh_conflict",
            "P145 M9 称重频次冲突 ⇒ PARAM_CONFLICT",
            bool(weighs) and all(w["figure_no"] in (None, "图5") for w in weighs),
            expected="PARAM_CONFLICT，detail 命中称重频次差异；图号=图5（未标注可接受）",
            actual=weighs,
            note="经 figure_text 冲突识别（图5 两版称重频次文本不同），非独立「称重频次」标签",
        )
    )
    stepPhotos = [
        r
        for r in collected["relations"]
        if r.role == "step_photo" and r.figure_no and r.evidence_id is not None
    ]
    covered = {r.figure_no for r in stepPhotos}
    expectedFigures = {f"图{i}" for i in range(1, 7)}
    checks.append(
        _observed(
            "002.figure_relations",
            "图1–图6 各有可追溯 step_photo 候选（图号↔步骤门）",
            expectedFigures <= covered,
            expected="图1–图6 各 ≥1 条 role=step_photo 且 evidence_id 非空",
            actual={"covered": sorted(covered), "stepPhotos": len(stepPhotos)},
        )
    )
    return checks


def _injectionFigureChecks(case: SampleCase, collected: dict[str, Any], ident: Any) -> list[dict[str, Any]]:
    prefix = case.sampleId[-3:]
    checks = [_templateCheck(prefix, "注塑", ident)]
    if case.sampleId == "SAMPLE-EVAL-003":
        fig6 = [r for r in collected["relations"] if r.figure_no == "图6"]
        checks.append(
            _observed(
                "003.figure6",
                "图6 候选可追溯",
                len(fig6) >= 1,
                expected="≥1 条 figure_no=图6 的图文候选",
                actual=[{"role": r.role, "evidenceId": r.evidence_id} for r in fig6],
            )
        )
    if case.sampleId == "SAMPLE-EVAL-004":
        fig5 = [r for r in collected["relations"] if r.figure_no == "图5"]
        distinctEvidence = {r.evidence_id for r in fig5}
        checks.append(
            _observed(
                "004.figure5_twice",
                "图5 出现两次 ⇒ 两条 CANDIDATE 共存（不去重/不合并）",
                len(fig5) >= 2
                and len(distinctEvidence) >= 2
                and all(r.review_status == "CANDIDATE" for r in fig5),
                expected="≥2 条 figure_no=图5 且证据不同的 CANDIDATE 关系",
                actual=[
                    {
                        "evidenceId": r.evidence_id,
                        "reviewStatus": r.review_status,
                        "stepBlockId": r.step_block_id,
                    }
                    for r in fig5
                ],
            )
        )
    return checks


def _assemblyChecks(collected: dict[str, Any], ident: Any) -> list[dict[str, Any]]:
    checks = [_templateCheck("005", "装配包装", ident)]
    stepSheet = _stepSheetMap(collected)
    inspByParent = _inspectionCountByParent(collected["inspections"])
    op30Steps = [s for s in collected["steps"] if stepSheet.get(s.id) == "OP30"]
    op35Steps = [s for s in collected["steps"] if stepSheet.get(s.id) == "OP35"]
    op30Inspections = sum(inspByParent.get(s.id, 0) for s in op30Steps)
    checks.append(
        _observed(
            "005.op30_multi_inspection",
            "OP30 父工步下挂多条检验要求",
            len(op30Steps) >= 1 and op30Inspections >= 2,
            expected="OP30 ≥1 工步、且其下 ≥2 条检验项",
            actual={"op30Steps": [s.id for s in op30Steps], "op30Inspections": op30Inspections},
        )
    )
    duplicatePages = [i for i in collected["issues"] if i.issue_code == "DUPLICATE_PAGE"]
    p4 = [
        i
        for i in duplicatePages
        if isinstance(i.detail, dict)
        and i.detail.get("page_no") == 4
        and {"OP30", "OP35"}.issubset(set(i.detail.get("sheets") or []))
    ]
    checks.append(
        _observed(
            "005.duplicate_page",
            "OP30 / OP35 同页眉第 4 页 ⇒ DUPLICATE_PAGE",
            bool(p4),
            expected="DUPLICATE_PAGE(page_no=4, sheets⊇{OP30,OP35})",
            actual=[i.detail for i in duplicatePages],
        )
    )
    op30Names = {s.process_name for s in op30Steps}
    op35Names = {s.process_name for s in op35Steps}
    checks.append(
        _observed(
            "005.not_merged",
            "OP30 与 OP35 是不同工序组，重复页码未合并",
            bool(op30Steps) and bool(op35Steps) and op30Names.isdisjoint(op35Names) and bool(p4),
            expected="OP30/OP35 各自独立、工序名不同；DUPLICATE_PAGE 同时引用两 sheet",
            actual={
                "op30": [s.id for s in op30Steps],
                "op35": [s.id for s in op35Steps],
                "op30Names": sorted(op30Names),
                "op35Names": sorted(op35Names),
            },
        )
    )
    converted = [e for e in collected["evidence"] if e.source_type == "converted_xls"]
    checks.append(
        _observed(
            "005.biff8_converted",
            "BIFF8 经 sidecar 转换后产出绘图证据",
            len(converted) >= 1,
            expected="≥1 条 source_type=converted_xls 的绘图证据",
            actual={"evidence": len(collected["evidence"]), "convertedXls": len(converted)},
        )
    )
    return checks


def _informationalChecks(case: SampleCase, collected: dict[str, Any], ident: Any) -> list[dict[str, Any]]:
    """006 起：只记录识别结果与产出行数（brief：运行并报告识别结果）。"""

    return [
        _check(
            f"{case.sampleId[-3:]}.identify",
            "记录识别结果（无金标准断言，不参与判决）",
            STATUS_RECORDED,
            expected="-",
            actual={
                "status": ident.status,
                "score": ident.score,
                "steps": len(collected["steps"]),
                "inspections": len(collected["inspections"]),
                "relations": len(collected["relations"]),
                "issues": [i.issue_code for i in collected["issues"]],
            },
            note="额外样本，只报告不判定",
        )
    ]


def _evaluate(case: SampleCase, collected: dict[str, Any], ident: Any) -> list[dict[str, Any]]:
    if case.kind == "stamping":
        return _stampingChecks(collected, ident)
    if case.sampleId == "SAMPLE-EVAL-002":
        return _p145Checks(collected, ident)
    if case.kind == "injection":
        return _injectionFigureChecks(case, collected, ident)
    if case.kind == "assembly":
        return _assemblyChecks(collected, ident)
    return _informationalChecks(case, collected, ident)


def _statusOf(checks: list[dict[str, Any]]) -> str:
    statuses = {check["status"] for check in checks}
    for status in (STATUS_FAILED, STATUS_UNVERIFIED):
        if status in statuses:
            return status
    return STATUS_RECORDED if statuses == {STATUS_RECORDED} else STATUS_OBSERVED


def _sampleSummary(case: SampleCase, result: dict[str, Any]) -> dict[str, Any]:
    collected = result.get("collected") or {}
    ident = result.get("identification") or {}
    return {
        "sampleId": case.sampleId,
        "label": case.label,
        "kind": case.kind,
        "template": {"status": ident.get("status"), "score": ident.get("score")},
        "steps": len(collected.get("steps") or []),
        "inspections": len(collected.get("inspections") or []),
        "relations": _relationCounts(collected.get("relations") or []),
        "issues": [i.issue_code for i in collected.get("issues") or []],
        "evidence": len(collected.get("evidence") or []),
        "verdict": _statusOf(result.get("checks") or []),
    }


def _markdownTable(summaries: list[dict[str, Any]]) -> str:
    lines = [
        "| 样本 | 版式识别 | 工步 | 检验项 | 图文关系 | 问题代码 | 证据 | 判决 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in summaries:
        template = row.get("template") or {}
        relationText = (
            "；".join(f"{key}:{value}" for key, value in (row.get("relations") or {}).items()) or "-"
        )
        issueText = "、".join(row.get("issues") or []) or "-"
        lines.append(
            f"| {row['sampleId']} {row['label']} | {template.get('status')} / {template.get('score')} | "
            f"{row.get('steps')} | {row.get('inspections')} | {relationText} | {issueText} | "
            f"{row.get('evidence')} | {row.get('verdict')} |"
        )
    return "\n".join(lines)


async def _analyseCase(case: SampleCase, client: Any, factory: Any) -> dict[str, Any]:
    path = SAMPLES_DIR / case.filename
    if not path.is_file():
        raise FileNotFoundError(f"样本缺失：{path}")
    content = path.read_bytes()
    key = f"acceptance-{case.sampleId}-{uuid.uuid4().hex[:10]}"
    response = await _upload(client, key=key, content=content, mime=case.mime, filename=case.filename)
    if response.status_code != 202:
        raise RuntimeError(
            f"{case.sampleId} upload-async 期望 202，实得 {response.status_code}: {response.text[:300]}"
        )
    receipt = response.json()
    workerResult = await _driveWorker(factory)
    if workerResult != "succeeded":
        raise RuntimeError(f"{case.sampleId} Worker 未成功：{workerResult}")

    collected = await _collect(factory, receipt["id"])
    ident = _identify(collected)
    result: dict[str, Any] = {
        "sampleId": case.sampleId,
        "label": case.label,
        "filename": case.filename,
        "container": case.filename.rsplit(".", 1)[-1].lower(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "fileSize": len(content),
        "uploadStatus": response.status_code,
        "workerResult": workerResult,
        "catalogId": receipt["id"],
        "identification": {"status": ident.status, "score": ident.score, "candidates": ident.candidates},
        "collected": collected,
        "checks": _evaluate(case, collected, ident),
    }

    if case.duplicateProbe:
        duplicate = await _upload(
            client, key=key + "-dup", content=content, mime=case.mime, filename=case.filename
        )
        documentIds = re.findall(r"DOC-[0-9A-F]{12}", duplicate.text)
        result["duplicateProbe"] = {"status": duplicate.status_code, "documentIds": documentIds}
        result["checks"].append(
            _check(
                f"{case.sampleId[-3:]}.duplicate_path",
                "内容哈希重复 ⇒ 走既有文档路径（仅记录，不参与判决）",
                STATUS_RECORDED,
                expected="409 且回执包含既有 document_id",
                actual={
                    "status": duplicate.status_code,
                    "documentIds": documentIds,
                    "matched": duplicate.status_code == 409 and bool(documentIds),
                },
                note="干净测试库无预先既有副本 ⇒ 以同字节二次上传执行该路径",
            )
        )
    return result


def _jsonSafe(result: dict[str, Any]) -> dict[str, Any]:
    c = result.get("collected") or {}
    if not c:
        return result

    def pick(rows: list[Any], names: tuple[str, ...]) -> list[dict[str, Any]]:
        return [{name: getattr(row, name, None) for name in names} for row in rows]

    return {
        **result,
        "collected": {
            "catalogId": c.get("catalogId"),
            "versionId": c.get("versionId"),
            "parseRunId": c.get("parseRunId"),
            "blockCount": len(c.get("blocks") or []),
            "steps": pick(c.get("steps") or [], ("id", "process_name", "step_text", "step_block_id")),
            "inspections": pick(
                c.get("inspections") or [], ("item_name", "frequency", "sample_size", "process_step_id")
            ),
            "relations": pick(
                c.get("relations") or [],
                ("figure_no", "role", "match_basis", "evidence_id", "step_block_id", "review_status"),
            ),
            "issues": pick(c.get("issues") or [], ("issue_code", "detail", "review_status")),
            "evidence": pick(
                c.get("evidence") or [],
                ("id", "sheet_name", "cell_range", "object_role", "source_type", "extracted_text"),
            ),
        },
    }


async def _run(args: argparse.Namespace) -> int:
    if not SAMPLES_DIR.is_dir():
        print(f"样本目录不存在：{SAMPLES_DIR}", file=sys.stderr)
        return EXIT_NO_SAMPLES
    try:
        testUrl = _bootstrapEnvironment(args.sidecar_url)
    except Exception as error:  # noqa: BLE001 —— 引导失败必须指明原因
        print(f"环境引导失败：{type(error).__name__}: {error}", file=sys.stderr)
        return EXIT_INFRA_ERROR

    stubs = _stubExternalWorld()
    print(f"[sample_association] test DB = {testUrl}\n[sample_association] stubs = {stubs}", file=sys.stderr)

    from app.infrastructure import database as dbModule
    from app.tests._pg_support import pgApiClient

    results: list[dict[str, Any]] = []
    async for client in pgApiClient():
        factory = dbModule.getSessionFactory()
        await _seedTemplates(factory)
        for case in SAMPLE_CASES:
            print(f"[sample_association] {case.sampleId} {case.filename} ...", file=sys.stderr, flush=True)
            try:
                results.append(await _analyseCase(case, client, factory))
            except Exception as error:  # noqa: BLE001 —— 单样本失败保留证据继续
                detail = f"{type(error).__name__}: {error}"
                results.append(
                    {
                        "sampleId": case.sampleId,
                        "label": case.label,
                        "filename": case.filename,
                        "error": detail,
                        "checks": [
                            _check(
                                f"{case.sampleId[-3:]}.run",
                                "样本全链路执行",
                                STATUS_FAILED,
                                expected="成功",
                                actual=detail,
                            )
                        ],
                    }
                )

    summaries = [_sampleSummary(case, result) for case, result in zip(SAMPLE_CASES, results, strict=True)]
    payload = {
        "samplesDir": str(SAMPLES_DIR),
        "stubs": stubs,
        "summaries": summaries,
        "results": [_jsonSafe(result) for result in results],
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print("\n" + _markdownTable(summaries), file=sys.stderr)

    goldenResults = [
        result for case, result in zip(SAMPLE_CASES, results, strict=True) if case.kind in GOLDEN_KINDS
    ]
    extras = [summary for summary in summaries if summary["kind"] not in GOLDEN_KINDS]
    if extras:
        print(
            f"\n额外样本（仅记录，不影响判决）：{[(s['sampleId'], s['verdict']) for s in extras]}",
            file=sys.stderr,
        )
    failed = [
        check
        for result in goldenResults
        for check in result.get("checks") or []
        if check["status"] in (STATUS_FAILED, STATUS_UNVERIFIED)
    ]
    if failed:
        print(f"\n未通过/未验证检查 {len(failed)} 项：", file=sys.stderr)
        for check in failed:
            print(
                f"  - {check['id']} [{check['status']}] {check['desc']}；期望={check['expected']} 实际={check['actual']}",
                file=sys.stderr,
            )
        return EXIT_CHECK_FAILED
    return EXIT_OK


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="五真实样本作业指导书关联金标准验收（批 2b-iii-b Task 6b）")
    parser.add_argument(
        "--sidecar-url",
        default=os.environ.get("SAMPLE_ASSOCIATION_SIDECAR", DEFAULT_SIDECAR_URL),
        help="qa-parse-engine 基地址（BIFF8 /convert-xls）",
    )
    parser.add_argument("--json-out", default=None, help="把完整 JSON 结果写入该路径")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except Exception as error:  # noqa: BLE001 —— 顶层只做 exit-code 映射
        print(f"验收脚本基础设施失败：{type(error).__name__}: {error}", file=sys.stderr)
        return EXIT_INFRA_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
