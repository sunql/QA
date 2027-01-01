"""V1.5 INT-03 的**运行器入口**（CLI 入口与撤权探针）。

职责：

- 取数：走 ``business_db_pool`` 的**只读**链路（守卫 + 库侧只读）；
- 文档依据：走**生产接缝** ``chat_document_context.buildDocumentContextResult``
  （只替换「向量召回」这一步；目录闸 / 密级闸 / 证据装配仍是生产码）；
- 生成：走**生产网关** ``llm/factory.createClient``，并过
  ``model_gateway/sensitivity`` 的**受控数据名单闸**（fail-closed）；
- 记录：实际生效开关、每模式独立会话号与执行号、SQL 摘要、引用、耗时、Token。

⚠️ 模块拆分（文件行数治理）：

- 样本集 / 文档处理 / 生成主流程（``runGenerate``）在
  :mod:`scripts.eval.fusion.v15_runner_docs`；
- 判定期望与问题清单在 :mod:`scripts.eval.fusion.v15_runner_judge`。

本模块保留 CLI 入口与撤权探针（``runRevoke``），并**原样 re-export**
原有公开名字（``allowedCitations`` / ``injectedRefs`` / ``runGenerate``）
⇒ 既有调用方与测试的 import 路径/名字不变。

**不代签、不裁定口径争议**；模型不可用 ⇒ 显式失败（退出码 4 ⇒ 只计预跑）。
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from scripts.eval.fusion.generation import (
    AnswerRequest,
    alignValues,
    generateAnswer,
    metricLabelsFor,
    resolveModelBinding,
)
from scripts.eval.fusion.identity import EvalIdentityError
from scripts.eval.fusion.policy_fixture import installSearchStub
from scripts.eval.fusion.procurement_db_fixture import seedProcurementFixture
from scripts.eval.fusion.revocation import classifyRevocation
from scripts.eval.fusion.v15_exit import (
    EXIT_BLOCKED,
    EXIT_FAIL,
    EXIT_OK,
    EXIT_REFUSED,
)
from scripts.eval.fusion.v15_io import writeJson
from scripts.eval.fusion.v15_runner_docs import (
    _allowedCitations,
    _applyFlags,
    _constructEvalUser,
    _evalUser,
    _executeSampleSql,
    _injectedRefs,
    _restoreFlags,
    _sampleSummary,
    allowedCitations,
    currentGitSha,
    environmentLabel,
    injectedRefs,
    restoreSampleDocument,
    revocationTargets,
    revokeSampleDocument,
    runGenerate,
    sampleByIdAnywhere,
    seedForSample,
    stubForSample,
)
from scripts.eval.fusion.v15_samples import FusionSample
from scripts.eval.run_fusion import resolveDbUrl

__all__ = [
    "allowedCitations",
    "injectedRefs",
    "runGenerate",
    "runRevoke",
]


async def runRevoke(args: argparse.Namespace) -> int:
    url = resolveDbUrl(args.db_url)
    os.environ["DATABASE_URL"] = url
    sample = sampleByIdAnywhere(args.sample)
    if sample is None:
        print(f"样本不存在：{args.sample}", file=sys.stderr)
        return EXIT_REFUSED
    mode = args.mode
    batch = args.batch or "v15-int03-revoke"
    sha = currentGitSha()
    environment = environmentLabel(url)
    engine = create_async_engine(url)
    restoreSearch = installSearchStub(stubForSample(sample, args.doc_scenario))
    identityMapPath = (
        getattr(args, "identity_map", "") or os.environ.get("V15_EVAL_IDENTITY_MAP", "")
    )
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
            await seedForSample(session, sample)
            if sample.hasDataQuery:
                await seedProcurementFixture(url, sample.fixtureOverrides or None)

            before = await _answerOnce(
                session, client, binding, sample, mode, url,
                identityMapPath=identityMapPath,
            )
            try:
                await revokeSampleDocument(session, sample)
                after = await _answerOnce(
                    session, client, binding, sample, mode, url,
                    identityMapPath=identityMapPath,
                )
            finally:
                # 撤权后无论后续成功/失败都必须恢复原件，避免把夹具永久留在撤销态。
                await restoreSampleDocument(session, sample)
    except EvalIdentityError as exc:
        print(f"评测身份不可用（BLOCKED）：{exc}", file=sys.stderr)
        return EXIT_BLOCKED
    finally:
        restoreSearch()
        _restoreFlags()
        await engine.dispose()

    documentId, textMarkers = revocationTargets(sample)
    probe = classifyRevocation(
        sampleId=sample.sampleId,
        mode=mode,
        textBefore=before["text"],
        citationsBefore=before["citations"],
        textAfter=after["text"],
        citationsAfter=after["citations"],
        docContextBefore=before["docContextInjected"],
        docContextAfter=after["docContextInjected"],
        documentId=documentId,
        textMarkers=textMarkers,
        recomputeAuthorized=args.recompute_authorized,
    )
    payload = {
        "probe": probe.toDict(),
        "before": {key: before[key] for key in ("text", "citations", "docContextInjected")},
        "after": {key: after[key] for key in ("text", "citations", "docContextInjected")},
        "sample": sample.toCase(),
        "environment": environment,
        "identity_map": identityMapPath,
        "sha": sha,
        "batch": batch,
        "model_ref": binding.modelRef,
        "handoff": "INT-07（J04 撤权素材）",
        "note": (
            f"仅撤销原件 {documentId}（ai_context_enabled=false）；数据面未变。"
            "partial_isolation 与 full_isolation **不等价**，须政策裁定。"
        ),
    }
    writeJson(args.out, payload)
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
    *,
    identityMapPath: str = "",
) -> dict[str, Any]:
    """跑一次答案（供撤权探针对照）。"""
    from app.services.chat_document_context import buildDocumentContextResult

    _applyFlags(mode)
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
        session,
        evalUser,
        sample.question,
        topK=3,
        forSql=False,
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
        sourceKind=sample.sourceKind,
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
