"""D08 · 工具停用复现/验证的**共享支持**（V1.4 FIX-04 · V5/V9）。

拆成独立模块的两个原因（同 p007_d05_support 先例）：

1. 用例文件保持 ≤800 行；「计数工具装配器」在多个用例间共享；
2. **D05 跨副本复核直接复用本模块**：计数 handler 让「停用后实际执行次数」
   变成可观测的整数（D08.01 口径），跨副本比对只看计数增量，不依赖 handler
   的业务副作用（无副作用 ⇒ 复跑安全）。

提供：

- ``CountingToolAssembly``：``AgentToolAssembly`` 透明包装 —— 元数据照常真装配，
  仅把 handler 换成**无副作用计数 handler**（计数器由调用方持有）；
- ``installCountingAssembly``：把包装装配器换进 registry 模块（monkeypatch，
  用例结束自动还原）；
- ``newIsolatedRegistry``：新建独立 ``AgentToolConfigRegistry`` 并 warmUp
  （副本模拟：多实例各自持有缓存，互不感知 invalidate）；
- ``disableViaSubprocess``：**真·跨进程**禁用 —— 子进程用独立 asyncpg 连接
  直接改 ``agent_tool_config.enabled``（模拟另一副本/另一实例的管理员写），
  本进程的 registry 与 outbox invalidate 钩子都收不到任何通知。

仅测试辅助；不参与生产路径。样本只读、无真实业务工具被操作。
"""

from __future__ import annotations

import dataclasses
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from app.services.agent_tool_config_registry import AgentToolConfigRegistry
from app.services.agent_tool_types import AgentTool, ToolResult

# 计数 handler 的 ToolResult（无 LLM、无业务库、无副作用）。
COUNTING_RESULT = ToolResult(data={"counted": True}, answer="d08-counting")


class CountingToolAssembly:
    """透明包装 ``AgentToolAssembly``：handler 换成计数桩，其余元数据不动。

    ``counter`` 是调用方持有的 ``list[str]``（每次 handler 调用 append 工具名）；
    用 list 而非 int 是为了在测试断言里直接看「调用序列」。
    """

    def __init__(self, counter: list[str]) -> None:
        self._counter = counter

    def assemble(self, config_row: Any) -> AgentTool:
        from app.services.agent_tools import AgentToolAssembly

        tool = AgentToolAssembly.assemble(config_row)
        counter = self._counter

        async def _countingHandler(session: Any, args: dict, ctx: Any) -> ToolResult:
            counter.append(tool.name)
            return COUNTING_RESULT

        return dataclasses.replace(tool, handler=_countingHandler)


def installCountingAssembly(
    monkeypatch: pytest.MonkeyPatch, counter: list[str]
) -> None:
    """把计数装配器换进 registry 模块（warmUp / reload_one 都会经过它）。"""
    monkeypatch.setattr(
        "app.services.agent_tool_config_registry.AgentToolAssembly",
        CountingToolAssembly(counter),
    )


async def newIsolatedRegistry(session: Any) -> AgentToolConfigRegistry:
    """新建**独立** registry 实例并 warmUp（模拟另一个副本的缓存）。"""
    registry = AgentToolConfigRegistry()
    await registry.warmUp(session)
    return registry


_SUBPROCESS_DISABLE_SCRIPT = textwrap.dedent(
    """
    import asyncio, os, re, sys
    import asyncpg

    def _resolveUrl() -> str:
        # CI 没有 backend/.env ⇒ 优先继承父进程环境（CI 注入 TEST_DATABASE_URL /
        # DATABASE_URL），.env 仅作本地回退；都无 ⇒ 显式失败（不猜）。
        for var in ("TEST_DATABASE_URL", "DATABASE_URL"):
            v = os.environ.get(var)
            if v:
                return v
        url = [l for l in open({env_path!r}) if l.startswith('DATABASE_URL=')][0]
        return url.strip().split('=', 1)[1]

    async def main() -> None:
        url = _resolveUrl()
        m = re.match(r'postgresql\\+asyncpg://([^:]+):([^@]+)@([^:/]+):(\\d+)/(.+)', url)
        conn = await asyncpg.connect(
            user=m[1], password=m[2], host=m[3], port=int(m[4]), database=m[5]
        )
        row = await conn.fetchrow(
            'UPDATE agent_tool_config SET enabled = false, '
            'version = version + 1, updated_time = now() '
            'WHERE name = $1 RETURNING name, enabled, version',
            {tool_name!r},
        )
        await conn.close()
        if row is None:
            print('MISSING')
            sys.exit(3)
        print('DISABLED', row['name'], row['enabled'], row['version'])

    asyncio.run(main())
    """
)


def disableViaSubprocess(tool_name: str) -> int:
    """**真·跨进程**禁用工具行（独立连接 + 独立事务，立即提交）。

    用子进程而非同进程第二个 session：同进程写不会穿透「另一副本」的语义
    （进程内对象仍共享模块级状态）；子进程只有 TCP 连接，等价于另一个实例。
    返回子进程退出码（0 = 已禁用）。

    数据源优先级：父进程环境 ``TEST_DATABASE_URL`` / ``DATABASE_URL``（CI 注入）
    → worktree ``backend/.env``（本地回退，须指向可销毁库）。都无 ⇒ 子进程显式失败。
    """
    envPath = Path(__file__).resolve().parents[3] / ".env"
    script = _SUBPROCESS_DISABLE_SCRIPT.format(env_path=str(envPath), tool_name=tool_name)
    proc = subprocess.run(
        [sys.executable, "-I", "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"跨进程禁用失败 rc={proc.returncode} stdout={proc.stdout!r} stderr={proc.stderr!r}"
        )
    return proc.returncode


async def reEnableViaService(session: Any, name: str, actor: Any) -> Any:
    """正式管理写路径重新启用（toggleEnabled True）。"""
    from app.services.agent_tool_config_service import AgentToolConfigService

    return await AgentToolConfigService().toggleEnabled(session, name, True, actor)
