# P1-07 模型网关｜现状对照（baseline）

- 批次 2 · 工作包 P1-07 · 2026-12-15
- 冻结基点：`6bbbcb82864f8c350dc5740c286d28a70ece833b`（批次 2 冻结基点 = V1.2 批次 1 全部合入后的 main）
- 分支：`feat/p1-07-model-gateway`
- 工作区：`.worktrees/b2-p107/`
- 任务书：`docs/1211/1214/QA_Batch2_5_Harness_V1.2/05_P1-07_模型网关_Harness_V1.2.md`

> 本文是 P1-07 任务书 §3「必须回答的现状问题」与 §T01「四类能力 × 六维度清单」的
> 落点。**逐格标注「已实现 + 证据路径」或「缺口（带 文件:行号）」。**
> 路径与行号均相对冻结基点 `6bbbcb82`。

---

## 1. 任务书 §3 的五个现状问题（逐条回答）

### Q1　四类能力各自是否已有独立调用入口？

**答：Chat 有；Embedding 有（独立池、独立表）；Rerank 与 Vision 完全不存在。**

| 能力 | 独立调用入口 | 候选池来源 | 证据 |
|---|---|---|---|
| Chat | 有 | `llm_config` 表 | `app/services/chat_service.py:1178`（`selectModel`）→ `app/infrastructure/llm/factory.py:117`（`createClient`）→ `app/infrastructure/llm/openai_client.py` / `ollama_client.py` |
| Embedding | 有 | `embedding_provider` 表（单活互斥） | `app/infrastructure/llm/embedding_provider_factory.py:51`（`getActiveEmbeddingClient`）→ `app/infrastructure/llm/embedding_client.py` |
| Rerank | **无** | — | 全仓 `rerank` 仅一处命中且是**测试函数名**：`app/tests/unit/test_chat_service.py:2312`；`app/infrastructure/llm/` 下无 reranker 客户端；`ProviderType` 无对应成员 |
| Vision | **无** | — | `app/infrastructure/llm/base_client.py:39-51` 的 `LlmMessage.content` 是 **纯 `str`**（无 content-part / image_url）；`openai_client.py:145-146` 只发 `{"role":…, "content": str}`；图片走 **OCR sidecar**（`app/services/parse_engine_client.py:433` `_OCR_PATH = "/ocr-image"`），不是模型调用 |

⇒ **能力维度此前完全不存在**：仓内没有任何字段/枚举能区分「对话模型」与「向量模型」。
Embedding 模型与 Chat 模型之所以今天不串，靠的是**两张表不相交**（`llm_config` vs
`embedding_provider`）这一**结构巧合**，而不是被断言钉住的契约。

### Q2　`selectModel` 的输入维度是什么？同一能力之外是否可能互相降级？

**答：输入维度 = provider / 成本阈值 / 权重 / 会话亲和 / 预算；能力维度此前不在其中。**

- `selectModel(configs, prompt, ctx)`（`app/services/model_router_service.py:61`）：
  启用过滤 → 预算降级 → 会话亲和 → 成本阈值过滤 → 加权随机。
- `selectFallbackModel(configs, excludeId)`（同文件 `:96`）：**启用 ∧ 非 excludeId → 取最便宜**。

**跨能力降级此前是可能的**：只要有人把一个 embedding 模型登记进 `llm_config`
（管理面 `POST /api/v1/models` 对 `provider`/模型名无任何能力校验），
路由器会把它当对话模型选中，降级链也会选它 —— 数据层不可表达、也不可断言。

**本包处置**：新增 `llm_config.capability_type`（迁移 0214，默认 `chat`），
并在**路由器这一唯一收口点**按能力过滤（选主模型与选降级模型同一份能力池）
⇒ 降级链天然不出现跨能力。见 `design.md` §2。

### Q3　计量写入点在哪几条链路？是否每条都落 `session_token_usage`？失败/重试是否重复计费？

**答：Chat / 研究 / Agent 编排落 `session_token_usage`；Wiki 与学习落**另一张表**
（`wiki_token_usage`）；**Embedding 链路不落任何 Token 流水表**；
失败路径此前**会整条消失**（无降级候选时直接 raise，不留痕）。

| 链路 | 计量入口 | 落表 | 证据 |
|---|---|---|---|
| Chat（非流式） | `UsageMixin._recordUsage` | `session_token_usage` | `app/services/chat_usage.py:449` → `app/services/token_usage_service.py:41` |
| Chat（流式） | 同上 | `session_token_usage` | `app/services/chat_stream_output.py:167,178`、`app/services/chat_stream_query.py:402,493` |
| 多步 / 计划 / 改写 | 同上 | `session_token_usage` | `app/services/chat_multistep.py:112,137,214,297,435,796`、`app/services/chat_stream_multistep.py:279` |
| L4 Agent 循环 | 同上 | `session_token_usage` | `app/services/chat_l4.py:182` |
| 研究链路 | `LlmUsageRecorder.recordUsage` | `session_token_usage` | `app/services/research_agent_ports.py:380` |
| Agent 编排 | `agent_orchestration_metering` | **编排专用表**（run/step 维度） | `app/services/agent_orchestration_metering.py:632,662,762` |
| Wiki / 学习 | `WikiTokenUsageService.record` | **`wiki_token_usage`**（刻意不复用 `session_token_usage`） | `app/services/wiki_qa_service.py:254`、`app/domain/wiki_learning_models.py:11,273` |
| **Embedding** | wiki 路径有 `_meterEmbedding` | **`wiki_token_usage`** | `app/services/wiki_vector_service.py:180,230`；文档向量化链路（`document_index_*`）**完全无计量** |

**失败/重试口径（实测）**：

- 降级路径：失败尝试记一行 `fallback_<purpose>`（携带异常里能提取到的 token，
  估算口径 `estimated`），成功尝试按**实际服务模型**另记一行 ⇒ **同一段 token
  不会被记两次**（`app/services/chat_service.py:2611-2619`）。
- **失败且无降级候选**：此前**直接 raise ⇒ 该次调用在账上彻底消失**（缺口）。
- 流式失败：记 0-token 审计行（`answer_stream_failed` / `fallback_answer`）
  —— 客户端在流未收完时不返回终块 usage ⇒ **不伪造消耗**。

### Q4　密钥是否只以密文落库、且不进日志？

**答：是（落库与日志都干净）；但**错误详情**这条通道此前会把上游异常原文回传前端**（缺口）。**

| 面 | 现状 | 证据 |
|---|---|---|
| 落库 | 只存 Fernet 密文（`api_key_encrypted`） | `app/infrastructure/security/crypto.py:37-41`；`app/domain/models.py:111` |
| 查询响应 | 读模型不含 `api_key` | `app/domain/schemas.py`（`LlmConfigRead` / `EmbeddingProviderRead` 无该字段） |
| 服务端日志 | 明文 key **未进日志**（`model_config_service.py:146` 只打 `fields=` 字段名列表，值已 pop） | `app/services/model_config_service.py:136-146` |
| `__repr__` | 不含 key | `app/domain/models.py:137`、`:204-207` |
| **错误详情** | **缺口**：`LlmClientError(detail=str(exc))` 装的是上游异常原文，而 `main.py` / `_testapp.py` 的 DomainError handler **原样回传 `exc.detail`** ⇒ 凭据写在 endpoint userinfo / query 时会随错误详情回显 | `app/infrastructure/llm/openai_client.py:163-167`（本包前）、`app/main.py:1043-1060`（本包前） |

### Q5　Embedding 模型变更后，既有索引是否会被混用？

**答：会 —— 且当前**无法判定**是否混用**（双重缺口）。**

| 缺口 | 说明 | 证据 |
|---|---|---|
| 索引行记的是**错的**模型 | `document_index_run.model_id` 写入的是 **env 默认模型名**（`getSettings().embeddingModel`），**不是**真正建向量时用的模型（真正用的是 `embedding_provider` 的激活行） | `app/services/document_index_run_open.py:251`（本包前） |
| 仓内**没有版本概念** | `embedding_model` / `embedding_version` / `model_version` 在生产代码里**零命中**（`model_version` 只存在于发现流水线的**对话模型**口径，与 embedding 无关） | 全仓 grep |
| 读取侧**无比对** | `milvus_document_search.py` 零处引用 `model_id`；`document_index_publish_service.py` 零处引用 `model_id` | 同上 |
| 向量行**不带模型/维度** | v2 行字段共 14 个，无 model/dimension | `app/infrastructure/milvus_document_search.py:341-355` |
| 维度只做**集合级**校验 | 激活 provider 时比对 provider 声明维度 vs Milvus 集合维度（能挡住**换维度**），但挡不住**同维度换模型**（如 bge-m3 → nomic-embed-text，两者同为 768） | `app/infrastructure/llm/embedding_provider_factory.py:160`（`_assertDimensionMatches`） |

⇒ **同维度换模型**时，旧向量与新查询向量不在同一语义空间却仍被检索，**结果质量
崩坏且无任何报错**。

---

## 2. T01 能力清单（四类能力 × 六维度）

> 标注含义：**已实现** = 已有实现 + 证据路径；**缺口** = 缺失 + `文件:行号`。
> 「本包处置」列写本包做了什么（详见 `tasks.md`）。

### 2.1 Chat（文本对话）

| 维度 | 现状 | 证据 / 缺口 | 本包处置 |
|---|---|---|---|
| 配置来源 | 已实现：`llm_config` 表 + 管理面 CRUD | `app/domain/models.py:102-150`；`app/api/v1/model_config.py`；`app/services/model_config_service.py` | 加 `capability_type` 列（迁移 0214），管理面可维护 |
| 调用入口 | 已实现：`selectModel` → `createClient` → `OpenAiClient`/`OllamaClient` | `app/services/chat_service.py:1178`；`app/infrastructure/llm/factory.py:117` | 入口不变，候选池前置能力/授权过滤 |
| 计量落点 | 已实现：`session_token_usage` | `app/services/chat_usage.py:449` → `app/services/token_usage_service.py:41` | 补「失败且无降级候选」的留痕 |
| 超时与重试 | 已实现（重试有界）/ 缺口（**无 provider 级超时**） | 重试：`app/services/llm_retry_policy.py:37-42`（`RETRY_MAX_ATTEMPTS=2`、指数退避 1~4s，SSOT）；超时：`app/infrastructure/llm/openai_client.py:125-134` **未传 `timeout`/`max_retries`** ⇒ SDK 默认 600s 超时 + **SDK 内部再重试 2 次**（应用层看不见的第二个重试层）；Ollama 硬编码 500s（`app/infrastructure/llm/ollama_client.py:27`）；流式块间 45s（`app/services/chat_stream_output.py:86`） | 复用 `llm_retry_policy`（**不改**）；provider 级超时登记为后置项 |
| 降级候选 | 已实现（但**无能力/授权维度**） | `app/services/model_router_service.py:96`（本包前） | 降级池 = 与主模型**同一份**能力池 + 授权池 |
| 现状缺口 | ①无能力维度（跨能力可降级）；②无受控数据路由约束；③失败无候选时计量消失；④provider 级超时缺失；⑤强制指定模型时降级池是**全量**配置（可能落到无 key 配置） | ①`app/domain/models.py:102-150`；②全仓无 external/internal 概念；③`app/services/chat_service.py:2608`（本包前）；④`openai_client.py:125-134`；⑤`app/services/chat_service.py:1113`（本包前） | ①②③⑤ 本包修；④ 登记后置项 |

### 2.2 Embedding（向量）

| 维度 | 现状 | 证据 / 缺口 | 本包处置 |
|---|---|---|---|
| 配置来源 | 已实现：`embedding_provider` 表（**单活互斥**，partial unique `uq_embedding_provider_active`） | `app/domain/models.py:176-207`；`app/api/v1/embedding_provider.py` | 不动（Embedding 候选池天然与 Chat 表不相交） |
| 调用入口 | 已实现：`getActiveEmbeddingClient` → `EmbeddingClient` | `app/infrastructure/llm/embedding_provider_factory.py:51` | 不动 |
| 计量落点 | **缺口**：不进 `session_token_usage`（wiki 路径进 `wiki_token_usage`；文档向量化链路**无计量**） | `app/services/wiki_vector_service.py:180,230`；`app/domain/wiki_learning_models.py:11,273` | 登记为后置项（口径分表是既有设计，改动面大） |
| 超时与重试 | **缺口**：无 tenacity 包装、无显式 timeout（SDK 默认） | `app/infrastructure/llm/embedding_client.py:127-131` | 登记为后置项 |
| 降级候选 | 已实现（**单活 ⇒ 无降级**）：无激活行 ⇒ 回退 env 默认 | `app/infrastructure/llm/embedding_provider_factory.py:60-68,106-126` | 不动 |
| 现状缺口 | ①**无版本概念**；②索引行记 env 模型（错）；③读取侧无比对 ⇒ 同维度换模型会静默混用；④向量行不带模型/维度；⑤激活 provider 的 CRUD **只要求登录、无 admin 校验** | ①`app/infrastructure/llm/embedding_provider_factory.py:46`（词表只有 provider_type，无版本）；②`app/services/document_index_run_open.py:251`；③`app/infrastructure/milvus_document_search.py` 零引用；④`milvus_document_search.py:341-355`；⑤`app/api/v1/embedding_provider.py:28` | ①②③ 本包修（写入侧记真实身份 + 读取侧比对 + 隔离）；④⑤ 登记为后置项 |

### 2.3 Rerank（重排）

| 维度 | 现状 | 证据 / 缺口 |
|---|---|---|
| 配置来源 | **缺口**：`llm_config` 无能力列（`ProviderType` 无对应成员）；`embedding_provider` 词表无 rerank | `app/domain/enums.py:12-19`；`embedding_provider_factory.py:46` |
| 调用入口 | **缺口**：全仓无 rerank 调用路径 | 全仓 grep `rerank` 仅命中测试函数名 `app/tests/unit/test_chat_service.py:2312` |
| 计量落点 | **缺口**：无入口即无落点 | — |
| 超时与重试 | **缺口**：同上 | — |
| 降级候选 | **缺口**：同上 | — |
| 现状缺口 | 整条能力**不存在** | 本包**不新建**能力（超出「统一覆盖待核」范围）：本包只把 `rerank` 纳入**能力词表与路由契约**，使「将来加 rerank 入口时不可能串到 chat 池」这条约束**现在就成立** |

### 2.4 Vision（视觉）

| 维度 | 现状 | 证据 / 缺口 |
|---|---|---|
| 配置来源 | **缺口**：`llm_config` 无能力列 | `app/domain/models.py:102-150` |
| 调用入口 | **缺口**：`LlmMessage.content` 是纯 `str`，无多模态载荷；图片走 OCR sidecar | `app/infrastructure/llm/base_client.py:39-51`；`app/infrastructure/llm/openai_client.py:145-146`；`app/services/parse_engine_client.py:433` |
| 计量落点 | **缺口**（OCR 侧车非 LLM 调用，无 Token 口径） | — |
| 超时与重试 | **缺口**：同上 | — |
| 降级候选 | **缺口**：同上 | — |
| 现状缺口 | 整条能力**不存在**（图片理解不在本系统能力范围内） | 本包**不新建**能力；把 `vision` 纳入能力词表，且**明确它是 chat 的超集**（见 `design.md` §2.2），避免将来把多模态模型误排除出 chat 池 |

---

## 3. 本包「通过 / 缺口 / 阻塞」三张清单

### 3.1 通过（已有实现 ⇒ 记录证据并跳过重写）

| 项 | 证据 | 结论 |
|---|---|---|
| 成本阈值熔断 + 会话亲和 + 加权随机 + 预算降级 | `app/services/model_router_service.py:61-125` | **已满足**，不重写 |
| 失败降级到同能力备选 | `app/services/model_router_service.py:96`（本包加能力过滤后） | **已满足**（能力维度由本包补齐） |
| 重试有界 + 指数退避 | `app/services/llm_retry_policy.py:37-42`（`RETRY_MAX_ATTEMPTS=2`、1~4s） | **已满足**，复用不重写 |
| 密钥密文落库 + 不进日志 | `app/infrastructure/security/crypto.py:37-41`；`app/services/model_config_service.py:136-146` | **已满足** |
| 成本来源口径（measured / estimated / unknown）白名单 fail-fast | `app/services/token_usage_service.py:36-58` | **已满足** |
| 显式选模型的 404 语义（不存在或已禁用） | `app/services/chat_service.py:1111` | **已满足**，保持 |

### 3.2 缺口（本包修）

| # | 缺口 | 判据 | 处置 |
|---|---|---|---|
| G1 | 无能力维度 ⇒ 跨能力可降级 | C03 | `llm_config.capability_type`（迁移 0214）+ 路由器按能力过滤 |
| G2 | 无受控数据路由约束 | C04 | `app/services/model_gateway/sensitivity.py` + chat 候选池过滤 + 403 明确文案 |
| G3 | 失败且无降级候选 ⇒ 计量消失 | C06 | `_recordFailedUsage`（`failed_<purpose>` 用途） |
| G4 | 强制指定模型时降级池是全量配置（可落到无 key 配置） | T04 | 降级池改为**授权后的同能力池** |
| G5 | 错误详情回传上游原文 ⇒ 密钥可能回显 | C08 | `app/infrastructure/security/redaction.py` + `app/services/error_payload.py`（生产/测试 app 共用收口） |
| G6 | 索引行记 env 模型 + 读取侧无比对 ⇒ 换版静默混用 | C07 | `document_index_run.embedding_model/_dimension`（迁移 0214）+ 写入侧记真实身份 + 读取侧隔离 |

### 3.3 阻塞 / 后置（登记接口、责任人与复跑条件）

| # | 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|---|
| P1 | provider 级超时（`llm_config` 超时列 + 客户端显式 timeout） | 需新增列且涉及 SDK 行为变更，超出本包「不改数据模型」默认边界；且 OpenAI SDK 内部隐式重试层需一并处理 | 后续批（模型网关 V1.3） | 加列 + 客户端改造后跑 `app/tests/unit/test_llm_client.py` |
| P2 | Embedding 计量并入 `session_token_usage` | `wiki_token_usage` 是**刻意**分表的设计（`app/domain/wiki_learning_models.py:11`），改动面波及学习/导入链路 | 与知识库批次对齐 | 口径决策书 + `app/tests/integration/test_token_usage_service.py` |
| P3 | Embedding 链接入重试/超时策略 | 当前 SDK 默认；与 P1 同批 | 同 P1 | 同 P1 |
| P4 | `embedding_provider` CRUD 补 admin 校验 | 属管理面授权面，影响既有前端行为 | 与 ONT-02 / 管理面批次对齐 | `app/tests/integration/test_embedding_provider_api.py` |
| P5 | Rerank / Vision 能力实体化 | 本包**不新建能力**（任务书定位「统一覆盖待核」）；能力词表与契约已就位 | 需求提出时 | 新增入口后跑本包能力契约套件 |
| P6 | 存量 `document_index_run` 的 embedding 身份回填 | 存量行身份不可考（`model_id` 是 env 值）⇒ 只能靠**重建**补齐 | 运维（重建索引） | 重建后 `embedding_model IS NULL` 的行数归零 |
| P7 | 迁移号 `0214` 的批次内协调 | 同批 4 包并行，均从 `6bbbcb82` 拉出；若他包也占 `0214`，需按批次合并顺序顺延 | 批次主控 | 合并前统一 renumber |
| P8 | **受控数据授权闸扩展到 doc_qa / wiki_qa / L4 / 研究 / 报表入口** | 本包把闸门接在 **chat 入口**（唯一带 `datasourceId` 且会发受控业务数据的入口）。其余入口的数据面与判定口径不同：①`DocQaRequest` **没有 `datasourceId`**（`app/domain/schemas.py:2218-2227`）⇒ 需按**命中文档的 datasource** 逐个判定；②`chat_l4._resolveChatLlmClient` 是**可降级契约**（返回 None ⇒ 降级），接闸后受控请求会静默降级而非明确拒绝（与 C04「提示明确」冲突）；③研究/报表走各自会话与数据面。**能力闸不受此限** —— 它在路由器收口，**所有**入口都受约束 | 后续批（模型网关 V1.3）与各入口负责人对齐 | `app/tests/integration/test_p107_model_gateway.py` + 各入口既有套件 |

---

## 4. 附件

- `access.csv` —— 调用入口 × 能力 × 计量落点 × 权限
- `fallback-matrix.csv` —— 降级链矩阵（正常 / 超时 / 失败 / 无候选 / 重试上限）
- `metering-coverage.csv` —— 计量口径表（能力 × 成功/失败/重试 × 是否落库）
- `design.md` —— 路由与降级契约
- `tasks.md` —— T01–T08 逐节点勾选
- `verification.md` —— 验证命令、退出码、证据
- `rollback.md` —— 回退演练
- `summary.md` —— 交接清单
