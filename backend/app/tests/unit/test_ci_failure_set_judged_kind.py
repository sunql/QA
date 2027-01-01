"""被裁决对象类型（``--judged-kind``）：**main 直推不套 PR 的新鲜度守卫**。

背景（2027-01-01 实测，闸门 run #1192 / `c04a78ac`）
---------------------------------------------------
PR 侧的新鲜度守卫（`ci_head.resolveHeadFreshness`）把「被裁决 run 的 head sha」
与「分支当前 head」比较，不一致即判 ``STALE_RUN``（退出码 3）。这个前提对 PR
成立（操作者可能拿旧 run 来对差），对 **main 直推**则是结构性错配：

- 被裁决对象是 main 的**历史快照**（由 `workflow_run` 事件钉死，不是操作者挑的）；
- 基线已按 ``created_at`` 钉在「本次 push run 之前最近完成的 main push run」；
- main 在闸门跑之前又前进了（哪怕只是 ``[skip ci]`` 的文档合入）**并不**使对差失效。

⇒ main 直推改用 `ci_head.resolveMainPushFreshness`（恒新鲜 + 报告留痕），
其余判据（净新增 / 净丢失 / 不可用 job / CI 相关面 / 覆盖等价）**一字不变**。

⚠️ 反向守卫：PR 口径（默认）**必须**继续被过期 run 拦下；main 直推口径
**只**跳过新鲜度，不得放松任何其它判据。
"""

from __future__ import annotations

import pytest

from app.tests.unit._ci_gate_support import (
    stubHeadFreshness,
    stubShards,
    writeWhitelistFile,
)
from app.utils import ci_failure_set
from app.utils.ci_head import HeadFreshness

_BASE = ("app/tests/unit/test_a.py::test_a",)
_EXTRA = "app/tests/unit/test_b.py::test_b"
_WHITELIST_NODE = "app/tests/unit/test_never_fails.py::test_never"


def _args(whitelistPath, *extra: str) -> list[str]:
    return [
        "--repo",
        "sunql/QA",
        "--base-run",
        "111",
        "--pr-run",
        "222",
        "--flake-whitelist",
        str(whitelistPath),
        *extra,
    ]


def _stubMainPushFreshness(
    monkeypatch: pytest.MonkeyPatch,
    *,
    isFresh: bool = True,
    reason: str | None = None,
    note: str | None = "main 已前进到 ccc",
    captured: dict[str, object] | None = None,
) -> None:
    def _fake(repo, runId, runSha, eventSha=None):
        if captured is not None:
            captured.update(
                {"repo": repo, "runId": runId, "runSha": runSha, "eventSha": eventSha}
            )
        return HeadFreshness(isFresh=isFresh, reason=reason, note=note)

    monkeypatch.setattr(ci_failure_set, "resolveMainPushFreshness", _fake)


def _forbidPrFreshness(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_args, **_kwargs):
        raise AssertionError("main 直推不得调用 PR 新鲜度守卫")

    monkeypatch.setattr(ci_failure_set, "resolveHeadFreshness", _boom)


def test_main_push_kind_does_not_apply_the_pr_freshness_guard(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture
) -> None:
    """main 直推 + main 已前进 ⇒ **不判 STALE_RUN**（退出码 0），且报告里留痕。"""
    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))
    stubShards(monkeypatch, _BASE, _BASE)
    _forbidPrFreshness(monkeypatch)
    _stubMainPushFreshness(monkeypatch)

    exitCode = ci_failure_set.main(_args(whitelistPath, "--judged-kind", "main_push"))

    assert exitCode == 0
    assert "main 已前进" in capsys.readouterr().out


def test_pull_request_kind_is_still_blocked_by_a_stale_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """默认口径（PR）**必须**继续被过期 run 拦下（退出码 3）——反向守卫。"""
    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))
    stubShards(monkeypatch, _BASE, _BASE)
    stubHeadFreshness(monkeypatch, isFresh=False, reason="run 已过期")

    exitCode = ci_failure_set.main(_args(whitelistPath))

    assert exitCode == 3


def test_main_push_kind_still_blocks_on_net_new_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """main 直推只跳过新鲜度：净新增失败仍然拦（退出码 1）。"""
    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))
    stubShards(monkeypatch, _BASE, (*_BASE, _EXTRA))
    _forbidPrFreshness(monkeypatch)
    _stubMainPushFreshness(monkeypatch)

    exitCode = ci_failure_set.main(_args(whitelistPath, "--judged-kind", "main_push"))

    assert exitCode == 1


def test_main_push_kind_still_blocks_when_the_run_is_not_a_main_push_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """main 直推口径的**前提**（确实是本仓 main 的 push run）不成立 ⇒ 失败关闭（3）。

    防止 workflow 接线错误把 PR run 当成 main 直推 ⇒ 新鲜度守卫被静默跳过（fail-open）。
    """
    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))
    stubShards(monkeypatch, _BASE, _BASE)
    _forbidPrFreshness(monkeypatch)
    _stubMainPushFreshness(
        monkeypatch, isFresh=False, reason="run 222 不是本仓库 main 分支的 push run", note=None
    )

    exitCode = ci_failure_set.main(_args(whitelistPath, "--judged-kind", "main_push"))

    assert exitCode == 3


def test_unknown_judged_kind_is_rejected(tmp_path) -> None:
    """未知口径 ⇒ argparse 拒绝（不得静默回退到 PR 口径）。"""
    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))

    with pytest.raises(SystemExit) as excinfo:
        ci_failure_set.main(_args(whitelistPath, "--judged-kind", "whatever"))

    assert excinfo.value.code == 2


def test_main_push_kind_passes_the_event_sha_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """`--run-sha`（事件 payload 的 head_sha）必须透传到新鲜度判定（独立来源绑定）。"""
    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))
    stubShards(monkeypatch, _BASE, _BASE)
    _forbidPrFreshness(monkeypatch)
    captured: dict[str, object] = {}
    _stubMainPushFreshness(monkeypatch, captured=captured)

    exitCode = ci_failure_set.main(
        _args(whitelistPath, "--judged-kind", "main_push", "--run-sha", "e" * 40)
    )

    assert exitCode == 0
    assert captured["eventSha"] == "e" * 40


def test_main_push_kind_without_run_sha_passes_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """不传 `--run-sha` ⇒ 事件绑定不做（`None`），其余前提仍由工具侧核对。"""
    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))
    stubShards(monkeypatch, _BASE, _BASE)
    _forbidPrFreshness(monkeypatch)
    captured: dict[str, object] = {}
    _stubMainPushFreshness(monkeypatch, captured=captured)

    exitCode = ci_failure_set.main(_args(whitelistPath, "--judged-kind", "main_push"))

    assert exitCode == 0
    assert captured["eventSha"] is None


def test_main_push_kind_is_fail_closed_when_surface_cannot_be_resolved(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """CI 相关面判不出来（`surface.error`）⇒ 退出码 6（`runSha is None` 不因此放行）。

    2027-01-02 安全评审 L-1：`prSha is None` 时 main_push 跳过 runSha 交叉核对，
    但 `surface.error` 非空 ⇒ `_applyCiSurfaceGuard` 保守拦下（闸门从不传
    `--allow-ci-changes`）⇒ 仍然 fail-closed。这里把它钉住。
    """
    from app.utils.ci_surface import CiSurfaceInfo

    whitelistPath = tmp_path / "whitelist.json"
    writeWhitelistFile(whitelistPath, (_WHITELIST_NODE,))
    stubShards(monkeypatch, _BASE, _BASE)
    _forbidPrFreshness(monkeypatch)
    _stubMainPushFreshness(monkeypatch)
    monkeypatch.setattr(
        ci_failure_set,
        "resolveCiSurface",
        lambda repo, baseRunId, prRunId: CiSurfaceInfo(
            baseSha="a" * 40,
            prSha=None,
            mainTipSha=None,
            changedFiles=(),
            mainAdvanceFiles=(),
            netChangedFiles=(),
            unattributedCiFiles=(),
            baseTrustError=None,
            error="compare API 挂了",
        ),
    )

    exitCode = ci_failure_set.main(_args(whitelistPath, "--judged-kind", "main_push"))

    assert exitCode == 6
