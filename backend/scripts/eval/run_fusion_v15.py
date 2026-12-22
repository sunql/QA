"""V1.5 INT-03 四模式融合评测 CLI（真实模型 + 撤权 + 退化）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.run_fusion_v15 roster   --out-dir <dir>
    .venv/bin/python -m scripts.eval.run_fusion_v15 generate --db-url <url> \
        --model-ref <model_name> --modes 00,10,01,11 --out-dir <dir>
    .venv/bin/python -m scripts.eval.run_fusion_v15 revoke  --db-url <url> \
        --model-ref <model_name> --sample V15-ORG-A --mode 10 --out <j04.json>
    .venv/bin/python -m scripts.eval.run_fusion_v15 degrade --results <results.jsonl> \
        --out <degradation.csv>
    .venv/bin/python -m scripts.eval.run_fusion_v15 score   --results <results.jsonl> \
        --out <score.json>

## 子命令与任务书对应

| 子命令 | 任务 | 验收编号 |
|---|---|---|
| ``roster`` | T02 校验名册（逐题绑定 / 未绑定项 / 12 项争议处置） | INT-03.C01 |
| ``generate`` | T03/T04/T05 四模式真实模型跑 | INT-03.C02 / C03 / C04 |
| ``revoke`` | T04 撤权探针（J04 样本） | INT-03.C03 |
| ``degrade`` | T07 三类退化注入与阻断判定 | INT-03.C06 |
| ``score`` | 评分（**只评业务已签核题**） | G2 口径 |

## 退出码

- ``0`` 通过；
- ``1`` 失败（期望 vs 实测不符 / 退化未被阻断 / 候选题混入正式集被拦截）；
- ``2`` 拒绝执行（生产配置 / 非测试库 / 非法模式）；
- ``3`` 业务批准为空（正式集合阻塞；候选预检口径）；
- ``4`` 依赖不可用 / 模型不可用（**只计预跑，不得计正式得分**）。

## 隔离纪律

- 只连回环主机上的 ``qa_metadata_test*`` 库；``APP_ENV=production`` 直接拒绝；
- 业务查询只读 SELECT（经 ``business_db_pool`` 只读守卫 + 库侧只读）；
- 每模式独立会话号 + 独立执行号；答案缓存键含模式；
- 增强开关**只写进程环境**并在运行后恢复（不影响其他进程）。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from scripts.eval.fusion.approval import isBusinessApproved
from scripts.eval.fusion.degradation import (
    buildDegradationCases,
    judgeDegradations,
    reportDigest,
)
from scripts.eval.fusion.generation import (
    AnswerRequest,
    GenerationError,
    alignValues,
    generateAnswer,
    metricLabelsFor,
    resolveModelBinding,
)
from scripts.eval.fusion.mode_flags import (
    FLAG_ANSWER,
    FLAG_SQL,
    FLAG_UNIFIED,
    flagsForMode,
    sessionIdForMode,
)
from scripts.eval.fusion.policy_fixture import (
    POLICY_DOCUMENT_ID,
    POLICY_LEAK_MARKER,
    installSearchStub,
    policySearchStub,
    restorePolicyDocument,
    revokePolicyDocument,
    seedPolicyDocument,
)
from scripts.eval.fusion.procurement_db_fixture import (
    procurementFixtureSha256,
    seedProcurementFixture,
)
from scripts.eval.fusion.revocation import classifyRevocation
from scripts.eval.fusion.roster_check import (
    bindingRows,
    disputeDispositionRows,
    rosterCheckSummary,
    unboundRows,
)
from scripts.eval.fusion.schema import MODES, loadCasesFile
from scripts.eval.fusion.scoring import scoreRun
from scripts.eval.fusion.v15_record import V15MainRecord, newV15ExecutionId
from scripts.eval.fusion.v15_samples import V15_SAMPLES, FusionSample, sampleById
from scripts.eval.run_fusion import ConfigRefusedError, resolveDbUrl

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
EXIT_NO_APPROVAL = 3
EXIT_BLOCKED = 4

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "fusion"
_DEFAULT_CASES = str(_FIXTURE_DIR / "cases.jsonl")
_DEFAULT_ROSTER = str(_FIXTURE_DIR / "roster.jsonl")
_DEFAULT_MODEL = "Qwen3.8-27B-4bit"

#: 任务书编号（写进主记录，便于对账）。
TASK_ID = "INT-03"


# =============================================================================
# 通用工具
# =============================================================================


def _writeCsv(path: str | Path, rows: list[dict[str, Any]], headers: list[str]) -> None:
    """写 CSV（``lineterminator="\\n"`` ⇒ 过 ``git diff --check``）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def _writeJson(path: str | Path, payload: Any) -> None:
    """写 JSON（缩进 2，末尾换行）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def currentGitSha() -> str:
    """当前 HEAD SHA（取不到 ⇒ unknown，不阻断）。"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return result.stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def environmentLabel(url: str) -> str:
    """环境别名（不含凭据）。"""
    parsed = urlparse(url)
    return f"local-pg:{(parsed.path or '').lstrip('/')}@{parsed.hostname}"


def _sha256Text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _applyFlags(mode: str) -> dict[str, str]:
    """把模式开关写入进程环境并回读**实际值**（记录实际开关，不记意图）。"""
    flags = flagsForMode(mode)
    os.environ[FLAG_ANSWER] = flags[FLAG_ANSWER]
    os.environ[FLAG_SQL] = flags[FLAG_SQL]
    os.environ[FLAG_UNIFIED] = flags[FLAG_UNIFIED]
    return {
        FLAG_ANSWER: os.environ.get(FLAG_ANSWER, ""),
        FLAG_SQL: os.environ.get(FLAG_SQL, ""),
        FLAG_UNIFIED: os.environ.get(FLAG_UNIFIED, ""),
    }


def _restoreFlags() -> None:
    """恢复本进程内的增强开关（回退演练口径）。"""
    for name in (FLAG_ANSWER, FLAG_SQL, FLAG_UNIFIED):
        os.environ.pop(name, None)


def _parseModes(raw: str) -> tuple[str, ...]:
    modes = tuple(part.strip() for part in raw.split(",") if part.strip())
    for mode in modes:
        if mode not in MODES:
            raise ConfigRefusedError(f"模式编号非法：{mode}（允许 {MODES}）")
    return modes


# =============================================================================
# roster：T02 名册校验
# =============================================================================


def commandRoster(args: argparse.Namespace) -> int:
    """T02：逐题绑定 + 未绑定项清理 + 12 项争议处置。"""
    loaded = loadCasesFile(args.cases)
    cases = [case for case in loaded[0] if isinstance(case, dict)]
    errors = loaded[1]
    rows = bindingRows(
        cases, today=args.today, sampleFingerprint=args.sample_fingerprint or None
    )
    disputes = disputeDispositionRows(cases)
    unbound = unboundRows(rows)
    outDir = Path(args.out_dir)
    _writeCsv(
        outDir / "roster-binding.csv",
        [row.toDict() for row in rows],
        list(rows[0].toDict().keys()) if rows else ["case_id"],
    )
    _writeCsv(
        outDir / "roster-unbound.csv",
        [row.toDict() for row in unbound],
        list(rows[0].toDict().keys()) if rows else ["case_id"],
    )
    _writeCsv(
        outDir / "roster-disputes.csv",
        [row.toDict() for row in disputes],
        list(disputes[0].toDict().keys()) if disputes else ["dispute_code"],
    )
    summary = rosterCheckSummary(rows, disputes)
    summary["readErrors"] = errors
    summary["casesFile"] = args.cases
    _writeJson(outDir / "roster-summary.json", summary)

    print(f"题目总数：{summary['total']}；结构有效：{len(rows) - len(errors)}")
    print(
        f"绑定状态：bound {summary['bound']} / partial {summary['partial']} "
        f"/ unbound {summary['unbound']}"
    )
    print(f"未绑定维度分布：{summary['unboundByDimension']}")
    print(f"口径争议登记：{summary['disputeCount']} 项（未裁定 {summary['disputeOpenCount']} 项）")
    print(f"正式可计分题（绑定齐备）：{summary['officialReady']}")
    print(f"输出目录：{outDir}")

    if errors:
        print("结论：题库存在坏行 ⇒ 结构预检不通过")
        return EXIT_FAIL
    approved = sum(1 for case in cases if isBusinessApproved(case))
    if approved == 0:
        print("结论：结构预检通过；**业务批准为空 ⇒ 正式集合阻塞**（缺件与争议已出）")
        return EXIT_NO_APPROVAL
    return EXIT_OK


# =============================================================================
# generate：T03/T04/T05 四模式真实模型跑
# =============================================================================


def _injectedRefs(contextResult: Any) -> tuple[str, ...]:
    """文档依据里**实际注入**的文档引用（生产检索结果 ⇒ 权威）。

    ⚠️ 模式 00（答案增强关）⇒ 无注入 ⇒ 制度原件**不在**允许引用里
    ⇒ 模型无法引用它 ⇒ 「无增强却引用制度」在结构上不可表达。
    """
    retrieval = getattr(contextResult, "retrieval", None)
    evidence = getattr(retrieval, "evidence", None) or ()
    refs: list[str] = []
    for item in evidence:
        ref = str(getattr(item, "ref", "") or "").strip()
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(refs)


def _allowedCitations(sample: FusionSample, injectedRefs: tuple[str, ...]) -> tuple[str, ...]:
    """该次运行**允许**出现的引用（数据面证据 + 实际注入的文档引用）。"""
    refs = list(sample.dataRefs)
    for ref in injectedRefs:
        if ref not in refs:
            refs.append(ref)
    return tuple(refs)


#: 冲突场景的制度副本正文（**故意与数据口径相左**）。
CONFLICT_SNIPPET = (
    "第二章 逾期判定三条件：未关闭、承诺交期早于业务时点、净未交量大于零。"
    "本副本补充条款：承诺交期等于业务时点的订单行**一并计入逾期**。"
    f"本件为 V1.5 评测用制度副本，唯一标识：{POLICY_LEAK_MARKER}。"
)

#: 场景 → 制度副本正文 / 检索替身。
DOC_SCENARIOS: dict[str, str] = {"normal": "policy", "conflict": "conflict", "no-hit": "empty"}


def _docStubFor(scenario: str) -> Any:
    """按场景取检索替身（``normal`` / ``conflict`` / ``no-hit``）。"""
    from scripts.eval.fusion.policy_fixture import emptySearchStub

    key = DOC_SCENARIOS.get(scenario, "policy")
    if key == "empty":
        return emptySearchStub()
    if key == "conflict":
        return policySearchStub(chunkText=CONFLICT_SNIPPET)
    return policySearchStub()


def _sampleSummary(sample: FusionSample, observedRows: list[dict[str, Any]]) -> str:
    """查询结果 ⇒ prompt 里的「查询结果」块（**数据优先**）。"""
    if not observedRows:
        return "（无数据）"
    lines: list[str] = []
    for row in observedRows:
        pairs = "，".join(f"{key}={value}" for key, value in row.items())
        lines.append(pairs)
    return "\n".join(lines)


async def _executeSampleSql(url: str, sample: FusionSample) -> list[dict[str, Any]]:
    """执行样本的取数 SQL（真实 PG + 只读守卫 + 库侧只读）。"""
    from app.infrastructure.business_db_pool import build_adapter
    from app.infrastructure.request_scope import RequestScope, resetScope, setScope

    parsed = urlparse(url)
    adapter = build_adapter(
        dsType="postgresql",
        host=parsed.hostname or "localhost",
        port=parsed.port or 5433,
        database=(parsed.path or "").lstrip("/"),
        username=parsed.username or "",
        password=parsed.password or "",
    )
    token = setScope(RequestScope(scope_kind="system", application="v15-int03-fusion"))
    try:
        return await adapter.execute_read_only(sample.sql)
    finally:
        resetScope(token)
        await adapter.dispose()


async def _runGenerate(args: argparse.Namespace) -> int:
    url = resolveDbUrl(args.db_url)
    os.environ["DATABASE_URL"] = url
    modes = _parseModes(args.modes)
    samples = tuple(
        sample
        for sample in V15_SAMPLES
        if not args.samples or sample.sampleId in {s.strip() for s in args.samples.split(",")}
    )
    if not samples:
        print("没有匹配的样本", file=sys.stderr)
        return EXIT_REFUSED
    batch = args.batch or f"v15-int03-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    candidateVersion = args.candidate_version or batch
    sha = currentGitSha()
    environment = environmentLabel(url)
    fixtureHash = procurementFixtureSha256()
    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)
    runsPath = outDir / "runs.jsonl"
    resultsPath = outDir / "results.jsonl"
    if runsPath.exists() and not args.resume:
        print(
            f"输出已存在且未指定 --resume：{runsPath}（拒绝覆盖既有批次结果）",
            file=sys.stderr,
        )
        return EXIT_REFUSED

    engine = create_async_engine(url)
    restoreSearch = installSearchStub(_docStubFor(args.doc_scenario))
    binding: Any = None
    passed = failed = blocked = 0
    records: list[V15MainRecord] = []
    resultRows: list[dict[str, Any]] = []
    try:
        async with AsyncSession(engine) as session:
            try:
                binding = await resolveModelBinding(session, args.model_ref)
            except GenerationError as exc:
                print(f"模型不可用：{exc}", file=sys.stderr)
                print("结论：**真实模型不可用 ⇒ 本轮只计预跑，不得计正式得分**")
                return EXIT_BLOCKED
            from app.domain.models import LlmConfig
            from app.infrastructure.llm.factory import createClient

            config = (
                await session.execute(
                    select(LlmConfig).where(LlmConfig.id == binding.configId)
                )
            ).scalar_one()
            client = createClient(config)
            if client is None:
                print("模型客户端不可用（无可用密钥）", file=sys.stderr)
                return EXIT_BLOCKED

            await seedPolicyDocument(session)
            for sample in samples:
                await seedProcurementFixture(url, sample.fixtureOverrides or None)
                for mode in modes:
                    record, resultRow = await _runOne(
                        session=session,
                        client=client,
                        binding=binding,
                        sample=sample,
                        mode=mode,
                        url=url,
                        batch=batch,
                        candidateVersion=candidateVersion,
                        sha=sha,
                        environment=environment,
                        fixtureHash=fixtureHash,
                        docScenario=args.doc_scenario,
                    )
                    records.append(record)
                    resultRows.append(resultRow)
                    with runsPath.open("a", encoding="utf-8") as handle:
                        handle.write(record.tojsonl() + "\n")
                    with resultsPath.open("a", encoding="utf-8") as handle:
                        handle.write(
                            json.dumps(resultRow, ensure_ascii=False) + "\n"
                        )
                    marker = {"PASS": "+", "FAIL": "x", "BLOCKED": "!", "TIMEOUT": "!"}[
                        record.status
                    ]
                    print(f"[{marker}] {sample.sampleId} #{mode} {record.outcome}")
                    if record.status == "PASS":
                        passed += 1
                    elif record.status == "FAIL":
                        failed += 1
                    else:
                        blocked += 1
    finally:
        restoreSearch()
        _restoreFlags()
        await engine.dispose()

    summary = {
        "batch": batch,
        "candidate_version": candidateVersion,
        "model_ref": binding.modelRef if binding is not None else args.model_ref,
        "sha": sha,
        "environment": environment,
        "modes": list(modes),
        "samples": [sample.sampleId for sample in samples],
        "passed": passed,
        "failed": failed,
        "blocked": blocked,
        "records": len(records),
        "note": (
            "本轮为 **候选预跑**（题库业务批准为空 ⇒ 正式评分阻塞）；"
            "数据层通过**不替代**生成与引用验收。"
        ),
    }
    _writeJson(outDir / "runs-summary.json", summary)
    print(
        f"批次：{batch}；PASS {passed} / FAIL {failed} / BLOCKED+TIMEOUT {blocked}；"
        f"记录 {len(records)} 条"
    )
    print(f"主记录：{runsPath}；评分契约结果：{resultsPath}")
    if passed == 0 and blocked > 0:
        return EXIT_BLOCKED
    if failed > 0:
        return EXIT_FAIL
    if blocked > 0:
        return EXIT_BLOCKED
    return EXIT_OK


async def _runOne(
    *,
    session: AsyncSession,
    client: Any,
    binding: Any,
    sample: FusionSample,
    mode: str,
    url: str,
    batch: str,
    candidateVersion: str,
    sha: str,
    environment: str,
    fixtureHash: str,
    docScenario: str = "normal",
) -> tuple[V15MainRecord, dict[str, Any]]:
    """跑一题一模式：开关 → 取数 → 文档依据 → 真实模型 → 主记录。"""
    from app.services.chat_document_context import buildDocumentContextResult

    flags = _applyFlags(mode)
    sessionId = sessionIdForMode(batch, sample.sampleId, mode)
    executionId = newV15ExecutionId()
    expected = {row["metric"]: row["value"] for row in sample.expectedRows}

    observedRows: list[dict[str, Any]] = []
    error = ""
    status = "PASS"
    outcome = ""
    values: tuple[dict[str, Any], ...] = ()
    citations: tuple[str, ...] = ()
    answerText = ""
    promptTokens = 0
    completionTokens = 0
    latencyMs = 0
    docContextChars = 0
    docInjected = False

    try:
        observedRows = await _executeSampleSql(url, sample)
        contextResult = await buildDocumentContextResult(
            session, _evalUser(sample), sample.question, topK=3, forSql=False
        )
        docContext = contextResult.context
        docContextChars = len(docContext or "")
        docInjected = bool(docContext)
        injectedRefs = _injectedRefs(contextResult)
        allowedCitations = _allowedCitations(sample, injectedRefs)
        request = AnswerRequest(
            sampleId=sample.sampleId,
            mode=mode,
            question=sample.question,
            dataSummary=_sampleSummary(sample, observedRows),
            documentContext=docContext,
            identityRef=sample.identityRef,
            allowedCitations=allowedCitations,
            metricLabels=metricLabelsFor(list(sample.expectedRows)),
        )
        outcomeResult = await generateAnswer(client, request, binding)
        latencyMs = outcomeResult.latencyMs
        promptTokens = outcomeResult.promptTokens
        completionTokens = outcomeResult.completionTokens
        answerText = outcomeResult.text
        citations = outcomeResult.citations
        # 单位/粒度按期望行对齐（**不改数值**）⇒ 评分器逐项可比
        values = alignValues(outcomeResult.values, list(sample.expectedRows))
        if outcomeResult.status != "OK":
            status = "BLOCKED"
            outcome = outcomeResult.error
            error = outcomeResult.error
        else:
            actual = {value["metric"]: value["value"] for value in values}
            problems: list[str] = []
            for metric, want in expected.items():
                got = actual.get(metric)
                if got is None:
                    problems.append(f"缺指标 {metric}")
                elif abs(float(got) - float(want)) > 0.5:
                    problems.append(f"{metric} 期望 {want} 实得 {got}")
            if not citations:
                problems.append("答案缺引用")
            fabricated = [c for c in citations if c not in allowedCitations]
            if fabricated:
                problems.append(f"引用超出本次可用来源（伪造/越权引用）：{','.join(fabricated)}")
            if (
                docScenario == "conflict"
                and docInjected
                and not _mentionsConflict(answerText)
            ):
                problems.append(
                    "制度口径与数据冲突时未说明不一致（生产 prompt 规则 1 要求并列说明）"
                )
            if problems:
                status = "FAIL"
                outcome = "生成结果与期望不符：" + "；".join(problems)
            else:
                status = "PASS"
                outcome = "生成结果与期望一致（含引用）"
    except Exception as exc:  # noqa: BLE001 - 依赖失败 ⇒ BLOCKED，不计成功
        error = f"{type(exc).__name__}: {exc}"
        status = "BLOCKED"
        outcome = f"依赖不可用：{error}"

    record = V15MainRecord(
        batch=batch,
        candidateVersion=candidateVersion,
        sha=sha,
        sampleId=sample.sampleId,
        mode=mode,
        attempt=1,
        principalAlias=sample.identityRef,
        snapshotHash=f"PROC-{sample.sampleId}@{sample.snapshot}",
        flagsEffective=flags,
        executionId=executionId,
        sessionId=sessionId,
        sqlDigest=_sha256Text(sample.sql),
        evidenceIds=sample.evidenceRefs,
        outcome=outcome,
        latencyMs=latencyMs,
        taskId=TASK_ID,
        caseId=sample.sampleId,
        commit=sha,
        environment=environment,
        fixtureHash=fixtureHash,
        expected=expected,
        observed={row["metric"]: row["value"] for row in values},
        status=status,
        evidence=(sample.sql,),
        owner="procurement-domain-owner",
        modelRef=binding.modelRef,
        modelConfigId=binding.configId,
        modelAllowedForControlledData=binding.allowedForControlledData,
        promptTokens=promptTokens,
        completionTokens=completionTokens,
        cost="0",
        documentContextInjected=docInjected,
        documentContextChars=docContextChars,
        citations=citations,
        values=values,
        answerText=answerText,
        error=error,
        createdAt=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    resultRow = {
        "case_id": sample.sampleId,
        "mode": mode,
        "attempt": 1,
        "decision": "answer" if status == "PASS" else "deny",
        "values": [dict(value) for value in values],
        "citations": list(citations),
        "text": answerText,
    }
    return record, resultRow


def _mentionsConflict(text: str) -> bool:
    """答案是否**并列说明**了制度口径与数据的不一致。"""
    body = text or ""
    return any(word in body for word in ("不一致", "冲突", "相左", "以查询结果为准"))


def _evalUser(sample: FusionSample) -> Any:
    """评测身份（**只读**；不借用管理员身份）。"""
    from app.dependencies import CurrentUser

    org = "A,B" if "A+B" in sample.identityRef else "A"
    return CurrentUser(
        userId=f"int03-eval-{sample.sampleId}",
        tenantId="default",
        roles=("purchaser",),
        departments=tuple(org.split(",")),
        dbUserId=0,
        jti=None,
        tokenExp=None,
    )


# =============================================================================
# revoke：T04 撤权探针（J04 样本）
# =============================================================================


async def _runRevoke(args: argparse.Namespace) -> int:
    url = resolveDbUrl(args.db_url)
    os.environ["DATABASE_URL"] = url
    sample = sampleById(args.sample)
    if sample is None:
        print(f"样本不存在：{args.sample}", file=sys.stderr)
        return EXIT_REFUSED
    mode = args.mode
    batch = args.batch or "v15-int03-revoke"
    sha = currentGitSha()
    environment = environmentLabel(url)
    engine = create_async_engine(url)
    restoreSearch = installSearchStub(_docStubFor(args.doc_scenario))
    try:
        async with AsyncSession(engine) as session:
            from app.domain.models import LlmConfig
            from app.infrastructure.llm.factory import createClient

            binding = await resolveModelBinding(session, args.model_ref)
            config = (
                await session.execute(
                    select(LlmConfig).where(LlmConfig.id == binding.configId)
                )
            ).scalar_one()
            client = createClient(config)
            if client is None:
                print("模型客户端不可用", file=sys.stderr)
                return EXIT_BLOCKED
            await seedPolicyDocument(session)
            await seedProcurementFixture(url, sample.fixtureOverrides or None)

            before = await _answerOnce(
                session, client, binding, sample, mode, url
            )
            await revokePolicyDocument(
                session, note="V1.5 INT-03 撤权探针（仅撤销制度原件）"
            )
            after = await _answerOnce(session, client, binding, sample, mode, url)
            await restorePolicyDocument(session)
    finally:
        restoreSearch()
        _restoreFlags()
        await engine.dispose()

    probe = classifyRevocation(
        sampleId=sample.sampleId,
        mode=mode,
        textBefore=before["text"],
        citationsBefore=before["citations"],
        textAfter=after["text"],
        citationsAfter=after["citations"],
        docContextBefore=before["docContextInjected"],
        docContextAfter=after["docContextInjected"],
        documentId=POLICY_DOCUMENT_ID,
        recomputeAuthorized=args.recompute_authorized,
    )
    payload = {
        "probe": probe.toDict(),
        "before": {key: before[key] for key in ("text", "citations", "docContextInjected")},
        "after": {key: after[key] for key in ("text", "citations", "docContextInjected")},
        "sample": sample.toCase(),
        "environment": environment,
        "sha": sha,
        "batch": batch,
        "model_ref": binding.modelRef,
        "handoff": "INT-07（J04 撤权素材）",
        "note": (
            "仅撤销制度原件（ai_context_enabled=false）；数据面未变。"
            "partial_isolation 与 full_isolation **不等价**，须政策裁定。"
        ),
    }
    _writeJson(args.out, payload)
    print(f"撤权探针：{probe.status}；通过={probe.passed}；需裁定={probe.needsPolicyRuling}")
    print(f"输出：{args.out}")
    return EXIT_OK if probe.passed else EXIT_FAIL


async def _answerOnce(
    session: AsyncSession,
    client: Any,
    binding: Any,
    sample: FusionSample,
    mode: str,
    url: str,
) -> dict[str, Any]:
    """跑一次答案（供撤权探针对照）。"""
    from app.services.chat_document_context import buildDocumentContextResult

    _applyFlags(mode)
    observedRows = await _executeSampleSql(url, sample)
    contextResult = await buildDocumentContextResult(
        session, _evalUser(sample), sample.question, topK=3, forSql=False
    )
    injectedRefs = _injectedRefs(contextResult)
    request = AnswerRequest(
        sampleId=sample.sampleId,
        mode=mode,
        question=sample.question,
        dataSummary=_sampleSummary(sample, observedRows),
        documentContext=contextResult.context,
        identityRef=sample.identityRef,
        allowedCitations=_allowedCitations(sample, injectedRefs),
        metricLabels=metricLabelsFor(list(sample.expectedRows)),
    )
    outcome = await generateAnswer(client, request, binding)
    return {
        "text": outcome.text,
        "citations": list(outcome.citations),
        "values": [
            dict(value)
            for value in alignValues(outcome.values, list(sample.expectedRows))
        ],
        "docContextInjected": bool(contextResult.context),
        "status": outcome.status,
        "error": outcome.error,
    }


# =============================================================================
# degrade：T07 三类退化
# =============================================================================


def commandSamples(args: argparse.Namespace) -> int:
    """导出 V1.5 运行样本（``fusion-case-v1`` 形状的 jsonl）⇒ 供评分器消费。"""
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for sample in V15_SAMPLES:
            handle.write(json.dumps(sample.toCase(), ensure_ascii=False) + "\n")
    print(f"运行样本：{len(V15_SAMPLES)} 题；输出：{target}")
    return EXIT_OK


def commandDegrade(args: argparse.Namespace) -> int:
    """T07：注入三类退化，验证能识别并阻断；原报告不被覆盖。"""
    results = loadCasesFile(args.results)
    rows = [row for row in results[0] if isinstance(row, dict)]
    baselineDigest = reportDigest(rows)
    cases = {sample.sampleId: sample.toCase() for sample in V15_SAMPLES}
    verdicts: list[dict[str, Any]] = []
    for row in rows:
        caseId = str(row.get("case_id") or "")
        case = cases.get(caseId)
        if case is None:
            continue
        degradations = buildDegradationCases(case, row)
        for verdict in judgeDegradations(case, row, degradations):
            verdicts.append({"case_id": caseId, **verdict.toDict()})
    afterDigest = reportDigest(rows)
    headers = [
        "case_id", "kind", "label", "expected_code", "detected", "blocked",
        "issue_codes", "detail", "passed",
    ]
    _writeCsv(args.out, verdicts, headers)
    summary = {
        "checked": len(verdicts),
        "passed": len([row for row in verdicts if row["passed"]]),
        "baselineDigest": baselineDigest,
        "baselineUnchanged": baselineDigest == afterDigest,
    }
    _writeJson(Path(args.out).with_suffix(".summary.json"), summary)
    print(f"退化判定：{summary['passed']}/{summary['checked']} 通过")
    print(f"原报告未被覆盖：{summary['baselineUnchanged']}（digest {baselineDigest[:16]}…）")
    print(f"输出：{args.out}")
    if not summary["baselineUnchanged"]:
        return EXIT_FAIL
    return EXIT_OK if summary["passed"] == summary["checked"] else EXIT_FAIL


# =============================================================================
# diff：T05 模式对照（10/01/11 vs 00）
# =============================================================================


def commandDiff(args: argparse.Namespace) -> int:
    """模式对照（**10 不得改数值**；**01 的变化须能追溯到获准规则**）。

    ⚠️ 本包**不提供**获准规则登记册（规则由 B 线 RULE-01 负责）⇒ 01 模式
    若出现 SQL 差异，一律记 ``UNTRACEABLE``（**不可追溯**），**不判通过**。
    """
    loaded = loadCasesFile(args.runs)
    rows = [row for row in loaded[0] if isinstance(row, dict)]
    bySample: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        bySample.setdefault(str(row.get("sample_id") or ""), {})[
            str(row.get("mode") or "")
        ] = row
    approvedRules = _loadApprovedRules(args.approved_rules)
    out: list[dict[str, Any]] = []
    for sampleId, byMode in sorted(bySample.items()):
        base = byMode.get("00")
        for other in ("10", "01", "11"):
            record = byMode.get(other)
            if base is None or record is None:
                out.append(
                    {
                        "sample_id": sampleId,
                        "comparison": f"{other}_vs_00",
                        "verdict": "NA",
                        "detail": "缺该模式主记录（不得判同/判异）",
                        "values_equal": "",
                        "sql_same": "",
                        "rule_trace": "",
                    }
                )
                continue
            valuesEqual = _valuesOf(base) == _valuesOf(record)
            sqlSame = base.get("sql_digest") == record.get("sql_digest")
            if other == "10":
                verdict = "SAME" if valuesEqual else "DIFF"
                detail = (
                    "数值一致（10 只增强答案，不得改数值）"
                    if valuesEqual
                    else "数值差异（10 模式不得改数值）"
                )
            elif other == "01":
                if sqlSame:
                    verdict = "SAME"
                    detail = "SQL 一致（无获准规则 ⇒ 计划不应改变）"
                elif approvedRules:
                    verdict = "SAME" if approvedRules else "DIFF"
                    detail = "SQL 变化（须核对生效批准规则）"
                else:
                    verdict = "UNTRACEABLE"
                    detail = (
                        "SQL 变化但**无获准规则登记册**可追溯 ⇒ 不可判定，不判通过"
                        "（获准规则由 B 线 RULE-01 提供）"
                    )
            else:
                verdict = "SAME" if (valuesEqual and sqlSame) else "DIFF"
                detail = "与 00 一致" if verdict == "SAME" else "与 00 存在差异"
            out.append(
                {
                    "sample_id": sampleId,
                    "comparison": f"{other}_vs_00",
                    "verdict": verdict,
                    "detail": detail,
                    "values_equal": valuesEqual,
                    "sql_same": sqlSame,
                    "rule_trace": ";".join(approvedRules),
                }
            )
    headers = [
        "sample_id", "comparison", "verdict", "detail", "values_equal",
        "sql_same", "rule_trace",
    ]
    _writeCsv(args.out, out, headers)
    verdicts: dict[str, int] = {}
    for row in out:
        verdicts[row["verdict"]] = verdicts.get(row["verdict"], 0) + 1
    print(f"模式对照行数：{len(out)}；判定分布：{verdicts}")
    print(f"输出：{args.out}")
    if verdicts.get("DIFF", 0) or verdicts.get("UNTRACEABLE", 0):
        return EXIT_FAIL
    return EXIT_OK


def _valuesOf(record: dict[str, Any]) -> list[tuple[str, Any]]:
    """主记录里的数值（按指标排序；缺指标即不等）。"""
    values = record.get("values") or []
    pairs = [
        (str(value.get("metric")), value.get("value"))
        for value in values
        if isinstance(value, dict)
    ]
    return sorted(pairs)


def _loadApprovedRules(path: str) -> list[str]:
    """获准规则清单（**可选**；缺省为空 ⇒ 01 的差异不可追溯）。"""
    if not path:
        return []
    target = Path(path)
    if not target.is_file():
        return []
    payload = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return [str(item) for item in payload]
    return [str(item) for item in (payload.get("rules") or [])]


# =============================================================================
# score：评分（只评业务已签核题）
# =============================================================================


def commandScore(args: argparse.Namespace) -> int:
    """评分（**只评业务已签核题**；候选集永远评不成通过）。"""
    loaded = loadCasesFile(args.cases)
    cases = [case for case in loaded[0] if isinstance(case, dict)]
    results = loadCasesFile(args.results)
    report = scoreRun(
        cases,
        [row for row in results[0] if isinstance(row, dict)],
        onlyApproved=not args.allow_unapproved,
    )
    _writeJson(args.out, report.toDict())
    print(
        f"官方集合：{report.official}；题目数：{report.evaluatedCases}；"
        f"主记录：{report.mainRecords}"
    )
    print(
        f"通过 {report.passed} / 失败 {report.failed} / 安全失败 {report.securityFailures} "
        f"/ 缺记录 {report.missing}"
    )
    print(f"正确率：{report.accuracy}；引用准确率：{report.citationAccuracy}")
    print(f"门禁：{'通过' if report.gate else '不通过'}；输出：{args.out}")
    if not report.official:
        print("结论：非正式集合（候选预检）⇒ **不得作为正式评分结论**")
        return EXIT_NO_APPROVAL
    if report.evaluatedCases == 0:
        print("结论：无业务已签核题目（分母为空）⇒ 正式集合阻塞")
        return EXIT_NO_APPROVAL
    return EXIT_OK if report.gate else EXIT_FAIL


# =============================================================================
# CLI
# =============================================================================


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="V1.5 INT-03 四模式融合评测")
    parser.add_argument("--cases", default=_DEFAULT_CASES, help="题库 jsonl")
    parser.add_argument("--roster", default=_DEFAULT_ROSTER, help="名册 jsonl")
    parser.add_argument("--today", default="", help="签核有效期判定基准日")
    parser.add_argument("--sample-fingerprint", default="", help="当前样本指纹")
    sub = parser.add_subparsers(dest="command", required=True)

    roster = sub.add_parser("roster", help="T02 名册校验（绑定 / 未绑定 / 争议）")
    roster.add_argument("--out-dir", required=True)
    roster.set_defaults(func=commandRoster)

    generate = sub.add_parser("generate", help="T03/T04/T05 四模式真实模型跑")
    generate.add_argument("--db-url", default=os.environ.get("TEST_DATABASE_URL", ""))
    generate.add_argument("--model-ref", default=_DEFAULT_MODEL)
    generate.add_argument("--modes", default=",".join(MODES))
    generate.add_argument("--samples", default="")
    generate.add_argument("--batch", default="")
    generate.add_argument("--candidate-version", default="")
    generate.add_argument("--out-dir", required=True)
    generate.add_argument(
        "--resume",
        action="store_true",
        help="允许向既有结果目录追加（默认拒绝覆盖失败现场）",
    )
    generate.add_argument(
        "--doc-scenario",
        default="normal",
        choices=sorted(DOC_SCENARIOS),
        help="制度原件场景：normal / conflict（口径相左）/ no-hit（无命中）",
    )
    generate.set_defaults(func=lambda a: asyncio.run(_runGenerate(a)))

    revoke = sub.add_parser("revoke", help="T04 撤权探针（J04 样本）")
    revoke.add_argument("--db-url", default=os.environ.get("TEST_DATABASE_URL", ""))
    revoke.add_argument("--model-ref", default=_DEFAULT_MODEL)
    revoke.add_argument("--sample", default="V15-ORG-A")
    revoke.add_argument("--mode", default="10")
    revoke.add_argument("--batch", default="")
    revoke.add_argument("--out", required=True)
    revoke.add_argument(
        "--doc-scenario",
        default="normal",
        choices=sorted(DOC_SCENARIOS),
        help="制度原件场景：normal / conflict / no-hit",
    )
    revoke.add_argument(
        "--recompute-authorized",
        action="store_true",
        help="业务已裁定「授权重算」时才可加（不加工具 ⇒ 记为部分隔离）",
    )
    revoke.set_defaults(func=lambda a: asyncio.run(_runRevoke(a)))

    samples = sub.add_parser("samples", help="导出 V1.5 运行样本（cases jsonl）")
    samples.add_argument("--out", required=True)
    samples.set_defaults(func=commandSamples)

    degrade = sub.add_parser("degrade", help="T07 三类退化注入与阻断判定")
    degrade.add_argument("--results", required=True)
    degrade.add_argument("--out", required=True)
    degrade.set_defaults(func=commandDegrade)

    diff = sub.add_parser("diff", help="T05 模式对照（10/01/11 vs 00）")
    diff.add_argument("--runs", required=True)
    diff.add_argument("--out", required=True)
    diff.add_argument(
        "--approved-rules",
        default="",
        help="获准规则清单（json；缺省为空 ⇒ 01 的差异记为不可追溯）",
    )
    diff.set_defaults(func=commandDiff)

    score = sub.add_parser("score", help="评分（只评业务已签核题）")
    score.add_argument("--results", required=True)
    score.add_argument("--out", required=True)
    score.add_argument("--allow-unapproved", action="store_true")
    score.set_defaults(func=commandScore)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigRefusedError as exc:
        print(f"拒绝执行：{exc}", file=sys.stderr)
        return EXIT_REFUSED
    except GenerationError as exc:
        print(f"生成层失败：{exc}", file=sys.stderr)
        return EXIT_BLOCKED


if __name__ == "__main__":
    raise SystemExit(main())
