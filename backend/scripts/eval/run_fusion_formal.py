"""V1.0 A03 · 正式计划执行 CLI（消费 A02 的 160 唯一键；独立于 A02 的 plan 命令）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.run_fusion_formal \
        --profile diagnostic8 --plan-rows <plan-rows.jsonl> \
        --plan-keys <plan-keys.jsonl> --out-dir <new-dir> \
        --db-url postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_a03 \
        --model-ref <model_name>

退出码与 ``run_fusion_v15`` 一致：``0`` 通过 / ``1`` 失败或缺键 /
``2`` 结构非法或拒绝覆盖 / ``3`` 业务未签认（正式口径阻塞，不执行）/
``4`` 依赖或模型不可用（只计预跑）。

纪律：
- 不给 ``|| echo`` 吞码；每个步骤写 ``run-steps.jsonl``（含退出码）；
- 输出目录默认拒绝覆盖（``--resume`` 才追加；重试用 ``--retry-failed`` 另记 attempt>=2）；
- 正式口径业务未签认时**不连接模型、不写主记录**；
- 业务查询只读（沿用既有 ``_runOne`` / 只读守卫）；不写生产库。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from scripts.eval.fusion.generation import GenerationError, resolveModelBinding
from scripts.eval.fusion.policy_fixture import installSearchStub
from scripts.eval.fusion.procurement_db_fixture import (
    procurementFixtureSha256,
    seedProcurementFixture,
)
from scripts.eval.fusion.v15_exit import (
    EXIT_BLOCKED,
    EXIT_FAIL,
    EXIT_NO_APPROVAL,
    EXIT_OK,
    EXIT_REFUSED,
)
from scripts.eval.fusion.v15_io import writeJson
from scripts.eval.fusion.v15_runner_docs import (
    _runOne,
    currentGitSha,
    environmentLabel,
    ruleTraceOf,
    seedForSample,
    stubForSample,
)
from scripts.eval.fusion.v152_formal_run import (
    PlanPreparation,
    executePlan,
    prepareFormalPlan,
    resolveProfile,
)
from scripts.eval.run_fusion import ConfigRefusedError, resolveDbUrl

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "fusion"
_DEFAULT_CASES = str(_FIXTURE_DIR / "cases.jsonl")
_DEFAULT_MODEL = "Qwen3.8-27B-4bit"


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="V1.0 A03 正式计划执行器")
    parser.add_argument("--plan-rows", required=True, help="A02 plan-rows.jsonl")
    parser.add_argument("--plan-keys", default="", help="A02 plan-keys.jsonl")
    parser.add_argument("--plan-summary", default="", help="A02 plan-summary.json")
    parser.add_argument(
        "--profile",
        default="formal40",
        choices=["diagnostic8", "formal40", "explore"],
        help="执行口径（与 A02 plan 同口径）",
    )
    parser.add_argument("--cases", default=_DEFAULT_CASES, help="题库 jsonl（非诊断口径）")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--db-url", default=os.environ.get("TEST_DATABASE_URL", ""))
    parser.add_argument("--model-ref", default=_DEFAULT_MODEL)
    parser.add_argument("--batch", default="")
    parser.add_argument("--candidate-version", default="")
    parser.add_argument("--approved-rules", default="")
    parser.add_argument(
        "--doc-scenario",
        default="normal",
        choices=["normal", "conflict", "no-hit"],
    )
    parser.add_argument("--resume", action="store_true", help="向既有结果目录追加")
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="对既有失败主记录另记重试（attempt>=2，不覆盖主记录）",
    )
    return parser


def _runDirBlocked(outDir: Path, resume: bool) -> bool:
    if resume:
        return False
    return any(
        (outDir / name).exists()
        for name in ("runs.jsonl", "results.jsonl", "formal-run-summary.json")
    )


def _readJsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            text = raw.strip()
            if not text:
                continue
            payload = json.loads(text)
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def _writeSteps(path: Path, steps: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for step in steps:
            handle.write(json.dumps(step, ensure_ascii=False) + "\n")


def _baseSummary(preparation: PlanPreparation, args: argparse.Namespace) -> dict[str, Any]:
    keys = [
        f"{row.get('case_id')}#{row.get('mode')}"
        for row in preparation.rows
    ]
    return {
        "profile": preparation.profile.name,
        "official": preparation.profile.official,
        "require_approval": preparation.profile.requireApproval,
        "plan_rows": str(args.plan_rows),
        "plan_keys": str(args.plan_keys),
        "plan_summary": str(args.plan_summary),
        "expected_key_count": len(keys),
        "expected_plan_keys": keys,
        "unique_key_count": len(set(keys)),
        "sha": currentGitSha(),
        "batch": args.batch,
        "candidate_version": args.candidate_version or args.batch,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def _finish(
    outDir: Path,
    steps: list[dict[str, Any]],
    summary: dict[str, Any],
    exitCode: int,
    status: str,
) -> int:
    _writeSteps(outDir / "run-steps.jsonl", steps)
    summary["status"] = status
    summary["exit_code"] = exitCode
    writeJson(outDir / "formal-run-summary.json", summary)
    print(f"结论：{status}（退出码 {exitCode}）")
    print(f"输出目录：{outDir}")
    return exitCode


async def _execute(
    args: argparse.Namespace,
    outDir: Path,
    preparation: PlanPreparation,
    steps: list[dict[str, Any]],
    summary: dict[str, Any],
) -> int:
    url = resolveDbUrl(args.db_url)
    os.environ["DATABASE_URL"] = url
    batch = args.batch or f"v10-a03-{preparation.profile.name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    candidateVersion = args.candidate_version or batch
    sha = currentGitSha()
    environment = environmentLabel(url)
    fixtureHash = procurementFixtureSha256()
    ruleTrace = ruleTraceOf(args.approved_rules or "")
    summary.update(
        {
            "batch": batch,
            "candidate_version": candidateVersion,
            "sha": sha,
            "environment": environment,
            "fixture_hash": fixtureHash,
            "model_ref": args.model_ref,
        }
    )
    runsPath = outDir / "runs.jsonl"
    resultsPath = outDir / "results.jsonl"
    existingRecords = _readJsonl(runsPath) if args.resume else []
    engine = create_async_engine(url)
    try:
        async with AsyncSession(engine) as session:
            try:
                binding = await resolveModelBinding(session, args.model_ref)
            except GenerationError as exc:
                steps.append(
                    {"step": "model_binding", "exit_code": EXIT_BLOCKED, "detail": str(exc)}
                )
                print(f"模型不可用：{exc}", file=sys.stderr)
                print("结论：**真实模型不可用 ⇒ 本轮只计预跑，不得计正式得分**")
                return _finish(outDir, steps, summary, EXIT_BLOCKED, "BLOCKED_MODEL")
            from app.domain.models import LlmConfig
            from app.infrastructure.llm.factory import createClient

            config = (
                await session.execute(
                    select(LlmConfig).where(LlmConfig.id == binding.configId)
                )
            ).scalar_one()
            client = createClient(config)
            if client is None:
                steps.append(
                    {"step": "model_binding", "exit_code": EXIT_BLOCKED, "detail": "无可用密钥"}
                )
                return _finish(outDir, steps, summary, EXIT_BLOCKED, "BLOCKED_MODEL")
            steps.append(
                {
                    "step": "model_binding",
                    "exit_code": EXIT_OK,
                    "detail": f"model_ref={binding.modelRef} config_id={binding.configId}",
                }
            )
            summary["model_ref"] = binding.modelRef
            async def runner(
                key: str, row: dict[str, Any]
            ) -> tuple[dict[str, Any], dict[str, Any]]:
                sample = preparation.samplesByKey[key]
                mode = str(row.get("mode") or "")
                attempt = int(row.get("_attempt") or 1)
                # 按样本播种（文档目录行 + 数据夹具），**在执行该样本前**，
                # 与 runGenerate 同口径（避免把最后一个样本的夹具状态套用到
                # 前面的 SAME-DAY 等覆盖样本）。
                await seedForSample(session, sample)
                if sample.hasDataQuery:
                    await seedProcurementFixture(url, sample.fixtureOverrides or None)
                restoreSearch = installSearchStub(
                    stubForSample(sample, args.doc_scenario)
                )
                try:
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
                        attempt=attempt,
                    )
                finally:
                    restoreSearch()
                return record.toDict(), resultRow

            outcome = await executePlan(
                preparation,
                runner=runner,
                existingRecords=existingRecords,
                retryFailed=bool(args.retry_failed),
            )
            with runsPath.open("a", encoding="utf-8") as runsHandle, resultsPath.open(
                "a", encoding="utf-8"
            ) as resultsHandle:
                for record in outcome["new_records"]:
                    runsHandle.write(
                        json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
                    )
                for resultRow in outcome["new_results"]:
                    resultsHandle.write(
                        json.dumps(resultRow, ensure_ascii=False) + "\n"
                    )
    finally:
        await engine.dispose()

    statusCounts = outcome["status_counts"]
    summary.update(
        {
            "main_record_count": len(outcome["present_keys"]),
            "missing_key_count": len(outcome["missing_keys"]),
            "missing_keys": outcome["missing_keys"],
            "executed_key_count": len(outcome["executed_keys"]),
            "retry_key_count": len(outcome["retry_keys"]),
            "skipped_key_count": len(outcome["skipped_keys"]),
            "keys_match_plan": outcome["keys_match_plan"],
            "unique_execution_ids": outcome["unique_execution_ids"],
            "unique_session_ids": outcome["unique_session_ids"],
            "status_counts": statusCounts,
            "new_record_count": len(outcome["new_records"]),
        }
    )
    failed = int(statusCounts.get("FAIL") or 0)
    blocked = int(statusCounts.get("BLOCKED") or 0) + int(
        statusCounts.get("TIMEOUT") or 0
    )
    missing = len(outcome["missing_keys"])
    if outcome["new_records"] or outcome["missing_keys"]:
        if blocked:
            code = EXIT_BLOCKED
        elif failed or missing:
            code = EXIT_FAIL
        else:
            code = EXIT_OK
    else:
        code = EXIT_OK if outcome["keys_match_plan"] else EXIT_FAIL
    steps.append(
        {
            "step": "execute",
            "exit_code": code,
            "detail": (
                f"main={len(outcome['present_keys'])} missing={missing} "
                f"status={statusCounts}"
            ),
        }
    )
    return _finish(outDir, steps, summary, code, "COMPLETED")


async def _run(args: argparse.Namespace) -> int:
    outDir = Path(args.out_dir)
    if _runDirBlocked(outDir, bool(args.resume)):
        print(
            f"拒绝执行：输出目录已有结果且未指定 --resume：{outDir}（拒绝覆盖既有证据）",
            file=sys.stderr,
        )
        return EXIT_REFUSED
    try:
        resolveProfile(args.profile)
    except KeyError as exc:
        print(f"拒绝执行：{exc}", file=sys.stderr)
        return EXIT_REFUSED
    outDir.mkdir(parents=True, exist_ok=True)
    steps: list[dict[str, Any]] = []
    preparation = prepareFormalPlan(
        planRowsPath=args.plan_rows,
        casesPath=args.cases,
        profileName=args.profile,
        planKeysPath=args.plan_keys or "",
        planSummaryPath=args.plan_summary or "",
    )
    summary = _baseSummary(preparation, args)
    summary["business_blockers"] = list(preparation.businessBlockers)
    if preparation.structuralErrors:
        steps.append(
            {
                "step": "plan_validate",
                "exit_code": EXIT_REFUSED,
                "detail": "; ".join(preparation.structuralErrors),
            }
        )
        for item in preparation.structuralErrors:
            print(f"拒绝执行：{item}", file=sys.stderr)
        return _finish(outDir, steps, summary, EXIT_REFUSED, "REFUSED")
    steps.append(
        {
            "step": "plan_validate",
            "exit_code": EXIT_OK,
            "detail": f"keys={len(preparation.rows)} unique=ok",
        }
    )
    if preparation.businessBlockers:
        for item in preparation.businessBlockers:
            print(f"业务阻断：{item}")
        steps.append(
            {
                "step": "business_gate",
                "exit_code": EXIT_NO_APPROVAL,
                "detail": "; ".join(preparation.businessBlockers),
            }
        )
        summary.update(
            {
                "main_record_count": 0,
                "missing_key_count": len(preparation.rows),
                "executed_key_count": 0,
                "keys_match_plan": False,
                "note": "业务未签认 ⇒ 正式驱动拒绝执行（未调用模型、未写主记录）",
            }
        )
        print(f"结论：**业务未签认 ⇒ 正式集合阻塞**（退出码 {EXIT_NO_APPROVAL}）")
        return _finish(outDir, steps, summary, EXIT_NO_APPROVAL, "BLOCKED_APPROVAL")
    steps.append(
        {"step": "business_gate", "exit_code": EXIT_OK, "detail": "approval/rules ok"}
    )
    try:
        return await _execute(args, outDir, preparation, steps, summary)
    except ConfigRefusedError as exc:
        print(f"拒绝执行：{exc}", file=sys.stderr)
        return EXIT_REFUSED


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
