# D10 · V27–V35 编号对照表（原文 → 实际符号 → 回归节点）

> 机器可读版：`wiki-verdict.csv`（同目录）。
> 状态口径：**已修** / **未修** / **缺证** / **不可判定**（任务书 §6 要求四值之一）。
> 「已修」= 本包已把**事实陈述**校正到与代码一致，且有回归节点钉住；
> 「缺证」= 原定交接件未交付，本包以 T1/T2 自证后补齐。

---

## V27 · seed_menu_config 文档数字不一致

| 栏 | 内容 |
|---|---|
| **原文** | `seed_menu_config.py:153` docstring「9 个一级类 + 60 叶 = 69」 vs 实际 13 + 68 = 81 |
| **实际符号** | `backend/scripts/seed_menu_config.py::SECTIONS`（**13**）/ `::ITEMS`（**68**）；函数 `seed_menu_config`（docstring 行 153）；编排脚本 `scripts/seed_agent_orchestration_menu.py::ITEMS`（**2**） |
| **回归节点** | ① 本包新增 `backend/app/tests/unit/test_v14_d10_menu_seed_alignment.py`（4 用例：模块 docstring 计数 / 模块 docstring 总行数 / 函数 docstring 计数 / 基线 83 行 + 程序定义结构自检）<br>② 既有 `backend/app/tests/integration/test_seed_menu_config.py::test_seed_inserts_all_sections_and_items`（`count == len(SECTIONS) + len(ITEMS)`） |
| **状态** | **已修**（文档） |
| **依据** | 修前：`backend/scripts/seed_menu_config.py:153`「幂等 upsert 9 个一级类 + 60 个叶子项。返回总行数（69）」；模块 docstring（同文件 :1）已写「13 类 68 项（共 81 行）」⇒ **同一文件内自相矛盾**。<br>修后：函数 docstring 改为「13 个一级类 + 68 个叶子项。返回总行数（81）」。<br>数字来源：模块级常量（AST 推导：SECTIONS 13 / ITEMS 68），非文档。 |

## V28 · agent-loop.md 的 max_iterations 与 AgentLoopResult 字段过时

| 栏 | 内容 |
|---|---|
| **原文** | `agent-loop.md` `max_iterations` 写 5 实为 10；`AgentLoopResult` 字段过时 |
| **实际符号** | `backend/app/services/agent_runtime_service.py::run_agent_loop`（`:973` `max_iterations: int = 10`；`:960` 定义）、`::AgentLoopResult`（`:426`） |
| **回归节点** | ① 本包新增 `backend/app/tests/unit/test_v14_d10_wiki_doc_alignment.py::TestAgentLoopDocAlignment`（字段集 == `dataclasses.fields(AgentLoopResult)`；默认值 == `inspect.signature(run_agent_loop)`）<br>② 既有 `backend/app/tests/unit/test_agent_loop_final_sql.py`（「不传 max_iterations 时默认 10 轮」） |
| **状态** | **已修**（文档） |
| **依据** | 实际字段（9 个）：`final_sql` / `answer_text` / `iterations_used` / `tool_calls_made` / `total_cost_usd` / `terminated_reason` / `prompt_tokens` / `completion_tokens` / `agent_trace`；旧文档贴的 `sql` / `success` / `iterations` / `cost_so_far_usd` / `tool_call_history` / `error` / `cost_cap_hit` **在代码里不存在**（`success` / `cost_cap_hit` 已由 `terminated_reason` 取代）。默认值 10 的由来：`agent_runtime_service.py:969-972` 注释（5→10，2026-10-31）。 |

## V29 · agent-runtime.md 行号过时 + 「②status→③bindingCache」顺序与代码相反

| 栏 | 内容 |
|---|---|
| **原文** | `agent-runtime.md` 行号过时 + 顺序与代码相反 |
| **实际符号** | `backend/app/services/agent_runtime_service.py::_runInContext`（`:259` 起）：**先** `agent_binding_cache.getToolName`（`:277-285`，无绑定 ⇒ 409 `agent_not_runnable_no_tool`）**再** `entity.status != ACTIVE`（`:287-293`，⇒ 409 `agent_not_runnable`）；`_enforcePolicies`（`:369`）；`run`（`:205`） |
| **回归节点** | ① 本包新增 `backend/app/tests/unit/test_v14_d10_agent_runtime_guard_order.py`（2 用例：非 ACTIVE + 无绑定 ⇒ 先命中「未绑定工具」；非 ACTIVE + 有绑定 ⇒ 命中「status」）<br>② 本包新增 `test_v14_d10_wiki_doc_alignment.py::TestAgentRuntimeDocAlignment`（wiki 里 `bindingCache.getToolName` 位置必须早于 `status ≠ ACTIVE`）<br>③ 上游交接：`Harness/changes/2026-12-17-v14-d08/d10-sync.md` §1（缓存生命周期） |
| **状态** | **已修**（文档 + 顺序钉住） |
| **依据** | 顺序证据 = 「同一个『不可运行』场景里先命中哪一个 409」（假绿防线：不能只看文案）。旧 wiki 写「② status ≠ ACTIVE → 409 / ③ bindingCache.getToolName」，与代码相反。 |

## V30 · model-router.md「降级记 zero-token」「只覆盖 NL2SQL+回答两步」

| 栏 | 内容 |
|---|---|
| **原文** | `model-router.md` 两处描述与现实现不符 |
| **实际符号** | `backend/app/services/chat_service.py::_callWithFallback`（`:2690`）：捕获 `LlmClientError` **与** `Nl2SqlError`；降级审计行 `purpose=f"fallback_{purpose}"`，token 取 `_consumedTokens(exc)`（`:2747`）——`Nl2SqlError` 携带累计 token（`cost_source=estimated`），只有 `LlmClientError` 记 0；失败路径另记 `failed_*`（P1-07 · D04.05，`_recordFailedUsage`）。<br>调用点（purpose）三族：`nl2sql`（`chat_service.py:1538`）、`answer`（`chat_usage.py:362` / `chat_multistep.py:770` / `chat_stream_multistep.py:244`）、**`clarify`（`chat_domain.py:108`）**。图表步骤不走本包装（`ChartService` 内部捕获）；流式回答另有独立降级（`chat_stream_output.py:179`，记 `fallback_answer` 的 0 token） |
| **回归节点** | 既有：`backend/app/tests/unit/test_fallback_backoff.py`、`chat_service` 计量用例（P1-07 · D04 批）。<br>本包**未新增**该面用例（chat 编排归 A02）⇒ 已在 `diff-list.md` 登记 |
| **状态** | **已修**（文档） |
| **依据** | 降级审计行的 token 口径见 `chat_service.py:2747-2753` 与模块 docstring `:2703-2705`；三 purpose 由**调用点枚举**（T2）得出，非文档转述。 |

## V31 · data-model.md 的 Neo4j / Milvus 节过时

| 栏 | 内容 |
|---|---|
| **原文** | `id` → `unified_id`；单集合 → 多集合 |
| **实际符号** | Neo4j：`backend/app/infrastructure/neo4j_client.py::upsertClassNode`（`:237` `MERGE (c:Class {unified_id: $unified_id})`）、`upsertPropertyNode`（`:260`）、`upsertMetricNode`（`:284`）；镜像侧 `neo4j_mirror_client.py`（MERGE 键 = `(unified_id, release_id)`）。<br>Milvus：`backend/app/infrastructure/milvus_collections.py`（`ontology_class_embeddings` / `ontology_property_embeddings` / `ontology_metric_embeddings` / `kpi_catalog_embeddings` / `document_embeddings` / `document_embeddings_v2`）+ `milvus_registry_v2.py::REGISTRY_V2_COLLECTION_NAMES`（4 个 `_v2`）+ `milvus_client.py::_QUERY_COLLECTION_NAME`（`query_embeddings`）；`ontology_embeddings` **已 drop**（`milvus_client.py:618`） |
| **回归节点** | ① 本包新增 `test_v14_d10_wiki_doc_alignment.py::TestDataModelDocAlignment`（6 个集合名逐个断言 + Neo4j 段必须含 `unified_id`）<br>② 上游交接：`Harness/changes/2026-12-17-v14-b01/d10-sync.md`（集合 / 维数 1024 / HNSW / `ef=max(64,limit)` 的权威口径） |
| **状态** | **已修**（文档） |
| **依据** | 集合名 SSOT = `milvus_collections.py` 模块 docstring 自述（「唯一来源（SSOT）」）；`ontology_embeddings` 已 drop 的证据：`milvus_client.py:618-630`。 |

## V32 · chat-service-assessment.md「L4 由 AGENT_RUN 单独触发」与代码冲突

| 栏 | 内容 |
|---|---|
| **原文** | L4 走关键词，AGENT_RUN 走 run |
| **实际符号** | L4：`backend/app/services/chat_l4.py::_handleNl2SqlAgent`（`:42`）——触发条件 = `ENABLE_L4_AGENT_LOOP`（`_isL4AgentLoopEnabled`，`:294`）+ **探索性关键词**（`_L4_EXPLORATORY_KEYWORDS`，`:39`：为什么/怎么算/拆解/解释/如何/是什么…）+ 非显式分步让路（`StepQueryPlanner.is_explicit_multi_step`）；命中即跑 L4，未命中回落 L2/L3。<br>AGENT_RUN：`backend/app/services/chat_service.py:704` → `_handleAgentRun` ⇒ **路径 A 单工具直跑**（`agent_runtime_service.py::run`） |
| **回归节点** | ① 本包新增 `test_v14_d10_wiki_doc_alignment.py::TestL4TriggerDocAlignment`（两份 wiki 都不得再宣称「L4 由 AGENT_RUN 单独触发」，且必须写明「探索性关键词」）<br>② 上游交接：`Harness/changes/2026-12-17-v14-a01/d10-sync.md` §2（V30/V32 归 A02，A01 不适用） |
| **状态** | **已修**（文档） |
| **依据** | `chat_l4.py:47-79` 的触发条件注释 + `:74-76` 的关键词判定；`chat_service.py:700-705` 的 AGENT_RUN 分支。 |

## V33 · agent-tool-maintenance.md 白名单快照「七个」

| 栏 | 内容 |
|---|---|
| **原文** | 白名单快照「七个」实为 19 |
| **实际符号** | `backend/app/services/agent_tools.py::BUILTIN_HANDLERS`（`:249`，**17**）/ `::NL2SQL_HANDLERS`（`:269`，**1**）/ `::ARG_EXTRACTORS`（`:272`，**15**）/ `::_VALID_HANDLER_REFS`（`:310`，从上面两个字典派生）；`backend/app/services/agent_orchestration_validation.py::READ_ONLY_HANDLER_REFS`（**17**） |
| **回归节点** | ① 本包新增 `backend/app/tests/unit/test_v14_d10_tool_whitelist_alignment.py`（5 用例：派生一致性 / 族间不相交 / 只读白名单 ⊆ BUILTIN / seed 三级命中白名单（逐行参数化）/ seed 名唯一）<br>② 本包新增 `test_v14_d10_wiki_doc_alignment.py::TestToolMaintenanceDocAlignment`（wiki 快照数字 == 代码字典长度）<br>③ 上游交接：`Harness/changes/2026-12-17-v14-d08/d10-sync.md` §2（清单 SSOT = 代码侧字典，DB 行是另一口径） |
| **状态** | **已修**（文档） |
| **依据** | 实测（`python -c` 导入字典）：BUILTIN 17 + NL2SQL 1 = **18 个 handler**，extractor 15。<br>⚠️ **原声明的「19」也不准确**——实际是 18（handler）或 17（只读白名单）；本包按**程序定义**重算，不沿用原声明的数字。 |

## V34 · 前端注释与硬验收测试仍宣称「/preview 302 丢 versionId」

| 栏 | 内容 |
|---|---|
| **原文** | 行为已在 `documents.py:327-330` 修复且有集成测试钉住，但前端注释 + 验收测试 + 三处 wiki 仍在宣称旧行为 |
| **实际符号** | 后端：`backend/app/api/v1/documents.py::previewDocument`（`:325-330`：302 的 `target` 拼 `?versionId={versionId}`）；前端组件 `frontend/src/components/documents/DocumentQaCitationList.tsx:128-129`（**注释已修**：明写「后端已保留 versionId」）；前端测试 `frontend/src/tests/DocumentQaCitation.test.tsx:107`（**注释仍旧**，断言「必须直调 `/source`」仍有效） |
| **回归节点** | ① 既有 `backend/app/tests/integration/test_document_source_api.py::test_preview_pdf_redirect_preserves_version_id`（`:358-386`，断言 `?versionId=` 在 `location` 里）+ `::test_preview_redirects_pdf_to_source`（`:542`）<br>② 本包新增 `test_v14_d10_wiki_doc_alignment.py::TestPreviewRedirectDocAlignment`（三份 wiki 不得再断言旧行为）<br>③ 上游交接：`Harness/changes/2026-12-17-v14-c01/v34-d10-sync.md` |
| **状态** | **已修**（后端行为 + 前端组件注释 + 三处 wiki）；**残留** = 前端测试文件注释 ⇒ 差异清单交 C 线 |
| **依据** | 后端代码 `documents.py:325-330` + 既有集成测试；C01 已实跑两个用例（2 passed）。 |

## V35 · schema_introspection docstring 写 MD5；routing_metrics 仍含 L3

| 栏 | 内容 |
|---|---|
| **原文** | docstring 写 MD5 实为 sha256；`routing_metrics_service.py:15` 仍含 L3（后端恒返回空 L3 桶，前端已删） |
| **实际符号** | 哈希：`backend/app/services/schema_introspection_service.py::_schemaVersion`（`:777-779`，`hashlib.sha256(...).hexdigest()`，64 位十六进制）；模块 docstring（`:9`，原写「MD5 版本」）。<br>L3：`backend/app/services/routing_metrics_service.py::_ROUTING_LAYERS`（`:15`，含 `"L3"`）；生产写路径**从不**写 `routing_layer="L3"`（`ROUTING_LAYER_L3` 常量在 `chat_constants.py:24` 定义但**零使用方**）；前端 `frontend/src/types/routingMetrics.ts:11-12` 已删 L3 |
| **回归节点** | ① 本包新增 `backend/app/tests/unit/test_v14_d10_schema_version_and_metrics_bucket.py`（sha256 逐字比对 + 64 位长度 + MD5 排除 + 键序无关 + **AST 扫描证明生产不写 L3** + docstring 不得再出现 MD5）<br>② 既有 `backend/app/tests/unit/test_routing_metrics_service.py:24,70,89,159,164`（**钉住了「含 L3」** ⇒ 守卫过时，须由 routing_metrics 模块作者裁决） |
| **状态** | **部分已修**：哈希侧 **已修**（docstring 校正 + 守卫钉住）；**L3 桶 = 未修**（差异清单交 A 线：删桶 or 保留兼容历史行，属行为决定） |
| **依据** | 哈希：`schema_introspection_service.py:777` 的 docstring 与实现自述；AST 守卫实证生产写路径的 `routing_layer` 取值集合 = {L1, L1C, L1B, L2, L4}。 |

---

## 汇总

| 状态 | 编号 | 数量 |
|---|---|---|
| 已修 | V27、V28、V29、V30、V31、V32、V33、V34（+V35 哈希侧） | 8（+1 半项） |
| 未修 | V35 的 L3 桶 | 1 |
| 缺证 | 无（D03 应交的 V27/V35 同步件缺失，已由本包 T1/T2 自证补齐） | 0 |
| 不可判定 | 无 | 0 |
