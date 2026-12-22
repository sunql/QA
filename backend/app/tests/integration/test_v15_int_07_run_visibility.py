"""V1.5 · INT-07 —— Agent 运行历史的**当前权限重验**（#269 组合版复核）。

## 为什么要有这个文件

`#269`（`7ef00c4c`）新增了 `app/services/agent_run_visibility.py`：Agent 编排运行
的历史回答在**读取/列表/轨迹/恢复/取消**前按**当前**权限重验。该模块在仓库里
**只有单元测试**（`app/tests/unit/test_agent_run_visibility.py`），集成层只有
ONT-06 一个套件顺带覆盖了「详情读 + 轨迹读」的**收窄**与**完全撤权**两条路径。

⇒ 以下集成面**当时无覆盖**（本文件补齐）：

| 缺口 | 本文件用例 |
|---|---|
| **列表面**（`GET /api/v1/agent-runs`）的隔离无覆盖 | `test_run_list_isolates_revoked_run` |
| **轨迹面**在**完全撤权**时的 403 无覆盖 | `test_run_steps_denied_after_full_revocation` |
| 轨迹 `outputJson` 的**占位隔离**无集成断言 | `test_run_steps_isolated_output_after_narrowing` |
| **依赖快照畸形** ⇒ fail-closed 无集成覆盖 | `test_malformed_dependency_snapshot_fails_closed` |
| **存量无依赖历史**（旧 run 无 `policyDependency`）的实际口径无固化 | `test_legacy_run_without_dependency_snapshot_keeps_answer` |
| **admin 豁免**无集成覆盖 | `test_admin_bypasses_revalidation` |

## 纪律

- 真实 PostgreSQL + 完整 API 链路（`Harness/rules/测试规范.md` 强制）。
- **不改生产代码**：本文件只固化**现状**口径；凡与「无法证明权限时保守隔离」
  相抵触的现状（如「存量无依赖历史不隔离」）一律**如实记录为待决项**，
  交总控/签署人裁决，**不擅自收紧或放宽**。
- 每条用例带**前置对照**断言（撤权/收窄前可见）⇒ 防止「本来就不可见」的假绿。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.agent_orchestration_models import (
    AgentOrchestrationRun,
    AgentOrchestrationStep,
)
from app.domain.models import DataPermissionAssetGrant
from app.services.data_permission_service import getDataPermissionService
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.tests.integration._agent_runs_api_helpers import client as client
from app.tests.integration.p009_d07_support import (
    DATABASE,
    OWNER,
    TABLE,
    currentFingerprint,
    setupAssetWorld,
)
from app.tests.integration.test_p0_01_acceptance import _grantAsset, _unique

pytestmark = pytest.mark.asyncio

#: 受控表上的 SQL（与 `p009_d07_support` 同源）。
_SQL = f"SELECT ID, AMOUNT FROM {OWNER}.{TABLE}"
#: 旧聚合标记（撤权/收窄前可见；之后不得出现）。
_SECRET = "SECRET-旧聚合值 8888"
#: 编排运行的 agent code（与生产无耦合，只用于列表过滤断言）。
_AGENT_CODE = "INT07_READONLY_TEST"


async def _seedRunWithDependency(
    dbSession: AsyncSession,
    *,
    runId: str,
    createdBy: str,
    dependency: dict | None,
    answer: str = _SECRET,
) -> AgentOrchestrationRun:
    """落一个 SUCCEEDED 的编排运行，并按需挂一条带 `policyDependency` 的 TOOL 步骤。

    ``dependency is None`` ⇒ **不挂任何步骤** ⇒ 模拟「存量无依赖历史」
    （#269 之前的 run 没有执行时策略依赖快照）。
    """
    now = datetime.now(UTC)
    run = AgentOrchestrationRun(
        run_id=runId,
        agent_code=_AGENT_CODE,
        profile_revision=1,
        instructions_snapshot="",
        tool_bindings_snapshot=[
            {"toolName": "pending_delivery_query", "description": "", "sortOrder": 0}
        ],
        max_observation_chars=50000,
        max_iterations=20,
        max_tool_calls=30,
        max_cost_usd=5,
        timeout_seconds=900,
        question="各供应商的收货数量汇总",
        created_by=createdBy,
        model_config_id=1,
        status="SUCCEEDED",
        final_answer=answer,
        created_time=now,
        queued_at=now,
    )
    dbSession.add(run)
    await dbSession.flush()
    if dependency is not None:
        dbSession.add(
            AgentOrchestrationStep(
                run_id=run.id,
                step_no=1,
                iteration_no=1,
                kind="TOOL",
                status="SUCCEEDED",
                tool_name="pending_delivery_query",
                input_json={"monthsBack": 12},
                output_json={
                    "text": json.dumps({"data": {"answer": answer}}, ensure_ascii=False),
                    "truncated": False,
                    "original_chars": 80,
                    "policyDependency": dependency,
                },
                started_at=now,
                finished_at=now,
            )
        )
    await dbSession.commit()
    await dbSession.refresh(run)
    return run


async def _dependencyOf(
    dbSession: AsyncSession, *, user, ds, sql: str = _SQL
) -> dict:
    """按**当前**授权算出执行时策略依赖快照（与 runner 写入端同形）。"""
    fingerprint = await currentFingerprint(dbSession, user=user, ds=ds, sql=sql)
    return {
        "datasourceId": ds.id,
        "fingerprint": fingerprint,
        "sql": sql,
        "assets": [f"v1:{DATABASE}:{OWNER}:{TABLE}"],
    }


async def _revokeAll(dbSession: AsyncSession, *, ds) -> None:
    """完全撤权：删掉该数据源上的**全部**资产授权（真实改授权行）。"""
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id
        )
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()


async def _narrowGrant(
    dbSession: AsyncSession, *, ds, roleId: int, allowedColumns: list[str]
) -> None:
    """把受控表的资产授权**收窄**到 ``allowedColumns``（资产仍有权 ⇒ 会话级放行）。"""
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id,
            DataPermissionAssetGrant.owner_name == OWNER,
        )
    )
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType="ROLE",
        subjectId=roleId,
        owner=OWNER,
        name=TABLE,
        database=DATABASE,
        allowedColumns=allowedColumns,
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()


# ---------------------------------------------------------------------------
# 列表面：撤权后 run 列表必须隔离旧回答
# ---------------------------------------------------------------------------


async def test_run_list_isolates_revoked_run(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """列表面按**当前**权限重验：收窄后旧回答被隔离为中性占位。

    鉴别要点：列表接口**不会**因撤权而 403（403 是详情/轨迹面）⇒ 断言
    ``finalAnswer`` 被替换为占位，而不是「列表消失」。
    """
    _config, user, ds, roleId = await setupAssetWorld(
        dbSession, grants=((TABLE, ["ID", "AMOUNT"]),)
    )
    dependency = await _dependencyOf(dbSession, user=user, ds=ds)
    run = await _seedRunWithDependency(
        dbSession,
        runId=_unique("run-int07-list"),
        createdBy=user.username,
        dependency=dependency,
    )
    headers = {"X-User-Id": user.username}

    before = await client.get("/api/v1/agent-runs", headers=headers)
    assert before.status_code == 200, before.text
    beforeRuns = {item["runId"]: item for item in before.json()}
    assert run.run_id in beforeRuns, "前置：撤权前自己的 run 应出现在列表里"
    assert _SECRET in before.text, "前置：撤权前旧聚合应可见"

    await _narrowGrant(dbSession, ds=ds, roleId=roleId, allowedColumns=["ID"])

    after = await client.get("/api/v1/agent-runs", headers=headers)
    assert after.status_code == 200, after.text
    afterRuns = {item["runId"]: item for item in after.json()}
    assert run.run_id in afterRuns, "收窄不改变归属 ⇒ run 仍应在列表里"
    assert afterRuns[run.run_id]["finalAnswer"] == ISOLATED_HISTORY_CONTENT, (
        f"列表面收窄后旧回答必须被隔离为中性占位：{afterRuns[run.run_id]}"
    )
    assert _SECRET not in after.text, "列表面不得继续回显旧聚合值"


# ---------------------------------------------------------------------------
# 轨迹面：完全撤权 ⇒ 403（与详情面同口径）
# ---------------------------------------------------------------------------


async def test_run_steps_denied_after_full_revocation(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """完全撤权后读轨迹 ⇒ **403**（会话级资产复核），且**不返回任何步骤内容**。

    与详情面（`GET /api/v1/agent-runs/{id}`）同口径：权威复核失败即整次拒绝，
    **不是**逐条隔离 —— 这正是 X03 记录过的「会话级先于逐条指纹」语义。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    dependency = await _dependencyOf(dbSession, user=user, ds=ds)
    run = await _seedRunWithDependency(
        dbSession,
        runId=_unique("run-int07-steps-403"),
        createdBy=user.username,
        dependency=dependency,
    )
    headers = {"X-User-Id": user.username}

    before = await client.get(
        f"/api/v1/agent-runs/{run.run_id}/steps", headers=headers
    )
    assert before.status_code == 200, before.text
    assert before.json(), "前置：撤权前应有轨迹步骤"

    await _revokeAll(dbSession, ds=ds)

    after = await client.get(
        f"/api/v1/agent-runs/{run.run_id}/steps", headers=headers
    )
    assert after.status_code == 403, after.text
    assert _SECRET not in after.text, "撤权后轨迹面不得回显任何旧内容"
    body = after.json()
    assert body.get("details", {}).get("code") == "TABLE_ACCESS_DENIED", (
        f"撤权后轨迹面拒绝的错误码应为 TABLE_ACCESS_DENIED：{after.text[:400]}"
    )


# ---------------------------------------------------------------------------
# 轨迹面：列级收窄 ⇒ 200 + 占位观测（逐条指纹是独立防线）
# ---------------------------------------------------------------------------


async def test_run_steps_isolated_output_after_narrowing(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """列级收窄（资产仍有权）⇒ 轨迹面 **200**，但步骤观测被**占位隔离**。

    鉴别要点：会话级放行 ⇒ 只剩逐条指纹比对能拒 ⇒ 该用例证明
    `isolateStepReads` 的 `outputJson` 隔离**真的生效**（不是只改了 `answer`）。
    """
    _config, user, ds, roleId = await setupAssetWorld(
        dbSession, grants=((TABLE, ["ID", "AMOUNT"]),)
    )
    dependency = await _dependencyOf(dbSession, user=user, ds=ds)
    run = await _seedRunWithDependency(
        dbSession,
        runId=_unique("run-int07-steps-narrow"),
        createdBy=user.username,
        dependency=dependency,
    )
    headers = {"X-User-Id": user.username}

    before = await client.get(
        f"/api/v1/agent-runs/{run.run_id}/steps", headers=headers
    )
    assert before.status_code == 200, before.text
    assert _SECRET in before.text, "前置：收窄前旧聚合应可见"

    await _narrowGrant(dbSession, ds=ds, roleId=roleId, allowedColumns=["ID"])

    after = await client.get(
        f"/api/v1/agent-runs/{run.run_id}/steps", headers=headers
    )
    # 200 ⇒ 会话级**没有**阻断 ⇒ 拒绝只能来自逐条判定。
    assert after.status_code == 200, after.text
    assert _SECRET not in after.text, "列级收窄后轨迹面不得继续展示旧聚合值"
    assert ISOLATED_HISTORY_CONTENT in after.text, "被隔离的步骤应写中性占位"
    # 对外读模型必须**剥离**执行时策略依赖快照（SQL / 指纹不回显给调用方）。
    assert "policyDependency" not in after.text, (
        "对外步骤读模型不得回显 policyDependency（内部策略依赖不外泄）"
    )


# ---------------------------------------------------------------------------
# 依赖快照畸形 ⇒ fail-closed
# ---------------------------------------------------------------------------


async def test_malformed_dependency_snapshot_fails_closed(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """TOOL 步骤带**畸形** `policyDependency`（缺指纹）⇒ run 不可见（fail-closed）。

    形状不可核验 ⇒ 无法证明权限 ⇒ 保守隔离。这是「无法证明权限时保守隔离」
    在运行面上的**已实现**部分（与「完全没有依赖快照」的存量口径相反）。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    run = await _seedRunWithDependency(
        dbSession,
        runId=_unique("run-int07-malformed"),
        createdBy=user.username,
        dependency={"datasourceId": ds.id, "sql": _SQL},
    )
    headers = {"X-User-Id": user.username}

    response = await client.get(
        f"/api/v1/agent-runs/{run.run_id}", headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["finalAnswer"] == ISOLATED_HISTORY_CONTENT, (
        f"畸形依赖快照必须 fail-closed 隔离：{response.text[:400]}"
    )
    assert _SECRET not in response.text, "畸形依赖快照下不得回显旧聚合值"


# ---------------------------------------------------------------------------
# 存量无依赖历史：现状口径如实固化（**待决项**，见归档 verification.md）
# ---------------------------------------------------------------------------


async def test_legacy_run_without_dependency_snapshot_keeps_answer(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """**存量无依赖历史**（旧 run 无 ``policyDependency``）⇒ 现状 = **不隔离**。

    ⚠️ **待决口径（不得当作已通过）**：`#269` 的设计取舍是
    「没有记录依赖的运行/步骤（非数据工具 / 存量行）维持既有口径
    （不可证 ≠ 不展示）」。本用例把该现状**如实钉住**，供总控/签署人裁决
    是否改为「无法证明权限 ⇒ 保守隔离」。

    ⇒ **本用例 PASS 的含义是「现状被准确记录」，不是「该行为已获批准」**。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    run = await _seedRunWithDependency(
        dbSession,
        runId=_unique("run-int07-legacy-nodep"),
        createdBy=user.username,
        dependency=None,
    )
    headers = {"X-User-Id": user.username}

    response = await client.get(
        f"/api/v1/agent-runs/{run.run_id}", headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["finalAnswer"] == _SECRET, (
        "存量无依赖历史：现状口径 = 维持既有口径（不隔离）—— 若此断言失败，"
        "说明生产口径已变，必须同步更新归档与待决项"
    )


# ---------------------------------------------------------------------------
# admin 豁免
# ---------------------------------------------------------------------------


async def test_admin_bypasses_revalidation(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """admin 读已被完全撤权的 run ⇒ **仍然可见**（admin 豁免逐条重验）。

    这是**刻意设计**（`_actorBypassesRevalidation`：``dbUserId is None`` 或
    含 ``admin`` 角色 ⇒ 不做逐条过滤），本用例把它固化，避免将来被无意改动。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    dependency = await _dependencyOf(dbSession, user=user, ds=ds)
    run = await _seedRunWithDependency(
        dbSession,
        runId=_unique("run-int07-admin"),
        createdBy=user.username,
        dependency=dependency,
    )

    await _revokeAll(dbSession, ds=ds)

    response = await client.get(
        f"/api/v1/agent-runs/{run.run_id}",
        headers={"X-User-Id": "int07-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["finalAnswer"] == _SECRET, (
        "admin 豁免逐条重验 ⇒ 完全撤权后仍可见（刻意设计）"
    )
