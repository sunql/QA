"""check **标题**必须一眼说清「为什么红、下一步做什么」（B03，2026-12-29）。

背景
----
闸门的 check 标题是操作者**第一眼**看到的东西（GitHub 的 PR 检查列表里
不用展开就能看到）⇒ 标题必须自己说清「结论是什么」。

⚠️ **实测缺陷（本文件要钉住的那条）**：退出码 6（`CI_SURFACE_CHANGED`）
有**两种截然不同的成因**，而闸门给它们**同一个**标题
（`退出码 6 ⇒ 不可通过（净新增 / 不可用 job / 核心集合缺失 / 待人工确认）`）：

| 成因 | 判定原文 | 处置 |
|---|---|---|
| **归因到本 PR** | 「PR 改动了 CI 相关面 ⇒ …」 | **真需人工裁决**：写清该文件为何不能压掉 FAILED 行 |
| **归因不到本 PR** | 「两次 run 跑的 CI 相关面不同、但归因不到本 PR …」 | **假拦**：main 侧推进造成的 ⇒ 等含该改动的 main push run 完成后重跑 |

⇒ 处置完全不同，但标题一模一样 ⇒ 操作者只能展开长正文才能分辨
⇒ 每一次 exit 6 都要走一遍人工仲裁（真裁决）/ 白跑一轮（假拦）。

⇒ 本文件钉住三件事：
1. **退出码 6 的标题必须写出归因路径**（归因到本 PR / 归因不到本 PR）；
2. **归因不到本 PR 时，报告必须给出能真正解决问题的处置**
   （等含该改动的 main push run 完成后重跑 ⇒ 而不是「推一个新 commit」——
   单纯推新 commit **不解决**：基线（= main 上**最新完成**的 push run）
   没前进 ⇒ 判定集合 `A` 不变 ⇒ 同样的 exit 6 会再来一次）；
3. **闸门在工具判失败时也必须采用工具给的标题**（否则标题改动不生效）。

⚠️ 共享替身见 `app/tests/unit/_ci_gate_support.py`。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.tests.unit._ci_gate_support import oneRedShard as _oneRedShard
from app.tests.unit._ci_gate_support import stubCiSurface, stubGithub
from app.utils import ci_failure_set

_REPO_ROOT = Path(__file__).resolve().parents[4]
_WORKFLOW = _REPO_ROOT / ".github" / "workflows" / "merge-gate.yml"

# 一条**确实会进 CI 相关面**的文件（任意深度的前端 config ⇒ 命中清单）。
_CI_SURFACE_FILE = "frontend/e2e/v13-dev12.playwright.config.ts"


def _runTool(
    monkeypatch: pytest.MonkeyPatch,
    titleFile: Path,
    changedFiles: tuple[str, ...],
    netChangedFiles: tuple[str, ...],
    unattributedCiFiles: tuple[str, ...] = (),
    error: str | None = None,
    mainTipSha: str = "a" * 40,
    mainAdvanceFiles: tuple[str, ...] = (),
) -> int:
    """跑一次 CLI（CI 相关面判定与 GitHub 全部替身）⇒ 退出码。"""
    result = _oneRedShard()
    stubGithub(monkeypatch, result, result)
    stubCiSurface(
        monkeypatch,
        changedFiles=changedFiles,
        netChangedFiles=netChangedFiles,
        unattributedCiFiles=unattributedCiFiles,
        error=error,
        mainTipSha=mainTipSha,
        mainAdvanceFiles=mainAdvanceFiles,
    )
    return ci_failure_set.main(
        [
            "--repo",
            "sunql/QA",
            "--base-run",
            "111",
            "--pr-run",
            "222",
            "--gate-title-file",
            str(titleFile),
        ]
    )


def test_gate_title_names_the_attribution_to_the_pr(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """exit 6 且**归因到本 PR** ⇒ 标题必须说「归因到本 PR … 须人工裁决」。

    ⚠️ 归因到本 PR = **真需人工裁决**（PR 自己改了 CI 相关面 ⇒ 两次 run 的
    失败集合确实不可比）⇒ 处置是「人工写清该文件为何不能压掉 FAILED 行」。
    ⇒ 标题若不写清，操作者会去按「假拦」的处置白跑一轮。
    """
    titleFile = tmp_path / "gate_title.txt"
    exitCode = _runTool(
        monkeypatch,
        titleFile,
        changedFiles=(_CI_SURFACE_FILE,),
        netChangedFiles=(_CI_SURFACE_FILE,),
    )
    capsys.readouterr()

    assert exitCode == 6
    assert titleFile.is_file(), "工具没有把标题写进独立文件 ⇒ 闸门拿不到"
    title = titleFile.read_text(encoding="utf-8")
    assert "退出码 6" in title
    assert "归因到本 PR" in title
    assert "人工裁决" in title
    assert "可合并" not in title, "失败标题里不得出现「可合并」"


def test_gate_title_says_the_difference_is_not_attributable_to_the_pr(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """exit 6 且**归因不到本 PR** ⇒ 标题必须说「归因不到本 PR … 假拦」+ 正确处置。

    ⚠️ 这一类是 **main 侧推进**造成的（PR 自己没碰 CI 相关面）
    ⇒ 处置不是「人工裁决」，而是「等含该改动的 main push run 完成后重跑」。
    ⇒ 标题若仍写「待人工确认」，操作者就会把每一次这种 exit 6 都当人工仲裁处理。
    """
    titleFile = tmp_path / "gate_title.txt"
    exitCode = _runTool(
        monkeypatch,
        titleFile,
        changedFiles=(),
        netChangedFiles=(_CI_SURFACE_FILE,),
        unattributedCiFiles=(_CI_SURFACE_FILE,),
    )
    capsys.readouterr()

    assert exitCode == 6
    title = titleFile.read_text(encoding="utf-8")
    assert "退出码 6" in title
    assert "归因不到本 PR" in title
    assert "main push run" in title, "标题必须给出真正能解决问题的处置（等基线前进）"


def test_report_explains_the_main_side_remedy_when_not_attributable_to_the_pr(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """归因不到本 PR ⇒ 报告必须说清「推新 commit **不解决**，要等基线前进」。

    ⚠️ 为什么必须写这一条：基线 = main 上**最新完成**的 push run
    ⇒ 推一个新 commit 只改 `M_T`（PR run 的 main 侧底座）与 `P`，
    **基线那一条没变** ⇒ 判定集合 `A`（main 的推进）不变
    ⇒ **同样的 exit 6 会再来一次** ⇒ 照着「推一个新 commit」做 = 白跑一轮。
    """
    titleFile = tmp_path / "gate_title.txt"
    exitCode = _runTool(
        monkeypatch,
        titleFile,
        changedFiles=(),
        netChangedFiles=(_CI_SURFACE_FILE,),
        unattributedCiFiles=(_CI_SURFACE_FILE,),
        mainTipSha="z" * 40,
        mainAdvanceFiles=(_CI_SURFACE_FILE,),
    )
    report = capsys.readouterr().out

    assert exitCode == 6
    assert "归因不到本 PR" in report
    noticeLines = [line for line in report.splitlines() if line.startswith("提示：")]
    assert any("等含该改动的 main push run 跑完" in line for line in noticeLines), (
        "报告必须给出真正能解决问题的处置（等基线前进）"
    )
    assert "推一个新 commit 到 PR 分支" not in report, (
        "归因不到本 PR 时不得再给「推一个新 commit」的无效处置（与正确处置矛盾）"
    )


def test_no_title_file_is_written_for_a_clean_pass(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """退出码 0 且无豁免 ⇒ **不写**标题文件 ⇒ 闸门沿用自己那句「净新增 0 ⇒ 可合并」。

    ⚠️ 这是**保持原行为**：成功路径的标题由闸门生成（豁免条数由工具给出）。
    ⇒ 本次改动只让**失败**路径多一条更具体的标题，不得影响成功路径。
    """
    titleFile = tmp_path / "gate_title.txt"
    result = _oneRedShard()
    stubGithub(monkeypatch, result, result)
    stubCiSurface(monkeypatch, ())

    exitCode = ci_failure_set.main(
        [
            "--repo",
            "sunql/QA",
            "--base-run",
            "111",
            "--pr-run",
            "222",
            "--gate-title-file",
            str(titleFile),
        ]
    )
    capsys.readouterr()

    assert exitCode == 0
    assert not titleFile.exists(), "成功且无豁免时不写标题文件（闸门用默认文案）"


def test_merge_gate_adopts_the_tool_title_when_the_tool_failed() -> None:
    """闸门在**工具判失败**时也必须采用工具给的标题。

    ⚠️ 旧实现只在 `conclusion == "success"` 时读标题文件
    ⇒ 失败路径的标题永远是闸门那句通用文案 ⇒ 工具侧再具体也没用
    ⇒ 「归因路径一眼可读」这条需求就落不了地。
    """
    script = _WORKFLOW.read_text(encoding="utf-8")

    adoptLine = next(
        (line for line in script.splitlines() if 'if [ -n "${TOOL_TITLE}" ]' in line),
        None,
    )
    assert adoptLine is not None, "闸门没有读工具给的标题文件"
    assert "TOOL_CODE" in adoptLine, (
        "标题采纳条件没有区分「工具自己的退出码」与「最终退出码」 ⇒ 工具判失败时不会采用工具给的标题"
    )
    assert '|| [ "${TOOL_CODE}" -ne 0 ]' in adoptLine, (
        "采纳条件必须是「成功 或 工具失败」；布尔结构被改（&& / -eq 0）会破坏失败路径"
    )
    # ⚠️ 顺序不变量：TOOL_CODE 必须在核心集合检查覆盖 code **之前**记录
    # （否则工具 0 + 核心红 ⇒ TOOL_CODE=核心码 ≠ 0 ⇒ 会采用工具的成功标题）。
    assert script.index('TOOL_CODE="${code}"') < script.index('code="${CORE_CODE}"'), (
        "TOOL_CODE 记录在核心集合覆盖 code 之后 ⇒ 核心红会误用工具成功标题"
    )


def test_merge_gate_never_adopts_a_pass_title_when_the_core_check_failed() -> None:
    """核心集合检查失败时，**不得**采用工具那句「净新增 0 ⇒ 可合并」。

    ⚠️ 闸门在工具退出码 0、但核心集合检查非 0 时会把最终退出码改成核心检查的码
    ⇒ 此时工具写的标题文件里是**成功**标题（`净新增 0 ⇒ 可合并`）
    ⇒ 若闸门照抄 ⇒ 核心集合的红被「可合并」盖住 ⇒ **真相被盖住**。
    ⇒ 成功标题的采纳必须以 `conclusion == "success"` 为条件。
    """
    script = _WORKFLOW.read_text(encoding="utf-8")

    adoptLine = next(
        (line for line in script.splitlines() if 'if [ -n "${TOOL_TITLE}" ]' in line),
        None,
    )
    assert adoptLine is not None
    assert re.search(r'\$\{conclusion\}\s*"?\s*==\s*"?success', adoptLine) is not None, (
        "成功标题的采纳没有以 conclusion == success 为条件 ⇒ 核心集合的红会被盖住"
    )


def test_gate_title_is_conservative_when_the_surface_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """surface.error（判不出来）⇒ exit 6 标题必须说「判不出来…保守拦下」。"""
    titleFile = tmp_path / "gate_title.txt"
    exitCode = _runTool(
        monkeypatch,
        titleFile,
        changedFiles=(),
        netChangedFiles=(),
        error="compare API 失败",
    )
    capsys.readouterr()

    assert exitCode == 6
    title = titleFile.read_text(encoding="utf-8")
    assert "退出码 6" in title
    assert "判不出来" in title
    assert "可合并" not in title


def test_report_does_not_claim_exit_6_when_the_ci_surface_guard_is_exempted(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--allow-ci-changes` 豁免后（exit 0）不得再写「同样的 exit 6」的处置提示。"""
    result = _oneRedShard()
    stubGithub(monkeypatch, result, result)
    stubCiSurface(
        monkeypatch,
        changedFiles=(),
        netChangedFiles=(_CI_SURFACE_FILE,),
        unattributedCiFiles=(_CI_SURFACE_FILE,),
        mainTipSha="z" * 40,
    )

    exitCode = ci_failure_set.main(
        [
            "--repo",
            "sunql/QA",
            "--base-run",
            "111",
            "--pr-run",
            "222",
            "--allow-ci-changes",
        ]
    )
    report = capsys.readouterr().out

    assert exitCode == 0
    assert "同样的 exit 6" not in report
    assert "等含该改动的 main push run 跑完" not in report


@pytest.mark.parametrize(
    ("code", "keyword"),
    [(1, "净新增"), (2, "不可用"), (3, "运行错误"), (4, "覆盖"), (5, "净丢失")],
)
def test_failure_titles_cover_every_exit_code(code: int, keyword: str) -> None:
    """退出码 1–5 的失败标题必须各自可读且绝不以正向「可合并」结尾。"""
    from app.utils.ci_report import gateFailureTitle

    title = gateFailureTitle(code, None)
    assert f"退出码 {code}" in title
    assert keyword in title
    assert "⇒ 可合并" not in title
