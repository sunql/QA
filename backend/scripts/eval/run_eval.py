"""A5 检索评估主脚本（seed-corpus / run / compare / write-baseline）。

一次 ``--run`` 做六件事：

1. 生产环境拒绝（``APP_ENV=production`` 且未 ``--allow-prod``）；
2. 核对 golden 集引用的语料文档都在 ``document_catalog``（缺 ⇒ MissingCorpusError）；
3. 逐用例调用 ``searchFn``（缺省走 embedding + Milvus，保留 ``page_number``）；
   单次异常重试 1 次，仍失败 ⇒ EvalInfraError；
4. ``computeMetrics`` 五项指标 + 读取门槛（缺键回落 DEFAULT_THRESHOLDS）；
5. 存档 ``results/run-<UTC>.json``（**先写盘、后落库**：写盘失败 ⇒ 退出 3
   且没有耐久行，不产生「有行无档」的半份结果）。基线存档由人工 ``git add``
   提交到仓内（``results/`` 不忽略），供 ``--compare A B`` 在 CI 中比较历史运行；
6. 写一行 ``RetrievalEvalRun``（快照 + 门槛判定 + 失败明细）。

退出码：0 通过 / 1 门槛未过 / 2 语料缺失 / 3 基础设施失败 / 4 生产拒绝。

``--seed-corpus`` 直接复用 ``RagService.ingestDocument``（脚本内无需 HTTP 与
登录），显式传 ``document_id=DOC-EVAL-###`` 保证业务编号与 golden 一致；
已存在的编号跳过（幂等）。

``--purge-corpus`` 删除所有 ``DOC-EVAL-*`` 语料（DB 行 + 关联 + Milvus 向量），
供语料重新生成后刷新既有库/向量库——否则 seed 按编号跳过会继续评旧内容。
MinIO 源对象**保留**（内容寻址全局共享，仓库红线）；生产环境同样需 --allow-prod。

``--compare A B`` 只读两份归档 JSON，``compareMetrics`` 的 delta = b - a。
``--write-baseline`` 先跑一次，再按 ``metrics × 0.95`` 回填 thresholds.json
（``None`` 指标不写：无样本 ≠ 0 分）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import subprocess
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import RetrievalEvalRun
from app.domain.models import DocumentCatalog
from app.infrastructure.database import getSessionFactory
from scripts.eval.metrics import (
    METRIC_KEYS,
    EvalMetrics,
    compareMetrics,
    computeMetrics,
)

logger = logging.getLogger(__name__)

#: 退出码契约（与 brief 一致）
EXIT_OK = 0
EXIT_THRESHOLD = 1
EXIT_MISSING_CORPUS = 2
EXIT_INFRA = 3
EXIT_PROD_REFUSED = 4

#: thresholds.json 缺键时的回退值；首跑后由 --write-baseline 回填
DEFAULT_THRESHOLDS: dict[str, float] = {
    "hitAt3": 0.6,
    "hitAt5": 0.7,
    "mrr": 0.4,
    "pageHitRate": 0.5,
    "negativeRejectRate": 0.5,
}

BASELINE_SCALE = 0.95
DEFAULT_TOP_K = 10
EVAL_BUSINESS_ID_PREFIX = "DOC-EVAL-"
EVAL_SEED_ACTOR_ID = "eval-seeder"
EVAL_PURGE_ACTOR_ID = "eval-purger"
GIT_TIMEOUT_SECONDS = 10

#: 归档 provenance：向量底座开关缺省值（SSOT = ``app.config.Settings.documentVectorCollection``，
#: alias ``DOCUMENT_VECTOR_COLLECTION``）。归档只做如实记录（不是行为开关）。
DEFAULT_VECTOR_COLLECTION = "v1"

_EVAL_DIR = Path(__file__).resolve().parent
_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_GOLDEN_PATH = _EVAL_DIR / "golden.json"
DEFAULT_THRESHOLDS_PATH = _EVAL_DIR / "thresholds.json"
DEFAULT_CORPUS_DIR = _EVAL_DIR / "corpus"
DEFAULT_RESULTS_DIR = _EVAL_DIR / "results"

_MIME_BY_SUFFIX = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    ),
}

#: searchFn 注入点：与 RagService.searchDocuments 同形（question + 关键字参数）
SearchFn = Callable[..., Awaitable[list[dict]]]


class EvalError(RuntimeError):
    """评测流程中的可预期失败（CLI 按子类映射退出码）。"""


class ProdRefusedError(EvalError):
    """生产环境拒绝执行（未显式 --allow-prod）。"""


class MissingCorpusError(EvalError):
    """golden 集引用的语料文档在 document_catalog 中不存在。"""

    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        super().__init__(f"缺少语料文档 {len(missing)} 篇: {', '.join(missing)}")


class EvalInfraError(EvalError):
    """检索 / DB / 外部依赖故障。"""


@dataclass(frozen=True)
class EvalRunResult:
    """一次评测的结果快照（frozen：调用方不可改）。"""

    metrics: EvalMetrics
    passed: bool
    failures: dict | None
    caseCount: int
    corpusDocCount: int
    durationMs: int


def _productionActive() -> bool:
    """先看进程环境变量（测试 monkeypatch 生效），再回落应用配置。"""
    appEnv = os.environ.get("APP_ENV")
    if appEnv is None:
        from app.config import getSettings

        appEnv = getSettings().appEnv
    return appEnv.strip().lower() == "production"


def _ensureNotProduction(allowProd: bool) -> None:
    if _productionActive() and not allowProd:
        raise ProdRefusedError(
            "检测到生产环境（APP_ENV=production）：拒绝执行检索评估。"
            "确需执行请显式传 --allow-prod。"
        )


def _loadJson(path: Path | str) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise EvalInfraError(f"读取 JSON 失败: {path}: {e}") from e


def loadThresholds(path: Path | str) -> dict[str, float]:
    """读 thresholds.json；缺失/缺键按 DEFAULT_THRESHOLDS 回退并 warn。"""
    target = Path(path)
    if not target.is_file():
        logger.warning("thresholds 文件不存在（%s），全部使用默认门槛", target)
        return dict(DEFAULT_THRESHOLDS)
    raw = _loadJson(target)
    thresholds: dict[str, float] = {}
    for key in METRIC_KEYS:
        if key in raw:
            thresholds[key] = float(raw[key])
        else:
            logger.warning("thresholds 缺少 %s，回落默认值 %s", key, DEFAULT_THRESHOLDS[key])
            thresholds[key] = DEFAULT_THRESHOLDS[key]
    return thresholds


async def _existingEvalDocumentIds(session: AsyncSession) -> set[str]:
    rows = await session.execute(
        select(DocumentCatalog.document_id).where(
            DocumentCatalog.document_id.like(f"{EVAL_BUSINESS_ID_PREFIX}%")
        )
    )
    return set(rows.scalars().all())


async def resolveCorpus(session: AsyncSession, golden: dict) -> dict[str, int]:
    """业务编号 → document_catalog 内部 id；golden 引用的文档缺失即抛错。"""
    rows = await session.execute(
        select(DocumentCatalog.document_id, DocumentCatalog.id).where(
            DocumentCatalog.document_id.like(f"{EVAL_BUSINESS_ID_PREFIX}%")
        )
    )
    catalog = {document_id: catalogId for document_id, catalogId in rows.all()}
    required = [doc["id"] for doc in golden.get("documents", [])]
    missing = sorted(docId for docId in required if docId not in catalog)
    if missing:
        raise MissingCorpusError(missing)
    return {docId: catalog[docId] for docId in required}


def _mimeFor(path: Path) -> str:
    mime = _MIME_BY_SUFFIX.get(path.suffix.lower())
    if mime is None:
        raise EvalInfraError(f"不支持的语料后缀: {path}")
    return mime


def _pageNumberOrNone(value: Any) -> int | None:
    """Milvus 无页码时用 -1 哨兵（标量字段不支持 NULL），评测侧统一成 None。"""
    if value is None:
        return None
    page = int(value)
    return page if page > 0 else None


def _corpusScope(corpusMap: dict[str, int]) -> list[str]:
    """语料口径：从 golden 语料映射取出参与评估的 document_id 集合。

    ``corpusMap`` 是 ``resolveCorpus`` 的产物（业务编号 → catalog id）。
    限定发生在 **Milvus 侧**（检索范围），不是命中后过滤——命中后过滤会让
    非语料文档先占满 top-K 窗口，语料文档被挤出窗口 ⇒ 指标依旧随环境漂移。

    返回**业务编号**（``DOC-EVAL-*``）——正是 Milvus ``document_id`` 字段的值
    （catalog id 是 DB 主键，两者不同）。
    """
    return sorted(corpusMap.keys())


async def _defaultSearch(
    query_text: str,
    *,
    top_k: int,
    security_level: str | None,
    session: AsyncSession | None,
    document_ids: list[str] | None = None,
) -> list[dict]:
    """缺省检索：直接调用产品方法 ``RagService.searchDocuments``。

    评测必须与生产走同一条检索路径（embedding / 重排 / 密级过滤的后续变更
    都要被基准测到），因此不另建一条 Milvus 直连实现。服务层现已透传
    ``page_number``；这里只把 Milvus 的 ``-1`` 哨兵归一化为 None。

    ``document_ids``：**语料口径**限定（仅 ``--corpus-only`` 时传，见
    ``_corpusScope``）。限定发生在 **Milvus 侧**（检索范围），不是命中后过滤
    ——命中后过滤会让非语料文档先占满 top-K 窗口，语料文档被挤出窗口 ⇒
    指标依旧随环境漂移。
    """
    from app.services.rag_service import RagService

    hits = await RagService().searchDocuments(
        query_text,
        security_level=security_level,
        user=None,
        top_k=top_k,
        session=session,
        document_ids=document_ids,
    )
    return [
        {
            "document_id": hit.get("document_id"),
            "score": hit.get("score"),
            "page_number": _pageNumberOrNone(hit.get("page_number")),
        }
        for hit in hits
    ]


async def _searchWithRetry(
    searchFn: SearchFn,
    *,
    query: str,
    topK: int,
    securityLevel: str | None,
    session: AsyncSession,
    documentIds: list[str] | None = None,
) -> list[dict]:
    """单次异常重试 1 次；仍失败 ⇒ EvalInfraError（退出码 3）。"""
    lastError: Exception | None = None
    for attempt in (1, 2):
        try:
            hits = await searchFn(
                query,
                top_k=topK,
                security_level=securityLevel,
                session=session,
                document_ids=documentIds,
            )
        except Exception as e:  # noqa: BLE001 —— 两类失败都要先重试一次再定性
            lastError = e
            logger.warning("检索失败（第 %d 次）query=%r: %s", attempt, query, e)
            continue
        if not isinstance(hits, list):
            raise EvalInfraError(f"searchFn 返回类型异常（{type(hits).__name__}），query={query!r}")
        return hits
    raise EvalInfraError(f"检索连续 2 次失败，query={query!r}: {lastError}") from lastError


def _bestRank(hits: list[dict], expectedDocuments: list[str]) -> int | None:
    expected = set(expectedDocuments)
    for rank, hit in enumerate(hits, start=1):
        if hit.get("document_id") in expected:
            return rank
    return None


def _caseFailures(cases: list[dict], results: dict[str, list[dict]], rejectScore: float) -> list[dict]:
    """失败用例明细：正例未命中 + 负例未拒绝（供 failures.cases 展示）。"""
    failures: list[dict] = []
    for case in cases:
        hits = results.get(case["id"], [])
        if case.get("negative", False):
            topScore = hits[0].get("score") if hits else None
            if topScore is not None and topScore >= rejectScore:
                failures.append(
                    {
                        "id": case["id"],
                        "type": case.get("type"),
                        "question": case.get("question"),
                        "negative": True,
                        "topScore": topScore,
                        "topDocumentId": hits[0].get("document_id"),
                    }
                )
            continue
        if _bestRank(hits, case.get("expectedDocuments") or []) is None:
            failures.append(
                {
                    "id": case["id"],
                    "type": case.get("type"),
                    "question": case.get("question"),
                    "negative": False,
                    "expectedDocuments": case.get("expectedDocuments") or [],
                    "returnedDocuments": [hit.get("document_id") for hit in hits],
                }
            )
    return failures


def _failedMetrics(metrics: EvalMetrics, thresholds: dict[str, float]) -> dict[str, dict]:
    """value < threshold 的指标；value 为 None（无样本）不参与判定。"""
    failed: dict[str, dict] = {}
    for key in METRIC_KEYS:
        value = getattr(metrics, key)
        threshold = thresholds[key]
        if value is not None and value < threshold:
            failed[key] = {"value": value, "threshold": threshold}
    return failed


def _gitSha() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def _gitDirty() -> bool:
    """工作树是否不干净（终审 I-1 provenance）。

    ``gitSha`` 只记录 HEAD，**不含**未提交改动——脏树上跑出的归档拿 gitSha
    复现会得到不同结果（230907Z/230918Z 档的实际教训：gitSha=95b86941 但
    功能代码尚未提交）。``git status --porcelain`` 非空即 True；与 ``_gitSha``
    同时点取样（均在写归档前），故本次运行自身要写的归档文件不构成脏。
    """
    try:
        completed = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return True  # 取证失败按脏处理（fail-closed：宁可多标注不可漏标）
    if completed.returncode != 0:
        return True
    return bool(completed.stdout.strip())


def _vectorCollection() -> str:
    """当前向量底座开关现值（终审 I-1 provenance：v1/v2 归档不可比，必须入档）。"""
    return os.environ.get("DOCUMENT_VECTOR_COLLECTION") or DEFAULT_VECTOR_COLLECTION


def _writeArchive(
    resultsDir: Path | str,
    *,
    result: EvalRunResult,
    goldenVersion: int,
    gitSha: str | None,
    thresholds: dict[str, float],
    engine: str | None = None,
    corpusOnly: bool = False,
    gitDirty: bool = False,
    vectorCollection: str | None = None,
) -> Path:
    targetDir = Path(resultsDir)
    try:
        targetDir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        suffix = f"-{engine}" if engine else ""
        target = targetDir / f"run-{stamp}{suffix}.json"
        payload = {
            "runAt": datetime.now(UTC).isoformat(),
            "goldenVersion": goldenVersion,
            "gitSha": gitSha,
            # 终审 I-1：gitSha 不含未提交改动——脏树归档必须自曝，否则拿 sha
            # 复现会对不上（230907Z/230918Z 的实际教训）。
            "gitDirty": gitDirty,
            "engine": engine,
            # 终审 I-1：v1/v2 归档不可比——向量底座现值必须入档。
            "vectorCollection": vectorCollection,
            # 语料口径标记（可审计）：True = 检索限定在 golden 语料集合内；
            # False = 全集合口径（共享环境里的非语料文档会参与 top-K 竞争）。
            # 跨环境对差**必须**先比这一项——口径不同的两次 run 不可直接比较。
            "corpusOnly": corpusOnly,
            "caseCount": result.caseCount,
            "corpusDocCount": result.corpusDocCount,
            "durationMs": result.durationMs,
            "metrics": asdict(result.metrics),
            "thresholds": thresholds,
            "passed": result.passed,
            "failures": result.failures,
        }
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        raise EvalInfraError(f"写归档失败: {targetDir}: {e}") from e
    return target


async def runEval(
    *,
    searchFn: SearchFn | None = None,
    sessionFactory: Any = None,
    goldenPath: Path | str = DEFAULT_GOLDEN_PATH,
    thresholdsPath: Path | str = DEFAULT_THRESHOLDS_PATH,
    topK: int = DEFAULT_TOP_K,
    rejectScore: float = 0.5,
    securityLevel: str | None = None,
    allowProd: bool = False,
    resultsDir: Path | str | None = None,
    engine: str | None = None,
    corpusOnly: bool = False,
) -> EvalRunResult:
    """跑一次评测：核对语料 → 检索 → 指标 → 门槛 → 落表 → 存档。

    ``searchFn`` 缺省走真实 embedding + Milvus；测试注入桩即可离线运行。
    ``resultsDir`` 仅供测试改归档位置（缺省 ``scripts/eval/results``）。

    ``corpusOnly``：**语料口径**开关（默认关，保持既有门槛语义与退出码语义
    不变）。开启后检索被限定在 golden 声明的语料文档集合内（Milvus 侧
    过滤）⇒ 共享集合里的非语料文档不抢占 top-K 窗口 ⇒ 指标跨环境可比。
    口径的取舍与实测见 ``Harness/wiki/document-pipeline.md`` 的
    「A5 切换验证（v2 态，Task 7）」节。
    """
    started = time.monotonic()
    _ensureNotProduction(allowProd)

    golden = _loadJson(goldenPath)
    goldenVersion = golden.get("version")
    if not isinstance(goldenVersion, int):
        raise EvalInfraError(f"golden 缺少整数 version: {goldenPath}")
    cases: list[dict] = golden.get("cases", [])
    thresholds = loadThresholds(thresholdsPath)

    search = searchFn or _defaultSearch
    factory = sessionFactory or getSessionFactory()
    async with factory() as session:
        corpusMap = await resolveCorpus(session, golden)
        corpusDocumentIds = _corpusScope(corpusMap) if corpusOnly else None

        results: dict[str, list[dict]] = {}
        for case in cases:
            # 默认 = 管理员/全密级口径（不过滤）：基准要衡量检索质量本身，
            # 而不是「提问人恰好能看多少篇」。--security-level 显式给定时才过滤。
            # golden 用例自带的 securityLevel 保留作元数据，默认不参与检索。
            hits = await _searchWithRetry(
                search,
                query=case["question"],
                topK=topK,
                securityLevel=securityLevel,
                session=session,
                documentIds=corpusDocumentIds,
            )
            results[case["id"]] = [
                {
                    "document_id": hit.get("document_id"),
                    "score": hit.get("score"),
                    "page_number": hit.get("page_number"),
                }
                for hit in hits
            ]

        metrics = computeMetrics(cases, results, rejectScore=rejectScore)
        failedMetrics = _failedMetrics(metrics, thresholds)
        passed = not failedMetrics
        failures = (
            None
            if passed
            else {
                "metrics": failedMetrics,
                "cases": _caseFailures(cases, results, rejectScore),
            }
        )
        durationMs = int((time.monotonic() - started) * 1000)
        result = EvalRunResult(
            metrics=metrics,
            passed=passed,
            failures=failures,
            caseCount=len(cases),
            corpusDocCount=len(corpusMap),
            durationMs=durationMs,
        )

        gitSha = _gitSha()
        gitDirty = _gitDirty()
        # 先写归档、后 commit：写盘失败 ⇒ 退出 3 且**没有耐久行**（不产生
        # 「有行无档」的半份结果）。反之 commit 失败只会留下一个孤立归档文件，
        # 可人工删除，不会污染评估历史。
        archive = _writeArchive(
            resultsDir or DEFAULT_RESULTS_DIR,
            result=result,
            goldenVersion=goldenVersion,
            gitSha=gitSha,
            thresholds=thresholds,
            engine=engine,
            corpusOnly=corpusOnly,
            gitDirty=gitDirty,
            vectorCollection=_vectorCollection(),
        )
        session.add(
            RetrievalEvalRun(
                run_at=datetime.now(UTC),
                golden_version=goldenVersion,
                git_sha=gitSha,
                case_count=result.caseCount,
                corpus_doc_count=result.corpusDocCount,
                metrics=asdict(metrics),
                passed=passed,
                failures=failures,
                duration_ms=durationMs,
                engine=engine,
            )
        )
        await session.commit()

    logger.info(
        "评测完成: passed=%s cases=%d corpus=%d durationMs=%d archive=%s",
        passed,
        result.caseCount,
        result.corpusDocCount,
        durationMs,
        archive,
    )
    return result


async def seedCorpus(
    *,
    sessionFactory: Any = None,
    goldenPath: Path | str = DEFAULT_GOLDEN_PATH,
    corpusDir: Path | str = DEFAULT_CORPUS_DIR,
    allowProd: bool = False,
) -> dict[str, int]:
    """把 corpus/ 逐文件经 RagService.ingestDocument 入库（按业务编号幂等）。

    ``document_id`` 显式取 golden 的业务编号：ingestDocument 只在未传时
    自动生成 ``DOC-<uuid>``，传了就原样使用 ⇒ catalog 编号与 golden 一致。
    """
    _ensureNotProduction(allowProd)
    golden = _loadJson(goldenPath)
    directory = Path(corpusDir)
    if not directory.is_dir():
        raise MissingCorpusError([str(directory)])

    from app.dependencies import CurrentUser
    from app.services.rag_service import RagService

    actor = CurrentUser(userId=EVAL_SEED_ACTOR_ID, roles=("admin",))
    rag = RagService()
    seeded = 0
    skipped = 0
    factory = sessionFactory or getSessionFactory()
    async with factory() as session:
        existing = await _existingEvalDocumentIds(session)
        for doc in golden.get("documents", []):
            documentId = doc["id"]
            if documentId in existing:
                skipped += 1
                continue
            path = directory / doc["filename"]
            if not path.is_file():
                raise MissingCorpusError([str(path)])
            await rag.ingestDocument(
                session,
                content=path.read_bytes(),
                filename=doc["filename"],
                mime_type=_mimeFor(path),
                document_id=documentId,
                document_name=doc.get("title") or doc["filename"],
                document_type="OTHER",
                version="v1.0",
                owner="",
                effective_date=None,
                security_level=doc.get("securityLevel", "L1"),
                actor=actor,
            )
            # 逐篇提交：中途失败时已入库的文档保留，重跑按编号跳过
            await session.commit()
            seeded += 1
    summary = {"seeded": seeded, "skipped": skipped}
    logger.info("语料播种完成: %s", summary)
    return summary


async def purgeCorpus(
    *,
    sessionFactory: Any = None,
    allowProd: bool = False,
) -> int:
    """删除所有 ``DOC-EVAL-*`` 语料：DB 行 + 关联 + Milvus 向量。

    复用 ``DocumentService.deleteDocument``（强于重写删除顺序）：它按
    「清发布指针 → job 行 → block 行 → run 行 → version 行 → catalog」的既有
    契约级联删除，删除前先清理 Milvus chunk，并在同一事务内 commit。

    ⚠️ MinIO 源对象**不删**：内容寻址全局共享，可能被其他文档引用（仓库红线）。
    返回删除的文档数；无匹配项时返回 0（幂等）。
    """
    _ensureNotProduction(allowProd)

    from app.dependencies import CurrentUser
    from app.services.document_service import DocumentService

    actor = CurrentUser(userId=EVAL_PURGE_ACTOR_ID, roles=("admin",))
    service = DocumentService()
    factory = sessionFactory or getSessionFactory()
    deleted = 0
    async with factory() as session:
        rows = await session.execute(
            select(DocumentCatalog.id).where(
                DocumentCatalog.document_id.like(f"{EVAL_BUSINESS_ID_PREFIX}%")
            )
        )
        catalogIds = list(rows.scalars().all())
        for catalogId in catalogIds:
            await service.deleteDocument(session, catalogId, actor)
            deleted += 1
    logger.info("语料清理完成: deleted=%d（MinIO 源对象保留）", deleted)
    return deleted


def _metricsFromArchive(payload: dict) -> dict:
    metrics = payload.get("metrics", payload)
    if not isinstance(metrics, dict):
        raise EvalInfraError("归档 metrics 不是对象")
    return metrics


def _compareCommand(paths: list[str]) -> int:
    rows = compareMetrics(
        _metricsFromArchive(_loadJson(paths[0])),
        _metricsFromArchive(_loadJson(paths[1])),
    )
    print(json.dumps(rows, ensure_ascii=False, indent=2))  # noqa: T201 —— CLI 输出
    return EXIT_OK


def _writeBaseline(thresholdsPath: Path | str, metrics: EvalMetrics) -> Path:
    baseline = {
        key: round(value * BASELINE_SCALE, 4)
        for key in METRIC_KEYS
        if (value := getattr(metrics, key)) is not None
    }
    target = Path(thresholdsPath)
    try:
        target.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        raise EvalInfraError(f"写基线失败: {target}: {e}") from e
    return target


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="A5 检索评估：seed-corpus / purge-corpus / run / compare / write-baseline"
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--seed-corpus", action="store_true", help="把 corpus/ 入库（按 DOC-EVAL 编号幂等）")
    action.add_argument(
        "--purge-corpus",
        action="store_true",
        help="删除所有 DOC-EVAL-* 语料（DB 级联 + Milvus 向量；MinIO 源对象保留）",
    )
    action.add_argument("--run", action="store_true", help="跑一次评测并落表/存档")
    action.add_argument(
        "--compare",
        nargs=2,
        metavar=("A", "B"),
        help="比较两份归档 JSON 的指标（delta = B - A）",
    )
    action.add_argument(
        "--write-baseline",
        action="store_true",
        help="跑一次评测后按 metrics × 0.95 回填 thresholds.json",
    )
    parser.add_argument("--security-level", choices=("L1", "L2", "L3"), default=None)
    parser.add_argument("--allow-prod", action="store_true", help="允许在 APP_ENV=production 下执行")
    parser.add_argument("--golden", default=str(DEFAULT_GOLDEN_PATH))
    parser.add_argument("--thresholds", default=str(DEFAULT_THRESHOLDS_PATH))
    parser.add_argument("--corpus-dir", default=str(DEFAULT_CORPUS_DIR))
    parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument(
        "--engine",
        choices=("docling", "paddle"),
        default=None,
        help="引擎对决维度（写入 run.engine 与归档）；A5 现状路径回归不传（NULL）",
    )
    parser.add_argument(
        "--corpus-only",
        action="store_true",
        help=(
            "语料口径：检索限定在 golden 语料文档集合内（Milvus 侧过滤）⇒ "
            "共享集合里的非语料文档不抢占 top-K 窗口，指标跨环境可比"
        ),
    )
    return parser


async def runMain(argv: list[str] | None = None, *, searchFn: SearchFn | None = None) -> int:
    """异步 CLI 核心：返回退出码（0/1/2/3/4）。

    与 ``main`` 分离是为了让测试在**已有事件循环**里直接 await ——
    同步 ``main`` 里的 ``asyncio.run`` 不能在 pytest-asyncio 的循环中调用，
    而 sessionFactory/searchFn 又必须留在同一个循环（asyncpg 连接池绑定 loop）。
    """
    args = _buildParser().parse_args(argv)
    try:
        if args.compare:
            return _compareCommand(args.compare)
        if args.seed_corpus:
            summary = await seedCorpus(
                goldenPath=args.golden,
                corpusDir=args.corpus_dir,
                allowProd=args.allow_prod,
            )
            print(json.dumps(summary, ensure_ascii=False))  # noqa: T201 —— CLI 输出
            return EXIT_OK
        if args.purge_corpus:
            deleted = await purgeCorpus(allowProd=args.allow_prod)
            summary = {"purged": deleted, "minioSourceRetained": True}
            print(json.dumps(summary, ensure_ascii=False))  # noqa: T201 —— CLI 输出
            return EXIT_OK

        result = await runEval(
            searchFn=searchFn,
            goldenPath=args.golden,
            thresholdsPath=args.thresholds,
            securityLevel=args.security_level,
            allowProd=args.allow_prod,
            resultsDir=args.results_dir,
            engine=args.engine,
            corpusOnly=args.corpus_only,
        )
        if args.write_baseline:
            target = _writeBaseline(args.thresholds, result.metrics)
            logger.info("已回填基线: %s", target)
            return EXIT_OK
        return EXIT_OK if result.passed else EXIT_THRESHOLD
    except ProdRefusedError as e:
        logger.error("%s", e)
        return EXIT_PROD_REFUSED
    except MissingCorpusError as e:
        logger.error("%s", e)
        return EXIT_MISSING_CORPUS
    except EvalInfraError as e:
        logger.error("评测基础设施失败: %s", e)
        return EXIT_INFRA
    except Exception:  # noqa: BLE001 —— CLI 兜底：任何未预期异常都归为基础设施失败
        logger.exception("评测未预期失败")
        return EXIT_INFRA


def main(argv: list[str] | None = None, *, searchFn: SearchFn | None = None) -> int:
    """同步 CLI 入口（脚本 / 子进程用）；返回退出码，不直接 sys.exit。"""
    return asyncio.run(runMain(argv, searchFn=searchFn))


if __name__ == "__main__":  # pragma: no cover —— 脚本入口
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    raise SystemExit(main())
