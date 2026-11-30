"""引擎对决（批 2b-i Task 5 + 终审 F5）：Docling vs PaddleOCR 五维判定。

流程（一次 ``--engine docling --engine paddle`` 全跑）：

1. 清空全部 ``DOC-EVAL-*`` 语料（避免 A5 原文字层文档与栅格文档同库污染检索）；
2. 逐**臂**：把 **12 篇清洁栅格文档**解析 → B3 打标 → B2 行级化 →
   切分/embedding/Milvus → ``document_catalog``；
3. 跑 ``run_eval``（``golden-raster.json``，行 ``retrieval_eval_run.engine=<臂>``）；
4. 清掉栅格语料，换下一臂；
5. 各臂完成后按事先写死的平局规则裁决，写 ``results/duel-<UTC>.json``；
6. 默认重新播种 A5 原语料（把环境恢复成基准态，供 A5 回归）。

**三个臂**（终审 F5 增补第三臂）：

| 臂 | 解析器 | 说明 |
|---|---|---|
| ``docling`` | sidecar /parse | 候选引擎 A |
| ``paddle`` | sidecar /parse | 候选引擎 B |
| ``legacy_pytesseract`` | 现状路径（``PARSE_ENGINE_URL`` 空 ⇒ 整档 pytesseract） | **现役基线**（incumbent） |

现役基线臂存在的理由：spec 的「都不用」规则写的是「两引擎均低于**现有基线**」。
原先实现拿 ``thresholds["hitAt3"] = 0.933`` 当那个基线 —— 但那是 **A5 原文字层
语料**的基线（0.9821 × 0.95），而对决跑的是**栅格语料**（更难，按构造），
跨语料比大小不成立。加了现役臂之后，「两引擎 vs 现役基线」变成**同语料、
同 golden、同入库链路**的可比比较。

**质量口径与生产一致**：候选臂走 ``parsePdfRouted``（文字层直抽 + 无文字页
sidecar OCR），不是绕过路由直接打 sidecar；栅格文档所有页无文字层 ⇒ 每页
都走引擎，正好隔离引擎质量与路由开销。现役臂走的是**同一个** ``parsePdfRouted``
但 URL 为空 ⇒ 委托现状 ``parse_document``（生产上开关关闭时走的同一条路）。

**Paddle 耗时处理**：本机（Apple Silicon，linux/amd64 仿真 + oneDNN 关闭）
测得的 Paddle 页均耗时不代表原生 amd64。默认把 Paddle 的
``timingComparable`` 置 False：平局规则落到耗时层时**不判胜负**，交人工；
原生 amd64 复测时加 ``--paddle-timing-comparable``。Paddle 单页预算须放宽
（sidecar 以 ``PARSE_PAGE_TIMEOUT_S=180`` 启动），否则 30s/页会被 20s 预算
标 failed —— 这是宿主仿真开销，不是引擎缺陷。

**噪声挑战与 200DPI 探针**只测质量（CER/表格/耗时），**不进检索语料**：
同内容重复文档会污染 hit@3，且噪声占比不应改变用例分母。

**模块拆分**（仓库 800 行硬上限 + 高内聚低耦合）：

- 本模块：**编排**（跑臂 → 抓证据 → 裁决 → 归档）；
- ``duel_metrics``：纯判定（平局规则 ``verdict`` + 门槛裁决 ``decideDuel``）；
- ``duel_report``：证据**装配**与**渲染**（归档行、跨篇聚合、表格打印）；
- ``duel_incumbent``：现役基线臂的解析器（现状路径 + 逐页证据合成）；
- ``duel_types``：共享类型（``DuelError`` / ``DuelContext`` / ``DuelArm``）。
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

from scripts.eval.duel_incumbent import parseLegacyDocument
from scripts.eval.duel_metrics import (
    computeDocQuality,
    decideDuel,
)
from scripts.eval.duel_report import (
    DocQuality,
    aggregateQuality,
    buildArchivePayload,
    docQualityPayload,
    printTable,
    writeDuelArchive,
)
from scripts.eval.duel_types import (
    INCUMBENT_ENGINE_LABEL,
    DuelArm,
    DuelContext,
    DuelError,
    ParsedDoc,
)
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
#: sidecar 基地址。**compose 里已不映射宿主端口**（终审 F1/F3），sidecar 只在
#: compose 网络内以 service 名可达 ⇒ 默认值改成 service 名。
#: 本机直连调试时另起一个只绑回环的容器：``docker run -p 127.0.0.1:8100:8100 …``
#: 然后用 ``--sidecar-url http://127.0.0.1:8100``。
DEFAULT_SIDECAR_URL = "http://parse-engine:8100"
DEFAULT_SIDECAR_CONTAINER = "qa-parse-engine"
DEFAULT_DUEL_DPI = 150
#: Paddle 页均耗时在本机（amd64 仿真）不可比；原生 amd64 复测时改 True。
DEFAULT_PADDLE_TIMING_COMPARABLE = False
#: 栅格语料业务编号前缀（per-arm 清库用）。
RASTER_ID_PREFIX = "DOC-EVAL-RAS-"
#: sidecar 冷启动（模型加载 + warmup）最长等待；不计入任何页预算。
HEALTH_TIMEOUT_S = 30.0
HEALTH_POLL_INTERVAL_S = 2.0
#: 全部页面都解析不出文本时的可行动提示（两个最可能的原因都要说清）。
ALL_PAGES_FAILED_HINT = (
    "所有页面解析失败（可能是 sidecar 单页预算不足：仿真宿主需 "
    "PARSE_PAGE_TIMEOUT_S=180；也可能是真扫描件/图片型 PDF）"
)
#: 候选引擎标签（可参与平局裁决的两臂）。
CANDIDATE_ENGINES = ("docling", "paddle")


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
        "先 `docker compose --profile parse-engine up -d parse-engine`"
        "（compose 网络内用 http://parse-engine:8100）；"
        "本机直连调试则 `docker run --platform linux/amd64 "
        "-p 127.0.0.1:8100:8100 -e PARSE_PAGE_TIMEOUT_S=180 "
        "qa-parse-engine:latest` 并用 --sidecar-url http://127.0.0.1:8100"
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
) -> ParsedDoc:
    """候选臂解析：走 sidecar（生产逐页路由路径）。

    Returns:
        ``ParsedDoc``（统一形状，让三臂共用入库/质检/归档三层）。
    """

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
    return ParsedDoc(blocks=routed.blocks, perPage=routed.perPage, wallMs=wallMs)


async def _ingestCleanDocs(
    *,
    sessionFactory,
    golden: dict,
    corpusDir: Path,
    arm: DuelArm,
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
            parsed = await arm.parseFn(pdfPath, document["filename"])
            blocks = expandTableRows(markBoilerplate(parsed.blocks))
            sourcePdf = _EVAL_DIR / "corpus" / document["sourceFilename"]
            quality = computeDocQuality(
                parsedBlocks=parsed.blocks,
                perPage=parsed.perPage,
                sourcePdf=sourcePdf,
                documentId=document["id"],
                filename=document["filename"],
                sourceDocumentId=document["sourceDocumentId"],
                wallMs=parsed.wallMs,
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
                "duel ingest arm=%s doc=%s pages=%d failed=%d cer=%.4f wallMs=%d",
                arm.label,
                document["id"],
                quality.pageCount,
                quality.failedPages,
                (quality.editDistance / quality.goldChars) if quality.goldChars else 0.0,
                parsed.wallMs,
            )
    return tuple(qualities)


async def _qualityForDiagnostics(
    *,
    golden: dict,
    corpusDir: Path,
    arm: DuelArm,
    url: str,
    dpi: int,
) -> tuple[DocQuality, ...]:
    qualities: list[DocQuality] = []
    for diagnostic in golden.get("diagnostics", []):
        pdfPath = corpusDir / diagnostic["filename"]
        if not pdfPath.is_file():
            raise DuelError(f"缺少诊断栅格语料：{pdfPath}")
        parsed = await arm.parseFn(pdfPath, diagnostic["filename"])
        sourcePdf = _EVAL_DIR / "corpus" / diagnostic["sourceFilename"]
        qualities.append(
            computeDocQuality(
                parsedBlocks=parsed.blocks,
                perPage=parsed.perPage,
                sourcePdf=sourcePdf,
                documentId=diagnostic["id"],
                filename=diagnostic["filename"],
                sourceDocumentId=diagnostic["sourceDocumentId"],
                wallMs=parsed.wallMs,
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


async def _runOneArm(*, context: DuelContext, arm: DuelArm) -> dict:
    """跑完一个臂：清库 → 摄入栅格语料 → 诊断样本 → 检索评测 → 汇总 → 再清库。"""

    armStarted = time.monotonic()
    await _purgeByPrefix(context.factory, prefix=RASTER_ID_PREFIX, actorId="duel-purge")
    cleanQuality = await _ingestCleanDocs(
        sessionFactory=context.factory,
        golden=context.golden,
        corpusDir=context.corpusDir,
        arm=arm,
        url=context.sidecarUrl,
        dpi=context.dpi,
    )
    diagnosticQuality = await _qualityForDiagnostics(
        golden=context.golden,
        corpusDir=context.corpusDir,
        arm=arm,
        url=context.sidecarUrl,
        dpi=context.dpi,
    )
    evalResult = await runEval(
        sessionFactory=context.factory,
        goldenPath=context.goldenPath,
        thresholdsPath=DEFAULT_THRESHOLDS_PATH,
        resultsDir=context.resultsDir,
        engine=arm.label,
        allowProd=context.allowProd,
    )
    aggregate = aggregateQuality(cleanQuality)
    timingComparable = arm.timingComparable
    # 现役臂在**进程内**跑（不走 sidecar），sidecar 容器的内存对它无意义 ⇒ None。
    memory = (
        None
        if arm.label == INCUMBENT_ENGINE_LABEL
        else _captureMemory(context.sidecarContainer)
    )
    durationMs = int((time.monotonic() - armStarted) * 1000)
    result = _engineResultPayload(
        engine=arm.label,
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
        "duel arm done: %s hit@3=%.4f cer=%s msPerPage=%s failedPages=%d "
        "timingComparable=%s durationMs=%d",
        arm.label,
        evalResult.metrics.hitAt3,
        aggregate["cer"],
        aggregate["msPerPage"],
        aggregate["failedPages"],
        timingComparable,
        durationMs,
    )
    return result


async def _runAllArms(*, context: DuelContext, arms: tuple[DuelArm, ...]) -> dict[str, dict]:
    armResults: dict[str, dict] = {}
    for arm in arms:
        armResults[arm.label] = await _runOneArm(context=context, arm=arm)
    return armResults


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
    needSidecar: bool,
) -> DuelContext:
    """前置校验 + 等 sidecar 就绪 + 清空 DOC-EVAL-* ⇒ 各臂循环的共享上下文。

    ``needSidecar=False``（只跑现役基线臂）时**不**等 sidecar —— 现役臂走
    现状路径，不需要 sidecar 在场。
    """

    golden = _loadDuelGolden(goldenPath, corpusDir)
    if needSidecar:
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


def _buildArms(
    *,
    engines: tuple[str, ...],
    sidecarUrl: str,
    dpi: int,
    paddleTimingComparable: bool,
) -> tuple[DuelArm, ...]:
    """构造本次要跑的臂。

    - 候选臂（docling / paddle）：解析走 sidecar；Paddle 的耗时在 amd64 仿真
      宿主上不可比（``timingComparable`` 默认 False，原生复测时打开）。
    - 现役基线臂（``legacy_pytesseract``）：解析走现状路径（URL 为空 ⇒
      整档 pytesseract）；**耗时不可比**（不同机器/不同实现，且它不是候选），
      且它不需要 sidecar 在场。
    """

    arms: list[DuelArm] = []
    for engine in engines:
        if engine == INCUMBENT_ENGINE_LABEL:
            continue
        arms.append(
            DuelArm(
                label=engine,
                parseFn=_makeCandidateParseFn(engine=engine, url=sidecarUrl, dpi=dpi),
                timingComparable=(
                    True if engine != "paddle" else paddleTimingComparable
                ),
            )
        )
    if INCUMBENT_ENGINE_LABEL in engines:
        arms.append(
            DuelArm(
                label=INCUMBENT_ENGINE_LABEL,
                parseFn=_makeIncumbentParseFn(dpi=dpi),
                timingComparable=False,
            )
        )
    return tuple(arms)


def _makeCandidateParseFn(*, engine: str, url: str, dpi: int):
    async def parseFn(pdfPath: Path, filename: str) -> ParsedDoc:
        return await _parseOne(
            pdfPath=pdfPath,
            filename=filename,
            engine=engine,
            url=url,
            dpi=dpi,
        )

    return parseFn


def _makeIncumbentParseFn(*, dpi: int):
    async def parseFn(pdfPath: Path, filename: str) -> ParsedDoc:
        return await parseLegacyDocument(pdfPath=pdfPath, filename=filename, dpi=dpi)

    return parseFn


async def _runArmsWithRestore(
    *,
    context: DuelContext,
    arms: tuple[DuelArm, ...],
    restoreA5: bool,
) -> tuple[dict[str, dict], dict | None, str | None]:
    """跑完所有臂，并在任何结局下尽量把 A5 原语料恢复回基准态。"""

    return await _runEnginesAndRestoreA5(
        restoreA5=restoreA5,
        runEngines=lambda: _runAllArms(context=context, arms=arms),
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
    arms = _buildArms(
        engines=engines,
        sidecarUrl=sidecarUrl,
        dpi=dpi,
        paddleTimingComparable=paddleTimingComparable,
    )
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
        needSidecar=any(arm.label in CANDIDATE_ENGINES for arm in arms),
    )
    engineResults, a5Restored, a5RestoreError = await _runArmsWithRestore(
        context=context,
        arms=arms,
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
    parser = argparse.ArgumentParser(
        description="Docling vs PaddleOCR 引擎对决 + 现役基线对照（栅格化 A5 语料）"
    )
    parser.add_argument(
        "--engine",
        action="append",
        choices=("docling", "paddle", INCUMBENT_ENGINE_LABEL),
        default=None,
        help=(
            "参与对决的臂（可重复；缺省 docling + paddle + 现役基线 "
            f"{INCUMBENT_ENGINE_LABEL}）。"
            f"现役基线臂走现状路径（{INCUMBENT_ENGINE_LABEL}），"
            "与候选引擎同语料同 golden 比较"
        ),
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
    engines = tuple(args.engine or (*CANDIDATE_ENGINES, INCUMBENT_ENGINE_LABEL))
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
