# Q4-A03 · verification · 验收记录

日期：2026-12-31 ｜ 候选 SHA：`7d521874`（基点）→ 本包分支 `feat/q4-a03-model-gateway-metering`
环境：本包专用测试库 `localhost:5434/qa_metadata_test_q4a03`（alembic **0235**）｜
共享库 `localhost:5433/qa_metadata`（**只读 SELECT**）｜Neo4j 测试实例 `localhost:7688`

> 按 `docs/1230/QA_Harness_第四批开发工作包_V1.3/05_验收规则与证据模板.md` 的「每包提交记录」表逐条登记。
> **结论只用「通过 / 失败 / 待验」**；待验行**不预填**真实运行号。

---

## 1　每包提交记录

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| T1 模型编排 · 路由与能力映射 | 候选 `7d521874`（本地 worktree，未打镜像） | 共享库 `qa_metadata`；`llm_config` 7 行/4 active；`roles` 2 行；`system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS` = 3 模型 | 读 `model_router_service.py:80-186`、`model_gateway/*`、`agent_orchestration_run_service.py:454-466`；预期：能力过滤 → 授权交集 → 预算 → 亲和 → 阈值 → 加权；编排链路只校验 `is_active` | 与预期一致 | `baseline.md` §1.2/§1.3 | **通过**（编排链路缺受控数据闸门 ⇒ 已登记 U-6，责任 A 线 + 安全负责人） |
| T1 模型端点获准状态 | 同上 | `llm_config` 列清单 16 列 | 读 `information_schema.columns` + 全表枚举；预期：存在模型获准登记位 | **不存在**（无 approver/approval 类字段，无 `model_approval` 类表） | `evidence/04-metering-ledger-probe.log` §1 | **待验**（业务获准登记缺位 ⇒ U-1，责任 环境方 + A 线；复验条件：登记位落地并有 4 个 active 端点的获准记录） |
| T2 工具注册表枚举 | 同上 | `agent_tool_config` 17 行（13 enabled / 4 disabled） | SELECT 全表；预期：与 `seed_agent_tool_configs.py` 一致 | 一致（wiki_search / wiki_read / rule_evaluate / coverage_status 四条 disabled，但其对应 4 个 Agent 仍 `status='active'`） | `baseline.md` §2.1 | **通过**（含 1 条新发现：Agent active + 工具 disabled 的组合） |
| T2 编排绑定 × Agent ACL | 同上 | `agent_orchestration_binding` 21 条；`agent_access_policy` 25 条 | 跑 `tools/probe_tool_gateway_acl.py`（逐字复刻 `_enforcePolicies`）；预期：判定与生产一致 | **6 条走不通**（policy_compliance_check ×2、quotation_query ×1、material_search ×1、supplier_360 ×1、graph_traverse ×1） | `evidence/01-tool-gateway-acl-probe.log` §A | **失败**（授权缺失 ⇒ 已登记 U-4，责任 采购业务负责人 + 平台管理员；复验条件：补齐对应 `agent_access_policy` 或改绑定后重跑探针） |
| T2 表级 ACL（业务库工具） | 同上 | `data_permission_grant` 54 行（ROLE 1 通配 / ROLE 36 36 表 / USER 923 17 表）；默认活跃源 id=1 `table_acl_enabled=true` | 同上探针 §B；预期：逐主体判定 | `purchase_history_query`（`DWD_PURCHASE_ORDER_LINE`）**10/15 用户 403**；`quotation_query` / `quotation_compare`（`DWD_PURCHASE_QUOTATION_YEARLY_DTL`）**9/15 用户 403** | `evidence/01-tool-gateway-acl-probe.log` §B | **失败**（授权缺失 ⇒ 已登记 U-5；复验条件：补 `data_permission_grant` 行 + 绑定 `ontology_class` id=20 的 `source_table`） |
| T2 三段执行链一致性 | 同上 | — | 读 `agent_tools.py` / `agent_orchestration_tool_executor.py` / `agent_runtime_service.py` / `agent_tool_guard.py` | UI/REST/编排三入口的**身份**与**参数白名单**三套口径；编排工具上下文丢 `datasource`/`user` | `baseline.md` §2.2/§2.7 | **失败**（⇒ U-7，责任 A 线） |
| T3 计量记录点逐条核对 | 同上 | `session_token_usage` 36 269 / `agent_orchestration_usage` 319 / `wiki_token_usage` 154 | 跑 `tools/probe_metering_ledger.py`；预期：每条 LLM 调用路径有落库动作 | 37 条路径全部有落库动作；**无「整条路径完全不落库」**；但存在 9 类失败路径/口径缺口 | `evidence/04-metering-ledger-probe.log` | **通过**（记录点清单完备性） |
| T3 计量漏记（缺陷复现） | 同上 | L4 链路；`LlmClientError.tokens` 通道 | 新增 `backend/app/tests/integration/test_l4_failure_path_metering.py`；预期（RED）：失败那一轮的用量**不**落台账 | **RED 复现**：`AssertionError: ... 实际 0 行`；用例 2（不带 token ⇒ 不产生额外行）通过 | `evidence/02-red-log-l4-failure-metering.log` | **失败**（缺陷成立 ⇒ 进入修复，见 T3-fix） |
| T3-fix 最小实现 | 同上 | 改动 `backend/app/services/agent_runtime_service.py`（+68/-2） | 跑同一测试文件；预期（GREEN）：2 passed | **2 passed** | `evidence/03-green-log-l4-failure-metering.log` | **通过**（详见 §3 变更与验证） |
| T3-fix 回归 | 同上 | 同上 | `pytest app/tests/integration/test_l4_agent_loop_metering.py test_l4_agent_loop.py test_agent_runtime_api.py test_l4_failure_path_metering.py` | **24 passed, 1 skipped**（skip：Neo4j 图推理用例，本机 7688 未就绪，与本包无关），退出码 0 | 同上命令输出 | **通过** |
| T3 口径不可比 | 同上 | `cost_source` 词表 | 同上探针；预期：跨表标签可对齐 | **四套口径**：session 小写 {measured, estimated, unknown, NULL} / 编排大写 {ESTIMATED, UNKNOWN} / `wiki_token_usage` **无该列** / modeling·discovery 在表外 | `evidence/04-metering-ledger-probe.log` §2 | **失败**（⇒ U-8，责任 A 线 + D08 口径裁决） |
| T3 零单价模型 | 同上 | active 且单价为 0：MiniMax-M3 / Qwen3.8-27B-4bit / Qwen4-35B-A3B-4bit | 同上探针 §3 | session 侧 **309 行**、编排侧 **32 行** cost 恒 0 但带标签 ⇒ 与「真的免费」不可区分；且授权名单 3 个模型中 2 个是零单价 | 同上 | **失败**（⇒ U-2，责任 模型成本责任方 + 环境方） |
| T3 可追溯性 | 同上 | — | 同上探针 §4 | `model_config_id=1` 但台账名 `deepseek-flash` **11 行** cost 0.064890（成本挂到别的配置行）；`deepseek-flash` 115 行未登记；`execution_id` 覆盖 89/36 269（0.25%） | 同上 §4 | **失败**（⇒ U-10，责任 A 线） |
| T4 退役 / 降级路径 | 同上 | — | 读 `agent_tool_config_registry.py` / `agent_tool_config_service.py` / `main.py:940` / `semantic_registry_rag_gate.py` / `agent_orchestration_runner.py` | 停用跨进程立即生效；版本无内置回滚；编排关闭 ⇒ 404；检索维度全空 ⇒ 200 空结果 | `baseline.md` §4 | **通过**（降级形态三档已归档；与 B03「过滤后恒空」合并判读） |
| T5 未关问题登记 | 同上 | — | — | 12 条（U-1 ~ U-12），逐条写明缺什么/谁能解/影响哪个下游 | `baseline.md` §5 | **通过** |
| 提交前 `git diff --check` | — | — | `git diff --check` | 见 §4 | — | **通过** |

---

## 2　缺陷复现与修复的完整链条（可复核）

### 2.1 缺陷陈述

> **L4 Agent Loop：失败的那一轮自己已消耗的 Token 完全不进台账。**
>
> `backend/app/services/agent_runtime_service.py` 的 `run_agent_loop` 中
> `except Exception:` 分支把异常整个吞掉，既不读 `LlmClientError.tokens`，
> 也不走 `backend/app/services/llm_retry_policy.py:99` 的 `consumedTokens`。
>
> 触发形态：`backend/app/infrastructure/llm/openai_client.py:392-406` ——
> provider 已返回响应（含 usage）、但 `tool_calls` 后处理解析失败时，
> **已读取**的 usage 被挂到 `LlmClientError.tokens` 上抛。
>
> 后果：该轮**真实计费**的钱在 `session_token_usage`、监控埋点
> `session_message.token_cost_usd`、会话成本报表里**全部消失**。
> 规模参照：真实台账 `purpose='l4_agent_loop'` **37 行**、`prompt_tokens` 合计 **3 153 102**、
> cost **4.163486**。

### 2.2 RED

```
cd backend && TEST_NEO4J_URI=bolt://localhost:7688 \
  .venv/bin/python -m pytest app/tests/integration/test_l4_failure_path_metering.py -p no:randomly -q
```

（还原生产代码到 HEAD 后执行，原始日志 `evidence/02-red-log-l4-failure-metering.log`）

```
FAILED app/tests/integration/test_l4_failure_path_metering.py::test_l4_failed_round_carries_consumed_tokens_into_ledger
>       assert len(rows) == 1, (
E       AssertionError: 失败那一轮的 LLM 用量必须落且仅落一条 l4_agent_loop 台账，实际 0 行
E       assert 0 == 1
1 failed, 1 passed
```

反向防线用例（不带 token 的异常 ⇒ 不产生额外行）**修复前即通过** ⇒ 该缺口此前确实不存在。

### 2.3 GREEN

```
cd backend && TEST_NEO4J_URI=bolt://localhost:7688 \
  .venv/bin/python -m pytest app/tests/integration/test_l4_failure_path_metering.py -p no:randomly -q
```

（`evidence/03-green-log-l4-failure-metering.log`）

```
2 passed, 1 warning in 4.16s
```

### 2.4 回归

```
cd backend && TEST_NEO4J_URI=bolt://localhost:7688 \
  .venv/bin/python -m pytest \
    app/tests/integration/test_l4_agent_loop_metering.py \
    app/tests/integration/test_l4_agent_loop.py \
    app/tests/integration/test_agent_runtime_api.py \
    app/tests/integration/test_l4_failure_path_metering.py \
    -p no:randomly -q
```

```
24 passed, 1 skipped, 1 warning in 31.81s
```

⚠️ **未跑全量**：`Harness/rules/测试规范.md` §「测试执行纪律」明确禁止在本地/AI 执行体上
跑全量 `app/tests/unit`（会挂死）。本次只跑自己包 + 直接相关回归文件。
覆盖率：CI 分片给出，本包未自行跑全量覆盖率（规范 §1）。

---

## 3　代码变更清单与判定

| 文件 | 变更 | 判定 |
|---|---|---|
| `backend/app/services/agent_runtime_service.py` | ① 新增 `_addFailedRoundUsage(state, exc, *, cost_per_1k_input, cost_per_1k_output)`；② `run_agent_loop` 的 `except Exception as exc:` 分支在置 `terminated_reason="error"` **之前**调用它 | **通过**：只信 `LlmClientError` 携带的用量；异常不带 token ⇒ 不补（零 token 不落行）；`total_cost` 用 float 与成功轮同型 |
| `backend/app/tests/integration/test_l4_failure_path_metering.py` | 新增 2 个集成用例（真实 PG + 完整 API 链路 `POST /api/v1/chat`） | **通过** |

**未改动**：`llm_config` / `agent_access_policy` / `data_permission_grant` / `system_config` /
`agent_tool_config` 任何一行；任何 `.github/workflows/`、CI 基线文件；5433 库（只读 SELECT）。

### 3.1 过程中踩到并修正的一个假绿陷阱（记录在案）

第一次 GREEN 尝试仍失败（0 行）。根因：`state["total_cost"]` 初始值是 float `0.0`
（成功轮用的是 `float(_cost_for_usage(...))`），而 `_cost_for_usage` 返回 `Decimal`
⇒ `float + Decimal` 抛 `TypeError` ⇒ **异常在 except 分支里再次穿出去**，
被 `chat_l4` 的 `except Exception` 吞掉 ⇒ 台账仍为空。
修正：`state["total_cost"] = float(state["total_cost"]) + float(_cost_for_usage(...))`。

⇒ 这条同时是**元教训**：补记代码跑在 except 分支里，**它自己抛异常会把补记悄悄吃掉**，
且表面现象是「台账 0 行」而不是「补记报错」。

### 3.2 一处我改了的判断（`cost_source`）

初版断言失败行为 `estimated`；实跑 `measured`。核对 `services/token_usage_service.py:31-33`
的 SSOT 后**修正断言为 `measured`**：L4 的 `complete_with_tools` 是**非流式**调用，
异常携带的是**完整** provider usage，不是「只有部分用量」⇒ 属 `measured`。
`ai_application_answer.py:273` 用 `estimated` 是因为那条路径同时覆盖流式中断（保守口径）。
**该差异已如实登记**（baseline §3.2），留给 D08 做跨表口径裁决。

---

## 4　纪律检查

| 检查项 | 命令 / 依据 | 结果 |
|---|---|---|
| 工作区初始状态 | `git status --short`（worktree） | 干净 |
| HEAD / 分支 | `git rev-parse HEAD` / `git branch --show-current` | `7d521874` / `feat/q4-a03-model-gateway-metering` |
| 提交前空白检查 | `git diff --check` | 无输出（通过） |
| 只读 5433 | 两个探针全文仅 `select` | ✔ 无 insert/update/delete/commit |
| 脱敏 | 归档中只出现「有/无 key」布尔与端点主机名 | ✔ 无任何 `api_key_encrypted` / password 值 |
| 未代签 | 验收结论只用「通过 / 失败 / 待验」；待验行注明责任方与复验条件 | ✔ |
| 未改 CI | 未触碰 `.github/workflows/`、`.github/ci-core-test-set.json` | ✔ |
| 并行纪律 | 只跑本包 + 直接相关用例文件，未跑全量 | ✔ |

---

## 5　待验清单（缺证，需他人补齐）

| # | 待验项 | 缺口 | 责任 | 补验条件 |
|---|---|---|---|---|
| W-1 | 4 个 active 模型端点的**业务获准登记** | 登记位在仓库里不存在 | 环境方 + A 线 | 登记位落地 + 4 个端点各有获准记录 |
| W-2 | 编排链路的**受控数据模型授权**实测 | 编排链路零闸门；本包未改代码 | A 线 + 安全负责人 | 在 `_loadActiveModel` 补 allowlist 交集后，用受控源建 run 实测拒绝 |
| W-3 | 6 条编排绑定的**可跑性**实测 | 只做了「用生产判定逻辑跑真实授权数据」的静态判定，未发真实编排 run | 采购业务负责人 + 平台管理员 | 补齐授权后发一次真实 `POST /api/v1/agent-runs`，核对不再 `PERMISSION_DENIED` |
| W-4 | 3 个业务库工具的**真实 403** | 同上（静态判定）；且本机无 Oracle 业务库实例 | 数据权限责任人 | 在受控 Oracle 实例上以非 admin 身份实调，核对 403 `TABLE_ACCESS_DENIED` |
| W-5 | **零单价模型**的补单价 | 3/4 active 模型单价为 0 | 模型成本责任方 | 单价补齐后重跑 `tools/probe_metering_ledger.py`，核对该批历史行的成本能否重算 |
| W-6 | **流式中断台账缺口**（L-2） | 未改代码（属 A 线后续） | A 线 | 公共 mixin 落地后，用「客户端中途断开」场景实测台账有 UNKNOWN 行 |
| W-7 | **工具停用后的旧会话/缓存不可绕过** | 已从代码确认（`invalidate` + `reload_one(populate_existing=True)`），**未做运行时实测**（需跨进程环境） | B06 / D08 | 跨进程实测：停用工具后，用旧会话/旧缓存再调，核对仍被拒 |
| W-8 | **`/admin/tools` UI** | 前端无该页面（已确认） | C 线 + 平台管理员 | 决定：补页面，还是把后端 docstring 的说法改成 REST |

---

## 6　结论

- **本包判定：部分通过 / 部分失败 / 部分待验**（按 05 表口径逐条见 §1）。
- **代码侧**：复现并修复了 1 个明确代码缺陷（L4 失败轮 Token 漏记），RED→GREEN，回归 24 passed。
- **配置/授权侧**：**6 条编排绑定 + 19 个工具×主体组合**因授权缺失走不通；
  **3/4 active 模型无业务获准登记**；**零单价**使成本口径失真。
  这些**一律只出证据、不代签、不代授权**。
