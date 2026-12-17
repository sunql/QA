"""A05 四模式融合问答运行器 —— CLI 入口（V1.4 · P0-05）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.run_fusion plan  --out <slots.csv> [--modes 00,10,01,11]
    .venv/bin/python -m scripts.eval.run_fusion smoke --db-url <test-pg-url> \
        [--modes 00] [--samples D1,D2,...] [--batch <id>] [--out-dir <dir>] [--resume]
    .venv/bin/python -m scripts.eval.run_fusion diff  --runs <runs.jsonl> --out <mode-diff.csv>

退出码：

- ``0`` 全部通过（或 plan/diff 结构性成功）；
- ``1`` 存在 FAIL 主记录（期望 vs 实测不符）；
- ``2`` 拒绝执行（生产配置 / 非 `*_test*` 库 / 非回环主机）；
- ``3`` 基础设施失败（连不上测试库等）；
- ``4`` 存在 BLOCKED 主记录且无 PASS（依赖不可用）。

## 与 A04 工具的分工（直接消费，不重造）

- 题库/校验/评分：``scripts.eval.p1_09_review``（``score`` 只评业务已签核题；
  当前批准 = 0 ⇒ 正式评分阻塞，本运行器**不**代签、**不**产出正式分）；
- 主记录口径：``scripts.eval.fusion.main_record``（每版本每题每模式一条
  ``attempt==1`` 主记录；重试单列，不挑最高分）；
- 模式↔开关：``scripts.eval.fusion.mode_flags``（00/10/01/11 ↔
  ``CHAT_DOC_CONTEXT`` / ``CHAT_DOC_CONTEXT_SQL``，另记
  ``CHAT_DOC_CONTEXT_UNIFIED`` 是否真正命中统一适配器）。

## 隔离纪律

- 每模式独立会话号 + 独立执行号（``newExecutionId``）；缓存键含模式 ⇒
  **跨模式复用回答缓存结构上不可表达**（总控 §4）；
- 只连回环主机上的 ``qa_metadata_test*`` 库；``APP_ENV=production`` 直接拒绝；
- 冒烟只跑只读 SELECT（经 ``business_db_pool`` 只读守卫 + 库侧
  ``SET TRANSACTION READ ONLY`` 双重边界）。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from scripts.eval.fusion.main_record import (
    MAIN_RECORD_ATTEMPT,
    MainRecord,
    MainRecordLedger,
    RecordConflictError,
    loadLedgerFromjsonl,
    newExecutionId,
)
from scripts.eval.fusion.mode_flags import (
    FLAG_ANSWER,
    FLAG_SQL,
    FLAG_UNIFIED,
    flagsForMode,
    isUnifiedEngaged,
)
from scripts.eval.fusion.procurement_db_fixture import (
    SAMPLE_CHECKS,
    evaluateObserved,
    procurementFixtureSha256,
    seedProcurementFixture,
)
from scripts.eval.fusion.schema import MODES, buildPlanRows, loadCasesFile

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
EXIT_INFRA = 3
EXIT_BLOCKED = 4

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "fusion"
_DEFAULT_CASES = str(_FIXTURE_DIR / "cases.jsonl")

_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_TEST_DB_PATTERN_PREFIX = "qa_metadata_test"


class ConfigRefusedError(RuntimeError):
    """目标库/环境不满足隔离纪律 ⇒ 拒绝执行（退出码 2）。"""


# =============================================================================
# 环境守卫（生产拒绝）
# =============================================================================


def resolveDbUrl(explicit: str | None) -> str:
    """解析并校验目标库 URL：回环主机 + ``qa_metadata_test*`` 库名，否则拒绝。"""
    url = explicit or os.environ.get("TEST_DATABASE_URL") or ""
    if not url:
        raise ConfigRefusedError(
            "未提供 --db-url / TEST_DATABASE_URL：运行器必须显式指向专用测试库"
        )
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_HOSTS:
        raise ConfigRefusedError(
            f"拒绝非回环主机 {host!r}（隔离纪律：只允许 {_ALLOWED_HOSTS}）"
        )
    dbname = (parsed.path or "").lstrip("/")
    if not dbname.startswith(_TEST_DB_PATTERN_PREFIX):
        raise ConfigRefusedError(
            f"拒绝非测试库 {dbname!r}（只允许 {_TEST_DB_PATTERN_PREFIX}*）"
        )
    if os.environ.get("APP_ENV", "").lower() == "production":
        raise ConfigRefusedError("APP_ENV=production：运行器拒绝在生产环境执行")
    return url


def currentGitSha() -> str:
    """当前 HEAD SHA（主记录 ``sha``/``commit`` 用；失败如实写 unknown）。"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return result.stdout.strip()
    except Exception:  # noqa: BLE001 - 取不到 SHA 时如实记录，不阻断
        return "unknown"


def environmentLabel(url: str) -> str:
    """环境别名（``local-pg:<db>@<host>``；不含凭据）。"""
    parsed = urlparse(url)
    return f"local-pg:{(parsed.path or '').lstrip('/')}@{parsed.hostname}"


# =============================================================================
# plan：160 条主记录槽位（40 题 × 4 模式；非结果，仅计划）
# ==============================================================================


def _writeCsv(path: str, rows: list[dict[str, Any]], headers: list[str]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def commandPlan(args: argparse.Namespace) -> int:
    loaded = loadCasesFile(args.cases)
    cases = [c for c in loaded[0] if isinstance(c, dict)]
    modes = tuple(m.strip() for m in args.modes.split(",") if m.strip())
    for mode in modes:
        if mode not in MODES:
            print(f"模式编号非法：{mode}（允许 {MODES}）", file=sys.stderr)
            return EXIT_REFUSED
    rows = buildPlanRows(cases, modes=modes)
    outRows = [
        {
            "batch": args.batch,
            "question_id": row["case_id"],
            "case_id": row["case_id"],
            "mode": row["mode"],
            "attempt": MAIN_RECORD_ATTEMPT,
            "expected_decision": row["expected_decision"],
            "review_status": row["review_status"],
            "identity_ref": row["identity_ref"],
            "as_of": row["as_of"],
            "snapshot": row["snapshot"],
            "status": "planned",
            "main_record": "missing",
            "note": "唯一主记录槽位（40 题 × 4 模式 = 160 条）；正式成绩依赖 A04 批准集",
        }
        for row in rows
    ]
    _writeCsv(args.out, outRows, list(outRows[0].keys()))
    print(f"主记录槽位：{len(outRows)} 行（题数 {len(cases)} × 模式 {len(modes)}）")
    print(f"输出：{args.out}")
    return EXIT_OK


# =============================================================================
# smoke：D1–D7 × 指定模式实跑（真实 PG + 只读守卫）
# ==============================================================================


def _flagsInEffect(mode: str) -> dict[str, str]:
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


def _sqlDigest(check) -> str:
    import hashlib

    joined = "\n".join(query.sql for query in check.queries)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _buildRecord(
    *,
    check,
    mode: str,
    batch: str,
    sha: str,
    environment: str,
    fixtureHash: str,
    observed: dict[str, Any],
    ok: bool,
    latencyMs: int,
    error: str,
    detail: str,
    replayCommand: str,
) -> MainRecord:
    flags = _flagsInEffect(mode)
    if error:
        status = "BLOCKED"
        outcome = f"基础设施/依赖不可用：{error}"
    elif ok:
        status = "PASS"
        outcome = "期望 vs 实测一致（真实 PG 只读链路）"
    else:
        status = "FAIL"
        outcome = f"期望 vs 实测不符：{detail}"
    expected: dict[str, Any] = {}
    for query in check.queries:
        expected[query.alias] = query.expected
    return MainRecord(
        batch=batch,
        sha=sha,
        question_id=check.questionId,
        mode=mode,
        principal_alias=check.principalAlias,
        snapshot_hash=f"PROC-{check.sampleId}@2026-12-14",
        flags_effective=flags,
        execution_id=newExecutionId(),
        sql_digest=_sqlDigest(check),
        evidence_ids=check.evidenceRefs,
        outcome=outcome,
        latency_ms=latencyMs,
        task_id="A05",
        case_id=check.sampleId,
        commit=sha,
        environment=environment,
        fixture_hash=fixtureHash,
        expected=expected,
        observed=observed,
        status=status,
        evidence=(replayCommand,),
        owner="a05-owner",
        unified_adapter_engaged=isUnifiedEngaged(flags),
        error=error,
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


async def _executeCheck(url: str, check) -> tuple[bool, dict[str, Any], str]:
    """真实执行：播种夹具 → 只读守卫 + 库侧只读 → 逐查询取数 → 对照期望。

    返回 ``(是否一致, 观测摘要, 不一致说明)``。
    """
    from app.infrastructure.business_db_pool import build_adapter
    from app.infrastructure.request_scope import RequestScope, resetScope, setScope

    await seedProcurementFixture(url)
    adapter = build_adapter(
        dsType="postgresql",
        host=urlparse(url).hostname or "localhost",
        port=urlparse(url).port or 5433,
        database=(urlparse(url).path or "").lstrip("/"),
        username=urlparse(url).username or "",
        password=urlparse(url).password or "",
    )
    token = setScope(RequestScope(scope_kind="system", application="v14a05-fusion-smoke"))
    try:
        observedRows: dict[str, Any] = {}
        for query in check.queries:
            observedRows[query.alias] = await adapter.execute_read_only(query.sql)
        ok, observed, detail = evaluateObserved(check, observedRows)
        return ok, observed, detail
    finally:
        resetScope(token)
        await adapter.dispose()


async def _runSmoke(args: argparse.Namespace) -> int:
    url = resolveDbUrl(args.db_url)
    # 隔离纪律：运行器进程内一切旁路写入（如 execute_read_only 成功后的
    # best-effort SQL_QUERY evidence 调度）都必须落在**同一个专用测试库**，
    # 绝不允许按进程默认 DATABASE_URL 打到开发/生产库。
    os.environ["DATABASE_URL"] = url
    modes = tuple(m.strip() for m in args.modes.split(",") if m.strip())
    for mode in modes:
        if mode not in MODES:
            print(f"模式编号非法：{mode}（允许 {MODES}）", file=sys.stderr)
            return EXIT_REFUSED
    wanted = {s.strip().upper() for s in args.samples.split(",") if s.strip()}
    checks = tuple(c for c in SAMPLE_CHECKS if not wanted or c.sampleId in wanted)
    if not checks:
        print(f"没有匹配的样例：{sorted(wanted)}（可用 D1–D7）", file=sys.stderr)
        return EXIT_REFUSED

    batch = args.batch or f"smoke-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    sha = currentGitSha()
    environment = environmentLabel(url)
    fixtureHash = procurementFixtureSha256()
    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)
    runsPath = outDir / "runs.jsonl"

    ledger = MainRecordLedger()
    if args.resume and runsPath.is_file():
        ledger = loadLedgerFromjsonl(str(runsPath))
    elif runsPath.is_file() and not args.resume:
        # 非 resume：拒绝覆盖既有批次结果（防误覆盖失败现场）
        print(f"输出已存在且未指定 --resume：{runsPath}", file=sys.stderr)
        return EXIT_REFUSED

    pending = [
        (check, mode)
        for check in checks
        for mode in modes
        if not ledger.hasMainRecord(batch, check.questionId, mode)
    ]
    skipped = len(checks) * len(modes) - len(pending)

    replayCommand = (
        "cd backend && .venv/bin/python -m scripts.eval.run_fusion smoke "
        f"--db-url <TEST_DATABASE_URL> --modes {','.join(modes)} "
        f"--samples {','.join(sorted({c.sampleId for c in checks}))} "
        f"--batch {batch} --out-dir {args.out_dir} --resume"
    )

    passed = failed = blocked = 0
    with runsPath.open("a", encoding="utf-8") as handle:
        for check, mode in pending:
            started = time.monotonic()
            error = ""
            ok = False
            observed: dict[str, Any] = {}
            detail = ""
            try:
                ok, observed, detail = await _executeCheck(url, check)
            except Exception as exc:  # noqa: BLE001 - 依赖失败 ⇒ BLOCKED 主记录
                error = f"{type(exc).__name__}: {exc}"
            latencyMs = int((time.monotonic() - started) * 1000)
            record = _buildRecord(
                check=check,
                mode=mode,
                batch=batch,
                sha=sha,
                environment=environment,
                fixtureHash=fixtureHash,
                observed=_jsonSafe(observed),
                ok=ok,
                latencyMs=latencyMs,
                error=error,
                detail=detail,
                replayCommand=replayCommand,
            )
            ledger.register(record)
            handle.write(record.tojsonl() + "\n")
            handle.flush()
            marker = {"PASS": "+", "FAIL": "x", "BLOCKED": "!"}[record.status]
            print(f"[{marker}] {check.questionId} #{mode} {record.outcome}")
            if record.status == "PASS":
                passed += 1
            elif record.status == "FAIL":
                failed += 1
            else:
                blocked += 1

    print(f"批次：{batch}；PASS {passed} / FAIL {failed} / BLOCKED {blocked}；续跑跳过 {skipped}")
    print(f"主记录：{runsPath}（唯一键 = batch + question_id + mode，attempt==1）")
    if passed == 0 and blocked > 0:
        return EXIT_BLOCKED
    if failed > 0:
        return EXIT_FAIL
    if blocked > 0:
        return EXIT_BLOCKED
    return EXIT_OK


def _jsonSafe(value: Any) -> Any:
    """观测值 JSON 化（Decimal/date 等按字符串；不可序列化类型如实标注）。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {key: _jsonSafe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonSafe(item) for item in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


# =============================================================================
# diff：模式间对照 → mode-diff.csv（A05.04）
# ==============================================================================


def commandDiff(args: argparse.Namespace) -> int:
    ledger = loadLedgerFromjsonl(args.runs)
    byQuestion: dict[str, dict[str, MainRecord]] = {}
    for record in ledger.mainRecords:
        byQuestion.setdefault(record.question_id, {})[record.mode] = record

    rows: list[dict[str, Any]] = []
    for questionId, byMode in sorted(byQuestion.items()):
        baseline = byMode.get("00")
        if baseline is None:
            rows.append(
                {
                    "question_id": questionId,
                    "comparison": "10_vs_00;01_vs_00;11_vs_00",
                    "verdict": "NA",
                    "detail": "缺 00 基线主记录（不得判同/判异）",
                }
            )
            continue
        for other in ("10", "01", "11"):
            record = byMode.get(other)
            if record is None:
                rows.append(
                    {
                        "question_id": questionId,
                        "comparison": f"{other}_vs_00",
                        "verdict": "NA",
                        "detail": "缺该模式主记录",
                    }
                )
                continue
            sameValues = _observedEqual(baseline.observed, record.observed)
            sameSql = baseline.sql_digest == record.sql_digest
            if other == "10":
                # A05-C02：条款增强不改数值 ⇒ 10 vs 00 数值必须一致
                verdict = "SAME" if sameValues else "DIFF"
                detail = "数值一致" if sameValues else "数值差异（10 模式不得改数值）"
            elif other == "01":
                # 01 仅计划增强：冒烟无生效批准规则 ⇒ SQL 应一致；有批准规则才可改
                verdict = "SAME" if sameSql else "DIFF"
                detail = (
                    "SQL 一致（无生效批准规则）" if sameSql else "SQL 变化（须核对生效批准规则）"
                )
            else:
                verdict = "SAME" if sameValues and sameSql else "DIFF"
                detail = "与 00 一致" if verdict == "SAME" else "与 00 存在差异"
            rows.append(
                {
                    "question_id": questionId,
                    "comparison": f"{other}_vs_00",
                    "verdict": verdict,
                    "detail": detail,
                    "sha": record.sha,
                    "flags_00": json.dumps(baseline.flags_effective, ensure_ascii=False, sort_keys=True),
                    "flags_other": json.dumps(record.flags_effective, ensure_ascii=False, sort_keys=True),
                }
            )
    _writeCsv(args.out, rows, list(rows[0].keys()))
    print(f"模式对照行数：{len(rows)}；输出：{args.out}")
    return EXIT_OK


def _observedEqual(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """观测摘要等值（逐别名逐键；缺失别名视为不等，不静默判同）。"""
    if set(a) != set(b):
        return False
    return all(a[alias] == b[alias] for alias in a)


# =============================================================================
# CLI
# ==============================================================================


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A05 四模式融合问答运行器（V1.4）")
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="160 条主记录槽位（40 题 × 4 模式，计划非结果）")
    plan.add_argument("--out", required=True)
    plan.add_argument("--cases", default=_DEFAULT_CASES)
    plan.add_argument("--modes", default=",".join(MODES))
    plan.add_argument("--batch", default="formal-40x4")
    plan.set_defaults(func=commandPlan)

    smoke = sub.add_parser("smoke", help="D1–D7 固定样例 × 指定模式实跑（真实 PG）")
    smoke.add_argument("--db-url", default=os.environ.get("TEST_DATABASE_URL", ""))
    smoke.add_argument("--modes", default="00")
    smoke.add_argument("--samples", default="D1,D2,D3,D4,D5,D6,D7")
    smoke.add_argument("--batch", default="")
    smoke.add_argument(
        "--out-dir",
        default=str(Path(__file__).parents[1] / "eval" / "results" / "fusion"),
    )
    smoke.add_argument(
        "--resume",
        action="store_true",
        help="断点续跑：已有主记录的（批次, 题号, 模式）跳过，不覆盖失败",
    )
    smoke.set_defaults(func=lambda a: asyncio.run(_runSmoke(a)))

    diff = sub.add_parser("diff", help="模式间对照（10/01/11 vs 00）→ mode-diff.csv")
    diff.add_argument("--runs", required=True)
    diff.add_argument("--out", required=True)
    diff.set_defaults(func=commandDiff)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigRefusedError as exc:
        print(f"拒绝执行：{exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RecordConflictError as exc:
        print(f"主记录结构冲突：{exc}", file=sys.stderr)
        return EXIT_REFUSED


if __name__ == "__main__":
    raise SystemExit(main())
