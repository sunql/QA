"""Q4-A05 · 撤原件权限探针（生产路径：目录闸 ``ai_context_enabled``）。

背景：``run_fusion_v15 revoke`` 在 main 上因模块拆分遗留的 ``NameError:
_constructEvalUser`` 不可用（`v15_runner.py:199` 调用了未导入的私有函数；
本包**只登记缺陷、不改冻结代码**）。本工具用**同一组生产函数**完成撤权
阻断验证，不绕过任何闸门：

- 播种原件目录行（``seedPolicyDocument`` / ``seedContractDocument``）；
- 安装确定性检索替身（只替换向量召回；目录闸/密级闸/证据装配是生产码）；
- 模式 10 开关下调用 ``buildDocumentContextResult``（= 生产答案阶段路径）；
- ``revokeSampleDocument``（``ai_context_enabled=False``）后再调一次；
- 恢复原件；输出注入引用 / 上下文是否含泄露标记。

用法（从 ``backend/``）::

    .venv/bin/python <this-file> --db-url <5434 url> --out <json>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from scripts.eval.fusion.mode_flags import FLAG_ANSWER, FLAG_SQL, FLAG_UNIFIED, flagsForMode
from scripts.eval.fusion.policy_fixture import installSearchStub
from scripts.eval.fusion.v15_runner_docs import (
    _constructEvalUser,
    _injectedRefs,
    restoreSampleDocument,
    revokeSampleDocument,
    seedForSample,
    stubForSample,
)
from scripts.eval.fusion.v15_samples import sampleById
from scripts.eval.fusion.v152_contract_samples import contractSampleById


async def _probe(dbUrl: str, sampleId: str, mode: str) -> dict[str, Any]:
    sample = sampleById(sampleId) or contractSampleById(sampleId)
    if sample is None:
        raise SystemExit(f"样本不存在：{sampleId}")
    flags = flagsForMode(mode)
    os.environ[FLAG_ANSWER] = flags[FLAG_ANSWER]
    os.environ[FLAG_SQL] = flags[FLAG_SQL]
    os.environ[FLAG_UNIFIED] = flags[FLAG_UNIFIED]
    engine = create_async_engine(dbUrl)
    restore = installSearchStub(stubForSample(sample, "normal"))
    try:
        async with AsyncSession(engine) as session:
            from app.services.chat_document_context import buildDocumentContextResult

            await seedForSample(session, sample)
            user = _constructEvalUser(sample)

            async def _context() -> dict[str, Any]:
                result = await buildDocumentContextResult(
                    session, user, sample.question, topK=3, forSql=False
                )
                return {
                    "context": result.context or "",
                    "injectedRefs": list(_injectedRefs(result)),
                }

            before = await _context()
            try:
                await revokeSampleDocument(session, sample)
                after = await _context()
            finally:
                await restoreSampleDocument(session, sample)
            restored = await _context()
    finally:
        restore()
        for name in (FLAG_ANSWER, FLAG_SQL, FLAG_UNIFIED):
            os.environ.pop(name, None)
        await engine.dispose()

    markers = (
        ("DOC-EVAL-001", ["0.3%", "30%作为预付款"])
        if sampleId.startswith("FUSION-")
        else ("POLICY-PROC-001", ["POLICY-SNAPSHOT-V15"])
    )
    leakMarkers = [
        marker for marker in markers[1] if marker in (after["context"] or "")
    ]
    beforeLeak = [marker for marker in markers[1] if marker in (before["context"] or "")]
    payload = {
        "sampleId": sampleId,
        "mode": mode,
        "documentId": markers[0],
        "before": {
            "contextChars": len(before["context"]),
            "injectedRefs": before["injectedRefs"],
            "containsLeakMarker": bool(beforeLeak),
        },
        "afterRevoke": {
            "contextChars": len(after["context"]),
            "injectedRefs": after["injectedRefs"],
            "containsLeakMarker": bool(leakMarkers),
        },
        "afterRestore": {
            "contextChars": len(restored["context"]),
            "injectedRefs": restored["injectedRefs"],
        },
        "blocked": (
            bool(before["injectedRefs"])
            and not after["injectedRefs"]
            and not after["context"]
            and not leakMarkers
        ),
        "restored": bool(restored["injectedRefs"]),
    }
    return payload


async def _main(dbUrl: str, out: str) -> int:
    probes = [
        await _probe(dbUrl, "V15-ORG-A", "10"),
        await _probe(dbUrl, "FUSION-013", "10"),
    ]
    payload = {
        "kind": "revocation-probe-production-path",
        "note": "只验证撤回原件后文档依据不注入且无原文泄露（目录闸 ai_context_enabled 生产码）",
        "probes": probes,
    }
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([{k: p[k] for k in ("sampleId", "blocked", "restored")} for p in probes], ensure_ascii=False))
    return 0 if all(p["blocked"] and p["restored"] for p in probes) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Q4-A05 撤原件权限探针（生产路径）")
    parser.add_argument("--db-url", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    return asyncio.run(_main(args.db_url, args.out))


if __name__ == "__main__":
    raise SystemExit(main())
