"""引擎对决（批 2b-i Task 5）：Docling vs PaddleOCR 五维判定。

流程（一次 ``--engine docling --engine paddle`` 全跑）：

1. 清空全部 ``DOC-EVAL-*`` 语料（避免 A5 原文字层文档与栅格文档同库污染检索）；
2. 逐引擎：把 **12 篇清洁栅格文档**经 ``parsePdfRouted``（生产逐页路由路径）
   解析 → B3 打标 → B2 行级化 → 切分/embedding/Milvus → ``document_catalog``；
3. 跑 ``run_eval``（``golden-raster.json``，行 ``retrieval_eval_run.engine=<引擎>``）；
4. 清掉栅格语料，换下一引擎；
5. 两引擎完成后按事先写死的平局规则裁决，写 ``results/duel-<UTC>.json``；
6. 默认重新播种 A5 原语料（把环境恢复成基准态，供 A5 回归）。

**质量口径与生产一致**：解析走 ``parsePdfRouted``（文字层直抽 + 无文字页
sidecar OCR），不是绕过路由直接打 sidecar；栅格文档所有页无文字层 ⇒ 每页
都走引擎，正好隔离引擎质量与路由开销。

**Paddle 耗时处理**：本机（Apple Silicon，linux/amd64 仿真 + oneDNN 关闭）
测得的 Paddle 页均耗时不代表原生 amd64。默认把 Paddle 的
``timingComparable`` 置 False：平局规则落到耗时层时**不判胜负**，交人工；
原生 amd64 复测时加 ``--paddle-timing-comparable``。Paddle 单页预算须放宽
（sidecar 以 ``PARSE_PAGE_TIMEOUT_S=180`` 启动），否则 30s/页会被 20s 预算
标 failed —— 这是宿主仿真开销，不是引擎缺陷。

**噪声挑战与 200DPI 探针**只测质量（CER/表格/耗时），**不进检索语料**：
同内容重复文档会污染 hit@3，且噪声占比不应改变用例分母。

**模块拆分**（仓库 800 行硬上限 + 高内聚低耦合）：

- 本模块：**编排**（跑引擎 → 抓证据 → 裁决 → 归档）；
- ``duel_metrics``：纯判定（平局规则 ``verdict`` + A5 门槛裁决 ``decideDuel``）；
- ``duel_report``：证据**装配**与**渲染**（归档行、跨篇聚合、表格打印）；
- ``duel_types``：共享类型（``DuelError`` / ``DuelContext``）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import httpx

from scripts.eval.duel_metrics import (
    decideDuel,
    editDistance,
    normalizeForCer,
    scoreTableStructure,
)
from scripts.eval.duel_report import (
    DocQuality,
    aggregateQuality,
    buildArchivePayload,
    docQualityPayload,
    printTable,
    writeDuelArchive,
)
from scripts.eval.duel_types import DuelContext, DuelError
from scripts.eval.run_eval import (
    DEFAULT_CORPUS_DIR,
    DEFAULT_RESULTS_DIR,
    DEFAULT_THRESHOLDS_PATH,
    EXIT_OK,
    _ensureNotProduction,
    loadThresholds,
    purgeCorpus,
    runEval,
    seedCorpus,
)

logger = logging.getLogger(__name__)

_EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_DUEL_GOLDEN_PATH = _EVAL_DIR / "golden-raster.json"
DEFAULT_RASTER_CORPUS_DIR = _EVAL_DIR / "corpus_raster"
DEFAULT_A5_GOLDEN_PATH = _EVAL_DIR / "golden.json"
DEFAULT_SIDECAR_URL = "http://127.0.0.1:8100"
DEFAULT_SIDECAR_CONTAINER = "qa-parse-engine"
DEFAULT_DUEL_DPI = 150
#: Paddle 页均耗时在本机（amd64 仿真）不可比；原生 amd64 复测时改 True。
DEFAULT_PADDLE_TIMING_COMPARABLE = False
#: 栅格语料业务编号前缀（per-engine 清库用）。
RASTER_ID_PREFIX = "DOC-EVAL-RAS-"
#: sidecar 冷启动（模型加载 + warmup）最长等待；不计入任何页预算。
HEALTH_TIMEOUT_S = 30.0
HEALTH_POLL_INTERVAL_S = 2.0
#: 全部页面都解析不出文本时的可行动提示（两个最可能的原因都要说清）。
ALL_PAGES_FAILED_HINT = (
    "所有页面解析失败（可能是 sidecar 单页预算不足：仿真宿主需 "
    "PARSE_PAGE_TIMEOUT_S=180；也可能是真扫描件/图片型 PDF）"
)


def _settingsForEngine(engine: str, url: str, dpi: int) -> SimpleNamespace:
    """构造 parsePdfRouted 所需的 settings 子集（不改进程全局配置）。"""

    return SimpleNamespace(
        parseEngineUrl=url,
        parseEngineName=engine,
        parseMaxPages=400,
        parsePageTimeoutS=30.0,
        parseDocTimeoutS=1200.0,
        parseDpi=dpi,
    )


async def _waitForSidecar(url: str) -> dict:
    deadline = time.monotonic() + HEALTH_TIMEOUT_S
    lastError: Exception | None = None
    async with httpx.AsyncClient(base_url=url.rstrip("/"), timeout=3.0, trust_env=False) as client:
        while time.monotonic() < deadline:
            try:
                response = await client.get("/health")
            except httpx.HTTPError as e:
                lastError = e
            else:
                if response.status_code == 200:
                    payload = response.json()
                    engines = payload.get("engines")
                    if engines not in (["docling", "paddle"], ("docling", "paddle")):
                        raise DuelError(f"sidecar /health engines 异常：{payload!r}")
                    return payload
                lastError = DuelError(f"sidecar /health HTTP {response.status_code}")
            await asyncio.sleep(HEALTH_POLL_INTERVAL_S)
    raise DuelError(
        f"sidecar 在 {HEALTH_TIMEOUT_S:.0f}s 内未就绪（{url}）：{lastError}。"
        "先 `docker run --platform linux/amd64 -p 8100:8100 "
        "-e PARSE_PAGE_TIMEOUT_S=180 qa-parse-engine:latest`"
    )


def _goldPageTexts(sourcePdf: Path) -> dict[int, str]:
    import pypdf

    reader = pypdf.PdfReader(str(sourcePdf))
    return {
        index + 1: page.extract_text() or ""
        for index, page in enumerate(reader.pages)
    }


def _goldTables(sourcePdf: Path) -> list[list[list[str | None]]]:
    import pdfplumber

    tables: list[list[list[str | None]]] = []
    with pdfplumber.open(str(sourcePdf)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables() or []:
                if table:
                    tables.append(table)
    return tables


def _enginePageText(blocks: object, pageNo: int) -> str:
    return "".join(
        block.text
        for block in blocks
        if block.page_number == pageNo and block.text
    )


def _engineTables(blocks: object) -> list[dict]:
    tables: list[dict] = []
    for block in blocks:
        if getattr(block, "block_type", None) == "table" and getattr(block, "table_data", None):
            tables.append(block.table_data)
    return tables


def _computeQuality(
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
    goldTexts = _goldPageTexts(sourcePdf)
    goldChars = 0
    edits = 0
    for pageNo, goldText in goldTexts.items():
        normalizedGold = normalizeForCer(goldText)
        if not normalizedGold:
            continue
        hypothesis = normalizeForCer(_enginePageText(parsedBlocks, pageNo))
        goldChars += len(normalizedGold)
        edits += editDistance(normalizedGold, hypothesis)
    goldTables = _goldTables(sourcePdf)
    table = scoreTableStructure(goldTables, _engineTables(parsedBlocks))
    ocrPages = len([entry for entry in perPage if entry.get("sourceMethod") == "engine_ocr"])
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


def _assertNoFailedPages(perPage: list[dict], *, engine: str, filename: str) -> None:
    """重跑守卫：任一页 ``failed`` ⇒ 拒绝把该次运行计入对决。

    默认 20s 单页预算下 Paddle 在本机仿真会把页标 failed；若继续评分，CER
    把失败页当空文本，可能让裁决在重跑时悄无声息地翻转。这里 fail-fast，
    而不是把「没跑出来」当引擎质量。
    """

    failed = [
        entry.get("page")
        for entry in perPage
        if entry.get("sourceMethod") == "failed"
    ]
    if failed:
        raise DuelError(
            f"引擎 {engine} 解析 {filename} 有 {len(failed)} 页 failed（页 {failed}）；"
            "拒绝计入对决。检查 sidecar 预算（Paddle 仿真宿主需 "
            "PARSE_PAGE_TIMEOUT_S=180）或提高 PARSE_PAGE_TIMEOUT_S 后重跑"
        )


async def _parseOne(
    *,
    pdfPath: Path,
    filename: str,
    engine: str,
    url: str,
    dpi: int,
):
    from app.services.document_parser import DocumentParserError, parsePdfRouted

    content = pdfPath.read_bytes()
    started = time.monotonic()
    try:
        routed = await parsePdfRouted(
            content,
            "application/pdf",
            filename,
            settings=_settingsForEngine(engine, url, dpi),
        )
    except DocumentParserError as e:
        # 路由在「整档零块」时先于 RoutedParseResult 抛错 ⇒ _assertNoFailedPages
        # 根本跑不到。此处补可行动提示（单页预算不足 vs 真扫描件），否则运维
        # 只看到「可能为扫描件或图片型 PDF」，无法定位到仿真宿主的页预算。
        raise DuelError(
            f"引擎 {engine} 解析 {filename} {ALL_PAGES_FAILED_HINT}：{e}"
        ) from e
    wallMs = int((time.monotonic() - started) * 1000)
    if routed.fallbackUsed:
        raise DuelError(
            f"引擎 {engine} 解析 {filename} 时 sidecar 不可达并降级 pytesseract；"
            "对决要求真实引擎输出，拒绝把降级样本计入指标"
        )
    if routed.engineUsed != engine:
        raise DuelError(
            f"引擎 {engine} 解析 {filename} 后 engineUsed={routed.engineUsed!r}；"
            "路由开关未生效（检查 PARSE_ENGINE_NAME / parseEngineName）"
        )
    _assertNoFailedPages(routed.perPage, engine=engine, filename=filename)
    return routed, wallMs


async def _ingestCleanDocs(
    *,
    sessionFactory,
    golden: dict,
    corpusDir: Path,
    engine: str,
    url: str,
    dpi: int,
) -> tuple[DocQuality, ...]:
    from app.dependencies import CurrentUser
    from app.services.document_boilerplate import markBoilerplate
    from app.services.document_table_blocks import expandTableRows
    from app.services.rag_service import RagService

    actor = CurrentUser(userId="duel-seeder", roles=("admin",))
    rag = RagService()
    qualities: list[DocQuality] = []
    async with sessionFactory() as session:
        for document in golden["documents"]:
            pdfPath = corpusDir / document["filename"]
            if not pdfPath.is_file():
                raise DuelError(f"缺少栅格语料：{pdfPath}")
            routed, wallMs = await _parseOne(
                pdfPath=pdfPath,
                filename=document["filename"],
                engine=engine,
                url=url,
                dpi=dpi,
            )
            blocks = expandTableRows(markBoilerplate(routed.blocks))
            sourcePdf = _EVAL_DIR / "corpus" / document["sourceFilename"]
            quality = _computeQuality(
                parsedBlocks=routed.blocks,
                perPage=routed.perPage,
                sourcePdf=sourcePdf,
                documentId=document["id"],
                filename=document["filename"],
                sourceDocumentId=document["sourceDocumentId"],
                wallMs=wallMs,
                diagnostic=False,
                variant=None,
            )
            qualities.append(quality)
            await rag.ingestDocument(
                session,
                content=pdfPath.read_bytes(),
                filename=document["filename"],
                mime_type="application/pdf",
                document_id=document["id"],
                document_name=document.get("title") or document["filename"],
                document_type="OTHER",
                version="v1.0",
                owner="",
                effective_date=None,
                security_level=document.get("securityLevel", "L1"),
                actor=actor,
                parsed_blocks=blocks,
            )
            await session.commit()
            logger.info(
                "duel ingest engine=%s doc=%s pages=%d failed=%d cer=%.4f wallMs=%d",
                engine,
                document["id"],
                quality.pageCount,
                quality.failedPages,
                (quality.editDistance / quality.goldChars) if quality.goldChars else 0.0,
                wallMs,
            )
    return tuple(qualities)


async def _qualityForDiagnostics(
    *,
    golden: dict,
    corpusDir: Path,
    engine: str,
    url: str,
    dpi: int,
) -> tuple[DocQuality, ...]:
    qualities: list[DocQuality] = []
    for diagnostic in golden.get("diagnostics", []):
        pdfPath = corpusDir / diagnostic["filename"]
        if not pdfPath.is_file():
            raise DuelError(f"缺少诊断栅格语料：{pdfPath}")
        routed, wallMs = await _parseOne(
            pdfPath=pdfPath,
            filename=diagnostic["filename"],
            engine=engine,
            url=url,
            dpi=dpi,
        )
        sourcePdf = _EVAL_DIR / "corpus" / diagnostic["sourceFilename"]
        qualities.append(
            _computeQuality(
                parsedBlocks=routed.blocks,
                perPage=routed.perPage,
                sourcePdf=sourcePdf,
                documentId=diagnostic["id"],
                filename=diagnostic["filename"],
                sourceDocumentId=diagnostic["sourceDocumentId"],
                wallMs=wallMs,
                diagnostic=True,
                variant=diagnostic.get("variant"),
            )
        )
    return tuple(qualities)


async def _purgeByPrefix(sessionFactory, *, prefix: str, actorId: str) -> int:
    from sqlalchemy import select

    from app.dependencies import CurrentUser
    from app.domain.models import DocumentCatalog
    from app.services.document_service import DocumentService

    actor = CurrentUser(userId=actorId, roles=("admin",))
    service = DocumentService()
    deleted = 0
    async with sessionFactory() as session:
        rows = await session.execute(
            select(DocumentCatalog.id).where(DocumentCatalog.document_id.like(f"{prefix}%"))
        )
        for catalogId in list(rows.scalars().all()):
            await service.deleteDocument(session, catalogId, actor)
            deleted += 1
    return deleted


def _captureMemory(container: str) -> str | None:
    if shutil.which("docker") is None:
        return None
    completed = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", container],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def _engineResultPayload(
    *,
    engine: str,
    evalResult,
    aggregate: dict,
    cleanQuality: tuple[DocQuality, ...],
    diagnosticQuality: tuple[DocQuality, ...],
    timingComparable: bool,
    memory: str | None,
    durationMs: int,
) -> dict:
    """单引擎结果行（归档契约，勿随意改名）。"""

    return {
        "engine": engine,
        "metrics": dict(evalResult.metrics.__dict__),
        "metricsPassed": evalResult.passed,
        "cer": aggregate["cer"],
        "table": aggregate["table"],
        "msPerPage": aggregate["msPerPage"],
        "wallMsPerPage": aggregate["wallMsPerPage"],
        "failedPages": aggregate["failedPages"],
        "timingComparable": timingComparable,
        "memory": memory,
        "durationMs": durationMs,
        "clean": [docQualityPayload(quality) for quality in cleanQuality],
        "diagnostics": [docQualityPayload(quality) for quality in diagnosticQuality],
    }


async def _runOneEngine(*, context: DuelContext, engine: str) -> dict:
    """跑完一个引擎：清库 → 摄入栅格语料 → 诊断样本 → 检索评测 → 汇总 → 再清库。"""

    engineStarted = time.monotonic()
    await _purgeByPrefix(context.factory, prefix=RASTER_ID_PREFIX, actorId="duel-purge")
    cleanQuality = await _ingestCleanDocs(
        sessionFactory=context.factory,
        golden=context.golden,
        corpusDir=context.corpusDir,
        engine=engine,
        url=context.sidecarUrl,
        dpi=context.dpi,
    )
    diagnosticQuality = await _qualityForDiagnostics(
        golden=context.golden,
        corpusDir=context.corpusDir,
        engine=engine,
        url=context.sidecarUrl,
        dpi=context.dpi,
    )
    evalResult = await runEval(
        sessionFactory=context.factory,
        goldenPath=context.goldenPath,
        thresholdsPath=DEFAULT_THRESHOLDS_PATH,
        resultsDir=context.resultsDir,
        engine=engine,
        allowProd=context.allowProd,
    )
    aggregate = aggregateQuality(cleanQuality)
    timingComparable = True if engine != "paddle" else context.paddleTimingComparable
    memory = _captureMemory(context.sidecarContainer)
    durationMs = int((time.monotonic() - engineStarted) * 1000)
    result = _engineResultPayload(
        engine=engine,
        evalResult=evalResult,
        aggregate=aggregate,
        cleanQuality=cleanQuality,
        diagnosticQuality=diagnosticQuality,
        timingComparable=timingComparable,
        memory=memory,
        durationMs=durationMs,
    )
    await _purgeByPrefix(context.factory, prefix=RASTER_ID_PREFIX, actorId="duel-purge")
    logger.info(
        "duel engine done: %s hit@3=%.4f cer=%s msPerPage=%s failedPages=%d "
        "timingComparable=%s durationMs=%d",
        engine,
        evalResult.metrics.hitAt3,
        aggregate["cer"],
        aggregate["msPerPage"],
        aggregate["failedPages"],
        timingComparable,
        durationMs,
    )
    return result


async def _runAllEngines(*, context: DuelContext, engines: tuple[str, ...]) -> dict[str, dict]:
    engineResults: dict[str, dict] = {}
    for engine in engines:
        engineResults[engine] = await _runOneEngine(context=context, engine=engine)
    return engineResults


async def _runEnginesAndRestoreA5(
    *,
    restoreA5: bool,
    runEngines,
    restoreA5Corpus,
) -> tuple[dict[str, dict], dict | None, str | None]:
    """引擎循环外包 ``finally``：无论中途哪个引擎/评测失败，都尽量恢复 A5 语料。

    ``restoreA5Corpus`` 失败只记日志、不覆盖引擎异常（异常继续向上抛）。
    返回 ``(engineResults, a5Restored, a5RestoreError)``。
    """

    engineResults: dict[str, dict] = {}
    a5Restored: dict | None = None
    a5RestoreError: str | None = None
    try:
        engineResults = await runEngines()
    finally:
        if restoreA5:
            try:
                a5Restored = await restoreA5Corpus()
            except Exception as e:  # noqa: BLE001 —— 恢复失败不得掩盖引擎异常
                logger.exception("A5 原语料恢复失败（对决结果可能未落档）")
                a5RestoreError = f"{type(e).__name__}: {e}"
    return engineResults, a5Restored, a5RestoreError


def _loadDuelGolden(goldenPath: Path, corpusDir: Path) -> dict:
    """读 golden-raster 并校验栅格语料文件齐全（缺一即中止）。"""

    if not goldenPath.is_file():
        raise DuelError(f"缺少 golden-raster：{goldenPath}（先跑 build_corpus --rasterize）")
    golden = json.loads(goldenPath.read_text(encoding="utf-8"))
    missing = [
        document["filename"]
        for document in golden.get("documents", [])
        if not (corpusDir / document["filename"]).is_file()
    ]
    if missing:
        raise DuelError(f"缺少栅格语料文件 {len(missing)} 个：{missing[:3]}...")
    return golden


async def _prepareContext(
    *,
    factory,
    goldenPath: Path,
    corpusDir: Path,
    sidecarUrl: str,
    dpi: int,
    resultsDir: Path,
    paddleTimingComparable: bool,
    sidecarContainer: str,
    allowProd: bool,
) -> DuelContext:
    """前置校验 + 等 sidecar 就绪 + 清空 DOC-EVAL-* ⇒ 引擎循环的共享上下文。"""

    golden = _loadDuelGolden(goldenPath, corpusDir)
    await _waitForSidecar(sidecarUrl)

    # 清空全部 DOC-EVAL-*：A5 原文字层文档若留在 Milvus，会让问题命中干净版
    # 而不是栅格版，两引擎都会被"抬分"且掩盖差异。恢复放在 finally（见下）。
    purged = await purgeCorpus(sessionFactory=factory, allowProd=allowProd)
    logger.info("duel purge: 删除 A5/旧栅格文档 %d 篇", purged)
    return DuelContext(
        factory=factory,
        golden=golden,
        goldenPath=goldenPath,
        corpusDir=corpusDir,
        sidecarUrl=sidecarUrl,
        dpi=dpi,
        resultsDir=resultsDir,
        paddleTimingComparable=paddleTimingComparable,
        sidecarContainer=sidecarContainer,
        allowProd=allowProd,
    )


async def _runEnginesWithRestore(
    *,
    context: DuelContext,
    engines: tuple[str, ...],
    restoreA5: bool,
) -> tuple[dict[str, dict], dict | None, str | None]:
    """跑完所有引擎，并在任何结局下尽量把 A5 原语料恢复回基准态。"""

    return await _runEnginesAndRestoreA5(
        restoreA5=restoreA5,
        runEngines=lambda: _runAllEngines(context=context, engines=engines),
        restoreA5Corpus=lambda: seedCorpus(
            sessionFactory=context.factory,
            goldenPath=DEFAULT_A5_GOLDEN_PATH,
            corpusDir=DEFAULT_CORPUS_DIR,
            allowProd=context.allowProd,
        ),
    )


async def runDuel(
    *,
    engines: tuple[str, ...],
    sidecarUrl: str,
    dpi: int,
    goldenPath: Path,
    corpusDir: Path,
    resultsDir: Path,
    restoreA5: bool,
    paddleTimingComparable: bool,
    sidecarContainer: str,
    sessionFactory=None,
    allowProd: bool = False,
) -> dict:
    from app.infrastructure.database import getSessionFactory

    _ensureNotProduction(allowProd)
    factory = sessionFactory or getSessionFactory()
    thresholds = loadThresholds(DEFAULT_THRESHOLDS_PATH)
    started = time.monotonic()
    context = await _prepareContext(
        factory=factory,
        goldenPath=goldenPath,
        corpusDir=corpusDir,
        sidecarUrl=sidecarUrl,
        dpi=dpi,
        resultsDir=resultsDir,
        paddleTimingComparable=paddleTimingComparable,
        sidecarContainer=sidecarContainer,
        allowProd=allowProd,
    )
    engineResults, a5Restored, a5RestoreError = await _runEnginesWithRestore(
        context=context,
        engines=engines,
        restoreA5=restoreA5,
    )
    duelVerdict = decideDuel(engineResults, thresholds)
    archive = writeDuelArchive(
        resultsDir=resultsDir,
        payload=buildArchivePayload(
            durationMs=int((time.monotonic() - started) * 1000),
            sidecarUrl=sidecarUrl,
            rasterDpi=dpi,
            thresholds=thresholds,
            engineResults=engineResults,
            verdict=duelVerdict,
            a5Restored=a5Restored,
            a5RestoreError=a5RestoreError,
        ),
    )
    logger.info("duel archive: %s", archive)
    return {
        "engineResults": engineResults,
        "verdict": duelVerdict,
        "archive": str(archive),
        "a5Restored": a5Restored,
        "a5RestoreError": a5RestoreError,
    }


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Docling vs PaddleOCR 引擎对决（栅格化 A5 语料）")
    parser.add_argument(
        "--engine",
        action="append",
        choices=("docling", "paddle"),
        default=None,
        help="候选引擎（可重复；缺省两引擎都跑）",
    )
    parser.add_argument("--sidecar-url", default=DEFAULT_SIDECAR_URL)
    parser.add_argument("--sidecar-container", default=DEFAULT_SIDECAR_CONTAINER)
    parser.add_argument("--dpi", type=int, default=DEFAULT_DUEL_DPI)
    parser.add_argument("--golden", default=str(DEFAULT_DUEL_GOLDEN_PATH))
    parser.add_argument("--corpus-dir", default=str(DEFAULT_RASTER_CORPUS_DIR))
    parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument(
        "--restore-a5",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="对决后重新播种 A5 原语料（默认是；会清空全部 DOC-EVAL-*）",
    )
    parser.add_argument(
        "--paddle-timing-comparable",
        action="store_true",
        default=DEFAULT_PADDLE_TIMING_COMPARABLE,
        help="原生 amd64 复测时启用：允许 Paddle 耗时参与平局裁决",
    )
    parser.add_argument("--allow-prod", action="store_true")
    return parser


async def runMain(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    engines = tuple(args.engine or ("docling", "paddle"))
    if len(set(engines)) != len(engines):
        raise DuelError(f"引擎重复：{engines}")
    try:
        payload = await runDuel(
            engines=engines,
            sidecarUrl=args.sidecar_url,
            dpi=args.dpi,
            goldenPath=Path(args.golden),
            corpusDir=Path(args.corpus_dir),
            resultsDir=Path(args.results_dir),
            restoreA5=args.restore_a5,
            paddleTimingComparable=args.paddle_timing_comparable,
            sidecarContainer=args.sidecar_container,
            allowProd=args.allow_prod,
        )
    except DuelError as e:
        logger.error("对决失败：%s", e)
        return 3
    except Exception:  # noqa: BLE001 —— CLI 兜底：任何未预期异常都归为基础设施失败
        logger.exception("对决未预期失败")
        return 3
    printTable(payload)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(runMain(argv))


if __name__ == "__main__":  # pragma: no cover —— 脚本入口
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    raise SystemExit(main())
