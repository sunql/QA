# Q4-A03 · tools · 可复跑探针（只读）

两个探针都**只做 SELECT**，连接**共享库** `qa_metadata`（5433，dev/prod 同库，本包只读）。
**凭据不入产物**：DSN 由环境变量提供（`Q4A03_PROBE_DSN`，或标准 `PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE`）。

## 运行

```bash
cd <repo>/.worktrees/q4-a03
export Q4A03_PROBE_DSN='postgresql://<user>:<pw>@localhost:5433/qa_metadata'
backend/.venv/bin/python Harness/changes/2026-12-31-q4-a03-model-gateway-metering/tools/probe_tool_gateway_acl.py
backend/.venv/bin/python Harness/changes/2026-12-31-q4-a03-model-gateway-metering/tools/probe_metering_ledger.py
```

⚠️ **不要**把 `backend/.env` 的 `DATABASE_URL` 直接用在这儿——它指向本包**专用测试库**
`qa_metadata_test_q4a03`（5434，空库），用它会得到「全部 0 行」的假结论。

## 两个探针各做什么

| 探针 | 判定逻辑来源 | 输出 |
|---|---|---|
| `probe_tool_gateway_acl.py` | 逐字复刻 `backend/app/services/agent_runtime_service.py::_enforcePolicies`（:402-449）与 `backend/app/services/data_access_guard.py::_assertLegacyMode`（:264-315） | ① 编排绑定 × Agent ACL 逐条判定；② 业务库工具 × L1 表级授权逐主体判定 |
| `probe_metering_ledger.py` | 直接统计 `session_token_usage` / `agent_orchestration_usage` / `wiki_token_usage` + `llm_config` | 模型登记与获准状态、`cost_source` 词表、零单价模型用量行、`model_name` ↔ `llm_config` 一致性、`execution_id` 覆盖率、`purpose` 分布 |

## 已知的两个坑（改脚本前先读）

1. **`data_layers` 是 `jsonb`，asyncpg 不自动解**（默认返回字符串）⇒ 直接迭代会把
   `'["DIM"]'` 按字符切成 `['[', '"', 'D', 'I', 'M', '"', ']']` ⇒ 判定**全线假红**。
   必须先 `json.loads`（见 `probe_tool_gateway_acl.py::_layersOf`）。
   —— 本包首次跑就踩中（假绿 23 条，真值 6 条）。
2. **探针连错库会得到「全 0」**⇒ 每次跑完先看 §1 的 `llm_config` 行数是不是 7。
