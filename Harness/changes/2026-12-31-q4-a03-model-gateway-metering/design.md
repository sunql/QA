# Q4-A03 · design · 判定口径与本包设计

日期：2026-12-31 ｜ 候选 SHA：`7d521874` ｜ 分支：`feat/q4-a03-model-gateway-metering`

---

## 1　设计前提（来自任务书与仓库硬约束）

1. **禁止新增平行编排框架**（任务书 §1）。⇒ 本包**没有**新建任何编排器 / 路由器 / 工具网关 /
   计量框架；只读现有实现 + 出证据。
2. **「存在」≠「已获准」**（本包硬规则 7）。⇒ 模型端点、工具、授权行一律分三档记：
   `已登记` / `已登记且获准` / `已登记但未获准`。
3. **改配置 = 代授权**（本包开发范围）。⇒ 只出证据、不改配置、不改授权数据。
4. **仓库硬约束 #3：每次 LLM 调用必须记录 Token 消耗与成本** ⇒ 「漏记」= 缺陷，可改代码；
   「记录了但口径不可比」= 口径问题，本包只出证据（除非能复现为明确代码缺陷）。
5. **真实 PostgreSQL + 完整 API 链路**（`Harness/rules/测试规范.md`）⇒ 计量类结论必须来自
   **真实调用或真实落库记录**；不许用 mock 替代真实验收。

---

## 2　三条判定链的口径（本包采用的唯一口径）

### 2.1 模型编排链

```
入口 (getCurrentUser)
  ├─ /api/v1/models            → ModelConfigService（写面 requireAdmin）
  ├─ /api/v1/agent-runs        → AgentOrchestrationRunService.createRun
  │     └─ model_config_id → _loadActiveModel：仅校验「存在」+ is_active
  └─ Chat / 研究               → ModelRouterService.selectModel
        能力过滤 → 授权交集 → 预算 → 亲和 → 阈值 → 加权随机
```

**「未获准登记」的判定**：模型端点的**业务**获准登记位在仓库里**不存在**
（`llm_config` 无 approver 类字段、无 `model_approval` 类表）。
唯一与模型相关的运行期授权是 `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`，
它的语义是「**受控数据**可用的外部模型名单」，**不是**业务获准登记。

⇒ 本包对每个模型端点给出**两行**结论：
- **运行期授权状态**（在/不在 `LLM_CONTROLLED_DATA_ALLOWED_MODELS`）；
- **业务获准登记状态**（一律「缺位」，责任 = 环境方 + A 线）。

### 2.2 工具网关链

```
注册：agent_tool_config (17 行) ──seed──▶ AgentToolAssembly.assemble
                                        ├─ handler_ref ∈ BUILTIN_HANDLERS 白名单
                                        ├─ arg_extractor_kind ∈ ARG_EXTRACTORS 白名单
                                        └─ read_only = (BUILTIN ∧ READ_ONLY_HANDLER_REFS)
缓存：AgentToolConfigRegistry（warmUp / invalidate / reload_one(populate_existing)）
鉴权：① AgentAccessPolicy（对象×层，deny-by-default）
      ② 表级 ACL（business_db_pool.execute_read_only → data_access_guard.assertTablesAllowed）
      ③ 文档密级闸（仅 DOCUMENT 类工具）
调用：prepare()（六闸，不碰 handler） → invoke()（唯一 handler 调用点）
回传：直跑 → AgentRunRead + agent_run_log；编排 → agent_orchestration_step.output
```

**「走不通」的判定**：沿用生产代码自己的判定函数
（`agent_runtime_service._enforcePolicies` + `data_access_guard._assertLegacyMode`），
**逐字复刻**到探针里，喂**真实库行**。
⇒ 结论不是「读代码推测」，而是「用生产判定逻辑跑真实数据」。

**分母口径纪律**（承 Q4-B03）：本包的「走不通」**只统计工具网关这一段**，
不与 B03 的 726 格授权矩阵混算——B03 是「人 × 数据面」，本包是「绑定 × 工具 × 主体」。
两者**不可相加**，只能并列引用。

### 2.3 计量链

```
落库载体：session_token_usage (chat/研究/工具型)
         agent_orchestration_usage (编排)
         wiki_token_usage (wiki)   ← 无 cost_source 列
         modeling_run / discovery_run (建模/发现)

口径判定三问：
  ① 这次 LLM 调用有没有落库行？          ⇒ 漏记 / 不漏记
  ② 落了行，标签能不能解释这行金额？      ⇒ 口径不可比的具体形态
  ③ 这行能不能回指到一条 llm_config？    ⇒ 可追溯性
```

**「漏记」的严格定义**：一次真实发生的 LLM 调用，在**所有**台账表里**查不到**对应行。
⇒ 只有「provider 已计费但异常吞掉了用量」这类才算漏记；
「provider 压根没报 usage」在本包按仓库既有口径（零 token 不落行）**不算缺陷**，
但要作为「口径分歧」单列（因为编排侧对同一现象记 `UNKNOWN` 行）。

---

## 3　本包改动的设计（唯一一处代码修复）

### 3.1 缺陷陈述

> `AgentRuntimeService.run_agent_loop` 的 `except Exception:` 分支把异常整个吞掉，
> 既不读 `LlmClientError.tokens`，也不走 `consumedTokens(exc)`。
> ⇒ **失败的那一轮自己已消耗的 Token 完全不进台账。**

### 3.2 为什么这是「明确代码缺陷」而不是「口径分歧」

| 判据 | 成立 |
|---|---|
| 违反仓库硬约束 | ✔ 硬约束 #3「每次 LLM 调用必须记录 Token 消耗与成本」 |
| 违反本模块自己的声明 | ✔ `services/chat_l4.py:4-6` docstring 明写「含 L4 的 LLM 计量落账（核心约束 #3 —— **失败路径也是计量路径**）」 |
| 仓内已有既定 SSOT 与范式 | ✔ `services/llm_retry_policy.py:99` `consumedTokens` 是用量 SSOT；`services/ai_application_answer.py:261-273`、`services/agent_orchestration_metering.py:646-659` 都是「失败路径用 `consumedTokens` 补记」的既有范式 |
| 生产可达 | ✔ `infrastructure/llm/openai_client.py:392-406` 在「响应已收到、tool_calls 后处理解析失败」时**确实**把已读取的 usage 挂到 `LlmClientError.tokens` 上抛 |
| 规模非零 | ✔ 真实台账 `purpose='l4_agent_loop'` 37 行、prompt_tokens 合计 3 153 102、cost 4.163486 |

### 3.3 最小实现

```python
def _addFailedRoundUsage(state, exc, *, cost_per_1k_input, cost_per_1k_output) -> None:
    """把「失败的那一轮自己已消耗的 token」补进 loop 累计值（in-place）。"""
    if not isinstance(exc, LlmClientError):
        return                      # 只信 LlmClientError 携带的用量（与编排侧同款判定）
    promptTokens, completionTokens = consumedTokens(exc)
    if promptTokens <= 0 and completionTokens <= 0:
        return                      # 异常不带 token ⇒ 不补（零 token 不落行）
    state["prompt_tokens"] += int(promptTokens)
    state["completion_tokens"] += int(completionTokens)
    state["total_cost"] = float(state["total_cost"]) + float(_cost_for_usage(...))
```

调用点：`run_agent_loop` 的 `except Exception as exc:` 分支，**在** `state["terminated_reason"]="error"`
**之前**。

**设计要点（每条都有反面防线）**：

| 要点 | 为什么 | 反面防线 |
|---|---|---|
| 只信 `LlmClientError` | 其它异常即使恰好有 `.tokens` 属性也不作数（那是巧合，不是计量契约） | 编排侧 `agent_orchestration_metering._recordFailure` 同款判定；本包第二条用例断言「不带 token 的异常 ⇒ 不产生额外台账行」 |
| 异常不带 token ⇒ **不补** | 零 token 不落行是仓内既有口径（`utility_usage.py:115-123` 等） | 用例 2：`test_l4_failure_without_token_carrier_writes_no_extra_row` |
| `total_cost` 用 **float** | `state["total_cost"]` 成功轮用的是 `float(_cost_for_usage(...))`；`float + Decimal` 会抛 `TypeError`，而本函数跑在 except 分支里 ⇒ 异常再次穿出去、把整段补记悄悄吃掉（**本次修复过程中真实踩到，见 verification.md §3**） | 用例 1 的 cost 断言 |
| 补记进 `state` 而非另起一行 | `state["prompt_tokens"]` 是 `AgentLoopResult.prompt_tokens` 的唯一来源 ⇒ 台账行与监控埋点 `session_message.token_cost_usd` **同源**，不产生第二套口径 | 用例 1 断言 `model_config_id` 透传 + cost 与单价一致 |
| 不改 `chat_l4` / `chat_usage` | 修复面最小；`_recordL4Usage` 的成功路径语义不动 | 回归：`test_l4_agent_loop_metering.py` 4 个用例全绿 |

### 3.4 `cost_source` 标签的取舍（**一处我改了初始判断**）

初版测试断言失败行应为 `estimated`；实跑是 `measured`。核对仓内 SSOT 后**修正为 `measured`**：

- `services/token_usage_service.py:31-33`：`measured` = 「token 由 provider 上报、单价来自 llm_config」；
  `estimated` = 「**只有部分用量**（如异常里提取的 token），成本为估算」。
- L4 的 `complete_with_tools` 是**非流式**调用 ⇒ 异常携带的是**完整**响应 usage，
  **不是**流式中断那种「部分用量」⇒ 属 `measured`。
- `services/ai_application_answer.py:273` 用 `estimated` 是因为那条路径**同时**覆盖流式中断，
  取保守口径；本包不照抄，按 SSOT 字面判定。

⇒ 该标签差异**已在本包归档里如实记录**（baseline §3.2），留给 D08 做跨表口径裁决。

### 3.5 明确**不做**的事（越界即代授权 / 代签）

- 不改 `llm_config` 的单价或 `is_active`（会改变「哪个模型可用」的口径）。
- 不改 `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（那是安全负责人的授权决定）。
- 不给 `agent_access_policy` / `data_permission_grant` 补行（那是授权决定）。
- 不改 `roles`（那是业务签核方的责任）。
- 不动 `.github/workflows/`、CI 基线文件。
- 不写 5433（dev/prod 同库）；对 5433 只做 SELECT。
- 不合并、不推 main、不开 PR、不代签任何验收结论。

---

## 4　探针设计（可复核）

| 探针 | 文件 | 判定逻辑来源 | 数据 | 只读保证 |
|---|---|---|---|---|
| 工具网关授权 | `tools/probe_tool_gateway_acl.py` | 逐字复刻 `agent_runtime_service._enforcePolicies`（:402-449）+ `data_access_guard._assertLegacyMode`（:264-315） | 共享库 `agent_access_policy` / `agent_orchestration_binding` / `agent_tool_config` / `data_permission_grant` / `data_source` | 纯 SELECT，无写语句 |
| 计量台账口径 | `tools/probe_metering_ledger.py` | 直接统计三张台账表 + `llm_config` | 同上 | 纯 SELECT，无写语句 |

**探针自身的一个假红陷阱（已修，记录在案）**：`agent_tool_config.data_layers` 是 `jsonb`，
**asyncpg 不自动解 jsonb**（默认返回字符串）⇒ 直接迭代会把 `'["DIM"]'` 按字符切成
`['[', '"', 'D', 'I', 'M', '"', ']']` ⇒ 判定全线假红（首次跑出 23 条「走不通」）。
修复：`json.loads` 后再归一化（`tools/probe_tool_gateway_acl.py::_layersOf`）⇒ 真值 **6 条**。

---

## 5　下游交接

| 下游 | 交付内容 |
|---|---|
| **Q4-B06** | 三库 45 例 / 300 题前的「工具可跑性」前置清单（§2.4 两张表）：哪些工具在什么主体下必然 403 |
| **Q4-D08** | 模型计量与网关回归表（§3.2/§3.3 四套口径 + §1.4 获准状态 + §1.5 闸门登记点） |
| **Q4-D06** | 接口及版本契约：**任务书里的 `/admin/tools`、`/agent-tasks` 不存在**，真实接口见 baseline §0 |
| **Q4-D04 / B09** | 界面可用性受 §2.4/§2.6 约束（6 条绑定 403、admin 改动重启即丢、`/admin/tools` 无 UI） |
| **Q4-D05** | 模型成本不可比（§3.3 M-1/M-2）会影响「模型计量」题的判分口径 |
