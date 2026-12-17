"""#221 三轮守望脚本的行为守卫（B03 · P0-06）。

脚本：`scripts/three_round_regression.sh`（同 SHA 三轮回归驱动）。

它有两个**曾经踩过的坑**（PR #221 实测），本守卫把它们钉成可执行断言：

1. **gh 瞬时失败被当成「run 失败」**
   原版遇空 `status` 直接退出等待循环 ⇒ 17:40 误判「复跑触发失败」并结束脚本
   （轮 2/3 差点没跑成）⇒ 修法是**空状态重试**（不退出、不判失败）。

2. **复跑成功判据错**
   `gh run rerun` 在 run 还在跑时返回「cannot be rerun」⇒ 脚本若只看 `gh`
   的退出码就会**谎报「已触发」**⇒ 修法是**以 attempt 计数真的涨了**才算触发成功。

⇒ 守卫用一个**假的 gh**（PATH 前置）驱动脚本：
   - 场景 A：前 N 次 `gh run view` 返回**空输出** ⇒ 脚本必须继续等并跑完三轮；
   - 场景 B：`gh run rerun` 前几次**不生效**（attempt 不涨）⇒ 脚本必须继续重试，
     直到 attempt **真的涨了**才判定「已触发」。

⚠️ 脚本里 `sleep 45/20/30` 是为真实 CI 准备的 ⇒ 守卫同时前置一个**空的 sleep**
（立即返回）⇒ 守卫在几秒内跑完。
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[4]
_SCRIPT = _REPO_ROOT / "scripts" / "three_round_regression.sh"

_FAKE_GH = """#!/usr/bin/env bash
# 假的 gh：状态全部落在 $FAKE_GH_STATE 目录里。
set -uo pipefail
STATE="${FAKE_GH_STATE}"
cmd="$1 $2 $3"
shift 3 2>/dev/null || true
args="$*"

read_num() { cat "$STATE/$1" 2>/dev/null || echo 0; }
write_num() { echo "$2" > "$STATE/$1"; }

case "$cmd" in
  "run view "*)
    if [ "${args#*--json jobs}" != "$args" ]; then
      echo '[{"name":"Backend / unit shard 0","conclusion":"success","startedAt":"t","completedAt":"t","attempt":1}]'
      exit 0
    fi
    if [ "${args#*--log-failed}" != "$args" ]; then
      exit 0
    fi
    calls=$(( $(read_num view_calls) + 1 ))
    write_num view_calls "$calls"
    empty=$(read_num empty_views)
    if [ "$calls" -le "$empty" ]; then
      # 模拟 gh 瞬时失败：空输出、退出码 0（脚本必须**重试**而不是判失败）。
      exit 0
    fi
    pending=$(read_num pending_completion_polls)
    if [ "$pending" -gt 0 ]; then
      write_num pending_completion_polls "$((pending - 1))"
      if [ "$((pending - 1))" -eq 0 ]; then
        write_num status completed
      fi
    fi
    echo "{\\"status\\":\\"$(cat "$STATE/status")\\",\\"conclusion\\":\\"success\\",\\"attempt\\":$(read_num attempt)}"
    ;;
  "run rerun "*)
    calls=$(( $(read_num rerun_calls) + 1 ))
    write_num rerun_calls "$calls"
    effective_after=$(read_num rerun_effective_after)
    if [ "$calls" -le "$effective_after" ]; then
      # run 还在跑 ⇒ gh 返回「cannot be rerun」；**attempt 不涨**。
      echo "cannot be rerun; This workflow is already running" >&2
      exit 0
    fi
    attempt=$(( $(read_num attempt) + 1 ))
    write_num attempt "$attempt"
    write_num status in_progress
    write_num pending_completion_polls 1
    ;;
esac
exit 0
"""

_FAKE_SLEEP = """#!/usr/bin/env bash
exit 0
"""


def _writeFakeBin(directory: Path, stateDir: Path) -> Path:
    binDir = directory / "bin"
    binDir.mkdir(parents=True, exist_ok=True)
    for name, body in (("gh", _FAKE_GH), ("sleep", _FAKE_SLEEP)):
        target = binDir / name
        target.write_text(body, encoding="utf-8")
        target.chmod(0o755)
    (stateDir / "status").write_text("completed", encoding="utf-8")
    (stateDir / "attempt").write_text("1", encoding="utf-8")
    (stateDir / "view_calls").write_text("0", encoding="utf-8")
    (stateDir / "rerun_calls").write_text("0", encoding="utf-8")
    (stateDir / "empty_views").write_text("0", encoding="utf-8")
    (stateDir / "rerun_effective_after").write_text("0", encoding="utf-8")
    (stateDir / "pending_completion_polls").write_text("0", encoding="utf-8")
    return binDir


def _runScript(
    tmp_path: Path,
    *,
    emptyViews: int = 0,
    rerunEffectiveAfter: int = 0,
) -> subprocess.CompletedProcess[str]:
    stateDir = tmp_path / "state"
    stateDir.mkdir(parents=True, exist_ok=True)
    binDir = _writeFakeBin(tmp_path, stateDir)
    (stateDir / "empty_views").write_text(str(emptyViews), encoding="utf-8")
    (stateDir / "rerun_effective_after").write_text(
        str(rerunEffectiveAfter), encoding="utf-8"
    )
    outDir = tmp_path / "out"
    outDir.mkdir(parents=True, exist_ok=True)

    env = {
        "PATH": f"{binDir}:{os.environ.get('PATH', '')}",
        "HOME": os.environ.get("HOME", "/tmp"),
        "FAKE_GH_STATE": str(stateDir),
    }
    return subprocess.run(
        ["bash", str(_SCRIPT), "1234567890", str(outDir)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def testScriptExists() -> None:
    assert _SCRIPT.is_file(), f"守望脚本不存在：{_SCRIPT}"


def testEmptyGhStatusIsRetriedNotTreatedAsFailure(tmp_path: Path) -> None:
    """场景 A：**空状态不作失败** —— gh 瞬时失败（空输出）必须重试并跑完三轮。"""
    result = _runScript(tmp_path, emptyViews=3)
    output = result.stdout + result.stderr
    assert result.returncode == 0, "脚本必须正常结束（空状态不得判失败）：\n" + output

    stateDir = tmp_path / "state"
    viewCalls = int((stateDir / "view_calls").read_text(encoding="utf-8").strip())
    assert viewCalls > 3, (
        "空状态必须触发**重试**（view 调用次数应超过空返回次数）；实际 view_calls="
        f"{viewCalls}\n{output}"
    )

    outDir = tmp_path / "out"
    for roundNumber in (2, 3):
        record = outDir / f"round{roundNumber}.json"
        assert record.is_file(), f"第 {roundNumber} 轮记录必须生成：{output}"
        payload = json.loads(record.read_text(encoding="utf-8"))
        assert payload["status"] == "completed"


def testRerunCountsOnlyWhenAttemptActuallyIncrements(tmp_path: Path) -> None:
    """场景 B：**轮次须有实际 attempt 递增** —— `gh run rerun` 成功不等于触发成功。"""
    result = _runScript(tmp_path, rerunEffectiveAfter=1)
    output = result.stdout + result.stderr
    assert result.returncode == 0, "脚本必须正常结束：\n" + output

    stateDir = tmp_path / "state"
    rerunCalls = int((stateDir / "rerun_calls").read_text(encoding="utf-8").strip())
    assert rerunCalls > 1, (
        "`gh run rerun` 不生效时脚本必须继续重试（不能相信 gh 的退出码）；"
        f"实际 rerun_calls={rerunCalls}\n{output}"
    )
    assert "已触发 attempt 2" in output, (
        "只有 attempt 真的涨了才允许判定「已触发」；输出：\n" + output
    )
    assert "已触发 attempt 3" in output, "第二次触发同样要求 attempt 真的涨了：\n" + output

    # 三轮 ⇒ 三个**不同**的 attempt（轮 N 对应 attempt N）。
    outDir = tmp_path / "out"
    for attempt in (1, 2, 3):
        payload = json.loads((outDir / f"attempt{attempt}.json").read_text(encoding="utf-8"))
        assert payload["attempt"] == attempt, (
            f"attempt{attempt}.json 必须记录 attempt {attempt} 的结果"
        )
        assert (outDir / f"attempt{attempt}_fails.txt").is_file()
    # 兼容旧文件名（按轮次号）：轮 N = 第 N 次 attempt。
    for roundNumber in (1, 2, 3):
        payload = json.loads(
            (outDir / f"round{roundNumber}.json").read_text(encoding="utf-8")
        )
        assert payload["attempt"] == roundNumber, (
            f"round{roundNumber}.json 必须对应 attempt {roundNumber}"
        )


def testSingleInvocationCoversThreeAttempts(tmp_path: Path) -> None:
    """**一次调用必须凑齐三轮**（2026-12-17 复核发现原版只触发一次复跑）。

    原版循环 `for round in 2 3` ⇒ 一次调用最多拿到 attempt 1/2 ⇒ 凑不出三轮
    ⇒ 「同 SHA 三轮」必须人工补触发，脚本本身不可复跑。
    """
    result = _runScript(tmp_path)
    output = result.stdout + result.stderr
    assert result.returncode == 0, "脚本必须正常结束：\n" + output

    stateDir = tmp_path / "state"
    attempt = int((stateDir / "attempt").read_text(encoding="utf-8").strip())
    assert attempt == 3, (
        "一次调用必须把 run 推进到第 3 个 attempt（= 三轮）；实际 attempt="
        f"{attempt}\n{output}"
    )
    outDir = tmp_path / "out"
    recorded = sorted(
        int(path.stem.replace("attempt", ""))
        for path in outDir.glob("attempt*.json")
        if path.stem.replace("attempt", "").isdigit()
    )
    assert recorded == [1, 2, 3], f"必须有 attempt 1/2/3 三份记录，实际 {recorded}"
