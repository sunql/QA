# P1-07 模型网关｜路由与降级契约（design）

- 批次 2 · 工作包 P1-07 · 2026-12-15
- 基线：`6bbbcb82` · 分支：`feat/p1-07-model-gateway`

> 本文的每条契约都必须有**可执行断言**（单测 / 集成测试），不是文档描述。
> 对应测试：`backend/app/tests/unit/test_model_gateway_capability.py`、
> `backend/app/tests/integration/test_p107_model_gateway.py`。

---

## 1. 契约总览（一张图）

```
                       ┌──────────────────────────────────────────┐
   请求（能力 C） ───▶ │ ① 能力闸：filterByCapability(pool, C)      │
                       │    → 跨能力行被剔除（永不入选、永不降级）   │
                       └───────────────┬──────────────────────────┘
                                       ▼
                       ┌──────────────────────────────────────────┐
                       │ ② 授权闸：受控数据 ⇒ 只留已授权模型       │
                       │    （内部模型恒授权；外部模型需在名单内）   │
                       └───────────────┬──────────────────────────┘
                                       ▼
                       ┌──────────────────────────────────────────┐
                       │ ③ 选主：ModelRouterService.selectModel     │
                       │    预算 → 亲和 → 成本阈值 → 加权随机        │
                       └───────────────┬──────────────────────────┘
                                       ▼ 失败（可重试）
                       ┌──────────────────────────────────────────┐
                       │ ④ 降级：selectFallbackModel（**同一份池**）│
                       │    无同能力候选 ⇒ 记 failed_* 计量 ⇒ 明确失败│
                       └──────────────────────────────────────────┘
```

**唯一收口点**：`app/services/model_router_service.py`。能力过滤写在路由器里，
因此**所有**调用方（chat / chat_l4 / rag_qa / wiki_qa / research / report）
自动受约束 —— 不依赖每个调用方自觉。

---

## 2. 能力契约（T02）

### 2.1 能力词表

`app/domain/enums.py` → `ModelCapability`：`chat` / `embedding` / `rerank` / `vision`。

**数据落点**：`llm_config.capability_type`（迁移 0214）。

- `NOT NULL DEFAULT 'chat'` ⇒ **存量行逐字等价于「全部是对话模型」** ⇒ 上线零行为变化。
- `CHECK (capability_type IN ('chat','embedding','rerank','vision'))` ⇒ 取值域由 DB 钉死。
- ORM 与迁移**双向一致**（本仓 schema drift 已知坑，见 `ck_llm_config_capability_type`）。

### 2.2 能力池矩阵（`app/services/model_gateway/capability.py`）

| 入口能力 | 允许的候选能力 | 理由 |
|---|---|---|
| Chat | `{chat, vision}` | **vision 是 chat 的超集**：视觉模型说 chat 协议（同一套 `complete`/`completeStream` 入口），多模态问答必须能选到它。若排除，多模态会退化成「无可用模型」。 |
| Embedding | `{embedding}` | 向量接口与 chat 接口**根本不同**（向量 vs 文本生成） |
| Rerank | `{rerank}` | 排序接口与前两者都不同 |
| Vision | `{vision}` | 独立视觉入口（当前**不存在**，词表先就位） |

**「跨能力不得降级」的精确含义**：Chat 失败 ⇒ 降级候选里**不可能**出现
`embedding` / `rerank` 能力的行；Embedding 失败 ⇒ 不可能落到 `chat` 能力的行。

### 2.3 兼容性

- `capability_type` 为 `None`（内存态构造、尚未落库）⇒ 按 `chat` 处理
  （与 DB 默认值一致）⇒ **既有单测与夹具零改动**。
- 取值非法 ⇒ DB CHECK 拒绝写入；管理面 API 在 service 层 fail fast
  （`app/services/model_config_service.py` → `_validateCapability`）。

### 2.4 断言

| 断言 | 位置 |
|---|---|
| embedding 模型永不被 chat 选中 | `test_model_gateway_capability.py::TestCapabilityContract::test_embedding_model_never_selected_for_chat` |
| 混合池里也不选 embedding | 同上 `::test_chat_model_selected_when_pool_mixed_with_embedding` |
| 降级链不返回跨能力模型 | 同上 `::test_fallback_never_returns_other_capability_model` / `::test_fallback_stays_within_same_capability` |
| vision 不被误排除 | 同上 `::test_vision_model_is_allowed_in_chat_pool` |
| 端到端：仅 embedding 模型时 chat 被拒 | `test_p107_model_gateway.py::TestCapabilityContract::test_chat_request_with_only_embedding_model_is_rejected` |
| 端到端：显式选 embedding 模型被拒（422） | 同上 `::test_explicitly_selected_embedding_model_is_rejected` |

---

## 3. 受控数据路由契约（T03）

### 3.1 判定口径（与数据表权限**同源**，不另建一套）

「受控数据」= 该次请求的数据源开启了**表级数据权限**
（`data_source.table_acl_enabled`，迁移 0201，默认 **false**）。

- 与 `assertSensitiveAccessCurrent`（`app/services/sensitive_access_gate.py:68`）
  **读同一个开关** —— 该模块在 `table_acl_enabled=false` 时也只做版本健康检查，
  口径自洽。
- 默认 false ⇒ 灰度期零行为变化 ⇒ **上线不需要发版**（关掉即回滚）。

### 3.2 「内部模型 / 外部模型」的可判定口径

仓内此前**没有**这个概念。本包给出：

| 判定 | 规则 | 证据 |
|---|---|---|
| 内部模型 | provider ∈ {`ollama`} **或** endpoint 指向回环 / 私有网段 / 单标签内网主机名 / `.local`/`.internal`/`.lan` | `app/services/model_gateway/sensitivity.py`（`isInternalEndpoint` / `isInternalModel`） |
| 外部模型 | 其余（公网 endpoint 的 OpenAI 兼容代理、云厂商 API） | 同上 |

### 3.3 授权名单

`system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（逗号分隔 `model_name`）。

- 走 `system_config`（运行时 KV）⇒ **授权调整不需发版**，与仓内既有开关
  （`Think_Hide` / `LLM_CACHE_HIT_MULTIPLIER` / `FULL_DATA_THRESHOLD`）同款。
- **默认为空** ⇒ 默认拒绝外部模型处理受控数据（符合 C04）。
- 读不到 / 未配置 ⇒ 空集合（**未授权**），由调用方走拒绝路径，**不是 500**。

### 3.4 拒绝形态

| 场景 | 异常 | HTTP | 文案 |
|---|---|---|---|
| 候选池为空（受控数据 + 无已授权模型） | `ControlledDataModelDenied` | **403** | 「当前数据源为受控数据，但没有已授权处理受控数据的模型；请联系管理员授权模型或改用非受控数据源」 |
| 显式选中未授权模型 | `ControlledDataModelDenied` | **403** | 「当前数据源为受控数据，所选模型 X 未获授权处理受控数据；请改用已授权模型或联系管理员授权」 |
| 内部模型 | — | — | 恒授权，无需名单 |

- `ControlledDataModelDenied` 继承 `PermissionDeniedError` ⇒ `statusForError` 映射 **403**；
  `classifyError` 归 `PERMISSION` ⇒ `sanitizeErrorMessage` 走 **passthrough**
  ⇒ **文案明确直达用户，不是 500 空体**。
- `details` 携带 `code=CONTROLLED_DATA_MODEL_DENIED` / `modelName` / `datasourceId`
  （**不含**密钥或业务数据）。

### 3.5 断言

| 断言 | 位置 |
|---|---|
| 受控 + 仅外部模型 ⇒ 403 + 文案明确 | `test_p107_model_gateway.py::TestControlledDataRouting::test_controlled_datasource_with_only_external_model_is_rejected` |
| 授权路径不受影响（名单内外部模型 ⇒ 200） | 同上 `::test_allowlisted_external_model_is_authorized` |
| 内部模型无需名单 | 同上 `::test_internal_model_needs_no_allowlist` |
| 未受控数据源行为零变化 | 同上 `::test_uncontrolled_datasource_is_unaffected` |
| 内外网判定 | `test_model_gateway_capability.py::TestControlledDataRouting` |

---

## 4. 降级契约（T04）

### 4.1 降级链不出现跨能力

`selectFallbackModel` 与 `selectModel` **共用** `poolFor(capability)`
⇒ 降级候选必然同能力。

### 4.2 fallback 候选集不得为空 ⇒ 快速失败并给明确提示

| 情形 | 行为 | HTTP |
|---|---|---|
| 能力池为空（无该能力模型） | `NoModelForCapabilityError`（「没有可用于对话的模型，请联系管理员配置」） | **503** |
| 受控数据 + 无已授权模型 | `ControlledDataModelDenied`（「…没有已授权处理受控数据的模型…」） | **403** |
| 有主模型但**无同能力备选**，主模型又失败 | 记 `failed_<purpose>` 计量行 ⇒ 原异常上抛（`LlmClientError`/`Nl2SqlError` ⇒ DomainError） | **400**（非 500 空体） |
| 有同能力备选 | 降级重试（≤ `RETRY_MAX_ATTEMPTS=2`，退避 1~4s） | — |

### 4.3 不得无限重试

复用 `app/services/llm_retry_policy.py`（**不另建一套**）：

- `RETRY_MAX_ATTEMPTS = 2`（1 + 1 次重试）
- 退避 `wait_exponential(multiplier=1, min=1s, max=4s)`
- `isRetryableLlmError` 把 4xx（400/401/403）判为**永久错误** ⇒ 不重试、不降级

⚠️ **已知的后续项**：OpenAI SDK 内部**还有一层隐式重试**（默认 `max_retries=2`），
因为 `openai_client.py` 构造 `AsyncOpenAI` 时**未传** `timeout` / `max_retries`
⇒ 应用层看不见这层重试，也拦不住。登记为 `baseline.md` §3.3 的 P1。

### 4.4 强制指定模型时降级池不再用全量配置

本包前：`dto.modelId` 命中时 `routeCandidates = configs`（**全量**）⇒ 强制模型
失败后可降级到**无 key 的配置**。本包后：降级池 = 授权后的同能力池。

### 4.5 断言

| 断言 | 位置 |
|---|---|
| 主模型失败 ⇒ 降级到同能力另一模型（200） | `test_p107_model_gateway.py::TestFallbackBoundary::test_primary_failure_falls_back_to_same_capability_model` |
| 降级链不落到 embedding 模型 | 同上 `::test_fallback_never_drops_to_embedding_model` |
| 无候选 ⇒ 明确失败（非 500） | 同上 `::test_no_candidate_gives_clear_error_not_500` |
| 重试次数有界 | 同上 `::test_retry_attempts_are_bounded` |

---

## 5. 计量契约（T05）

### 5.1 口径表（摘要，完整表见 `metering-coverage.csv`）

| 能力 | 成功 | 失败 | 重试/降级 | 落表 |
|---|---|---|---|---|
| Chat | 落 1 行（实际服务模型，`measured`） | 落 1 行（`failed_<purpose>`，`estimated`，token 取得到才取） | 降级：失败尝试 1 行 `fallback_<purpose>` + 成功尝试 1 行（实际服务模型） | `session_token_usage` |
| Chat（流式） | 落 1 行 | 落 1 行 0-token（`answer_stream_failed`） | 落 1 行 0-token（`fallback_answer`） | `session_token_usage` |
| Embedding | **不落**（wiki 路径落 `wiki_token_usage`；文档向量化链路无计量） | — | — | 见 `metering-coverage.csv` |
| Rerank | 入口不存在 | — | — | — |
| Vision | 入口不存在 | — | — | — |

### 5.2 「重试不重复计费」

- 一次调用的 token **只出现在一行**：失败尝试行携带**异常里提取到的** token
  （`consumedTokens`），成功尝试行携带**响应里实测的** token。
- 流式失败记 **0-token**：客户端在流未收完时不返回终块 usage ⇒ **不伪造消耗**
  （`llm_retry_policy` 的 `_retryGenTokens` 通道只带「已测得」的数）。
- 同模型瞬态重试（`completeWithTransientRetry`）**不额外计一行** ——
  它把累计用量挂在异常上，由**上层那一行**统一落账 ⇒ 不重复。

### 5.3 断言

| 断言 | 位置 |
|---|---|
| 成功调用落计量行且模型名正确 | `test_p107_model_gateway.py::TestMeteringCompleteness::test_successful_call_is_metered` |
| 降级路径两条口径都在（`fallback_*` + 实际服务模型） | 同上 `::test_failed_then_fallback_records_both_attempts` |
| 失败且无降级候选也留痕 | 同上 `::test_failed_call_without_fallback_is_still_metered` |

---

## 6. Embedding 身份与索引绑定契约（T06）

### 6.1 身份定义

`EmbeddingIdentity = (provider_type, model_name, dimension)`

- **当前身份**：`embedding_provider` 的激活行（单活互斥）；无激活行 ⇒ 回退 env 默认
  （与 `embedding_provider_factory` 的回退链同款）。
- **批次身份**：`document_index_run.embedding_model` / `embedding_dimension`
  （迁移 0214）。

### 6.2 写入侧修正

本包前：`model_id = getSettings().embeddingModel`（**env 默认模型名**，不是实际用的模型）。
本包后：**新增两列**记**实际激活 provider** 的模型名与维度；`model_id` 保持原样
（不动既有语义，避免影响批 3a/3b 的既有行与发布链）。

### 6.3 读取侧隔离

`app/services/rag_service.py::_searchDocumentsV2` 在**指针过滤之后**追加一道：
已发布批次的 embedding 身份与当前身份不一致 ⇒ **丢弃该命中**（fail-closed）。

### 6.4 兼容口径（存量行）

存量 `document_index_run` 的新列为 NULL ⇒ 身份**未知**。按既定口径：**放行并记账**
（`reason=legacy-unknown-identity`）。

> **为什么不是直接拒绝**：存量行的 `model_id` 是 env 值（不可信），
> 直接拒绝 ⇒ 全部存量索引在换版前就整体消失（生产上是检索全灭），
> 比"混用"更糟。重建债登记在 `summary.md` 的交接清单（P6）。

### 6.5 判定依据落在数据上

不靠运行时猜测：判定输入全部来自 **DB 行**（`embedding_provider` 激活行 +
`document_index_run` 行），不依赖进程内状态。

### 6.6 断言

| 断言 | 位置 |
|---|---|
| 模型名不同 ⇒ 不兼容 | `test_model_gateway_capability.py::TestEmbeddingIdentityBinding::test_model_mismatch_is_incompatible` |
| 同名不同维度 ⇒ 不兼容 | 同上 `::test_dimension_mismatch_is_incompatible` |
| 同身份 ⇒ 兼容 | 同上 `::test_same_identity_is_compatible` |
| 存量未知身份 ⇒ 放行（口径） | 同上 `::test_legacy_unknown_identity_is_allowed` |
| 批次行读不到 ⇒ fail-closed | `test_p107_model_gateway.py::TestEmbeddingVersionBinding::test_missing_index_run_is_incompatible` |

---

## 7. 密钥与日志卫生契约（T07）

### 7.1 既有事实（不改）

- 落库只有密文（Fernet）；查询响应不含明文；业务日志不含明文 key。

### 7.2 本包补的缺口

**错误详情**是此前唯一可能回显密钥的通道：`LlmClientError(detail=str(exc))`
→ DomainError handler **原样回传** `exc.detail`。

三道防线：

| 层 | 位置 | 作用 |
|---|---|---|
| ① 产生端 | `app/infrastructure/security/redaction.py` + `openai_client.py` / `embedding_client.py` | 客户端**知道**明文 key ⇒ 出错前先抹（`redactSecrets`） |
| ② 序列化边界 | `app/services/error_payload.py` + `app/main.py` + `app/tests/_testapp.py` | 生产 app 与测试 app **共用**收口 ⇒ 不出现"生产脱敏、测试不脱敏"的口径分叉 |
| ③ 日志点 | `llm_retry_policy.py` / `chat_service.py` / `chat_stream_output.py` | 打 `exc.message` 的地方先脱敏 |

脱敏口径：
- 已知明文密钥（客户端层）⇒ 逐字替换 `***`；
- 裸 `sk-` 前缀串 ⇒ 替换 `***`；
- URL userinfo（`https://user:pass@host/…`）与凭据 query（`api_key=` 等）⇒ 替换 `***`。

### 7.3 断言

| 断言 | 位置 |
|---|---|
| 异常里带密钥 ⇒ 响应体无明文 | `test_p107_model_gateway.py::TestSecretHygiene::test_plaintext_key_never_appears_in_error_payload` |
| 库里只有密文 | 同上 `::test_stored_key_is_ciphertext_only` |

---

## 8. 数据模型变更（唯一一处迁移）

`backend/alembic/versions/0214_model_gateway_capability.py`

| 列 | 表 | 类型 | 默认 | 可逆性 |
|---|---|---|---|---|
| `capability_type` | `llm_config` | `String(20)` NOT NULL | `'chat'` | downgrade drop 列 + CHECK；**信息量为「存量行全是 chat」**，可由默认值无损重建 |
| `embedding_model` | `document_index_run` | `String(128)` NULL | — | downgrade drop 列；**只增的观测字段**，删列即丢弃观测值（不影响任何判定：读取侧把 NULL 视为「未知」） |
| `embedding_dimension` | `document_index_run` | `Integer` NULL | — | 同上 |

**回退目标 = 上一可用配置**：本包默认不改数据模型；本次迁移是**纯增列**，
downgrade 不触碰任何业务数据（无行删除、无数据重写）。
