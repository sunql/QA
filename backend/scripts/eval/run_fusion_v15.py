"""V1.5 INT-03 四模式融合评测 CLI（真实模型 + 撤权 + 退化）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.run_fusion_v15 roster   --out-dir <dir>
    .venv/bin/python -m scripts.eval.run_fusion_v15 samples  --out <cases.jsonl>
    .venv/bin/python -m scripts.eval.run_fusion_v15 generate --db-url <url> \
        --model-ref <model_name> --modes 00,10,01,11 --out-dir <dir>
    .venv/bin/python -m scripts.eval.run_fusion_v15 revoke  --db-url <url> \
        --model-ref <model_name> --sample V15-ORG-A --mode 10 --out <j04.json>
    .venv/bin/python -m scripts.eval.run_fusion_v15 degrade --results <results.jsonl> \
        --out <degradation.csv>
    .venv/bin/python -m scripts.eval.run_fusion_v15 diff    --runs <runs.jsonl> \
        --out <mode-diff.csv>
    .venv/bin/python -m scripts.eval.run_fusion_v15 score   --results <results.jsonl> \
        --out <score.json>
    .venv/bin/python -m scripts.eval.run_fusion_v15 plan \
        --profile formal40 --out-dir <dir> \
        --approved-rules <R13 approved-rules.json> \
        --candidate-version <sha> --model-ref <model>

## 子命令与任务书对应

| 子命令 | 任务 | 验收编号 | 实现模块 |
|---|---|---|---|
| ``roster`` | T02 校验名册（逐题绑定 / 未绑定项 / 12 项争议处置） | INT-03.C01 | ``fusion/v15_commands`` |
| ``samples`` | 导出 V1.5 运行样本（``fusion-case-v1`` 形状） | — | ``fusion/v15_commands`` |
| ``generate`` | T03/T04/T05 四模式真实模型跑 | C02 / C03 / C04 | ``fusion/v15_runner`` |
| ``revoke`` | T04 撤权探针（J04 样本） | INT-03.C03 | ``fusion/v15_runner`` |
| ``degrade`` | T07 三类退化注入与阻断判定 | INT-03.C06 | ``fusion/v15_commands`` |
| ``diff`` | T05 模式对照（10/01/11 vs 00） | INT-03.C04 | ``fusion/v15_commands`` |
| ``score`` | 评分（**只评业务已签核题**） | G2 口径 | ``fusion/v15_commands`` |
| ``plan`` | **A02**：正式 28×4 计划闸门（执行前校验 112 唯一键） | G2 前置 | ``fusion/v152_formal_plan_cmd`` |

## 退出码

- ``0`` 通过；
- ``1`` 失败（期望 vs 实测不符 / 退化未被阻断 / 模式对照出现差异）；
- ``2`` 拒绝执行（生产配置 / 非测试库 / 非法模式 / 拒绝覆盖既有结果）；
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
import os
import sys
from pathlib import Path

from scripts.eval.fusion.schema import MODES
from scripts.eval.fusion.v15_commands import (
    commandApprovedRoster,
    commandDegrade,
    commandDiff,
    commandModeResults,
    commandRoster,
    commandSamples,
    commandScore,
)
from scripts.eval.fusion.v15_exit import (
    EXIT_BLOCKED,
    EXIT_REFUSED,
)
from scripts.eval.fusion.v15_runner import runGenerate, runRevoke
from scripts.eval.fusion.v152_formal_plan_cmd import commandFormalPlan
from scripts.eval.run_fusion import ConfigRefusedError

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "fusion"
_DEFAULT_CASES = str(_FIXTURE_DIR / "cases.jsonl")
_DEFAULT_ROSTER = str(_FIXTURE_DIR / "roster.jsonl")
_DEFAULT_PLANS = str(_FIXTURE_DIR / "plans.jsonl")
_DEFAULT_MODEL = "Qwen3.8-27B-4bit"


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="V1.5 INT-03 四模式融合评测")
    parser.add_argument("--cases", default=_DEFAULT_CASES, help="题库 jsonl")
    parser.add_argument("--roster", default=_DEFAULT_ROSTER, help="名册 jsonl")
    parser.add_argument("--today", default="", help="签核有效期判定基准日")
    parser.add_argument("--sample-fingerprint", default="", help="当前样本指纹")
    sub = parser.add_subparsers(dest="command", required=True)

    roster = sub.add_parser("roster", help="T02 名册校验（绑定 / 未绑定 / 争议）")
    roster.add_argument("--out-dir", required=True)
    roster.add_argument(
        "--runs",
        default="",
        help="本轮主记录 jsonl（给出 ⇒ 名册带实测列）",
    )
    roster.set_defaults(func=commandRoster)

    approved = sub.add_parser(
        "approved-roster", help="V1.5.2 实际名册（approved-roster.csv）"
    )
    approved.add_argument("--out", required=True)
    approved.add_argument(
        "--runs", default="", help="本轮主记录 jsonl（给出 ⇒ 名册带实测列）"
    )
    approved.set_defaults(func=commandApprovedRoster)

    modeResults = sub.add_parser(
        "mode-results", help="V1.5.2 四模式结果表（mode-results.csv）"
    )
    modeResults.add_argument("--runs", required=True)
    modeResults.add_argument(
        "--cases",
        default=_DEFAULT_CASES,
        help="题目 jsonl（逗号分隔；默认 40 题题库）",
    )
    modeResults.add_argument("--score", default="", help="评分报告 json")
    modeResults.add_argument("--out", required=True)
    modeResults.set_defaults(func=commandModeResults)

    samples = sub.add_parser("samples", help="导出 V1.5 运行样本（cases jsonl）")
    samples.add_argument("--out", required=True)
    samples.set_defaults(func=commandSamples)

    generate = sub.add_parser("generate", help="T03/T04/T05 四模式真实模型跑")
    generate.add_argument("--db-url", default=os.environ.get("TEST_DATABASE_URL", ""))
    generate.add_argument("--model-ref", default=_DEFAULT_MODEL)
    generate.add_argument("--modes", default=",".join(MODES))
    generate.add_argument("--samples", default="")
    generate.add_argument(
        "--sample-set",
        default="v15",
        choices=["v15", "contract", "all"],
        help="运行样本集：v15=采购数据题（旧行为）/ contract=合同事实题 / all=两者",
    )
    generate.add_argument("--batch", default="")
    generate.add_argument("--candidate-version", default="")
    generate.add_argument("--out-dir", required=True)
    generate.add_argument(
        "--resume",
        action="store_true",
        help="允许向既有结果目录追加（默认拒绝覆盖失败现场）",
    )
    generate.add_argument(
        "--approved-rules",
        default="",
        help="获准规则清单（json；缺省为空 ⇒ 01 的差异记为不可追溯）",
    )
    generate.add_argument(
        "--doc-scenario",
        default="normal",
        choices=["normal", "conflict", "no-hit"],
        help="制度原件场景：normal / conflict（口径相左）/ no-hit（无命中）",
    )
    generate.add_argument(
        "--identity-map",
        default="",
        help="真实授权身份映射（json；缺省读 V15_EVAL_IDENTITY_MAP；未映射⇒BLOCKED）",
    )
    generate.set_defaults(func=lambda a: asyncio.run(runGenerate(a)))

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
        choices=["normal", "conflict", "no-hit"],
        help="制度原件场景：normal / conflict / no-hit",
    )
    revoke.add_argument(
        "--identity-map",
        default="",
        help="真实授权身份映射（json；缺省读 V15_EVAL_IDENTITY_MAP；未映射⇒BLOCKED）",
    )
    revoke.add_argument(
        "--recompute-authorized",
        action="store_true",
        help="业务已裁定「授权重算」时才可加（不加工具 ⇒ 记为部分隔离）",
    )
    revoke.set_defaults(func=lambda a: asyncio.run(runRevoke(a)))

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

    plan = sub.add_parser(
        "plan", help="A02 正式 28×4 计划闸门（执行前校验 112 唯一键）"
    )
    plan.add_argument("--out-dir", required=True, help="本口径的**专属**输出目录")
    plan.add_argument(
        "--profile",
        default="formal40",
        choices=["diagnostic8", "formal40", "explore"],
        help="计划口径：diagnostic8=8 题诊断 / formal40=28 题正式（沿用历史名）/ explore=新参数探索",
    )
    plan.add_argument(
        "--plans",
        default=_DEFAULT_PLANS,
        help="既有计划 jsonl（与题库逐键比对；diagnostic8 口径不比对）",
    )
    plan.add_argument(
        "--approved-rules",
        default="",
        help="获准规则登记（R13 approved-rules.json）；正式口径必填",
    )
    plan.add_argument(
        "--candidate-version", default="", help="本轮候选版本（与签核批次一致）"
    )
    plan.add_argument("--model-ref", default="", help="本轮模型版本标识")
    plan.add_argument(
        "--unified",
        default="0",
        choices=["0", "1"],
        help="统一语义开关；正式/诊断口径冻结为 0，新参数实验只走 explore 口径",
    )
    plan.add_argument(
        "--experiment-note", default="", help="新参数实验说明（explore 口径必填）"
    )
    plan.add_argument(
        "--resume", action="store_true", help="允许向既有计划目录追加（默认拒绝覆盖）"
    )
    plan.set_defaults(func=commandFormalPlan)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigRefusedError as exc:
        print(f"拒绝执行：{exc}", file=sys.stderr)
        return EXIT_REFUSED
    except Exception as exc:  # noqa: BLE001 - 生成层失败 ⇒ 依赖不可用（只计预跑）
        from scripts.eval.fusion.generation import GenerationError

        if isinstance(exc, GenerationError):
            print(f"生成层失败：{exc}", file=sys.stderr)
            return EXIT_BLOCKED
        raise


if __name__ == "__main__":
    raise SystemExit(main())
