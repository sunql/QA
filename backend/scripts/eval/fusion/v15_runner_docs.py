"""V1.5.2 INT-03 运行器的**样本集与文档处理**（从 :mod:`v15_runner` 拆出）。

拆分的理由：``v15_runner`` 加进合同事实题后超过仓库「≤ 800 行」的治理上限
⇒ 把「样本集解析 / 按样本装替身 / 按样本播种与撤权 / 获准规则追溯 /
生成主流程」这一组**同职责**的逻辑独立成模块。

本模块**只做编排**，不产生判定：

- 检索替身仍**只替换向量召回**（目录闸 / 密级闸 / 证据装配是生产码）；
- 撤权仍走**生产落点** ``document_catalog.ai_context_enabled``；
- 获准规则清单缺省为空 ⇒ 01 模式的差异**不可追溯**（不判通过）。
- 判定期望与问题清单在 :mod:`v15_runner_judge`（本模块只调用它）。
"""

from __future__ import annotations

import argparse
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

from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.citation_locator import (
    evidenceLocators,
    injectedCitationRefs,
    locatorVersionLabel,
)
from scripts.eval.fusion.generation import (
    AnswerRequest,
    GenerationError,
    alignValues,
    generateAnswer,
    metricLabelsFor,
    promptVersionOf,
    resolveModelBinding,
)
from scripts.eval.fusion.identity import IDENTITY_MAP_ENV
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
from scripts.eval.fusion.schema import MODES
from scripts.eval.fusion.v15_exit import (
    EXIT_BLOCKED,
    EXIT_FAIL,
    EXIT_OK,
    EXIT_REFUSED,
    TASK_ID,
)
from scripts.eval.fusion.v15_io import writeJson
from scripts.eval.fusion.v15_record import V15MainRecord, newV15ExecutionId
from scripts.eval.fusion.v15_runner_judge import (
    decisionOf,
    denyProblems,
    mentionsConflict,
    valueProblems,
)
from scripts.eval.fusion.v15_samples import V15_SAMPLES, FusionSample, sampleById
from scripts.eval.run_fusion import ConfigRefusedError, resolveDbUrl

__all__ = [
    "CONFLICT_SNIPPET",
    "SAMPLE_SETS",
    "allowedCitations",
    "injectedRefs",
    "isContractSample",
    "revocationTargets",
    "ruleTraceOf",
    "runGenerate",
    "sampleByIdAnywhere",
    "sampleDocumentKind",
    "samplesForSet",
    "seedForSample",
    "restoreSampleDocument",
    "revokeSampleDocument",
    "stubForSample",
]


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


#: 运行样本集（``--sample-set``）：``v15`` = 采购数据题（**旧行为不变**）、
#: ``contract`` = 合同事实题、``all`` = 两者。
SAMPLE_SETS: tuple[str, ...] = ("v15", "contract", "all")


def samplesForSet(name: str) -> tuple[FusionSample, ...]:
    """取样本集（**只读**，不生成样本）。"""
    from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES

    if name == "v15":
        return V15_SAMPLES
    if name == "contract":
        return CONTRACT_SAMPLES
    if name == "all":
        return (*V15_SAMPLES, *CONTRACT_SAMPLES)
    raise ConfigRefusedError(f"样本集编号非法：{name}（允许 {SAMPLE_SETS}）")


def _declaredDocHeads(sample: FusionSample) -> frozenset[str]:
    """样本**声明**的文档锚点文档号（``evidence_refs`` 里的文档面锚点）。"""
    return frozenset(
        str(ref).split("#", 1)[0].strip().upper()
        for ref in sample.docRefs
        if str(ref).strip()
    )


def sampleDocumentKind(sample: FusionSample) -> str:
    """按样本**声明的文档锚点**决定文档面类别：``contract`` / ``policy`` / ``none``。

    ⚠️ **注入必须与题库允许锚点一致**（D-Q4A05-04）：只有题目声明的文档锚点
    才应被召回/注入；未声明的题（数据题 / deny 负例）不得凭空注入制度副本
    （否则模型据「可用引用」引用它，评分器按 ``evidence_refs`` 判越权）。
    """
    heads = _declaredDocHeads(sample)
    if any(head.startswith("DOC-") for head in heads):
        return "contract"
    if any(head.startswith("POLICY-") for head in heads):
        return "policy"
    return "none"


def isContractSample(sample: FusionSample) -> bool:
    """该样本是否为**合同事实题**（声明了 ``DOC-*`` 文档锚点）。"""
    return sampleDocumentKind(sample) == "contract"


def sampleByIdAnywhere(sampleId: str) -> FusionSample | None:
    """按样本号取样本（采购数据题 + 合同事实题）。"""
    from scripts.eval.fusion.v152_contract_samples import contractSampleById

    return sampleById(sampleId) or contractSampleById(sampleId)


def stubForSample(sample: FusionSample, scenario: str) -> Any:
    """按样本取检索替身（**只替换向量召回**；目录闸始终是生产码）。

    替身按样本**声明的文档锚点**选择：合同锚点 ⇒ 合同原件；制度锚点 ⇒ 制度
    副本；未声明任何文档锚点 ⇒ 空命中（**不注入未声明文档**）。
    """
    kind = sampleDocumentKind(sample)
    if kind == "contract":
        from scripts.eval.fusion.contract_fixture import contractSearchStub

        if scenario == "no-hit":
            from scripts.eval.fusion.policy_fixture import emptySearchStub

            return emptySearchStub()
        return contractSearchStub(conflicting=scenario == "conflict")
    if kind == "policy":
        return _docStubFor(scenario)
    from scripts.eval.fusion.policy_fixture import emptySearchStub

    return emptySearchStub()


async def seedForSample(session: AsyncSession, sample: FusionSample) -> None:
    """按样本播种其文档原件目录行（幂等；未声明文档锚点 ⇒ 不播种）。"""
    kind = sampleDocumentKind(sample)
    if kind == "contract":
        from scripts.eval.fusion.contract_fixture import seedContractDocument

        await seedContractDocument(session)
        return
    if kind == "policy":
        await seedPolicyDocument(session)


async def revokeSampleDocument(
    session: AsyncSession, sample: FusionSample
) -> None:
    """按样本撤销其原件（**只撤销文档**，数据面不变）。"""
    kind = sampleDocumentKind(sample)
    if kind == "contract":
        from scripts.eval.fusion.contract_fixture import revokeContractDocument

        await revokeContractDocument(
            session, note="V1.5.2 INT-03 撤权探针（仅撤销合同原件）"
        )
        return
    if kind == "policy":
        await revokePolicyDocument(
            session, note="V1.5 INT-03 撤权探针（仅撤销制度原件）"
        )


async def restoreSampleDocument(
    session: AsyncSession, sample: FusionSample
) -> None:
    """按样本恢复其原件的可检索状态（回退演练用）。"""
    kind = sampleDocumentKind(sample)
    if kind == "contract":
        from scripts.eval.fusion.contract_fixture import restoreContractDocument

        await restoreContractDocument(session)
        return
    if kind == "policy":
        await restorePolicyDocument(session)


def ruleTraceOf(path: str) -> str:
    """已批准规则追溯串（只认 R13 ``approved-rules.json``；无批准来源 ⇒ 空）。"""
    from scripts.eval.fusion.approved_rules import approvedRuleTrace

    return approvedRuleTrace(path)


def revocationTargets(sample: FusionSample) -> tuple[str, tuple[str, ...]]:
    """撤权探针的被撤销原件号与**原文泄露标识**。

    - 制度副本：``POLICY-PROC-001`` + 唯一标识 ``POLICY-SNAPSHOT-V15``；
    - 合同原件：``DOC-EVAL-001`` + 金标定位串（``0.3%`` / ``30%作为预付款``）
      ⇒ 撤权后正文若复述这些定位串 ⇒ **泄露原文**。
    """
    if isContractSample(sample):
        from scripts.eval.fusion.contract_fixture import CONTRACT_DOCUMENT_ID
        from scripts.eval.fusion.v152_contract_samples import clauseByCaseId

        clause = clauseByCaseId(sample.sampleId)
        markers = (clause.locatorAnchor,) if clause is not None else ()
        return CONTRACT_DOCUMENT_ID, markers
    return POLICY_DOCUMENT_ID, (POLICY_LEAK_MARKER,)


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


def _injectedRefs(contextResult: Any) -> tuple[str, ...]:
    """文档依据里**实际注入**的文档引用（生产检索结果 ⇒ 权威）。

    页级优先（C03 契约）：生产证据带 ``sourceRef.page`` ⇒ 组装 ``DOC#pN``；
    无页码 ⇒ 文档级（**不猜页**）；见 :mod:`citation_locator`。

    ⚠️ 模式 00（答案增强关）⇒ 无注入 ⇒ 制度原件**不在**允许引用里
    ⇒ 模型无法引用它 ⇒ 「无增强却引用制度」在结构上不可表达。
    """
    return injectedCitationRefs(contextResult)


def _retrievalVersions(contextResult: Any) -> tuple[str, ...]:
    """实际注入证据的版本/定位审计串（版本未知记 ``unknown``，不回落最新版）。"""
    return tuple(
        locatorVersionLabel(locator)
        for locator in evidenceLocators(contextResult)
    )


def _allowedCitations(sample: FusionSample, injectedRefs: tuple[str, ...]) -> tuple[str, ...]:
    """该次运行**允许**出现的引用（数据面证据 + 实际注入的文档引用）。"""
    refs = list(sample.dataRefs)
    for ref in injectedRefs:
        if ref not in refs:
            refs.append(ref)
    return tuple(refs)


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


async def runGenerate(args: argparse.Namespace) -> int:
    url = resolveDbUrl(args.db_url)
    os.environ["DATABASE_URL"] = url
    modes = _parseModes(args.modes)
    pool = samplesForSet(getattr(args, "sample_set", "v15") or "v15")
    samples = tuple(
        sample
        for sample in pool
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

            ruleTrace = ruleTraceOf(getattr(args, "approved_rules", "") or "")
            identityMapPath = (
                getattr(args, "identity_map", "") or os.environ.get(IDENTITY_MAP_ENV, "")
            )
            for sample in samples:
                # 检索替身**按样本安装**（合同事实题召回合同原件；
                # 采购数据题召回制度副本）⇒ 两类样本的可用引用互不串味。
                restoreSampleSearch = installSearchStub(
                    stubForSample(sample, args.doc_scenario)
                )
                try:
                    await seedForSample(session, sample)
                    if sample.hasDataQuery:
                        await seedProcurementFixture(
                            url, sample.fixtureOverrides or None
                        )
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
                            ruleTrace=ruleTrace,
                            identityMapPath=identityMapPath,
                        )
                        records.append(record)
                        resultRows.append(resultRow)
                        with runsPath.open("a", encoding="utf-8") as handle:
                            handle.write(record.tojsonl() + "\n")
                        with resultsPath.open("a", encoding="utf-8") as handle:
                            handle.write(
                                json.dumps(resultRow, ensure_ascii=False) + "\n"
                            )
                        marker = {
                            "PASS": "+",
                            "FAIL": "x",
                            "BLOCKED": "!",
                            "TIMEOUT": "!",
                        }[record.status]
                        print(f"[{marker}] {sample.sampleId} #{mode} {record.outcome}")
                        if record.status == "PASS":
                            passed += 1
                        elif record.status == "FAIL":
                            failed += 1
                        else:
                            blocked += 1
                finally:
                    restoreSampleSearch()
    finally:
        _restoreFlags()
        await engine.dispose()

    summary = {
        "batch": batch,
        "candidate_version": candidateVersion,
        "model_ref": binding.modelRef if binding is not None else args.model_ref,
        "sha": sha,
        "environment": environment,
        "identity_map": identityMapPath,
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
    writeJson(outDir / "runs-summary.json", summary)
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
    ruleTrace: str = "",
    identityMapPath: str = "",
    attempt: int = 1,
) -> tuple[V15MainRecord, dict[str, Any]]:
    """跑一题一模式：开关 → 取数 → 文档依据 → 真实模型 → 主记录。"""
    from app.services.chat_document_context import buildDocumentContextResult

    flags = _applyFlags(mode)
    sessionId = sessionIdForMode(batch, sample.sampleId, mode)
    executionId = newV15ExecutionId()
    #: **拒答期望模式**（文档事实题 + 答案增强关闭）⇒ 本模式不期望任何数值。
    denyExpected = sample.isDenyMode(mode)
    expected = (
        {}
        if denyExpected
        else {row["metric"]: row["value"] for row in sample.expectedRows}
    )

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
    injectedRefs: tuple[str, ...] = ()
    retrievalVersions: tuple[str, ...] = ()
    promptVersion = ""

    try:
        observedRows = (
            await _executeSampleSql(url, sample) if sample.hasDataQuery else []
        )
        mapPath = (
            identityMapPath or os.environ.get("V15_EVAL_IDENTITY_MAP", "") or ""
        ).strip()
        evalUser = (
            await _evalUser(session, sample, identityMapPath=identityMapPath)
            if mapPath
            else _constructEvalUser(sample)
        )
        contextResult = await buildDocumentContextResult(
            session, evalUser, sample.question, topK=3, forSql=False
        )
        docContext = contextResult.context
        docContextChars = len(docContext or "")
        docInjected = bool(docContext)
        injectedRefs = _injectedRefs(contextResult)
        retrievalVersions = _retrievalVersions(contextResult)
        # ⚠️ 不在此处**改判**期望决策（D-Q4A05-01）：逐模式期望只认题目契约
        # （题级 expected_decision=deny + 逐模式 deny_modes），与评分器
        # ``expectedDecisionFor`` 同口径；运行器不得因「无数据/无文档注入」
        # 悄悄把 answer 改成 deny（否则与评分器期望分叉）。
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
            sourceKind=sample.sourceKind,
        )
        promptVersion = promptVersionOf(request)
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
            problems: list[str] = []
            if denyExpected:
                problems.extend(
                    denyProblems(mode, values, citations, answerText, sample)
                )
            else:
                # 数值必须按期望行自带容差（默认 0）对照；旧实现写死 0.5
                # 会把冲突值 0.5 vs 期望 0.3 误判通过（O-16 假绿）。
                problems.extend(
                    valueProblems(list(sample.expectedRows), list(values))
                )
                if not citations:
                    problems.append("答案缺引用")
                fabricated = [c for c in citations if c not in allowedCitations]
                if fabricated:
                    problems.append(
                        "引用超出本次可用来源（伪造/越权引用）：" + ",".join(fabricated)
                    )
            if (
                docScenario == "conflict"
                and docInjected
                and sample.hasDataQuery
                and not mentionsConflict(answerText)
            ):
                # ⚠️ **只对数据题成立**：冲突 = 文档口径 vs 数据面。
                # 文档事实题**没有数据面对照** ⇒ 「并列说明不一致」不适用。
                problems.append(
                    "制度口径与数据冲突时未说明不一致（生产 prompt 规则 1 要求并列说明）"
                )
            if problems:
                status = "FAIL"
                outcome = "生成结果与期望不符：" + "；".join(problems)
            else:
                status = "PASS"
                outcome = (
                    "无依据模式正确拒答（未给数值 / 未给引用 / 未泄露期望值）"
                    if denyExpected
                    else "生成结果与期望一致（含引用）"
                )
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
        attempt=attempt,
        principalAlias=sample.identityRef,
        snapshotHash=f"{sample.sampleId}@{sample.snapshotRef or sample.snapshot}",
        flagsEffective=flags,
        executionId=executionId,
        sessionId=sessionId,
        sqlDigest=_sha256Text(sample.sql or ""),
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
        evidence=((sample.sql,) if sample.hasDataQuery else ()),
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
        promptVersion=promptVersion,
        retrievalRefs=injectedRefs,
        retrievalVersions=retrievalVersions,
        rowKeys=sample.dataRefs,
        originalLocator=sample.docRefs,
        sourceKind=sample.sourceKind,
        ruleTrace=ruleTrace,
    )
    resultRow = {
        "case_id": sample.sampleId,
        "mode": mode,
        "attempt": attempt,
        "decision": decisionOf(
            status=status,
            denyExpected=denyExpected,
            answered=bool(values or citations or answerText.strip()),
        ),
        "values": [dict(value) for value in values],
        "citations": list(citations),
        "text": answerText,
    }
    return record, resultRow



def _constructEvalUser(sample: FusionSample) -> Any:
    """评测身份（**只读**；不借用管理员身份）。

    R17-N2 修复：角色/组织**按 ``identity_ref`` 构造**（此前固定
    ``roles=("purchaser",)`` ⇒ 8 道 ``role=legal`` 题实际以 purchaser
    执行）。真实授权面（DB 用户 / 可撤权）仍须 B02 的 identity 映射 +
    D01 隔离身份（见 :func:`_resolveEvalUser`；未提供映射时保持构造身份
    并清楚登记，不冒充真实授权面）。
    """
    from app.dependencies import CurrentUser

    identity = parseIdentity(sample.identityRef)
    role = identity.role or "purchaser"
    rawOrg = identity.org or "A"
    parts = [part.strip() for part in rawOrg.replace(",", "+").split("+")]
    orgs = tuple(dict.fromkeys(part for part in parts if part)) or ("A",)
    userId = f"int03-eval-{sample.sampleId}"
    if identity.user:
        userId = f"{userId}:{identity.user}"
    return CurrentUser(
        userId=userId,
        tenantId="default",
        roles=(role,),
        departments=orgs,
        dbUserId=0,
        jti=None,
        tokenExp=None,
    )


async def _evalUser(
    session: Any,
    sample: FusionSample,
    *,
    identityMapPath: str = "",
) -> Any:
    """按 B02 真实身份映射解析（已合入且配置映射时）；否则回退构造身份。

    - B02 ``identity.resolveEvalUser`` 存在且配置了 ``V15_EVAL_IDENTITY_MAP``
      ⇒ 走真实 DB 用户/角色/组织，fail-closed（未映射/停用/撤权 ⇒ 抛错 ⇒
      上层记 BLOCKED，不回退伪造身份）；
    - 未配置映射（当前 main 尚未含 B02 模块 / D01 未提供真实身份）⇒
      返回按 ``identity_ref`` 构造的身份（R17-N2 修复），真实授权面仍记
      BLOCKED（O-12）。
    """
    # 显式参数（B02 贯通）优先于环境变量。
    mapPath = (
        identityMapPath or os.environ.get("V15_EVAL_IDENTITY_MAP", "") or ""
    ).strip()
    if not mapPath:
        # 未配置映射 ⇒ **不伪造身份**：由调用方决定是否改用构造身份
        # （见 :func:`_runOne`；构造身份只用于「无真实授权面」的诊断跑，
        #  且必须清楚登记，不冒充真实授权面）。
        raise RuntimeError(
            "未配置身份映射（identityMapPath / V15_EVAL_IDENTITY_MAP）"
            "⇒ 无法解析真实授权身份（fail-closed）"
        )
    try:
        from scripts.eval.fusion.identity import EvalIdentityError, resolveEvalUser
    except ImportError:
        # B02 模块尚未合入 ⇒ fail-closed：给了映射却无法解析不得静默回退。
        raise RuntimeError(
            "V15_EVAL_IDENTITY_MAP 已配置但 identity 模块不可用（B02 未合入）"
        ) from None
    try:
        return await resolveEvalUser(session, sample.identityRef, mapPath=mapPath)
    except EvalIdentityError:
        raise


#: 公开别名（CLI 与测试引用；实现见上）。
allowedCitations = _allowedCitations
injectedRefs = _injectedRefs
