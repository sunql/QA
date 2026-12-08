# 本体驱动的通用知识增强 NL2SQL —— 设计

> 2026-12-08。让问答链路「**读懂本体 + 读懂文档中心**」：
> 问句 → 召回本体对象 → 按对象定位文档知识 → LLM 结合两者生成 SQL → 查库 →
> 结果再结合文档知识给出分析。
> **不绑定任何业务场景**：知识按「本体对象 ↔ 文档」动态绑定，换问句换对象换知识，自动适配。

## 目标

1. **文档 ↔ 本体关联自动建立**：文档解析后自动抽取「这份文档讲哪些本体类/属性/指标」，高置信自动入库、低置信进待复核；
2. **按本体对象定位文档知识**：问句召回本体对象 ⇒ 用它去检索文档，而不是纯按问句模糊检索；
3. **文档知识进入 SQL 生成阶段**：不只进计划阶段；
4. **本体自身口径进入 prompt**：类 description / 指标口径不再只活在向量里；
5. **结果分析阶段结合文档知识**：数据为准，文档负责解释与指出冲突（可回溯原文）。

**非目标**：不预置任何业务场景的专用逻辑；不做通用规则引擎；不改 SQL Guard 与只读约束；不改检索层的密级/目录状态/有效期三道闸。

## 现状（实测，2026-12-08）

| 维度 | 现状 | 位置 |
|---|---|---|
| 文档知识进 prompt | 链**已存在**：`searchProcurementDocuments` → 格式化 → 计划阶段注入 | `chat_document_context.py:86-110` |
| 注入开关 | **生产默认关**：`CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL` 均 `"0"` | `chat_document_context.py:29-32` |
| 按本体对象定位文档 | `searchProcurementDocuments` **已支持 `entityKeys`**，但调用方只传 `query=问句` ⇒ **钩子在、没人用** | `chat_document_context.py:105` |
| 文档 ↔ 本体关联 | 几乎为空：`document_entity_relation` 2 行 / `wiki_ontology_link` 活动 3 行；**均纯人工** | `document_entity_relation` / `wiki_ontology_link` |
| SQL 阶段 | `generateSql` **无知识块位**；wiki/KPI/文档三块**只进计划阶段** | `chat_service.py:1713-1750` |
| 本体口径进 prompt | 属性 description 进；**类 description 从未被渲染**（数据在、快照也带，纯渲染缺失）；`ontology_metric` 的 `filter_expression`/`time_grain`/`time_column` 未进契约 | `nl2sql_schema.py:333-349`、`kpi_contract_builder.py:149-193` |
| 素材量 | 生产 53 篇文档、**36 篇已发布可检索**、51 篇 AI 可用 | `document_catalog` |

**关键结论**：用户要的链路**不需要新建检索系统**，缺的是「**谁填 `entityKeys`**」与「**关联从哪来**」两件事。真正的工作量集中在**解析管线的自动关联抽取**与**两处注入的接线**。

## 架构

```
【解析时】PARSE 完成 → 块落库 → 抽取关联（LLM + 置信度分流）
                          ├─ 高置信 → document_entity_relation（自动）
                          └─ 低置信 → document_entity_relation_candidate（待复核）

【问答时】
  问句 ─→ 本体类召回（Milvus，含属性/指标按需召回）──┐
                                                    ├─→ entityKeys（"ONTOLOGY_CLASS:DIM_SUPPLIER"）
  问句 ─→ 文档检索（现有 Milvus/RAG + 密级/状态/有效期闸）
                                                    │
                              ┌─────────────────────┴─────────────────────┐
                        计划阶段 prompt                              SQL 阶段 prompt
                        （已有 documentContext 位）                 （本批新增）
                              └─────────────────────┬─────────────────────┘
                                                    ↓
                                                生成 SQL → 执行
                                                    ↓
                              答案阶段 prompt：数据结论 + 文档依据（解释/指出冲突）
```

## 五项改造

### G1 · 文档 ↔ 本体关联自动建立

**挂点**：`backend/app/workers/document_worker.py:649-655` —— 紧邻既有的 `runContractClauseExtractionGuarded` 调用（**同一范式**：发布真正生效后才跑、失败被守卫吞掉不阻塞管线、幂等在服务内）。

```
① 前置：版本已发布（catalog.published_version_id 非空）+ catalog.ai_context_enabled=true
② 取文档的块文本（document_block，按 parse_run 取）
③ LLM 抽取候选：「这份文档讲哪些本体类/属性/指标」
   输入 = 文档标题 + 块文本摘要（按块截断，总量有界）
   输出 = [{entityType, entityKey, relationType, confidence, reason}]
   ⚠️ entityKey **必须**落在白名单：本体类名 / 指标名 / 「类名.属性名」
      （与 document_relation_targets.py:92-149 的生成口径一致）⇒ 非法即丢弃该条
④ 分流：
   confidence ≥ 阈值（默认 0.85，常量可调）→ 自动写 document_entity_relation
   否则 → 写 document_entity_relation_candidate（待复核）
⑤ 幂等：同 (document_id, entity_type, entity_key, relation_type) 已存在 ⇒ 跳过
```

**写入复用**：`document_service.createRelation(session, dto)`（`document_service.py:704`）—— 无 HTTP 依赖、无审计依赖，但**自带 `commit()`** ⇒ worker 里必须放在**独立 session**（否则会提前提交管线事务）。

**新建表 `document_entity_relation_candidate`**（待复核队列）：

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | BIGINT PK | |
| `document_id` | VARCHAR(50) NOT NULL | 业务文档号 |
| `entity_type` | VARCHAR(20) NOT NULL | `ONTOLOGY_CLASS` / `ONTOLOGY_METRIC` / `ONTOLOGY_PROPERTY` |
| `entity_key` | VARCHAR(100) NOT NULL | 类名 / 指标名 / 类名.属性名 |
| `relation_type` | VARCHAR(30) NOT NULL | 与 `document_entity_relation` 同枚举 |
| `confidence` | FLOAT NOT NULL | CHECK [0,1] |
| `reason` | TEXT NULL | 抽取理由（给人看） |
| `status` | VARCHAR(20) NOT NULL | `PENDING` / `ACCEPTED` / `REJECTED` |
| `extracted_by` | VARCHAR(64) NULL | 模型标识 |
| `reviewed_by` / `reviewed_time` | | 人工复核 |
| `created_time` / `updated_time` | TIMESTAMPTZ NOT NULL | |

索引：`uq_doc_rel_candidate`(document_id, entity_type, entity_key) WHERE status='PENDING'；`ix_doc_rel_candidate_status`(status)。

⚠️ **置信度阈值**：低于阈值不是丢弃，而是**进待复核**（人可接受）⇒ 宁可多召回、不可漏。

### G2 · 按本体对象定位文档知识

**改动点**：`chat_document_context.py:86-110` 的 `buildDocumentContext` 增加 `entityKeys: list[str] | None = None` 参数，并把它传给已有的 `searchProcurementDocuments(..., entityKeys=...)`。

**entityKeys 构造**（新增 helper，放 `chat_service.py` 或新建 `knowledge_entity_keys.py`）：

```
对 pc.classes（本体类召回结果，class_name / class_alias 都在）：
  ONTOLOGY_CLASS:{class_name}
对按需召回的属性/指标（复用 `_recallExtraOntologyScores` 的结果）：
  ONTOLOGY_PROPERTY:{类名}.{属性名}
  ONTOLOGY_METRIC:{metric_name}
```

⚠️ `entityKeys` 匹配口径（`knowledge/document_search.py:68-88`）：**两侧都大写**，`split(":", 1)` 后**元组必须完全相等**；不含 `:` 的 key 被丢弃 ⇒ 构造时必须带 `:`。
⚠️ `_classRecallScores`（`chat_service.py:1563-1583`）**只保留 id 与 score，丢掉了 `class_name`** ⇒ entityKeys 必须从 `pc.classes` 原始对象构造，不能从 `_classRecallScores` 派生。

### G3 · 文档知识进入 SQL 阶段

**六处改动**（全部为加参数 + 透传，无逻辑改写）：

| # | 位置 | 改动 |
|---|---|---|
| 1 | `nl2sql_service.py:699` `generateSql` 签名 | 加 `documentContext: str | None = None`（keyword-only） |
| 2 | `nl2sql_service.py:801-806` 调用 `_buildSystemPrompt` | 追加 `documentContext=documentContext` |
| 3 | `nl2sql_prompts.py:479-489` `_buildSystemPrompt` 签名 | 加 `documentContext: str | None = None` |
| 4 | `nl2sql_prompts.py:492-540` 拼块区 | 新增 `documentPart`，用 `wrapUntrusted(UntrustedLabel.DOCUMENT_CONTEXT, ...)` 包（与计划阶段同标签同写法） |
| 5 | `chat_service.py:1663` `_twoStageGenerate` 签名 | 加 `documentContext: str \| None = None`，并在 `_callWithFallback` 透传 |
| 6 | `chat_service.py:1737-1749` `generateSql(...)` 实参 | 传 `documentContext=planDocumentContext` |

⚠️ `nl2sql_service.py:464-478` 的门面方法 `_buildSystemPrompt` 会**静默吞掉**新参数 ⇒ 必须同步改（否则参数丢失，且无报错）。

⚠️ 计划阶段已有的注释（`chat_service.py:1291-1294`）说明「只在计划阶段注入：口径在这里最有用；SQL 阶段沿用计划结果，不重复注入（省 token）」。**本批推翻该口径** —— 用户明确要求「LLM 理解文档 + 本体生成 SQL」，⇒ SQL 阶段也要看到文档依据。代价是 token 增加 ⇒ 靠 `CHAT_DOC_CONTEXT_SQL` **独立开关**灰度。

### G4 · 本体口径进 prompt

| 位置 | 改动 |
|---|---|
| `nl2sql_schema.py:348` 之后 | 类头与 `"  Columns:"` 之间插入 `  说明: {cls.description}`（同属性行口径走 `_sanitizeSchemaField` 转义） |
| `kpi_contract_builder.py:149-193` `renderContractEntry` | 补 `ontology_metric.filter_expression` / `time_grain` / `time_column` 三个未覆盖字段 |

⚠️ 类 description **不是数据缺失**：`ontology_class.description` 存在（`models.py:251`），语义快照路径也携带（`semantic_schema_adapter.py:141`）⇒ 纯渲染缺失，补渲染即可。
⚠️ 类 description 可能为空 ⇒ 空则不输出该行（不产 `说明: ` 空行）。

### G5 · 开关灰度

| 开关 | 位置 | 默认 | 本批 |
|---|---|---|---|
| `CHAT_DOC_CONTEXT`（答案阶段） | env | 0 | **灰度开启**（建议先开答案阶段） |
| `CHAT_DOC_CONTEXT_SQL`（SQL/计划阶段） | env | 0 | **灰度开启**（第二阶段） |
| `WIKI_INJECTION_ENABLED` | system_config | true | 不动 |

⚠️ 两个开关**独立**：先开答案阶段（风险低，文档不改数），观察后再开 SQL 阶段（影响生成 SQL 的口径，风险高）。

## 纪律（必须守住）

1. **数据为准**：文档不得改写查询结果数值 —— 沿用既有 prompt 口径（`chat_document_context.py:80`）。
2. **结论不可复现是通用路线的固有代价**：同一问句两次表述可能不同 ⇒ 因此**「口径」类结论（逾期/合规/金额）必须走确定性判定**，不能靠上下文增强得出（那是另一条路线的素材）。
3. **文档是增强项**：检索失败/无命中/格式化失败一律降级为空块，不阻断问答。
4. **密级与状态闸不绕过**：文档检索仍走 `searchProcurementDocuments` 的三道闸（密级 / 目录状态 / 有效期）+ `ai_context_enabled`。
5. **LLM 输出受控**：抽取出的 `entityKey` 必须在本体白名单内（类名/指标名/`类名.属性名`），否则丢弃。

## 数据流与失败面

| 环节 | 失败时 | 用户可见 |
|---|---|---|
| 自动关联抽取 | 守卫吞掉（warning），管线继续 | 无（文档没被关联 ⇒ 检索时命中少） |
| 关联写库 | 单条失败跳过 | 无 |
| 按对象定位文档 | 无命中 ⇒ 空块 | 回答少文档依据 |
| 注入格式化 | 空 ⇒ 不注入 | 同上 |
| SQL 阶段注入 | 同上 | 同上 |

**没有新增失败面会打断问答**。

## 测试策略

| 层 | 用例 | 断言要点 |
|---|---|---|
| 单测 | entityKeys 构造（类/属性/指标三种形态、大写化、带冒号） | 格式正确；空类列表 ⇒ 空 key 列表 |
| 单测 | 关联抽取的 LLM 回复解析（合法 / 非法 entityKey / 缺 confidence / 非法 JSON） | 非法一律丢弃该条，**不抛** |
| 单测 | 置信度分流（≥阈值 ⇒ 自动；<阈值 ⇒ 待复核） | 两条路径 |
| 单测 | 类 description 渲染进 schema 文本 | 有 description ⇒ 出现；无 ⇒ 不出现空行 |
| 集成 | 端到端：建文档 → 抽取 → 高置信自动关联 → 建本体类 → 问句召回该类 → 检索命中该文档 | 注入块含该文档标题与片段 |
| 集成 | 待复核关联被接受后 ⇒ 参与定位 | 检索命中 |
| 集成 | `generateSql` 实参确实带上 documentContext | 断言实参（非空） |
| 回归 | 现有问答链路**逐字不变**（两个开关都关时） | prompt 无文档块 |
| 回归 | SQL 阶段 prompt 快照 | 除新增块外其余不变 |

**覆盖率 ≥ 80%**（仓内硬规）。

## 迁移与回滚

- 迁移 `0200`（`document_entity_relation_candidate` 新表，零回填）⇒ downgrade = drop 表；
- G2/G3/G4 全部是**代码 + 开关** ⇒ 回滚 = 关开关（`CHAT_DOC_CONTEXT=0` / `CHAT_DOC_CONTEXT_SQL=0`），无需回滚代码；
- 关联抽取的自动写入需**可关**（`system_config` 开关，默认开但可关）⇒ 出问题时关掉即可停止新增关联，已有数据保留。

## 风险与对策

| 风险 | 对策 |
|---|---|
| 自动关联抽错 ⇒ 检索到无关文档 | entityKey 白名单 + 置信度分流 + 低置信进待复核；文档依据是**增强项**，错关联最坏是「多一段无关文字」，不改数 |
| 文档依据挤爆 token | 两个开关独立；预算有界（现 topK=3 / ≤1200 字）；SQL 阶段单独灰度 |
| 关联抽取拖慢发布 | 挂在发布**之后**、守卫包装器吞异常；不在关键路径 |
| 文档依据与数据冲突时 LLM 胡说 | prompt 纪律：数据为准，冲突并列呈现并指出依据 |
| 类 description 全量进 prompt 变长 | 只在有 description 时输出；schema 文本本就有长度治理 |
| 通用链路结论不可复现 | 已在纪律里写明：口径类结论必须走确定性判定（另路） |

## 交付顺序

| 批 | 内容 | 验收 |
|---|---|---|
| 1 | **G1** 自动关联抽取（worker 挂点 + 抽取服务 + 待复核表 + 复核 API） | 解析一篇文档后自动产出关联；高置信入 `document_entity_relation`、低置信入候选表 |
| 2 | **G2** 按本体对象定位文档（entityKeys 构造 + `buildDocumentContext` 传参） | 问句召回类 X ⇒ 检索只命中与 X 关联的文档 |
| 3 | **G4** 本体口径进 prompt（类 description + 指标三字段） | schema 文本含类说明；KPI 契约含 filter/time |
| 4 | **G3** 文档依据进 SQL 阶段（6 处改动）+ **G5** 开关灰度 | 两个开关开启后，SQL 阶段 prompt 含文档依据；关时逐字不变 |
| 5 | 收尾：变更记录 + wiki + 回归 | 合规闭环 |

## 关联

- 设计稿：本文件
- 旧路线（**已取代**）：`2026-12-08-clause-judgment-delivery-overdue-design.md`（条款判据 + 垂直切片；作为「可复现结论」路线的素材保留）
- 相关既有设计：`2026-12-05-batch4a-graph-pilot-design.md`（LLM 抽取 + 四眼范式）、
  `2026-12-07-home-dashboard-design.md`、`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md`
- 相关记忆：`qa-system-document-pipeline-batch0`、`qa-system-batch5a-multi-evidence-facts`、`qa-system-local-green-gate-blockers`
