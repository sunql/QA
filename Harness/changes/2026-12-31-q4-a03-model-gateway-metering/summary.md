# Q4-A03 · summary · 模型编排、工具网关与计量回归

日期：2026-12-31 ｜ 第四批 V1.3 ｜ A 线 ｜ W1 ｜ 准备与核对
候选 SHA：`7d521874`（基点 = main）｜ 分支：`feat/q4-a03-model-gateway-metering`
下游：**Q4-B06**（模型计量与网关回归表）、**Q4-D08**（联合验收）、**Q4-D06**（接口契约）、**Q4-D04 / B09**（界面可用性）

---

## 1　一句话结论

本包在**真实只读台账**上把模型编排、工具网关、计量三条链拆开核对：**37 条 LLM 调用路径的落库记录点全部存在**，
但复现并修复了 **1 个明确的计量漏记代码缺陷**（L4 失败那一轮已消耗的 Token 完全不进台账）；
同时用**生产判定逻辑跑真实授权数据**测出**6 条编排绑定 + 19 个工具×主体组合因授权缺失而走不通**，
并确认**模型端点没有任何「获准」登记位**（7 行 / 4 active，其中 3 个单价为 0）。

---

## 2　四条线的实测结论

### 2.1 模型编排

| 问 | 答 |
|---|---|
| 有哪些编排器 / 路由？ | ① `ModelRouterService`（chat / 研究：能力过滤 → 授权交集 → 预算 → 亲和 → 阈值 → 加权随机）；② **编排子系统不走路由器**——`AgentRunCreate.model_config_id` 只校验「存在 + is_active」 |
| 能力→模型映射 | `llm_config.capability_type`（CHECK 约束，当前 7 行全 `chat`，**无 vision 模型登记** ⇒ vision 能力候选池恒空 ⇒ 503） |
| 每条路径的真实读回 | chat/研究 → `session_token_usage`（36 269 行）；编排 → `agent_orchestration_usage`（319 行）+ run/step 计数；wiki → `wiki_token_usage`（154 行）；建模/发现 → `modeling_run` / `discovery_run` |
| 哪些端点未获准登记？ | **全部 4 个 active 端点都「未获准登记」**——`llm_config` 无 approver 类字段、仓库无获准表；唯一相关的运行期授权 `LLM_CONTROLLED_DATA_ALLOWED_MODELS` 只含 3 个模型，**active 的 `MiniMax-M3`（公网 api.minimax.cn）不在其中** |

**新发现（高）**：编排链路（`agent_orchestration_*` / `agent_runs.py`）**零处**受控数据模型授权闸门
（全仓 `recordAuthorization` 只有 chat + 研究 2 处、`assertAuthorizedForControlledData` 只有 chat + 研究 + Agent 直跑 3 处）
⇒ 任意登录用户可建编排 run 并把 `model_config_id` 指到未授权的外部模型。

### 2.2 工具网关

链路：注册（`agent_tool_config` 17 行 + seed）→ 装配（`AgentToolAssembly.assemble`，只读由白名单派生）
→ 缓存（`AgentToolConfigRegistry`，写时失效 + 执行前重读 ⇒ **停用跨进程立即生效**）
→ 鉴权三闸（AgentAccessPolicy 对象×层 deny-by-default / 表级 ACL 在**适配器层**生效 / 文档密级闸）
→ 调用（`prepare()` 六闸 + `invoke()` 唯一 handler 调用点）→ 回传（直跑 `AgentRunRead`+`agent_run_log`；编排 `step.output`）。

**因授权缺失走不通的（实测，非推导）**：

| 口径 | 条数 | 明细 |
|---|---|---|
| 编排绑定 × Agent ACL | **6** | policy_compliance_check ×2（`DOCUMENT×FEATURE` 缺）、quotation_query ×1（`SUPPLIER×DWD` 缺）、material_search ×1（`MATERIAL×DIM` 缺）、supplier_360 ×1（`SUPPLIER×FEATURE` 缺）、graph_traverse ×1（`SUPPLIER×DWD` 缺） |
| 业务库工具 × 表级 ACL（工具×主体） | **19** | `purchase_history_query`（`DWD_PURCHASE_ORDER_LINE`，**该表不在任何授权行里**）⇒ 15 个主体中 **10 个 403**；`quotation_query` / `quotation_compare`（`DWD_PURCHASE_QUOTATION_YEARLY_DTL`）⇒ **9 个 403** |

**与 B03 的关系（口径纪律）**：B03 的 726 格是「**人 × 数据面**」，本包是「**绑定 × 工具 × 主体**」
⇒ **两者不可相加**。B03 的 185 格「无法判定」（165 缺角色码 + 20 缺 `source_table` 绑定）
在工具侧的具体落点：`roles` 只有 admin/user ⇒ 五类业务签核角色**无平台身份**、`l3_acl` 0 行 ⇒ 密级闸只能按默认 `["L0","L1"]` 判；
`business_object` 的 `PR` / `ZZ_DEMO_OBJ` 无 `source_table`；另 `ontology_class` id=20
`DWD_PURCHASE_ORDER_LINE` 的 `source_table` **也是 NULL**（而工具却硬编码了该表名）。

### 2.3 计量回归

| 问 | 答 |
|---|---|
| 每次 LLM 调用都记录了吗？ | **成功路径：是**（37 条调用路径全部有落库动作）。**失败路径：部分否** |
| 明确的漏记（已修） | **L4 Agent Loop 失败的那一轮自己已消耗的 Token 完全不进台账** —— `run_agent_loop` 的 `except` 吞掉 `LlmClientError.tokens`，不走 `consumedTokens`。真实台账 `purpose='l4_agent_loop'` 37 行、prompt_tokens 合计 **3 153 102**、cost **4.163486** ⇒ L4 是真实花钱的大户 |
| 其它缺口（只出证据） | 零 token 不落行 vs 编排侧记 `UNKNOWN` 行；流式中断/消费者放弃无台账（chat/rag_qa/wiki_qa 三处均无编排侧那套补记）；learning 链 fallback 失败丢 token；研究 `MeteredClient` 不记失败 token；9 个工具型 service 异常分支写 0/0；`feature_rules` 用 `createClient(None)` ⇒ 模型名恒 `gpt-4o-mini` ⇒ 成本恒 0（且 `OPENAI_API_KEY` 未配 ⇒ 生产实际 503） |
| 「记录了但口径不可比」形态 | **四套 `cost_source` 口径**（session 小写 / 编排大写 / `wiki_token_usage` **无该列** / modeling·discovery 在表外）；**3/4 active 模型单价为 0** ⇒ 341 行「看起来完整的 0 元账单」；授权名单 3 个模型中 **2 个零单价** ⇒ 受控数据成本不可见；`model_config_id=1` 但台账名 `deepseek-flash` 的 11 行（成本挂到别的配置行）；`deepseek-flash` 115 行未登记 ⇒ 成本恒 0；历史 2 361 行 `cost_source=NULL`（占 session 侧金额 81%）；`execution_id` 覆盖 89/36 269（0.25%） |

### 2.4 退役 / 降级路径

三档形态：
1. **显式拒绝**：Agent ACL 403、表级 ACL 403/503、工具停用 409、编排身份不可还原 ⇒ `IDENTITY_UNRESTORABLE` 暂停。
2. **静默空 / 静默降级**：文档密级闸拿不到身份 ⇒ `{"evidence": []}`（编排当正常 observation 继续走）；
   语义发布钉不住 ⇒ 直读治理表；**检索「过滤后恒空」⇒ 200 空结果而不是抛错**
   （B03 已在生产实测命中：Milvus v2 metric 12 行 0 维度，与后端启动日志 `🚨 语义注册表 RAG v2 有行但治理维度全空：{'metric': 12}` 吻合）。
3. **吞异常降级**：Chat 内 Agent 失败 → 降级 L2/L3，不向用户暴露 403/409 原因；L4 失败 → 降级 L2/L3。

⇒ ② 与 ③ 在 UI 上都表现为「有结果但没结果」，与 B03 的「过滤后恒空」同族。

---

## 3　本包改了什么

| 项 | 内容 |
|---|---|
| 代码（1 处） | `backend/app/services/agent_runtime_service.py`：新增 `_addFailedRoundUsage`；`run_agent_loop` 的 except 分支补记失败轮用量（+68/-2） |
| 测试（1 文件） | `backend/app/tests/integration/test_l4_failure_path_metering.py`：2 用例，真实 PG + 完整 API 链路 |
| 产物 | 六件套 + `tools/`（2 个可复跑只读探针）+ `evidence/`（4 份原始日志） |
| **没改** | 任何配置 / 授权数据 / CI 文件；5433 库全程只读；未合并、未推 main、未开 PR、未代签 |

**TDD 链**：RED（0 行）→ GREEN（第一次因 `float + Decimal` 抛 TypeError 仍 0 行，已定位并修正）→ 2 passed → 回归 24 passed / 1 skipped。

---

## 4　未关问题（12 条，摘要）

| # | 缺什么 | 谁能解 | 影响哪个下游 |
|---|---|---|---|
| U-1 | 模型端点的**业务获准登记位**（仓库里不存在） | 环境方 + A 线 | B06 / D05 / D06 / D08 |
| U-2 | 3/4 active 模型的 `cost_per_1k_*` = 0 | 模型成本责任方 + 环境方 | B06（300 题成本对账）/ G3 |
| U-3 | 五类业务签核**角色码**（`roles` 只有 admin/user） | 业务负责人 + 独立授权人 | D05 / D08 |
| U-4 | 6 组 `agent_access_policy`（或改绑定） | 采购业务负责人 + 平台管理员 | B04 / D04 / B06 |
| U-5 | `DWD_PURCHASE_ORDER_LINE` 的授权行 + 本体 `source_table` 绑定 | 数据权限责任人 + 本体建模人 | B06 / D06 |
| U-6 | 编排链路的**受控数据模型授权闸门** | A 线 + 安全负责人 | D08 / D06 |
| U-7 | 编排工具上下文的 `datasource` / `user` | A 线 | B06 / D06（三端一致性） |
| U-8 | 统一 `cost_source` 词表与大小写 | A 线 + D08 | G3「模型计量」 |
| U-9 | 流式中断的补记（公共 mixin） | A 线 | G3 / B06 |
| U-10 | `execution_id` 贯通 | A 线（P1-03.T04 链） | D07 |
| U-11 | 工具配置的 seed 覆盖策略 | 平台管理员 + A 线 | B09 |
| U-12 | `/admin/tools` UI 不存在（后端 docstring 与现实不符） | C 线 + 平台管理员 | B09 / D04 |

---

## 5　交给下游的接口口径修正（**请 D06 / B04 / D08 注意**）

任务书 §2 写的四个入口里，**两个在仓库里不存在**：

| 任务书写法 | 仓库真实 | 备注 |
|---|---|---|
| `/models` | `/api/v1/models` | ✔ |
| `/admin/tools` | `/api/v1/agent-tools` | **无 `/admin/tools`**，且**前端无该页面** |
| `/agent-orchestrations` | `/api/v1/agent-orchestrations` | ✔ 但**开关关闭时整组 404** |
| `/agent-tasks` | `/api/v1/agent-runs` / `/api/v1/agents/{code}/run` | **无 `/agent-tasks`** |

---

## 6　本包判定

**DONE_WITH_CONCERNS**

- 通过：模型编排三问已答；工具网关链路已完整登记；计量记录点已逐条核对；
  退役/降级路径已归三档；1 个代码缺陷已 TDD 修复并回归。
- 失败（**只出证据、不代签**）：6 条编排绑定 + 19 个工具×主体组合因授权缺失走不通；
  计量口径四套不可比；3/4 active 模型零单价。
- 待验：8 项（W-1 ~ W-8）已写明责任方与补验条件，见 `verification.md` §5。
- 关注：① 编排链路缺受控数据模型授权闸门（未授权外部模型可被指派）；
  ② 任务书入口路径与仓库现实不符（见 §5）；③ 本包是「准备与核对」包，
  **绝大多数结论是「缺什么、谁能解」**，不是「已修好」。
