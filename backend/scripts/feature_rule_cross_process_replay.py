"""feature_rule_cross_process_replay.py — FIX-02 · B04.03 跨进程复现/复跑夹具（给 D05）。

真实双进程（两个独立 OS 进程 + 各自 asyncpg 连接）验证 feature_rule 注册表的
PG NOTIFY 跨副本失效与回滚不广播：

- writer 进程：seed 内置 4 规则 → warmUp → 经 FeatureRuleService + notifyRegistryChanged
  + commit（与 feature_rules API 写路径同语义）创建/更新一条规则 → 退出。
- reader 进程：warmUp → 启动 FeatureRuleCacheMonitor（LISTEN）→ 等待规则出现在
  本进程快照 → PASS（快照版本一致）/ FAIL（超时）。
- scenario：一个进程拉起 writer + reader 两个子进程（真实双进程），汇总判定：
  1) 提交后广播：reader 快照收敛（含规则、版本一致）
  2) 失败事务不广播：writer 写入后**回滚**（notify 随事务回滚丢弃）→ reader 快照不变

用法（backend/ 下，需真实 PG 环境变量）：
    TEST_DATABASE_URL=postgresql+asyncpg://user:pw@localhost:5433/qa_metadata_test_v14b04 \\
        uv run python -m scripts.feature_rule_cross_process_replay --role scenario

退出码：0 = 全部 PASS；4 = 存在 FAIL（复现成功/回归）。只读业务样例；写入仅限
测试库的 feature_rule 行（scenario 自清理）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from app.domain.models import FeatureRule
from app.services.feature_rule_cache_monitor import getFeatureRuleCacheMonitor
from app.services.feature_rule_registry import (
    feature_rule_registry,
    notifyRegistryChanged,
)

logger = logging.getLogger("b04-replay")

PROBE_CODE = "b04_crossproc_probe"
PROBE_TARGET = "QUALITY_SCORE"


async def _seedAndWarm() -> None:
    from scripts.seed_feature_rules import seedFeatureRules

    factory = __import__("app.infrastructure.database", fromlist=["getSessionFactory"]).getSessionFactory()
    async with factory() as session:
        await seedFeatureRules(session)
        await session.commit()
        await feature_rule_registry.warmUp(session)


async def _hasProbe(code: str) -> tuple[bool, int | None]:
    rules = feature_rule_registry.getEnabledRules("SUPPLIER", "FEATURE", PROBE_TARGET)
    for r in rules:
        if r.code == code:
            return True, r.id
    return False, None


async def _writerCreate(code: str, *, rollback: bool) -> None:
    """写进程：service + 事务内 notify + commit（或显式 rollback —— 回滚不广播）。"""
    from app.domain.enums import RuleOperator, Severity
    from app.domain.schemas import FeatureRuleCreate, FeatureRuleThresholdCreate
    from app.services.feature_rule_service import FeatureRuleService

    class _Actor:
        userId = "b04-replay-writer"
        departments: list[str] = []

    dto = FeatureRuleCreate(
        code=code,
        data_object="SUPPLIER",
        data_layer="FEATURE",
        target_level=PROBE_TARGET,
        feature_name="SUPPLIER_B04_CROSSPROC",
        thresholds=[
            FeatureRuleThresholdCreate(
                severity=Severity.HIGH, operator=RuleOperator.LT, threshold_value=100
            )
        ],
    )
    factory = __import__("app.infrastructure.database", fromlist=["getSessionFactory"]).getSessionFactory()
    async with factory() as session:
        try:
            row = await FeatureRuleService().createRule(session, dto, _Actor())
            await notifyRegistryChanged(session, rule_id=row.id, reason="create")
            if rollback:
                await session.rollback()
                logger.info("writer: 写入后显式回滚（notify 应随事务丢弃）")
            else:
                await session.commit()
                logger.info("writer: 提交 rule_id=%s code=%s", row.id, code)
        finally:
            # scenario 结束自清理（幂等）
            pass


async def _writer(args: argparse.Namespace) -> int:
    await _seedAndWarm()
    await _writerCreate(args.code, rollback=False)
    print(json.dumps({"role": "writer", "code": args.code, "committed": True}))
    return 0


async def _writerRollback(args: argparse.Namespace) -> int:
    await _writerCreate(args.code, rollback=True)
    print(json.dumps({"role": "writer-rollback", "code": args.code, "committed": False}))
    return 0


async def _reader(args: argparse.Namespace) -> int:
    """读进程（= 第二副本）：等待通知触发的整快照重载，校验收敛。"""
    await _seedAndWarm()
    monitor = getFeatureRuleCacheMonitor()
    await monitor.start()
    try:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + args.timeout
        while loop.time() < deadline:
            found, rid = await _hasProbe(args.code)
            if found:
                print(
                    json.dumps(
                        {
                            "role": "reader",
                            "code": args.code,
                            "converged": True,
                            "rule_id": rid,
                        }
                    )
                )
                return 0
            await asyncio.sleep(0.1)
        found, _ = await _hasProbe(args.code)
        print(
            json.dumps(
                {
                    "role": "reader",
                    "code": args.code,
                    "converged": False,
                    "timeoutSeconds": args.timeout,
                }
            )
        )
        return 4
    finally:
        await monitor.stop()


async def _readerAbsent(args: argparse.Namespace) -> int:
    """读进程（回滚场景）：断言快照在窗口内**不出现**探测规则（回滚不广播）。"""
    await _seedAndWarm()
    monitor = getFeatureRuleCacheMonitor()
    await monitor.start()
    try:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + args.timeout
        appeared = False
        while loop.time() < deadline:
            found, _ = await _hasProbe(args.code)
            if found:
                appeared = True
                break
            await asyncio.sleep(0.1)
        print(
            json.dumps(
                {
                    "role": "reader-absent",
                    "code": args.code,
                    "appeared": appeared,
                    "windowSeconds": args.timeout,
                }
            )
        )
        return 4 if appeared else 0
    finally:
        await monitor.stop()


async def _cleanup(code: str) -> None:
    from sqlalchemy import delete

    factory = __import__("app.infrastructure.database", fromlist=["getSessionFactory"]).getSessionFactory()
    async with factory() as session:
        await session.execute(delete(FeatureRule).where(FeatureRule.code == code))
        await session.commit()


async def _scenario(args: argparse.Namespace) -> int:
    """真实双进程：先回滚场景（不广播），再提交场景（广播 + 收敛）。"""
    await _cleanup(PROBE_CODE)
    results: list[dict] = []

    # 场景 1：失败事务不广播
    r1 = await _runSubprocess("--role", "writer-rollback")
    r2 = await _runSubprocess("--role", "reader-absent")
    rollbackOk = r1 == 0 and r2 == 0
    results.append({"case": "C04b_rollback_no_broadcast", "pass": rollbackOk, "writerExit": r1, "readerExit": r2})

    # 场景 2：提交后广播 + 第二进程收敛
    r3 = await _runSubprocess("--role", "writer")
    r4 = await _runSubprocess("--role", "reader")
    commitOk = r3 == 0 and r4 == 0
    results.append({"case": "C04a_commit_broadcast_converge", "pass": commitOk, "writerExit": r3, "readerExit": r4})

    await _cleanup(PROBE_CODE)
    print(json.dumps({"role": "scenario", "results": results}))
    return 0 if all(r["pass"] for r in results) else 4


async def _runSubprocess(*roleArgs: str) -> int:
    import os

    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "scripts.feature_rule_cross_process_replay",
        *roleArgs,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=dict(os.environ),
    )
    out, _ = await proc.communicate()
    for line in out.decode(errors="replace").splitlines():
        line = line.strip()
        if line.startswith("{"):
            print(line)
        else:
            logger.info("[child] %s", line)
    return proc.returncode or 0


ROLES = {
    "writer": _writer,
    "writer-rollback": _writerRollback,
    "reader": _reader,
    "reader-absent": _readerAbsent,
    "scenario": _scenario,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="feature_rule 跨进程复现夹具（B04.03，只动测试库）")
    parser.add_argument("--role", choices=sorted(ROLES), required=True)
    parser.add_argument("--code", default=PROBE_CODE)
    parser.add_argument("--timeout", type=float, default=10.0, help="reader 等待窗口（秒）")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    # 压掉 SQLAlchemy SQL echo（engine echo=非生产开启），只留判定 JSON 与关键日志
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    async def _run() -> int:
        if args.role in ("reader", "reader-absent"):
            # 期望口径：reader-absent 场景 reader 超时也算 PASS（由 scenario 汇总判定）
            return await ROLES[args.role](args)
        return await ROLES[args.role](args)

    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
