"""Q4-A03 探针 · 工具网关授权链路（Agent ACL × 编排绑定 × 表级授权）

用途
----
复现「哪些工具因授权缺失而走不通」。判定逻辑**逐字复刻**生产代码：

- Agent ACL：``app/services/agent_runtime_service.py::_enforcePolicies``（:402-449）
  - 工具不声明层 ⇒ 回落 data_object 粒度；否则**逐层**要求可读；
  - ``FORBIDDEN`` / ``FORBIDDEN_WRITE`` 显式否决优先于任何 READ 授予；
  - 可读 = ``permission ∈ {read, masked_read}`` 且 ``data_layer`` 归一化后精确匹配或 ``None`` 通配。
- 编排绑定：``agent_orchestration_binding``（profile → tool），仅 ``enabled=true`` 生效。
- 表级授权（L1）：``data_permission_grant``（subject_type ∈ ROLE/USER/ORG 的并集），
  ``table_name IS NULL`` 视为该主体全表授权；``data_source.table_acl_enabled=false`` 时该闸关闭。
- 工具目标物理表：从工具 SQL 模板 / 常量提取（见 ``TOOL_TARGET_TABLES``）。

数据源：共享库 ``qa_metadata``（只读 SELECT）。脚本**只读**，不写任何表。

用法
----
    cd backend && .venv/bin/python ../Harness/changes/2026-12-31-q4-a03-model-gateway-metering/tools/probe_tool_gateway_acl.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

import asyncpg

# 共享库只读 DSN。**凭据不进产物**（backend/.env 是 gitignored 的本地文件，
# 且它指向的是本包**专用测试库**，不是共享库）⇒ 取值顺序：
#   ① 环境变量 Q4A03_PROBE_DSN
#   ② 标准 libpq 环境变量 PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE
#   ③ 报错退出（绝不静默连到别的库）
def _resolveDsn() -> str:
    explicit = os.environ.get("Q4A03_PROBE_DSN")
    if explicit:
        return explicit
    host = os.environ.get("PGHOST")
    user = os.environ.get("PGUSER")
    password = os.environ.get("PGPASSWORD")
    database = os.environ.get("PGDATABASE")
    if host and user and password and database:
        port = os.environ.get("PGPORT", "5432")
        return f"postgresql://{user}:{password}@{host}:{port}/{database}"
    raise SystemExit(
        "未找到共享库 DSN。请设置 Q4A03_PROBE_DSN（形如 "
        "postgresql://<user>:<pw>@localhost:5433/qa_metadata），"
        "或设置 PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE。"
        "凭据不入产物，请勿把口令写进本仓库。"
    )


DEFAULT_DSN = _resolveDsn()

_READABLE = ("read", "masked_read")
_DENY = ("forbidden", "forbidden_write")

#: 工具 → 其业务 SQL 会引用的物理表（来源见 tools/README 的逐条出处）。
#: 只读工具（零 LLM、只查元数据库）不在此表内 ⇒ L1 闸对它们不适用。
TOOL_TARGET_TABLES: dict[str, tuple[str, ...]] = {
    # agent_tools_procurement.py:263 `_HISTORY_TABLE`
    "purchase_history_query": ("DWD_PURCHASE_ORDER_LINE",),
    # agent_tools_procurement.py:359 buildQuotationSql → :433 FROM
    "quotation_query": ("DWD_PURCHASE_QUOTATION_YEARLY_DTL",),
    # agent_tools_procurement.py:583 buildQuotationCompareSql → :591 FROM
    "quotation_compare": ("DWD_PURCHASE_QUOTATION_YEARLY_DTL",),
}


def _layersOf(raw: object) -> list[str]:
    """``agent_tool_config.data_layers`` 是 jsonb；asyncpg 默认返回 **字符串**。

    ⚠️ 2026-12-31 实踩：asyncpg 不自动解 jsonb ⇒ 直接 ``for x in raw`` 会把
    字符串按字符切分（``['[', '"', 'D', 'W', 'D', ...]``）⇒ 判定全线假红。
    这里显式 json.loads 后再归一化。
    """
    if raw is None:
        return []
    value = raw
    if isinstance(value, (str, bytes)):
        value = json.loads(value)
    if not isinstance(value, list):
        return []
    return [str(x).strip().upper() for x in value if str(x).strip()]


def _normLayer(value: object) -> str | None:
    """复刻 ``agent_runtime_service._normalizeDataLayer``（strip+upper，None 保留）。"""
    if value is None:
        return None
    text = str(value).strip().upper()
    return text or None


def _aclVerdict(
    policies: list[tuple[str, str | None, str]],
    dataObject: str,
    dataLayers: list[str],
) -> tuple[bool, str]:
    """复刻 ``_enforcePolicies`` 的判定，返回 (是否放行, 原因)。"""
    matching = [p for p in policies if p[0] == dataObject]
    if any(p[2].lower() in _DENY for p in matching):
        return False, "显式 FORBIDDEN"
    if not dataLayers:
        if not any(p[2].lower() in _READABLE for p in matching):
            return False, f"对象 {dataObject} 无可读策略"
        return True, "对象粒度放行"
    for layer in dataLayers:
        scoped = [
            p for p in matching if _normLayer(p[1]) in (None, layer)
        ]
        if any(p[2].lower() in _DENY for p in scoped):
            return False, f"层 {layer} 显式 FORBIDDEN"
        if not any(p[2].lower() in _READABLE for p in scoped):
            return False, f"层 {layer} 无可读策略（对象 {dataObject} 策略未覆盖该层）"
    return True, "逐层放行"


async def main() -> int:
    conn = await asyncpg.connect(DEFAULT_DSN)
    try:
        # --- 只读装载 -----------------------------------------------------
        dsRows = await conn.fetch(
            """select id, name, table_acl_enabled from data_source where is_active"""
        )
        aclEnabled = {r["id"]: bool(r["table_acl_enabled"]) for r in dsRows}
        defaultDs = await conn.fetchval(
            """select id from data_source
               where is_active and is_default order by id limit 1"""
        )

        policies: dict[int, list[tuple[str, str | None, str]]] = {}
        for r in await conn.fetch(
            """select p.agent_id, p.data_object, p.data_layer, p.permission
               from agent_access_policy p"""
        ):
            policies.setdefault(r["agent_id"], []).append(
                (r["data_object"], r["data_layer"], r["permission"])
            )

        grants: dict[tuple[str, int], set[str]] = {}
        wildcard: dict[tuple[str, int], bool] = {}
        for r in await conn.fetch(
            """select subject_type, subject_id, table_name from data_permission_grant"""
        ):
            key = (r["subject_type"], r["subject_id"])
            if r["table_name"] is None:
                wildcard[key] = True
            grants.setdefault(key, set()).add(r["table_name"] or "")

        bindings = await conn.fetch(
            """select b.profile_id, b.tool_name, b.enabled,
                      p.agent_id, a.agent_code, p.enabled as profile_enabled
               from agent_orchestration_binding b
               join agent_orchestration_profile p on p.id = b.profile_id
               join agent_definition a on a.id = p.agent_id
               order by a.agent_code, b.sort_order"""
        )
        tools = {
            r["name"]: r
            for r in await conn.fetch(
                """select name, data_object, data_layers, enabled from agent_tool_config"""
            )
        }
        roleIds = {
            r["id"]: r["code"]
            for r in await conn.fetch("""select id, code from roles""")
        }
        userRoles: dict[int, list[int]] = {}
        for r in await conn.fetch("""select user_id, role_id from user_roles"""):
            userRoles.setdefault(r["user_id"], []).append(r["role_id"])
        users = await conn.fetch(
            """select id from users order by id"""
        )

        print("=" * 100)
        print("A. 编排绑定 × Agent ACL（复刻 _enforcePolicies）")
        print("=" * 100)
        blocked = []
        for b in bindings:
            tool = tools.get(b["tool_name"])
            if tool is None:
                print(f"  [绑定缺失工具] {b['agent_code']} -> {b['tool_name']}")
                continue
            layers = _layersOf(tool["data_layers"])
            ok, why = _aclVerdict(
                policies.get(b["agent_id"], []), tool["data_object"], layers
            )
            state = "放行" if ok else "✗ 403 PERMISSION_DENIED"
            flag = "" if (ok and b["enabled"] and tool["enabled"]) else ""
            print(
                f"  {b['agent_code']:42s} -> {b['tool_name']:32s} "
                f"obj={tool['data_object']:14s} layers={layers or '[]'} "
                f"bind={b['enabled']} tool={tool['enabled']} => {state} ({why}){flag}"
            )
            if not ok:
                blocked.append((b["agent_code"], b["tool_name"], why))

        print()
        print(f"  ⇒ 因 Agent ACL 走不通的绑定：{len(blocked)} 条")
        for agent, tool, why in blocked:
            print(f"     - {agent} / {tool}：{why}")

        # --- L1 表级授权 ---------------------------------------------------
        print()
        print("=" * 100)
        print("B. 业务库工具 × L1 表级授权（data_permission_grant，legacy 口径）")
        print("=" * 100)
        dsOn = aclEnabled.get(defaultDs, False)
        print(f"  默认活跃源 id={defaultDs}；table_acl_enabled={dsOn}")
        print(f"  roles = {roleIds}")
        print(f"  users = {[r['id'] for r in users]}")
        print()
        for toolName, tables in TOOL_TARGET_TABLES.items():
            print(f"  工具 {toolName} → 目标表 {list(tables)}")
            for uid in [r["id"] for r in users]:
                subjects = [("USER", uid)]
                subjects += [("ROLE", rid) for rid in userRoles.get(uid, [])]
                granted: set[str] = set()
                hasWildcard = False
                for st, sid in subjects:
                    if wildcard.get((st, sid)):
                        hasWildcard = True
                    granted |= grants.get((st, sid), set())
                if hasWildcard:
                    verdict = "全表授权（通配）"
                    denied: list[str] = []
                else:
                    denied = [t for t in tables if t not in granted]
                    verdict = "放行" if not denied else f"✗ 403 TABLE_ACCESS_DENIED：{denied}"
                print(
                    f"     user={uid:4d} roles={roleIds and [roleIds.get(x) for x in userRoles.get(uid, [])]}"
                    f" ⇒ {verdict}"
                )
            print()

        print("=" * 100)
        print("C. L1 授权矩阵摘要（ROLE 36 / USER 923 / admin 通配）")
        print("=" * 100)
        for st, sid in [("ROLE", 1), ("ROLE", 36), ("USER", 923)]:
            g = grants.get((st, sid), set())
            w = wildcard.get((st, sid), False)
            print(
                f"  {st} {sid}: 表数={len(g)} 通配={w} "
                f"含 DWD_PURCHASE_ORDER_LINE={'DWD_PURCHASE_ORDER_LINE' in g} "
                f"含 DWD_PURCHASE_QUOTATION_YEARLY_DTL="
                f"{'DWD_PURCHASE_QUOTATION_YEARLY_DTL' in g}"
            )
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
