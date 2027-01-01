"""PR run 的**新鲜度**：这次 CI 到底跑的是不是 PR 当前那版代码？

背景
----
「失败集合对差」的前提是 **PR run 跑的就是 PR 当前那版代码**。
若 PR 又推了新 commit，而操作者拿的是**上一次** push 的 run id
⇒ 对差的是**旧代码**的失败集合 ⇒ 「净新增 0」是假的
（而 GitHub 上最新那次 CI 可能已经红了）。

⇒ 本模块把 PR run 的 head_sha 与**该分支当前的 head sha**对比：
不一致 ⇒ run 已过期 ⇒ 对差不成立 ⇒ 必须用最新一次的 run 重跑对差。
"""

from __future__ import annotations

from app.utils import ci_gh, ci_head, ci_surface
from app.utils.ci_gh import RunHeadInfo


def _headInfo(
    headSha: str = "a" * 40,
    headBranch: str = "feat/ci-integration-sharding",
    headRepo: str = "sunql/QA",
    event: str = "push",
) -> RunHeadInfo:
    return RunHeadInfo(
        headSha=headSha,
        headBranch=headBranch,
        headRepo=headRepo,
        event=event,
        createdAt="2026-11-06T19:38:13Z",
        runStartedAt="2026-11-06T19:38:13Z",
    )


def test_resolveHeadFreshness_rejects_stale_run(monkeypatch) -> None:
    """run 跑的 sha 与分支当前 head 不一致 ⇒ **run 已过期** ⇒ 必须拦下。

    这是 2026-11-03 代码审查 M-1 指出的漏洞：工具拿 `surface.prSha` 印在报告里
    却**从不**与 PR 当前 head 比较 ⇒ 拿旧 run 对差会得出「净新增 0」。
    """
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _headInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "b" * 40)

    result = ci_head.resolveHeadFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None
    assert "过期" in result.reason


def test_resolveHeadFreshness_accepts_current_run(monkeypatch) -> None:
    """run 的 sha 就是分支当前 head ⇒ 新鲜 ⇒ 放行（反向守卫，别误拦）。"""
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _headInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveHeadFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is True
    assert result.reason is None


def test_resolveHeadFreshness_notes_fork_pr_without_blocking(monkeypatch) -> None:
    """PR 来自 fork ⇒ 分支不在本仓库 ⇒ **判不出来** ⇒ 不拦，但必须留下人工确认提示。

    拦下来会让工具对 fork PR 完全不可用 ⇒ 反而没人用 ⇒ 判为「不拦 + 明示」。
    （这是本工具唯一一处「判不出来却不拦」的地方，必须在报告里显式提示。）
    """
    monkeypatch.setattr(
        ci_head, "fetchRunHeadInfo", lambda repo, runId: _headInfo(headRepo="someone/QA")
    )

    def mustNotBeCalled(repo: str, branch: str) -> str:
        raise AssertionError("fork 的分支不在本仓库，不该去查它的 head")

    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", mustNotBeCalled)

    result = ci_head.resolveHeadFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is True
    assert result.reason is None
    assert result.note is not None
    assert "人工确认" in result.note


def test_resolveHeadFreshness_blocks_when_head_cannot_be_fetched(monkeypatch) -> None:
    """分支 head 拉不到 ⇒ **判定不出来** ⇒ 保守拦下（「不知道」不等于「没有」）。"""

    def boom(repo: str, branch: str) -> str:
        raise RuntimeError("gh 挂了")

    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _headInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", boom)

    result = ci_head.resolveHeadFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None
    assert "gh 挂了" in result.reason


def test_resolveHeadFreshness_blocks_when_run_head_cannot_be_fetched(monkeypatch) -> None:
    """run 自己的 head 信息拉不到 ⇒ 同样判定不出来 ⇒ 保守拦下。"""

    def boom(repo: str, runId: str) -> RunHeadInfo:
        raise RuntimeError("gh 挂了")

    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", boom)

    result = ci_head.resolveHeadFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None


# ---------------------------------------------------------------------------
# main 直推口径（2027-01-01）：历史快照 ⇒ main 往前走**不**使对差失效
# ---------------------------------------------------------------------------


def _mainPushInfo(
    headSha: str = "a" * 40,
    headBranch: str = "main",
    headRepo: str = "sunql/QA",
    event: str = "push",
) -> RunHeadInfo:
    return _headInfo(
        headSha=headSha, headBranch=headBranch, headRepo=headRepo, event=event
    )


def test_resolveMainPushFreshness_is_fresh_when_main_moved_forward(monkeypatch) -> None:
    """main 已前进（哪怕只是 [skip ci] 的文档合入）⇒ **不判过期**，只留痕。

    实测：闸门 run #1192 裁决 `c04a78ac` 时 main 已到 `e3047a57` ⇒ 旧实现判
    STALE_RUN（退出码 3），而两侧 run 都是 0 失败。main 直推的被裁决对象是
    历史快照，基线已按 created_at 钉在更早的 run ⇒ main 前进不影响对差。
    """
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "c" * 40)
    # 被裁决 commit 仍在 main 主线上（merge-base == 被裁决 commit）⇒ 确实只是「前进了」
    monkeypatch.setattr(
        ci_head, "fetchMergeBaseSha", lambda repo, baseSha, headSha: "a" * 40
    )

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is True
    assert result.reason is None
    assert result.note is not None
    assert "已前进" in result.note


def test_resolveMainPushFreshness_has_no_note_when_head_matches(monkeypatch) -> None:
    """run 的 sha 就是 main 当前 head ⇒ 新鲜且无需提示（别制造噪音）。"""
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is True
    assert result.reason is None
    assert result.note is None


def test_resolveMainPushFreshness_is_fresh_when_main_head_cannot_be_fetched(
    monkeypatch,
) -> None:
    """取不到 main 当前 head ⇒ 只影响「能否说明 main 已前进」⇒ 不拦，留痕。"""

    def boom(repo: str, branch: str) -> str:
        raise RuntimeError("gh 挂了")

    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", boom)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is True
    assert result.reason is None
    assert result.note is not None
    assert "gh 挂了" in result.note


def test_resolveMainPushFreshness_blocks_when_run_is_not_a_main_push_run(
    monkeypatch,
) -> None:
    """前提不成立（不是本仓 main 的 push run）⇒ **失败关闭**。

    否则 workflow 接线错误把 PR run 当成 main 直推 ⇒ 新鲜度守卫被静默跳过（fail-open）。
    """
    monkeypatch.setattr(
        ci_head,
        "fetchRunHeadInfo",
        lambda repo, runId: _mainPushInfo(headBranch="feat/x", event="pull_request"),
    )
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None


def test_resolveMainPushFreshness_blocks_when_run_head_cannot_be_fetched(
    monkeypatch,
) -> None:
    """run 自己的 head 信息拉不到 ⇒ 前提无法核对 ⇒ 保守拦下。"""

    def boom(repo: str, runId: str) -> RunHeadInfo:
        raise RuntimeError("gh 挂了")

    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", boom)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None


def test_resolveMainPushFreshness_blocks_when_run_sha_disagrees_with_run_head(
    monkeypatch,
) -> None:
    """调用方给的 run sha 与 run 自己的 head_sha 不一致 ⇒ 事实矛盾 ⇒ 保守拦下。"""
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "b" * 40)

    assert result.isFresh is False
    assert result.reason is not None


# ---------------------------------------------------------------------------
# 2027-01-02 安全评审补强：前提各腿 / main 被改写 / 事件 payload 绑定 / 共享判定
# ---------------------------------------------------------------------------


def test_resolveMainPushFreshness_blocks_when_run_is_from_a_fork(monkeypatch) -> None:
    """fork 上名叫 `main` 的分支 ⇒ `head_repository != repo` ⇒ 拦下。

    这正是「PR run 冒充 main 直推」最相关的一条腿（历史事故根因，见
    `ci_gh.RunHeadInfo` 的注释）⇒ 必须有测试钉住。
    """
    monkeypatch.setattr(
        ci_head,
        "fetchRunHeadInfo",
        lambda repo, runId: _mainPushInfo(headRepo="attacker/QA"),
    )
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None


def test_resolveMainPushFreshness_blocks_on_non_push_event(monkeypatch) -> None:
    """`workflow_dispatch` / `schedule` 等非 push 事件 ⇒ 拦下。"""
    monkeypatch.setattr(
        ci_head,
        "fetchRunHeadInfo",
        lambda repo, runId: _mainPushInfo(event="workflow_dispatch"),
    )
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None


def test_resolveMainPushFreshness_blocks_when_branch_name_differs_in_case(
    monkeypatch,
) -> None:
    """分支名大小写敏感：`Main` ≠ `main` ⇒ 拦下（方向偏严，不会 fail-open）。"""
    monkeypatch.setattr(
        ci_head,
        "fetchRunHeadInfo",
        lambda repo, runId: _mainPushInfo(headBranch="Main"),
    )
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None


def test_resolveMainPushFreshness_blocks_when_head_repository_is_missing(
    monkeypatch,
) -> None:
    """`head_repository` 为 null（API 返回空串）⇒ 拦下。"""
    monkeypatch.setattr(
        ci_head,
        "fetchRunHeadInfo",
        lambda repo, runId: _mainPushInfo(headRepo=""),
    )
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None


def test_resolveMainPushFreshness_blocks_when_main_was_rewritten(monkeypatch) -> None:
    """main 前进但被裁决 commit **已不在 main 主线上**（force-push / 历史改写）⇒ 拦下。

    「currentSha != runSha」有两种成因：正常前推 vs 主线被改写。只有前者才是
    「历史快照仍然有效」⇒ 必须用 merge-base 区分（否则守卫强度比 PR 侧低）。
    """
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "c" * 40)
    monkeypatch.setattr(
        ci_head, "fetchMergeBaseSha", lambda repo, baseSha, headSha: "d" * 40
    )

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None
    assert "主线" in result.reason


def test_resolveMainPushFreshness_blocks_when_ancestry_cannot_be_checked(
    monkeypatch,
) -> None:
    """merge-base 拉不到 ⇒ 判不出「是否仍在主线上」⇒ 失败关闭。"""

    def boom(repo: str, baseSha: str, headSha: str) -> str:
        raise RuntimeError("gh 挂了")

    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "c" * 40)
    monkeypatch.setattr(ci_head, "fetchMergeBaseSha", boom)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is False
    assert result.reason is not None
    assert "gh 挂了" in result.reason


def test_resolveMainPushFreshness_is_fresh_when_run_is_an_ancestor_of_main(
    monkeypatch,
) -> None:
    """merge-base == 被裁决 commit ⇒ 确实只是「main 前进了」⇒ 放行 + 留痕。"""
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "c" * 40)
    monkeypatch.setattr(
        ci_head, "fetchMergeBaseSha", lambda repo, baseSha, headSha: "a" * 40
    )

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)

    assert result.isFresh is True
    assert result.reason is None
    assert result.note is not None


def test_resolveMainPushFreshness_blocks_when_event_sha_disagrees(monkeypatch) -> None:
    """事件 payload 的 head_sha 与 API 记录不一致 ⇒ 拦下（独立来源的绑定）。"""
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40, "e" * 40)

    assert result.isFresh is False
    assert result.reason is not None


def test_resolveMainPushFreshness_accepts_matching_event_sha(monkeypatch) -> None:
    """事件 payload 的 head_sha 与 API 记录一致 ⇒ 正常放行。"""
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    result = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40, "a" * 40)

    assert result.isFresh is True
    assert result.reason is None


def test_main_push_premise_is_one_shared_predicate(monkeypatch) -> None:
    """被裁决 run 与基线 run 的「本仓 main 的 push run」前提必须走**同一个**判定。

    两处各写一份 ⇒ 未来给一处加条件时另一处必然漂移（方向可能是 fail-open）。
    """
    monkeypatch.setattr(
        ci_gh, "mainPushRunMismatch", lambda repo, info: "head_repository"
    )
    monkeypatch.setattr(ci_head, "fetchRunHeadInfo", lambda repo, runId: _mainPushInfo())
    monkeypatch.setattr(ci_head, "fetchBranchHeadSha", lambda repo, branch: "a" * 40)

    judged = ci_head.resolveMainPushFreshness("sunql/QA", "222", "a" * 40)
    baseTrust = ci_surface._baseTrustError("sunql/QA", _mainPushInfo())

    assert judged.isFresh is False, "被裁决 run 的前提没有走共享判定"
    assert baseTrust is not None, "基线 run 的前提没有走共享判定"
