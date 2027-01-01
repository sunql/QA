"""PR run 的**新鲜度**判定：这次 CI 到底跑的是不是 PR 当前那版代码？

背景
----
「失败集合对差」的前提是 **PR run 跑的就是 PR 当前那版代码**。
若 PR 又推了新 commit，而操作者拿的是**上一次** push 的 run id
⇒ 对差的是**旧代码**的失败集合 ⇒ 「净新增 0」是假的
（而 GitHub 上最新那次 CI 可能已经红了，而且没人看）。

⇒ 本模块把 PR run 的 head_sha 与**该分支当前的 head sha**对比：
不一致 ⇒ run 已过期 ⇒ 对差不成立 ⇒ 必须用最新一次的 run 重跑对差。

⚠️ 威胁模型的边界（与 `ci_failure_set` 一致）：
本模块核对的是「run 记录的 head sha」与「GitHub 上分支当前 head」两个
**服务端事实** ⇒ 不受 PR 作者对日志内容的控制影响。
但它**不能**证明 run 本身是真的跑完了 —— 那由 `ci_failure_set` 的
完成标记 / 汇总行判据负责。

## main 直推口径（2027-01-01）

`resolveHeadFreshness` 的前提是「操作者可能拿**旧 run** 来对差」⇒ 只对 PR 成立。
**main 直推**的被裁决对象是 main 的历史快照（由 `workflow_run` 事件钉死，不是
操作者挑的），基线已按 `created_at` 钉在「本次 push run 之前最近完成的 main
push run」⇒ main 在闸门跑之前又前进了（哪怕只是 `[skip ci]` 的文档合入）
**并不**使对差失效。实测：闸门 run #1192 裁决 `c04a78ac` 时 main 已到
`e3047a57`，两侧 run 均 0 失败，却被判 `STALE_RUN`（退出码 3）。

⇒ main 直推改用 :func:`resolveMainPushFreshness`：**恒新鲜 + 报告留痕**；
但「它确实是本仓库 main 分支的 push run」这一前提**必须**核对（否则 workflow
接线错误会把 PR run 当成 main 直推 ⇒ 新鲜度守卫被静默跳过 ⇒ fail-open），
前提不成立或核对不出来 ⇒ 失败关闭。
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

from app.utils import ci_gh
from app.utils.ci_gh import (
    RunHeadInfo,
    fetchBranchHeadSha,
    fetchMergeBaseSha,
    fetchRunHeadInfo,
)
from app.utils.ci_text import sanitizeForReport

# 拉取失败时可能被抛出的异常类型（`gh` 调用 + JSON 解析）。
_FETCH_ERRORS = (
    RuntimeError,
    OSError,
    ValueError,
    KeyError,
    AttributeError,
    subprocess.SubprocessError,
)


@dataclass(frozen=True)
class HeadFreshness:
    """PR run 新鲜度判定结果。

    `reason` 非空 ⇒ **不可用**（必须用最新一次的 run 重跑对差）。
    `note` 非空 ⇒ 不拦，但必须在报告里明示（当前只有 fork PR 这一种情况）。
    """

    isFresh: bool
    reason: str | None
    note: str | None


def resolveHeadFreshness(repo: str, runId: str, runSha: str) -> HeadFreshness:
    """判断 `runId` 这轮 run 是否跑在分支的**当前** head 上。

    - run 的 head sha == 分支当前 head ⇒ 新鲜；
    - 不等 ⇒ **已过期**（PR 推了新 commit）⇒ 拦下；
    - PR 来自 fork ⇒ 分支不在本仓库 ⇒ 判不出来 ⇒ **不拦但明示**
      （拦下来会让工具对 fork PR 完全不可用 ⇒ 反而没人用）；
    - 其余拉取失败 ⇒ 判不出来 ⇒ **保守拦下**（「不知道」不等于「没有」）。
    """
    try:
        headInfo = fetchRunHeadInfo(repo, runId)
    except _FETCH_ERRORS as error:
        return HeadFreshness(
            isFresh=False,
            reason=f"拉取 run {runId} 的 head 信息失败 ⇒ 无法确认 run 是否最新：{sanitizeForReport(str(error))}",
            note=None,
        )
    # ⚠️ **大小写不敏感**比较（2026-11-07 安全评审 MEDIUM-1）：
    # GitHub 的仓库名大小写不敏感，API 侧会原样返回 `Sunql/QA` 这类形态
    # ⇒ 严格相等会把**同一个仓库**当成 fork ⇒ 直接跳过新鲜度核对
    # ⇒ 「run 已过期」这条守卫**静默失效**（fail-open）。
    # 与 `ci_surface._baseTrustError` 的比较方式保持一致。
    if headInfo.headRepo.lower() != repo.lower():
        return HeadFreshness(
            isFresh=True,
            reason=None,
            note=(
                f"PR 来自 fork 仓库（{sanitizeForReport(headInfo.headRepo)}）"
                "⇒ 分支不在本仓库，无法自动核对 run 是否最新 ⇒ 请人工确认用的是最新一次 run"
            ),
        )
    try:
        currentSha = fetchBranchHeadSha(repo, headInfo.headBranch)
    except _FETCH_ERRORS as error:
        return HeadFreshness(
            isFresh=False,
            reason=(
                f"拉取分支 {sanitizeForReport(headInfo.headBranch)} 的当前 head 失败"
                f" ⇒ 无法确认 run 是否最新：{sanitizeForReport(str(error))}"
            ),
            note=None,
        )
    if currentSha != runSha:
        return HeadFreshness(
            isFresh=False,
            reason=(
                f"PR run {runId} 跑的是 {sanitizeForReport(runSha)}，"
                f"而分支 {sanitizeForReport(headInfo.headBranch)} 当前 head 已是 "
                f"{sanitizeForReport(currentSha)} ⇒ run 已过期（PR 推了新 commit）"
                "⇒ 对差的是旧代码 ⇒ 须用最新一次的 run 重跑对差"
            ),
            note=None,
        )
    return HeadFreshness(isFresh=True, reason=None, note=None)


def _mainPushPremiseError(
    repo: str,
    runId: str,
    headInfo: RunHeadInfo,
    runSha: str | None,
    eventSha: str | None,
) -> str | None:
    """「可以按 main 直推历史快照裁决」的前提是否成立；不成立 ⇒ 返回原因。

    1. **必须是本仓库 main 分支的 push run**（共享判定 `ci_gh.mainPushRunMismatch`，
       与基线 run 同一份前提）—— 否则 workflow 接线错误会把 PR run 当成 main 直推
       ⇒ 新鲜度守卫被静默跳过（fail-open）。
    2. **事件 payload 的 head_sha 必须等于 run 的 API 记录**（`eventSha`，独立来源）
       ⇒ 钉死「工具裁决的就是触发闸门的那一轮 run」。
    3. `runSha` 与 run 自己的 `head_sha` 一致 —— ⚠️ 这是**同源自洽性复核**
       （两者都来自 API），不是独立事实；它的价值是防未来 `prSha` 换来源时静默错位。
    """
    mismatch = ci_gh.mainPushRunMismatch(repo, headInfo)
    if mismatch is not None:
        return (
            f"run {runId} 不是本仓库 {ci_gh.MAIN_BRANCH} 分支的 {ci_gh.MAIN_PUSH_EVENT} run"
            f"（不满足：{mismatch}；repo={sanitizeForReport(headInfo.headRepo)} "
            f"branch={sanitizeForReport(headInfo.headBranch)} "
            f"event={sanitizeForReport(headInfo.event)}）"
            "⇒ 不得按 main 直推口径跳过新鲜度守卫"
        )
    if eventSha is not None and headInfo.headSha != eventSha:
        return (
            f"事件 payload 的 head_sha {sanitizeForReport(eventSha)} 与 run {runId} 的 API 记录 "
            f"{sanitizeForReport(headInfo.headSha)} 不一致 ⇒ 工具裁决的不是触发闸门的那一轮 run"
            "⇒ 保守拦下"
        )
    if runSha is not None and headInfo.headSha != runSha:
        return (
            f"调用方给的 run sha {sanitizeForReport(runSha)} 与 run {runId} 自己的 "
            f"head_sha {sanitizeForReport(headInfo.headSha)} 不一致（同源自洽性复核失败）"
            "⇒ 保守拦下"
        )
    return None


def resolveMainPushFreshness(
    repo: str, runId: str, runSha: str | None, eventSha: str | None = None
) -> HeadFreshness:
    """main 直推 run 的新鲜度：**恒新鲜**（历史快照），main 往前走不影响对差。

    与 :func:`resolveHeadFreshness` 的区别只在「main 已前进」这一种情形：
    PR 侧判过期（退出码 3），main 直推侧只留痕。

    前提（**失败关闭**，见 :func:`_mainPushPremiseError`）：``runId`` 必须是
    本仓库 main 分支的 push run，且事件 payload / 调用方给的 sha 与 run 自身记录一致；
    任一核对不了 ⇒ 拦下。

    ⚠️ 「main 已前进」还必须**确实只是前进**：被裁决 commit 仍须在 main 主线上
    （merge-base 核对）⇒ main 被 force-push / 历史改写时**不放行**（2027-01-02
    安全评审 M-1：否则守卫强度比 PR 侧低，且会把改写误报成「已前进」）。
    """
    try:
        headInfo = fetchRunHeadInfo(repo, runId)
    except _FETCH_ERRORS as error:
        return HeadFreshness(
            isFresh=False,
            reason=(
                f"拉取 run {runId} 的 head 信息失败 ⇒ 无法确认它确实是 main 直推 run："
                f"{sanitizeForReport(str(error))}"
            ),
            note=None,
        )
    premiseError = _mainPushPremiseError(repo, runId, headInfo, runSha, eventSha)
    if premiseError is not None:
        return HeadFreshness(isFresh=False, reason=premiseError, note=None)
    try:
        currentSha = fetchBranchHeadSha(repo, ci_gh.MAIN_BRANCH)
    except _FETCH_ERRORS as error:
        return HeadFreshness(
            isFresh=True,
            reason=None,
            note=(
                f"取不到 {ci_gh.MAIN_BRANCH} 当前 head（{sanitizeForReport(str(error))}）"
                "⇒ 无法说明 main 是否已前进；main 直推按历史快照裁决，不拦"
            ),
        )
    if currentSha == headInfo.headSha:
        return HeadFreshness(isFresh=True, reason=None, note=None)
    try:
        mergeBase = fetchMergeBaseSha(repo, headInfo.headSha, currentSha)
    except _FETCH_ERRORS as error:
        return HeadFreshness(
            isFresh=False,
            reason=(
                "无法核对被裁决 commit 是否仍在 main 主线上（merge-base 拉取失败）："
                f"{sanitizeForReport(str(error))} ⇒ 保守拦下"
            ),
            note=None,
        )
    if mergeBase != headInfo.headSha:
        return HeadFreshness(
            isFresh=False,
            reason=(
                f"被裁决 commit {sanitizeForReport(headInfo.headSha)} 已不在 main 主线上"
                f"（main 当前 head {sanitizeForReport(currentSha)} 的 merge-base 是 "
                f"{sanitizeForReport(mergeBase)}）⇒ main 被 force-push / 历史改写"
                "⇒ 不得按历史快照放行"
            ),
            note=None,
        )
    return HeadFreshness(
        isFresh=True,
        reason=None,
        note=(
            f"main 已前进到 {sanitizeForReport(currentSha)}（被裁决 commit 仍在主线上）："
            f"本次裁决的是 main push run {runId}（{sanitizeForReport(headInfo.headSha)}）"
            "这一历史快照，基线已按 created_at 钉在更早的 run ⇒ 不判「run 已过期」"
        ),
    )
