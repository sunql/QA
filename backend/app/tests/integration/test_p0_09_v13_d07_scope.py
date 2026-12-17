"""D07 · P0-09 跨线联合验收 G1（V1.3）—— **收窄与复制接缝**。

**本包是什么**：D07 不实现新功能，只做**跨线联合验收**：把 D01/D02/D05/D06 与
A01/A02/A03 已合入 main 的取证结论，与 P0-09 自己的 J01–J08 / X01–X03 验收矩阵
逐条**对齐到同一个可重放节点**上，并对**跨包接缝处**补真实链路用例。

**为什么要有这一包**：各上游包各自证明了「单条线上的那一段」（例如 D05 证明
「撤权后旧字节不交付」、P0-09 batch1 证明「复制不落孤立副本」），但**接缝**
——「先复制、复制后才撤权、再读副本」——没有任何一包单独覆盖过。G1 放行看的
是接缝，不是各段。

## 本文件的用例 → 验收项

| 用例 | 验收项 | 跨包接缝 |
|---|---|---|
| ``test_j03_real_narrowing_changes_fingerprint_and_isolates_old_aggregate`` | J03 | P1-03 指纹 × P0-01 授权收窄 |
| ``test_j03_multi_step_real_narrowing_isolates_whole_answer`` | J03 | P1-03 逐步依赖 × P0-01 授权收窄 |
| ``test_x01_fork_registration_failure_leaves_no_orphan_after_separate_commit`` | X01 | P0-09 复制原子性 × 归属登记失败 |
| ``test_x03_copy_then_revoke_then_read_copy_reevaluates_dependencies`` | X03 | P0-09 复制 × P0-01 撤权 |

真实 PostgreSQL + 完整 API 链路（``Harness/rules/测试规范.md`` 强制要求）。
asset 模式（完整资产键）为主口径 —— P0-09 的判定键是资产键，不是裸表名。

**防假绿约定**：每条用例都带「前置对照」断言（收窄前可见 / 失权前可见），
并在写档前用**变异测试**（改坏生产判定 ⇒ 本用例必须红）逐条验证过。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DataPermissionAssetGrant,
    SessionMessage,
    SessionOwnership,
    SessionQueryState,
)
from app.services.data_permission_service import getDataPermissionService
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.session_ownership_service import SOURCE_FORK
from app.tests.integration.p009_d07_support import (
    DATABASE,
    OWNER,
    TABLE,
    TABLE_B,
    currentFingerprint,
    installChatFakes,
    seedHistory,
    setupAssetWorld,
)
from app.tests.integration.test_p0_01_acceptance import (
    _grantAsset,
    _unique,
)

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# J03：真实收窄（改授权本身）⇒ 指纹变化 ⇒ 旧聚合隔离
# ---------------------------------------------------------------------------


async def test_j03_real_narrowing_changes_fingerprint_and_isolates_old_aggregate(
    pg_client, dbSession: AsyncSession
) -> None:
    """**真收窄**（授权列变少）⇒ 当前指纹变化 ⇒ 旧聚合值必须隔离。

    为什么这条不能省：既有 J03 用例（``test_p103_dependency_contract.py``）是
    **手种一个过期指纹**（``"0000000000000000"``）来模拟「收窄」—— 它验证的是
    「指纹不等 ⇒ 隔离」这半段，**没有**验证「收窄 ⇒ 指纹变化」那半段。

    ⇒ 若指纹算法忘了把列策略算进去（``_policyFingerprints`` 漏掉 allowcol），
    既有用例**照样全绿**，而线上「金额列被收窄 ⇒ 旧合计仍展示」会真实泄漏。
    本条用**真实授权变更**（allowedColumns 变少）把两半接起来。
    """
    _config, user, ds, roleId = await setupAssetWorld(
        dbSession, grants=((TABLE, ["ID", "AMOUNT"]),)
    )
    sql = "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT"
    wideFingerprint = await currentFingerprint(
        dbSession, user=user, ds=ds, sql=sql
    )

    sessionId = _unique("s-d07-j03-narrow")
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": "旧聚合值：合计 5000 万",
                "sql": sql,
                "fingerprint": wideFingerprint,
                "assets": [f"v1:UNKNOWN:{DATABASE}:{OWNER}:{TABLE}"],
            }
        ],
    )

    # 对照：收窄前旧回答可见（证明用例不是「本来就不可见」的假绿）。
    before = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages",
        headers={"X-User-Id": user.username},
    )
    assert before.status_code == 200, before.text
    assert "合计 5000 万" in before.text, "前置：收窄前旧聚合应可见"

    # 真实收窄：金额列（AMOUNT）不再授权。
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
        allowedColumns=["ID"],
    )
    await dbSession.commit()

    narrowedFingerprint = await currentFingerprint(
        dbSession, user=user, ds=ds, sql=sql
    )
    assert narrowedFingerprint != wideFingerprint, (
        "列级收窄必须改变判定指纹（否则 J03 的收窄半段形同虚设）"
    )

    after = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages",
        headers={"X-User-Id": user.username},
    )
    assert after.status_code == 200, after.text
    assert "合计 5000 万" not in after.text, "收窄后旧聚合值不得继续展示"
    assert ISOLATED_HISTORY_CONTENT in after.text


async def test_j03_multi_step_real_narrowing_isolates_whole_answer(
    pg_client, dbSession: AsyncSession
) -> None:
    """多步汇总里**任一步**的依赖被真实收窄 ⇒ 整条汇总回答隔离。

    与单步用例的差别：多步的依赖在 ``steps_snapshot[].dependency`` 里，
    判定走 ``_stepsSnapshotNoLongerAllowed``（逐步复核 + 指纹比对）。

    两步各依赖**不同资产**（否则指纹相同 ⇒ 无区分度）：第一步依赖
    ``ZJTH.PRECEIPT``（授权列 ``ID,AMOUNT``），第二步依赖 ``ZJTH.PSUPPLIER``
    （授权列 ``ID``）。随后**真实收窄**第一步的资产（AMOUNT 列不再授权）
    ⇒ 第一步记录的指纹过期 ⇒ 整条复合汇总无法拆分 ⇒ 整条隔离。
    """
    _config, user, ds, roleId = await setupAssetWorld(
        dbSession,
        grants=((TABLE, ["ID", "AMOUNT"]), (TABLE_B, ["ID"])),
    )
    sqlA = "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT"
    sqlB = "SELECT ID FROM ZJTH.PSUPPLIER"
    fingerprintA = await currentFingerprint(
        dbSession, user=user, ds=ds, sql=sqlA
    )
    fingerprintB = await currentFingerprint(
        dbSession, user=user, ds=ds, sql=sqlB
    )
    assert fingerprintA != fingerprintB, (
        "两步依赖不同资产 ⇒ 指纹应不同（否则多步判定无区分度）"
    )

    sessionId = _unique("s-d07-j03-multi")
    now = datetime.now(UTC)
    dbSession.add_all(
        [
            SessionMessage(
                session_id=sessionId,
                role="user",
                content="分步问题",
                channel="chat",
                user_id=user.username,
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content="第一步旧聚合值 999；第二步新值 1",
                sql_generated=None,
                channel="chat",
                user_id=user.username,
                steps_snapshot=[
                    {
                        "stepIndex": 0,
                        "sql": sqlA,
                        "dependency": {
                            "contract": "dependency-v1",
                            "stepId": "step-a",
                            "executionId": "d07-j03-multi",
                            "datasourceId": ds.id,
                            "fingerprint": fingerprintA,
                            "policyVersion": 1,
                            "assets": [f"v1:UNKNOWN:{DATABASE}:{OWNER}:{TABLE}"],
                            "integrity": "complete",
                            "documentVersions": [],
                            "semanticReleaseId": None,
                        },
                    },
                    {
                        "stepIndex": 1,
                        "sql": sqlB,
                        "dependency": {
                            "contract": "dependency-v1",
                            "stepId": "step-b",
                            "executionId": "d07-j03-multi",
                            "datasourceId": ds.id,
                            "fingerprint": fingerprintB,
                            "policyVersion": 1,
                            "assets": [f"v1:UNKNOWN:{DATABASE}:{OWNER}:{TABLE_B}"],
                            "integrity": "complete",
                            "documentVersions": [],
                            "semanticReleaseId": None,
                        },
                    },
                ],
                created_time=now,
                updated_time=now,
            ),
            SessionQueryState(
                session_id=sessionId,
                datasource_id=ds.id,
                user_id=user.id,
                turn_count=1,
            ),
        ]
    )
    await dbSession.commit()

    # 对照：收窄前可见（防「本来就不可见」的假绿）。
    before = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages",
        headers={"X-User-Id": user.username},
    )
    assert before.status_code == 200, before.text
    assert "第一步旧聚合值 999" in before.text, "前置：收窄前应可见"

    # 真实收窄：只收窄**第一步**依赖的资产（AMOUNT 列不再授权）。
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id,
            DataPermissionAssetGrant.object_name == TABLE,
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
        allowedColumns=["ID"],
    )
    await dbSession.commit()

    after = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages",
        headers={"X-User-Id": user.username},
    )
    assert after.status_code == 200, after.text
    assert "第一步旧聚合值 999" not in after.text, "收窄后多步旧聚合不得展示"
    assert ISOLATED_HISTORY_CONTENT in after.text


# ---------------------------------------------------------------------------
# X01 / X03：复制接缝（复制 → 撤权 → 再读）
# ---------------------------------------------------------------------------


async def test_x01_fork_registration_failure_leaves_no_orphan_after_separate_commit(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """归属登记失败 ⇒ **消息与归属都无残留**（含「消息已 flush 进库」的情形）。

    既有 X01 用例（``test_p0_09_batch1_recheck.py``）注入的是
    ``claimSessionOwnershipInSession`` 抛错 —— 此时消息行**还没**提交
    ⇒ 回滚天然干净 ⇒ 它验证的是「登记失败不报错」。

    本条注入**更坏**的情形：先 ``flush()`` 把消息行**真正写进数据库**（仍在
    同一事务内，未 commit），再让归属登记失败。
    这是「先 commit 消息、再用独立会话登记归属」旧实现下会产生孤立副本的真实
    形状（旧实现的第一次 commit 已把消息落库 ⇒ 登记失败后残留无主副本）。

    期望：即便消息行已 flush 进库，回滚后也**不得**留下任何副本行 ——
    这才证明「消息写入 + 归属登记」确实在**同一事务**里。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    sourceSessionId = _unique("s-d07-x01-source")
    await seedHistory(
        dbSession,
        sessionId=sourceSessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[{"content": "源回答", "sql": "SELECT ID FROM ZJTH.PRECEIPT"}],
    )

    import app.services.session_fork_service as forkService

    flushed: list[str] = []

    async def _flushThenFail(session, *args, **kwargs):
        """先把待写的消息行 flush 进库（未 commit），再让登记失败。"""
        await session.flush()
        flushed.append("flushed")
        raise RuntimeError("归属登记故障注入")

    monkeypatch.setattr(
        forkService, "claimSessionOwnershipInSession", _flushThenFail
    )

    with pytest.raises(RuntimeError, match="归属登记故障注入"):
        await pg_client.post(
            f"/api/v1/sessions/{sourceSessionId}/fork",
            headers={"X-User-Id": user.username},
        )
    assert flushed, "前置：故障注入必须发生在消息行 flush 之后"

    forkMessages = (
        await dbSession.execute(
            select(SessionMessage).where(SessionMessage.session_id.like("fork-%"))
        )
    ).scalars().all()
    assert forkMessages == [], "登记失败后不得残留已 flush 的消息行（须同事务回滚）"

    forkOwners = (
        await dbSession.execute(
            select(SessionOwnership).where(SessionOwnership.source == SOURCE_FORK)
        )
    ).scalars().all()
    assert forkOwners == [], "登记失败后不得残留归属登记"

    # 源会话零改动。
    sourceRows = (
        await dbSession.execute(
            select(SessionMessage).where(
                SessionMessage.session_id == sourceSessionId
            )
        )
    ).scalars().all()
    assert len(sourceRows) == 2, "源会话的消息行数不得变化"


async def test_x03_copy_then_revoke_then_read_copy_reevaluates_dependencies(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**先复制、后撤权、再读副本** ⇒ 副本按原依赖重新判定，不泄旧字节。

    这是 X03 的真实形状：副本生成时**尚有权**，撤权发生在副本生成**之后**。
    既有证据（P0-09 batch1 的 ``test_t02_fork_copies_only_visible_answers``）
    覆盖的是「复制**时**已失权」—— 那是复制入口的逐条过滤，不是 X03 的时序。

    **关键时序（否则本条是假绿）**：副本**不复制** ``session_query_state`` ⇒
    刚复制出来的副本**没有数据源归因** ⇒ 读时一律按「无法归因 ⇒ 隔离」处理
    ⇒ **无论撤没撤权，旧值都不会出现**（本条若停在这里就白测了）。

    ⇒ 必须让副本**先获得归因**（在副本里问一个真问题 ⇒ 落
    ``session_query_state``），此时副本里的旧回答**是可见的**（对照断言），
    再撤权 ⇒ 副本必须**重新判定**并隔离旧值。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    sourceSessionId = _unique("s-d07-x03-source")
    await seedHistory(
        dbSession,
        sessionId=sourceSessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": "SECRET-旧聚合值 8888",
                "sql": "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT",
            }
        ],
    )
    headers = {"X-User-Id": user.username}

    # ① 复制（此时尚有权）。
    forked = await pg_client.post(
        f"/api/v1/sessions/{sourceSessionId}/fork", headers=headers
    )
    assert forked.status_code == 200, forked.text
    forkId = forked.json()["sessionId"]

    # ② 在副本里问一个真问题 ⇒ 副本获得数据源归因（session_query_state）。
    await installChatFakes(monkeypatch, dbSession, _config)
    chat = await pg_client.post(
        "/api/v1/chat",
        json={
            "sessionId": forkId,
            "question": "各供应商的收货数量汇总",
            "datasourceId": ds.id,
        },
        headers=headers,
    )
    assert chat.status_code == 200, chat.text
    attribution = (
        await dbSession.execute(
            select(SessionQueryState).where(
                SessionQueryState.session_id == forkId
            )
        )
    ).scalars().all()
    assert attribution, "前置：副本须先获得数据源归因，否则撤权前后读都是隔离（假绿）"

    # 对照：有归因且未撤权 ⇒ 副本里旧值**可见**（证明后面的隔离是撤权导致的）。
    beforeRevoke = await pg_client.get(
        f"/api/v1/sessions/{forkId}/messages", headers=headers
    )
    assert beforeRevoke.status_code == 200, beforeRevoke.text
    assert "SECRET-旧聚合值 8888" in beforeRevoke.text, (
        "前置：有归因且未撤权时，副本旧值应可见"
    )

    # ③ 撤权（发生在复制**之后**）。
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id
        )
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()

    # ④ 再读副本：不得展示旧聚合值。
    afterRevoke = await pg_client.get(
        f"/api/v1/sessions/{forkId}/messages", headers=headers
    )
    assert afterRevoke.status_code == 403, afterRevoke.text
    assert "SECRET-旧聚合值 8888" not in afterRevoke.text, (
        "副本生成后才撤权 ⇒ 副本不得继续展示旧聚合值"
    )
