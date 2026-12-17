"""D08 · 工具停用有效性**复现矩阵**（V1.4 FIX-04 · V5/V9，真实 PG）。

三层矩阵（计划 V1.4 §V5/V9：检查同进程、不同副本、恢复启用三个场景，
停用后新请求实际工具执行次数为零）：

- **层1 直接路径（既有守卫，预期已绿）**：正式写路径停用 + 显式 invalidate
  → ``_resolveTool`` 409（reload_one 命中 enabled=false）。
- **层2 缓存命中路径（RED：真缺陷）**：正式写路径 ``toggleEnabled`` **只提交
  不 invalidate**（生产写路径从不调 registry.invalidate）→ 缓存命中的执行
  仍跑 handler（计数 +1）⇒ 停用无效。
- **层3 跨进程（RED：真缺陷）**：子进程用独立连接禁用工具行（等价另一副本
  的管理员写）→ 本副本缓存命中的执行仍跑 handler ⇒ 停用无效。

修复口径（GREEN）：
- ``AgentRuntimeService._resolveTool`` 每次执行前 ``reload_one`` 核验当前态
  （与编排 executor 同口径；层2/层3 由执行前核验兜住）；
- API 写路径提交成功后精确 invalidate（进程内快速路径同步，V5）；
- ``AgentRunRead`` 增加 ``toolVersion``，执行证据记录 ``tool_invocation``
  （toolName/toolVersion/executionId —— FIX-04：工具调用证据带 A02 执行号）。

样本：``d08_counter`` 工具（handler 被计数桩替换，无副作用、无业务库访问）。
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.dependencies import CurrentUser
from app.domain.enums import (
    AgentPermission,
    AgentResponseLatency,
    AgentStatus,
    AgentTriggerType,
)
from app.domain.exceptions import ConflictError
from app.domain.models import AuditOutbox
from app.domain.schemas import (
    AgentAccessPolicyCreate,
    AgentDefinitionCreate,
    AgentRunRead,
)
from app.services.agent_binding_cache import agent_binding_cache
from app.services.agent_registry_service import AgentRegistryService
from app.services.agent_runtime_service import AgentRuntimeService
from app.services.agent_tool_config_registry import (
    AgentToolConfigRegistry,
    agent_tool_config_registry,
)
from app.services.agent_tool_config_service import AgentToolConfigService
from app.services.execution_context import (
    currentExecutionContext,
    enterExecutionContext,
    newExecutionContext,
    resetExecutionContext,
)
from app.tests.integration.v14_d08_tool_state_support import (
    disableViaSubprocess,
    installCountingAssembly,
    newIsolatedRegistry,
)

_ADMIN = CurrentUser(userId="test-admin", roles=("admin",))

# API 层 admin 头（/agent-tools 写路径要求 admin）
AUTH_ADMIN = {
    "X-User-Id": "admin",
    "X-User-Roles": "admin",
    "X-User-Departments": "IT",
}

_TOOL = {
    # ⚠️ name 必须在 AgentDefinitionCreate 的注册工具白名单内 ⇒ 复用既有
    # ``supplier_360`` 注册名；handler 元数据照常装配，但 handler 被计数桩
    # 替换（无副作用、无业务库访问）⇒ 满足 D08.01「无副作用的计数工具」。
    "name": "supplier_360",
    "description": "D08 无副作用计数工具",
    "data_object": "SUPPLIER",
    "data_layers": ["DIM"],
    "handler_kind": "BUILTIN",
    "handler_ref": "supplier_360",
    "arg_extractor_kind": "supplier_key",
    "enabled": True,
}
_AGENT = "D08_COUNTER_AGENT"

_INPUT = "供应商 100001 的 360° 视图"


@pytest.fixture(autouse=True)
async def _seedAndWarm(dbSession, monkeypatch) -> AsyncIterator[list[str]]:
    """seed 计数工具 + Agent（DIM 层 READ 策略）→ warmUp → 计数桩装配。"""
    counter: list[str] = []
    installCountingAssembly(monkeypatch, counter)

    service = AgentToolConfigService()
    await service.upsertSeed(dbSession, _TOOL["name"], dict(_TOOL))
    await dbSession.commit()

    registry = AgentToolConfigRegistry()
    await registry.warmUp(dbSession)
    tool = registry.get(_TOOL["name"])
    assert tool is not None, "计数工具装配失败"

    await AgentRegistryService().createAgent(
        dbSession,
        AgentDefinitionCreate(
            agent_code=_AGENT,
            agent_name="D08 计数 Agent",
            description="D08 复现矩阵",
            trigger_type=AgentTriggerType.USER_QUESTION,
            response_latency=AgentResponseLatency.REALTIME,
            data_domains=["PROCUREMENT"],
            # 注册名 supplier_360 的规范层集含 FEATURE（DTO validator 校验）；
            # 实际执行策略按装配后的 config 层（DIM）授 READ。
            data_layers=["DIM", "FEATURE"],
            status=AgentStatus.ACTIVE,
            version="v1.0",
            tool_name=_TOOL["name"],
            policies=[
                AgentAccessPolicyCreate(
                    data_object=tool.data_object,
                    permission=AgentPermission.READ,
                    data_layer=layer,
                    notes="D08 复现矩阵",
                )
                for layer in tool.data_layers
            ],
        ),
        _ADMIN,
    )
    await dbSession.commit()

    agent_binding_cache.invalidate()
    await agent_binding_cache.warmUp(dbSession)
    agent_tool_config_registry.invalidate()
    await agent_tool_config_registry.warmUp(dbSession)
    yield counter
    agent_binding_cache.invalidate()
    agent_tool_config_registry.invalidate()


async def _runOnce(dbSession, registry: AgentToolConfigRegistry) -> AgentRunRead:
    svc = AgentRuntimeService(registry=registry)
    return await svc.run(dbSession, _AGENT, _INPUT, actor="d08-test")


async def _disableViaWritePath(dbSession) -> None:
    """正式管理写路径停用（toggleEnabled；API /toggle 底层就是它）。"""
    await AgentToolConfigService().toggleEnabled(dbSession, _TOOL["name"], False, _ADMIN)
    await dbSession.commit()


# ── 层1：直接路径（既有守卫：停用 + 显式 invalidate → 409） ────────────────


async def test_layer1_disabled_with_invalidate_rejected(dbSession, _seedAndWarm):
    counter = _seedAndWarm
    await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]]

    await _disableViaWritePath(dbSession)
    agent_tool_config_registry.invalidate(_TOOL["name"])

    with pytest.raises(ConflictError):
        await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "停用后新请求执行计数增量必须为 0"


# ── 层2：缓存命中路径（生产写路径不 invalidate ⇒ 停用无效） ────────────────


async def test_layer2_disabled_via_write_path_cache_hit_rejected(dbSession, _seedAndWarm):
    """RED→GREEN：正式写路径停用后，缓存命中的执行不得再跑 handler。"""
    counter = _seedAndWarm
    await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "停用前应可执行一次"

    await _disableViaWritePath(dbSession)

    # 不做任何手动 invalidate —— 生产写路径从不通知 registry。
    with pytest.raises(ConflictError):
        await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "停用后缓存命中路径执行计数增量必须为 0"


# ── 层3：跨进程（另一副本/独立连接禁用 ⇒ 本副本缓存命中仍执行） ────────────


async def test_layer3_cross_process_disable_cache_hit_rejected(dbSession, _seedAndWarm):
    """RED→GREEN：跨进程禁用后，本副本的执行前核验必须拒绝。"""
    counter = _seedAndWarm
    replica = await newIsolatedRegistry(dbSession)
    await _runOnce(dbSession, replica)
    assert counter == [_TOOL["name"]]

    disableViaSubprocess(_TOOL["name"])

    with pytest.raises(ConflictError):
        await _runOnce(dbSession, replica)
    assert counter == [_TOOL["name"]], "跨进程停用后执行计数增量必须为 0"


# ── D08.04：并发 reload（asyncio.Lock 竞态下不重复装配、不漏 409） ──────────


async def test_concurrent_resolves_under_lock_are_consistent(dbSession, _seedAndWarm):
    """并发 _resolveTool：全部拿到同一工具；并发停用窗口内不得有执行穿透。"""
    counter = _seedAndWarm
    svc = AgentRuntimeService(registry=agent_tool_config_registry)

    async def _resolve():
        return await svc._resolveTool(dbSession, _TOOL["name"])

    results = await asyncio.gather(*(_resolve() for _ in range(8)))
    assert all(r.name == _TOOL["name"] for r in results), "并发解析全部成功"
    assert counter == [], "resolve 不触发 handler（计数不动）"

    await _disableViaWritePath(dbSession)
    outcomes = await asyncio.gather(
        *(_resolve() for _ in range(8)), return_exceptions=True
    )
    assert all(isinstance(o, ConflictError) for o in outcomes), (
        "并发停用后全部 409（锁保证 reload 幂等，无穿透）"
    )
    assert counter == [], "停用窗口内执行计数增量必须为 0"


# ── V5：API 写路径提交成功后精确 invalidate（进程内同步快速路径） ───────────


async def test_api_toggle_precisely_invalidates_registry(client: AsyncClient, dbSession, _seedAndWarm):
    """toggle 成功提交后，registry 单例对该工具立即失效；重新启用后下一调用恢复。"""
    counter = _seedAndWarm
    name = _TOOL["name"]
    assert agent_tool_config_registry.get(name) is not None
    await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "停用前应可执行一次"

    resp = await client.post(
        f"/api/v1/agent-tools/{name}/toggle", headers=AUTH_ADMIN, json={"enabled": False}
    )
    assert resp.status_code == 200, resp.text
    assert agent_tool_config_registry.get(name) is None, "提交成功后必须精确失效"
    with pytest.raises(ConflictError):
        await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "停用后执行计数增量必须为 0"

    resp = await client.post(
        f"/api/v1/agent-tools/{name}/toggle", headers=AUTH_ADMIN, json={"enabled": True}
    )
    assert resp.status_code == 200, resp.text
    # invalidate 是「移除」（fail-closed）；执行前核验在下一调用时重建有效版本。
    await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]] * 2, "重新启用后下一调用必须恢复执行"


# ── D08-C04：重新启用使用新有效版本 ────────────────────────────────────────


async def test_reenable_executes_with_new_version(dbSession, _seedAndWarm):
    counter = _seedAndWarm
    await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "停用前应可执行一次"

    await _disableViaWritePath(dbSession)
    with pytest.raises(ConflictError):
        await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "停用窗口内执行计数增量必须为 0"

    await AgentToolConfigService().toggleEnabled(dbSession, _TOOL["name"], True, _ADMIN)
    await dbSession.commit()

    result = await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]] * 2, "重新启用后必须使用新有效版本执行"
    assert result.tool_version is not None, "执行证据必须带工具版本"
    assert result.tool_version >= 1


# ── D08-C03：更新回滚（version mismatch）不广播、原配置仍有效 ──────────────


async def test_update_version_mismatch_no_broadcast(dbSession, _seedAndWarm):
    counter = _seedAndWarm
    before = (
        await dbSession.execute(select(func.count()).select_from(AuditOutbox))
    ).scalar_one()

    svc = AgentToolConfigService()
    row = await svc.getTool(dbSession, _TOOL["name"])
    from app.domain.schemas import AgentToolConfigUpdate

    with pytest.raises(ConflictError):
        await svc.updateTool(
            dbSession,
            _TOOL["name"],
            AgentToolConfigUpdate(version=row.version + 100, description="不应生效"),
            _ADMIN,
        )
    await dbSession.rollback()

    after = (
        await dbSession.execute(select(func.count()).select_from(AuditOutbox))
    ).scalar_one()
    assert after == before, "回滚不得产生多余广播（outbox 行数不变）"

    result = await _runOnce(dbSession, agent_tool_config_registry)
    assert counter == [_TOOL["name"]], "原配置必须仍然有效（计数 +1）"
    assert result.tool == _TOOL["name"]
    assert result.execution_id is not None


# ── FIX-04：工具执行证据带 A02 执行号 ──────────────────────────────────────


async def test_tool_invocation_evidence_carries_execution_id(dbSession, _seedAndWarm):
    """外层执行上下文（模拟 chat 轮内调起）⇒ 工具证据/返回值挂同一把执行号。"""
    counter = _seedAndWarm
    fixed = uuid.uuid4()
    token = enterExecutionContext(
        newExecutionContext(entry="chat_sync", executionId=fixed, subject="d08-test")
    )
    try:
        result = await _runOnce(dbSession, agent_tool_config_registry)
        context = currentExecutionContext()
        assert context is not None
        kinds = context.evidenceCollector.kinds()
        assert "tool_invocation" in kinds, "执行证据必须记录 tool_invocation"
        payload = next(
            e.payload
            for e in context.evidenceCollector.entries
            if e.kind == "tool_invocation"
        )
        assert payload["toolName"] == _TOOL["name"]
        assert payload["toolVersion"] == result.tool_version
        assert payload["executionId"] == str(fixed), "证据必须挂 A02 同一执行号"
        assert result.execution_id == str(fixed)
        assert counter == [_TOOL["name"]]
    finally:
        resetExecutionContext(token)


async def test_standalone_run_creates_own_execution_id(dbSession, _seedAndWarm):
    """独立直调 ⇒ 自建一把执行号（上下文无外层时）。"""
    result = await _runOnce(dbSession, agent_tool_config_registry)
    assert result.execution_id is not None
    assert len(result.execution_id) == 36  # UUID 形态
