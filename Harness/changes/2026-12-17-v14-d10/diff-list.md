# D10 · 差异清单（交模块作者；本包**只汇总不代改**）

> 任务书 §3 D10.04：「测试改动与模块作者同步，不在本包改产品行为」。
> 本清单逐条给出：**哪个包 / 哪个文件哪个断言 / 依据 / 建议动作**。
> 接收人：D07（跨线汇总）+ 各模块作者。

---

## D-01 · 【A 线 / routing_metrics 作者】L3 桶恒空，但既有守卫测试钉住了「含 L3」

| 项 | 内容 |
|---|---|
| **模块** | A 线（chat / routing 编排面）；具体归属 `backend/app/services/routing_metrics_service.py` |
| **文件 / 断言** | `backend/app/tests/unit/test_routing_metrics_service.py:24`（`layers = ["L1", "L2", "L3", "L4"]`）、`:70`（`assert by_layer["L3"].hit_count == 2`）、`:89`（`assert layers == ["L1", "L1C", "L2", "L3", "L4"]`）、`:159`（用例名「Empty data still returns every known layer (L1/L1C/L2/L3/L4)」）、`:164`（同上的 layers 断言） |
| **依据** | 生产写路径**从不**写 `routing_layer="L3"`：D10 新增 AST 守卫 `backend/app/tests/unit/test_v14_d10_schema_version_and_metrics_bucket.py::TestRoutingMetricsL3Bucket::test_production_never_writes_routing_layer_l3`（扫描 `backend/app` 全部生产 `.py` 的 `routing_layer=` 关键字取值，实测集合 = {L1, L1C, L1B, L2, L4}）。`ROUTING_LAYER_L3` 常量（`backend/app/services/chat_constants.py:24`）**零使用方**。前端已删 L3（`frontend/src/types/routingMetrics.ts:11-12`）。⇒ `routing_metrics_service.py:15` 的 `_ROUTING_LAYERS` 里的 `"L3"` 是**恒空桶** |
| **建议动作（由作者裁决，D10 不代改）** | ① 从 `_ROUTING_LAYERS` 去掉 `"L3"`，并同步上述 5 处测试断言；**或** ② 保留桶并在代码注释里写明「L3 为历史兼容桶，生产不写」+ 保留测试。<br>⚠️ 选 ① 前请确认生产 `session_message.routing_layer` 里**没有**存量 L3 行（历史数据兼容）——D10 未读生产，无法断言 |
| **状态** | 未修（阻塞在作者裁决） |

## D-02 · 【C 线 / 引用面作者】前端验收测试的**注释**仍在宣称「302 丢参」

| 项 | 内容 |
|---|---|
| **模块** | C 线（文档 / 引用面） |
| **文件 / 断言** | `frontend/src/tests/DocumentQaCitation.test.tsx:107` 注释：「⚠️ Task 2 硬验收：必须直调 /source（不能给 /preview 加 versionId —— **302 丢参静默返回当前版**）」 |
| **依据** | 后端 `backend/app/api/v1/documents.py:325-330` 的 302 target 已拼 `?versionId={versionId}`；既有集成测试 `backend/app/tests/integration/test_document_source_api.py::test_preview_pdf_redirect_preserves_version_id`（`:358-386`）断言 `?versionId=` 在 `location` 里；C01 交接件 `Harness/changes/2026-12-17-v14-c01/v34-d10-sync.md` 已实跑 2 passed。<br>⇒ **断言本身仍有效**（前端「必须直调 `/source`」的做法正确且更稳），**只有注释的理由过时** |
| **建议动作** | 只改**注释文字**（说明「后端 302 已保留 versionId；直调 /source 是为了少一跳、避免 query 语义再漂移」），**不要改断言**。组件注释 `frontend/src/components/documents/DocumentQaCitationList.tsx:128-129` 已在上游修正，无需再动 |
| **状态** | 未修（低风险；注释级） |

## D-03 · 【D03 · 本体包】V27 / V35 的同步件未交付

| 项 | 内容 |
|---|---|
| **模块** | D03（本体卡片与生效绑定）——其任务书 §6 写明「同步给 D10 提供 V27、V35 的实际行为、源码定位及回归结果」 |
| **缺什么** | `Harness/changes/` 下**没有** `2026-12-17-v14-d03` 目录；D10 未收到任何 V27/V35 的 d10-sync 交接件 |
| **本包处置** | 按 T1/T2 自证并已修文档：V27（菜单数字，程序定义 13/68/81）、V35 哈希侧（sha256）。结论的**全部数字来自程序定义** ⇒ 与 D03 后续结论不会冲突 |
| **建议动作** | D03 若补做，只需复核两处**事实**：① `seed_menu_config` 数字是否为 13/68/81；② `schema_introspection` 版本指纹是否仍为 sha256。不一致以**程序定义**为准 |
| **状态** | 已由 D10 补齐（登记备查） |

## D-04 · 【A02 / chat 编排作者】V30 降级覆盖范围与 V32 L4 触发条件的口径确认

| 项 | 内容 |
|---|---|
| **模块** | A02（chat 编排）；`Harness/changes/2026-12-17-v14-a01/d10-sync.md` §2 已明确「V30 / V32 请 D10 向 A02 取」 |
| **D10 的取证结果（待 A02 确认）** | ① **V30**：`_callWithFallback`（`chat_service.py:2690`）的 purpose 共三族 —— `nl2sql`（`chat_service.py:1538`）、`answer`（`chat_usage.py:362` / `chat_multistep.py:770` / `chat_stream_multistep.py:244`）、**`clarify`（`chat_domain.py:108`）**；降级审计行 token 取 `_consumedTokens(exc)`（`Nl2SqlError` 携带累计 token，`LlmClientError` 记 0），失败路径另记 `failed_*`（`_recordFailedUsage`）。<br>② **V32**：L4 由**探索性关键词**触发（`chat_l4.py:39` `_L4_EXPLORATORY_KEYWORDS`）+ `ENABLE_L4_AGENT_LOOP` + 非显式分步让路（`chat_l4.py:42` `_handleNl2SqlAgent`）；`IntentType.AGENT_RUN` 走 `chat_service.py:704` → `_handleAgentRun`（路径 A 单工具直跑） |
| **建议动作** | A02 若实现口径与上列不同（如还有未登记的降级调用点、或 L4 触发条件有变），**回告 D10** 复核 `Harness/wiki/model-router.md` / `chat-service-assessment.md` / `agent-loop.md` 三处措辞（本包已按上列改写） |
| **状态** | 待确认（D10 已先按代码取证落文档） |

## D-05 · 【C02 · 文档清理 / 向量同步】Milvus 集合名若变动，需回跑 D10 守卫

| 项 | 内容 |
|---|---|
| **模块** | C02（文档清理四维对账 + Wiki 向量同步修复） |
| **触发条件** | 若 C02 / 后续批次**新增、删除或改名** Milvus 集合（`backend/app/infrastructure/milvus_collections.py` 是集合名 SSOT） |
| **影响** | `backend/app/tests/unit/test_v14_d10_wiki_doc_alignment.py::TestDataModelDocAlignment::test_milvus_collection_names_are_documented` 会变红（wiki 里少集合名 / 名字对不上） |
| **建议动作** | 改名时**同批**更新 `Harness/wiki/data-model.md` 的 Milvus 表；或改用本文档表格里的口径（集合名一律引用 `milvus_collections.py` 常量，不写字面量） |
| **状态** | 未修（条件性；当前**绿**） |

---

## 汇总

| 编号 | 模块 | 性质 | 风险 | 是否需重算 CI 基线 |
|---|---|---|---|---|
| D-01 | A 线（routing_metrics） | **守卫测试过时**（钉住恒空 L3 桶）+ 行为待裁决 | 中（删桶前需确认生产无存量 L3 行） | 否（只改既有 unit 文件） |
| D-02 | C 线（引用面） | 注释过时（断言仍有效） | 低 | 否 |
| D-03 | D03（本体） | 交接件缺失（已补齐） | 低 | 否 |
| D-04 | A02（chat 编排） | 口径待确认（本包已先落文档） | 低 | 否 |
| D-05 | C02（文档/向量） | 条件性联动 | 低 | 否 |

⚠️ **本包未新增 integration 测试文件** ⇒ **不需要重算 CI 基线**（P0-06 的基线重算规则不触发）。
