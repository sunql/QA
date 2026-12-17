---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/knowledge_facade.py
  - backend/app/api/v1/procurement_knowledge.py
  - backend/app/api/v1/retrieval_eval.py
  - backend/app/services/knowledge/facade.py
  - backend/app/services/knowledge/route_input.py
  - backend/app/services/knowledge/route_outcome.py
  - backend/app/services/knowledge/sql_route.py
  - backend/app/services/knowledge/rag_route.py
  - backend/app/services/knowledge/graph_route.py
  - backend/app/services/knowledge/metric_route.py
  - backend/app/services/knowledge/permission.py
  - backend/app/services/knowledge/release_context.py
  - backend/app/services/knowledge/matching.py
  - backend/app/services/knowledge/conflicts.py
  - backend/app/services/knowledge/messages.py
  - backend/app/services/knowledge/domain_slice.py
  - backend/app/services/knowledge/document_search.py
  - backend/app/services/knowledge/unified_retrieval.py
  - backend/app/services/knowledge/entry_adapter.py
  - backend/app/services/knowledge/fusion.py
  - backend/app/services/knowledge/budget.py
  - backend/app/services/knowledge/goldset.py
  - backend/app/services/knowledge/pilot_eval.py
  - backend/app/domain/knowledge_schemas.py
  - backend/app/domain/document_pipeline_models.py
  - backend/app/config.py
  - backend/app/main.py
  - backend/app/tests/_testapp.py
  - backend/scripts/eval/run_eval.py
  - backend/scripts/eval/metrics.py
  - backend/scripts/eval/golden.json
  - backend/scripts/eval/thresholds.json
  - frontend/src/pages/RetrievalEvalPage.tsx
  - frontend/src/pages/WikiChatPage.tsx
  - frontend/src/api/retrievalEval.ts
  - frontend/src/api/wikiChat.ts
  - frontend/src/utils/retrievalEvalFormat.tsx
  - frontend/src/stores/wikiChatStore.ts
  - frontend/src/App.tsx
tags: [业务域, 知识服务, 检索评估]
---

# Wiki Chat / 知识 Facade 与检索评估（A5）

> 知识域的**统一入口**（把 SQL / RAG / 图谱 / 指标四种知识源收敛成一次调用）与**质量标尺**
>（A5 检索评估：五项指标 + 门槛 + 退出码）；两块互为因果——Facade 改召回就会动 A5 数字，
> A5 数字是判定「改动有没有让检索变差」的唯一客观依据。

本页讲**这两层的边界与工程约束**。NL2SQL 的语义/执行细节见 [[nl2sql-engine]]；
文档解析、向量底座与 A5 的批次演进史见 [[document-pipeline]]（检索链路 SSOT）；
本页不重复那两页的内容，只写「Facade 层如何收敛多路」与「A5 如何被正确地跑」。

---

**先分清三个容易混在一起的东西**：仓内「知识检索」有三个**互不相干**的入口，长得像但语义完全不同：

| 名称 | 入口 | 检索对象 |
|---|---|---|
| **知识 Facade**（P4 D32–D37） | `POST /api/v1/semantic/knowledge/query` | **语义发布快照**：本体类/属性/JOIN/指标/KPI + 语义注册表向量 |
| **统一知识检索**（P1-02 / V1.3 A01） | 内部服务 `services/knowledge/unified_retrieval.py` | 文档 chunks（`document_search`）+ 可选本体路 |
| **Wiki Chat**（feat-wiki-chat） | `POST /api/v1/wiki/chat`（SSE） | **企业 Wiki 页面**（`wiki_page`）+ LLM 合成 |

⚠️ **Wiki Chat 不走 Facade**：`WikiChatPage.tsx`（`frontend/src/pages/WikiChatPage.tsx:16`）
调的是 `/api/v1/wiki/chat`（`frontend/src/api/wikiChat.ts:11`），后端在
`backend/app/api/v1/wiki.py:1372` 的 `wikiChat`，内部是 `WikiQaService.answer_stream`
（`backend/app/services/wiki_qa_service.py:168`），会话历史走共享的
`/sessions/chat-history`（`channel=wiki_qa`，见 `frontend/src/stores/wikiChatStore.ts:4`）。
它与 Facade 唯一的共同点是「都产生引用」——**判定口径、权限口径、发布面全部不同**。
把两者混为一谈会导致「Wiki Chat 查不到 = Facade 坏了」的错误归因。

---

## 功能清单

### A. 知识 Facade（P4）

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| 无独立页面（采购侧有 API 客户端 `frontend/src/api/procurementKnowledge.ts`） | `POST /api/v1/semantic/knowledge/query` | `data_domain` / `organization` / `business_object` / `business_object_domain` / 语义发布快照表 | 跨域通用入口；一次查询编排 4 路 |
| 同上（薄别名） | `POST /api/v1/procurement/knowledge/query` | 同上 | 域固定 `PROCUREMENT`，**只做转发** |
| 同上（文档检索 / 实体 / 图邻接） | `POST /api/v1/procurement/knowledge/documents/search`；`GET .../entities/search`、`.../graph/neighbors` | `document_catalog` / `document_entity_relation` / `business_object` / `entity_mapping` | M2-3 / M2-2 / M2-2b；文档路走 `document_search.py` |

> ⚠️ **Facade 没有前端页面**。截至本条目写作时，`frontend/src` 里**没有**任何调用
> `/api/v1/semantic/knowledge/query` 的代码（grep 只命中 `api/procurementKnowledge.ts` 的注释）。
> ⇒ 「用户能不能感知到 Facade」取决于 chat / agent 入口是否接了
> 本页「统一知识检索层（P1-02 / V1.3 A01）」小节描述的旁路，不是取决于这个端点本身。

### B. 检索评估（A5）

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/retrieval-evals`（`frontend/src/App.tsx:214`） | `GET /api/v1/retrieval-evals?limit=` | `retrieval_eval_run` | 列表（run_at 降序，默认 50 / 上限 200） |
| 同上（详情抽屉） | `GET /api/v1/retrieval-evals/{runId:int}` | 同上 | 单次运行完整快照（含 failures） |
| 同上（对比抽屉） | `GET /api/v1/retrieval-evals/compare?a=&b=` | 同上 | 两次运行对比，`delta = b - a` |
| —（CLI，无页面） | `backend/scripts/eval/run_eval.py` | `document_catalog` + Milvus | `--seed-corpus` / `--purge-corpus` / `--run` / `--compare` / `--write-baseline` |

---

## 业务逻辑

### Facade：一次查询，三条纪律

编排器 `KnowledgeFacade.query`（`backend/app/services/knowledge/facade.py:131`）的执行顺序
**不可交换**：

1. **先解权限口径**（`facade.py:149`）：`resolveKnowledgeScope` 只推导**一次**，
   产出一个 `KnowledgeScope`（可见域 / 可见组织 / 可见业务对象 / 密级上限 / is_admin）。
2. **再判域可见性**（`facade.py:156`）：`request.domain not in scope.domain_codes`
   ⇒ 走 `_deniedResponse`（`facade.py:259`），**一路都不跑、连发布面都不解**。
3. **再解发布面**（`facade.py:159`）：`resolveKnowledgeRelease` 定出「这一轮读哪一版发布」。
4. **再算请求侧收窄**（`facade.py:165` → `_entityFilter` `facade.py:286`）。
5. **构造唯一 `RouteInput`**（`facade.py:167`）传给 4 路。
6. **逐路跑**（`facade.py:177`），每路异常都**不炸整轮**（`_runChannel` `facade.py:234`）；
7. **合并**：证据去重（`facade.py:186`）→ 冲突检测（`facade.py:202`）→ 汇总 warnings（`facade.py:203`）。

**「四路同口径」不是靠约定，是靠只造一个对象**：`RouteInput` 是 frozen dataclass
（`backend/app/services/knowledge/route_input.py:28`），字段固定为
`question / domain_code / release / scope / top_k / session / entity_filter`。
路由**只读**、不许自己再收窄一遍（`route_input.py:14-16` 明确写死）。

### 四路各自的前置条件与降级

| 路 | 语义源 | 前置条件 | 开关 | 降级触发点 |
|---|---|---|---|---|
| **GRAPH** | 发布快照的类/属性/JOIN | 发布可用 | — | 发布降级（`graph_route.py:205`）；条款证据读取失败只少一类证据（`graph_route.py:290-294`） |
| **METRIC** | 发布快照的 `metrics[]` / `kpis[]` | 发布可用 | — | 发布降级（`metric_route.py:134`） |
| **RAG** | 语义注册表向量 | 发布可用 **且** `ENABLE_SEMANTIC_REGISTRY_RAG=true` **且** Milvus 可达 | 该开关（默认关） | 发布降级 / 开关关 / embedding 失败 / 向量召回失败 / 闸门自带降级（`rag_route.py:160-224`） |
| **SQL** | 发布快照复原出的**物理 schema** | 发布可用 **且** 快照可复原 | —（**刻意不用** `ENABLE_SEMANTIC_REGISTRY_NL2SQL`） | 发布降级 / `restoreSnapshotSchema` 抛 `DomainError` / 渲染异常（`sql_route.py:144-183`） |

#### ⚠️ 坑 1：SQL 路**故意不走** NL2SQL 闸门

`sql_route.py:10-23` 的文档串写明：NL2SQL 的 `ENABLE_SEMANTIC_REGISTRY_NL2SQL` 开关**默认关**，
而它的降级语义是「直读治理表」。知识服务若直读治理表，**引用就无法回溯到发布版本**
⇒ 与「引用可回溯」判据直接矛盾。
⇒ SQL 路改为 **从 manifest 复原渲染视图**（`restoreSnapshotSchema`）+
**闸门模块的快照专用入口**（`renderSnapshotText`），「天生出自那一版发布」，**不需要任何开关**；
复用的是复原层与渲染器，**不复用闸门的策略**（开关 / 直读降级）。
另注：服务层**不许直接调** `nl2sql_schema.buildSchemaText`，否则被
`Test生产侧不许绕过闸门` 判为「第二个渲染后门」。

#### ⚠️ 坑 2：RAG 路**关开关就降级**，绝不回落成「不过滤的召回」

`rag_route.py:178-185`：RAG 路**永远带作用域**（四路统一口径 ⇒ 作用域必然存在），
按 P3a 的 D19 口径「调用方声明了作用域，而收窄能力不可用 ⇒ **fail-closed**」⇒ 降级。
理由写在 `rag_route.py:12-15`：回落成不过滤的召回等于「悄悄给一份没过滤的答案」。
这条**省掉了「为了拿一份不该看的答案去调 embedding」的成本**。

同时 `rag_route.py:5-9` 说明了为什么必须**把过滤下推到 Milvus 表达式**（`RegistryFilter`）：
「先召回再过滤会漏」——被过滤掉的高分项占位后，剩下的邻域已经偏了。

#### ⚠️ 坑 3：域不可见 = **空结果 + 警告**，不是 403

`knowledge_facade.py:8-11` 写死了理由：403 会把「域不可见」与「域不存在」混为一谈，
还给探测者一个**枚举域的状态码**。
⇒ 域不可见时返回 `status=DENIED` + `warnings=("域不存在或当前用户无权查看",)`
（`messages.py:19`），**零证据**。
`DENIED` 与 `EMPTY` 是两个不同的 status（`knowledge_schemas.py:49-55`）⇒ 调用方能区分
「我没权限」与「这个域里没这些东西」。

#### ⚠️ 坑 4：钉住的发布**不是越权开关**

`release_context.py:81-101`：给了 `releaseId` ⇒ 按主键取那一版，**不去问 ACTIVE**
（钉住的意义是「重放还是上次那一版」），但**必须过授权**：域要对得上
（`domain_code IS NULL` 的全局发布对任何域成立）、状态必须 ACTIVE（除非 admin）。
不通过 ⇒ 降级，且**文案统一**为 `MSG_PINNED_RELEASE_UNAVAILABLE`
（`messages.py:16`）——否则「不存在」与「存在但无权」的差别就是一个**存在性 oracle**（可二分枚举 release id）。

#### ⚠️ 坑 5：发布不可用 ⇒ **空结果 + 显式降级标记**，不直读治理表

`release_context.py:8-16` 明确：schema 文本路径的降级是「降级直读治理表」，
知识服务路径的降级是「空结果 + 显式降级标记」。
原因：治理表是**原地 UPDATE 的活数据**，直读它拿到的内容**没有版本可引** ⇒ 引用无法回溯。
⇒ 因此 `source=LIVE` 这个常量（`knowledge_schemas.py:63`）**本批不产出**，
知识路径的证据要么带 `releaseId` + `releaseVersion`，要么没有证据。
**唯一例外**：GRAPH 路的条款事实（`kind=CLAUSE`）直读图内 Fact 节点 ⇒ `source=LIVE`、不挂发布版本。

#### ⚠️ 坑 6：`maxSecurityLevel` **本批不消费**，但不许静默忽略

`permission.py:22-28`（L-P4-8）：用户的**文档安全等级没有权威来源**
（`document_catalog.security_level` 是**文档**的属性，不是用户的）⇒
权威值按「admin ⇒ L3、其余 ⇒ L1」（`permission.py:282`）。
请求里显式传了 `maxSecurityLevel` ⇒ 响应带一条明确警告
（`MSG_SCOPE_SECURITY_LEVEL_IGNORED`，`facade.py:309-313`）。
**「传了却当没传」是本仓明令禁止的行为。**

#### ⚠️ 坑 7：请求侧业务对象收窄到空 ⇒ 各路切片为空，**不许回落成「全都给」**

`facade.py:286-306`：`_entityFilter` 返回三种语义——
`None`（请求没要收窄）/ `()`（要了但交集为空 ⇒ 各路切片为空 + 一条警告）/ 实际交集。
「要了但为空」是最容易被写错的一种：回落成「不收窄」等于**放大了可见面**。

#### ⚠️ 坑 8：GRAPH 路的条款证据在 `entity_filter is not None` 时**整段跳过**

`graph_route.py:156-170`：事实节点没有实体键，无法按请求侧实体收窄 ⇒
只要 `entity_filter is not None`（**含空元组**）就跳过条款证据，
**绝不做「忽略收窄、返回任意匹配文档条款」的 fail-open**。
另有一道「不碰库」守卫（`graph_route.py:172`）：`session` 没有 `execute` 能力时直接返回，
避免 unit 作用域为了读图去连 Neo4j。

### 证据合并与冲突

- **去重**（`facade.py:93-103`）：同 `(channel, kind, ref)` 只留一条（confidence 最高；无则首条）。
  动机写在 `facade.py:183-185`：RAG 路实测同一属性命中 3 次、距离略有差异；
  且冲突检测依赖「每个通道对同一对象只有一条主张」，否则会自相矛盾。
- **冲突**（`backend/app/services/knowledge/conflicts.py`）：同 `(kind, ref)`、
  来自 ≥2 个通道、且 snippet 归一后**不完全一致** ⇒ 判为冲突；
  **只输出冲突提示与来源时间，不替模型选值**（`conflicts.py:14-16`）；
  单通道内部的多条渲染**不构成**冲突（`conflicts.py:11-13`）。
- **`evidenceId` 是内容确定的**（`knowledge_schemas.py:298-308`）：对除自身外的全部字段做
  canonical JSON SHA-256 ⇒ `ev-<hex16>`。⚠️ **不能用随机 uuid**：ACL 守卫用
  「两次调用 evidence 全等」断言访问面不变，随机 id 会让这类断言永假（`knowledge_schemas.py:269-271`）。

### 匹配口径（不调 LLM）

`backend/app/services/knowledge/matching.py` 是**确定性词项匹配**：

- 词项只来自**名字与别名**（`className` / `classAlias` / `propertyName` / `propertyAlias` /
  `businessAliases` / `metricName` / `kpiCode` / `kpiName` / `semanticKeywords`），
  **不碰散文描述**（`description` / `businessDefinition`）——散文命中噪声太大
  且同一段散文会被几十个条目共享 ⇒ 排序失去区分度（`matching.py:11-17`）。
- CJK 走子串包含，ASCII 走词边界（否则 `po` 命中 `portfolio`）+ 允许复数（`matching.py:19-22`）；
  权重档：别名 4 > 名字 3 > 复合标识符全词命中 2（`matching.py:47-49`）；单字符词项不参与匹配（`matching.py:21`）。
- **I2-A 自然问法放宽**：去 `DWD_/DIM_/ODS_` 前缀重试 + ≥3 字片段命中（降两档）；
  `allowPartial` **只给类名/类别名与指标名/别名**，属性词项保持精确
  （否则 SQL schema 会被无关属性撑大）（`matching.py:65-77`）。

### 统一知识检索层（P1-02 / V1.3 A01）

Facade 之上还有**第二代编排层**：`services/knowledge/unified_retrieval.py`，
把「Chat / Agent / API 三个入口各自的检索口径」收敛到一处
（scope 只推导一次、取数有预算、跨路合并排序有单点事实、结果完整性有明确标记）。

- **合并排序用 RRF**（秩融合，`services/knowledge/fusion.py`）：各路分值尺度不同
  （向量路 `1-distance` 连续值 / 词项路权重和 / 元数据路命中强度）⇒ 直接相加会让
  「词项多的那条」永远赢 ⇒ 只用名次不用分值（`RRF_K = 60`）。
  ⚠️ **去重不吞冲突**（`fusion.py:17-21`）：同 ref 但内容不同 ⇒ 各自保留，
  否则上层 `detectConflicts` 检不出冲突（**去重把冲突吞掉 = 静默说谎**）。
- **扩召不扩大权限**（`services/knowledge/budget.py`）：扩召只改**取数条数**，
  权限/版本过滤在扩召之后照常执行 ⇒ 构造上保证。
  ⚠️ **预算耗尽 ⇒ 显式不完整**：`budgetExhausted=True` + `incompleteReason`，
  **不许静默截断**（`budget.py:16-20`）。
- **入口级旁路**（`services/knowledge/entry_adapter.py`）：三个入口各有开关，
  **全部默认关**（`entry_adapter.py:62-66`）：
  `CHAT_DOC_CONTEXT_UNIFIED` / `AGENT_PROCUREMENT_UNIFIED` / `PROCUREMENT_DOCUMENTS_UNIFIED`。
  ⚠️ **`ENABLE_KNOWLEDGE_FACADE` 本包不动**（保持默认关）⇒ 统一编排只在入口级开关打开时生效，
  **绝不随 Facade 全局打开**（`entry_adapter.py:22-26`）。
  ⚠️ **本体路默认关**（`UNIFIED_RETRIEVAL_ONTOLOGY`，`entry_adapter.py:72-75`）：
  本体路带发布版本口径，注入到答案/工具输出是**语义级变更**，必须显式打开。
  ⚠️ **带文档侧收窄 ⇒ 只走文档路**（`entry_adapter.py:217-230`）：
  本体路无法消费 `documentTypes` / `entityKeys` / `effectiveAt` ⇒ 让它参与会让合同类型限制失效。
- **编排层异常 ⇒ 回落旧路径**（`entry_adapter.py:28-31`）：统一编排是增强项，挂了不许把问答打挂。
- ⚠️ **白名单坑**（`entry_adapter.py:157-161`）：`CurrentUser` 的**用户名就在 `userId`**（JWT 路径
  `userId=user.username`）⇒ 白名单若只认 `username` 就**永远匹配不到**，
  「灰度到人」是假的，运维下一步就会清空白名单 = 全量开启。

### A5：五项指标与门槛

定义与计算在 `backend/scripts/eval/metrics.py`（**纯函数，无 I/O**）：

| 指标 | 定义 | 分母 | 无样本时 |
|---|---|---|---|
| `hitAt3` | 期望文档出现在**前 3** 条命中 | **全部正例** | — |
| `hitAt5` | 期望文档出现在**前 5** 条命中 | 全部正例 | — |
| `mrr` | 每正例取 `1/最佳排名`，未命中记 0 | 全部正例 | — |
| `pageHitRate` | 期望文档的**块**中有 `page_number ∈ expectedPages` | **只含「已命中且 expectedPages 非空」的正例** | `None`（**不是 0.0**） |
| `negativeRejectRate` | 负例 top1 `score < rejectScore` 的占比 | 负例数 | `None` |

坑位（`metrics.py:1-14` 的文档串）：

- ⚠️ **同一文档多个块只计一次，按最佳排名**（`_bestRank` `metrics.py:48`）；
  **`pageHitRate` 的分子要求「期望文档的块」落在期望页**——**其它文档的同页块不算**
  （`_pageHit` `metrics.py:57-61`）。
- ⚠️ **负例恰好等于阈值不算拒绝**（严格小于）；**没有 top1（空命中）同样不算拒绝**——
  「宁可让检索故障显形，也不把空结果当成『拒绝』刷绿」（`metrics.py:11-13`）。
- ⚠️ **`sampleCount` = 正例数（不含负例）**，与 `RetrievalEvalRun.case_count`
  （全部用例，含负例）**不是同一个数**（`metrics.py:36-38`）；门槛判定里 **`None` 不参与**
  （`_failedMetrics` `run_eval.py:343-351`）——「无样本」≠「0 分」；
  `--write-baseline` 回填时 **`None` 指标不写**（`run_eval.py:684-689`）。

**当前语料与门槛**（`backend/scripts/eval/golden.json` / `thresholds.json`）：

| 项 | 值 |
|---|---|
| golden version | `1` |
| 语料文档 | **55 篇**（`DOC-EVAL-###` 业务编号；`corpus/` 下 55 个文件） |
| 用例 | **85**（正例 81 + 负例 4） |
| 用例类型分布 | contract 22 / policy 20 / excel 14 / word_table 10 / deck 10 / spreadsheet 5 / negative 4 |
| 门槛 `thresholds.json` | hitAt3 0.933 / hitAt5 0.933 / mrr 0.9182 / pageHitRate 0.95 / negativeRejectRate 0.7125 |
| 缺键回退 `DEFAULT_THRESHOLDS` | 0.6 / 0.7 / 0.4 / 0.5 / 0.5（`run_eval.py:68-74`） |

⚠️ **文档管线 wiki 上写的「40 篇 / 60 用例」是旧口径**——批 2b-ii 扩展后是 55 篇 / 85 用例
（`Harness/wiki/document-pipeline.md:18`）。引用语料规模时以 `golden.json` 为准。

**退出码契约**（`run_eval.py:61-65`，`runMain` `run_eval.py:744`）：

| 码 | 常量 | 语义 |
|---|---|---|
| 0 | `EXIT_OK` | 门槛全过 |
| 1 | `EXIT_THRESHOLD` | 有指标低于门槛 |
| 2 | `EXIT_MISSING_CORPUS` | golden 引用的语料文档在 `document_catalog` 中不存在 |
| 3 | `EXIT_INFRA` | 基础设施失败（检索连续 2 次失败 / 写归档失败 / 读 JSON 失败 / **任何未预期异常**） |
| 4 | `EXIT_PROD_REFUSED` | `APP_ENV=production` 且未显式 `--allow-prod` |

⚠️ **顺序即语义**：`--write-baseline` 跑完后**仍返回 0**，**即使门槛没过**（`run_eval.py:779-783`）——
它只判「基线是否被回填」，不判「指标是否达标」。

⚠️ **写盘先于落库**（`run_eval.py:532-545`）：归档写盘失败 ⇒ 退出 3 且**没有耐久行**
（不产生「有行无档」的半份结果）；反之 commit 失败只留下一个孤立归档文件，可人工删除。

---

## 架构与数据流

### Facade 调用链

```
POST /api/v1/semantic/knowledge/query
  │ enforceRouteLimit(scope="knowledge:query", 30/minute)   ← knowledge_facade.py:66
  │ Cache-Control: no-store                                 ← knowledge_facade.py:41-43,67
  ▼
KnowledgeFacade.query(body, user, session)                  ← facade.py:131
  ├─ resolveKnowledgeScope(session, roles, departments, requestScope)
  │     ├─ _loadDomainRows   → data_domain.enabled + LEFT JOIN organization(primary_org_id)
  │     ├─ deriveVisibleDomains  (admin ⇒ 全部 enabled；非 admin ⇒ 主组织 ∈ user.departments)
  │     ├─ resolveAllowedOrgCodes (admin 未指定 ⇒ None=不收窄)
  │     ├─ narrowDomainsByOrgs
  │     ├─ _loadBusinessObjectRows (business_object 主域 + business_object_domain 附域) → deriveEntityTypes / narrowEntityTypes
  │     └─ narrowSecurityLevel (admin⇒L3, 其余⇒L1)
  ├─ 域不可见 ⇒ _deniedResponse (四路 DENIED + 零证据 + 警告)   ← facade.py:156-157
  ├─ resolveKnowledgeRelease(session, domain, releaseId, isAdmin)
  │     ├─ 钉住 ⇒ semanticRegistry.getById + _pinnedReleaseDenial（域一致 + 非 admin 须 ACTIVE）
  │     └─ 未钉住 ⇒ semanticRegistry.getActive(domain)
  ├─ _entityFilter (请求 ∩ 可见) + _ignoredScopeDimensions
  ├─ RouteInput(frozen)  ← route_input.py:28
  └─ 逐路（顺序固定：GRAPH → METRIC → RAG → SQL）
        ├─ GRAPH  : sliceManifestByDomain → matchTerms → 类/属性/JOIN 证据
        │           └─(session 可用 且 entity_filter is None)→ 条款事实证据(kind=CLAUSE, source=LIVE)
        ├─ METRIC : sliceManifestByDomain → 指标词项 / KPI 词项 → METRIC / KPI 证据
        ├─ RAG    : registryRagEnabled? → EmbeddingService.embedWithUsage
        │           → RegistryFilter(domain/org/entity/releaseId) → searchRegistryEmbeddings
        │           → CLASS / PROPERTY / METRIC / KPI 证据 (confidence = 1 - distance)
        └─ SQL    : sliceManifestByDomain → matchTerms → restoreSnapshotSchema
                    → renderSnapshotText → TABLE 证据 + JOIN 证据
  ▼
合并：去重(channel,kind,ref) → detectConflicts → warnings 去重 → answer_draft（确定性摘要）
```

**证据落点**：GRAPH / METRIC / RAG / SQL 的证据带 `release_id` + `release_version` + `source=RELEASE`，
`source_ref` 按通道可得性回填（GRAPH: object/record_key；SQL/METRIC: object）；
**GRAPH 条款证据**与**文档路**是 `source=LIVE`（不挂发布版本，锚点取自证据边的 documentId/page；
文档路的 `catalog.version` 持久可溯，`document_search.py:17-20`）。

### A5 数据流

`golden.json`（55 文档 + 85 用例）→ `resolveCorpus`（`DOC-EVAL-*` → `document_catalog.id`，
缺 ⇒ 退出 2）→ 逐用例 `_searchWithRetry`（失败重试 1 次，仍失败 ⇒ 退出 3；默认走
`RagService.searchDocuments`，**与生产同一条检索路径**；`--corpus-only` 时在 **Milvus 侧**限定语料）
→ `computeMetrics`（5 项）→ `_failedMetrics`（`value < threshold` 且 `value ≠ None`）
→ **先写归档** `results/run-<UTC>.json`（`gitSha` / `gitDirty` / `vectorCollection` / `corpusOnly`）
→ **后写一行** `retrieval_eval_run` → 只读 API → `RetrievalEvalPage`。

---

## 接口契约

### `POST /api/v1/semantic/knowledge/query`

**鉴权**：登录即可（`Depends(getCurrentUser)`，见 `knowledge_facade.py:51`）。
路由级 `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope` 由
`main.py:874-878` / `_testapp.py:449-451` 在 `include_router` 时统一挂上。
**读也要按权限收窄** ⇒ 域级可见性由服务层 `permission.resolveKnowledgeScope` 判定。

**限流**：端点内再显式限流一次（`enforceRouteLimit`，`knowledge_facade.py:66`），桶键用
**领域常量** `knowledge:query`（`knowledge_facade.py:32-33`）而不是 URL 路径——挂载前缀会变，
路径做键会静默失效（`backend/app/infrastructure/rate_limit.py:299-301`）。
⚠️ 该文件同时记录了仓内限流的一条**已知键空间错配**：slowapi 装饰器登记的路由级限额因
`_auto_check=False` 且未挂 `SlowAPIMiddleware` 而**永远命不中**（装饰器登记在 `module.func` 键上，
`rateLimitDep` 按 URL 路径查）⇒ `enforceRouteLimit` 是端点内显式执行的替代。

**请求体**（`backend/app/domain/knowledge_schemas.py`）：

| 字段 | 类型 | 边界 |
|---|---|---|
| `domain` | str | 1..20，**去首尾空白**；全空白 = 未填（`min_length=1` 拦不住 `"   "`，靠 `_normalizeDomain` 补，`knowledge_schemas.py:164-171`） |
| `question` | str | 1..500 |
| `channels` | tuple[str]? | 封闭枚举 `GRAPH/METRIC/RAG/SQL`；**非法值在请求解析层被拒**（`knowledge_schemas.py:139-149`），漏到编排层会被静默忽略 |
| `entity_hints` | tuple | type 1..32 / code 1..128，**只做提示不做授权** |
| `top_k` | int | 1..50，默认 8（`DEFAULT_TOP_K`） |
| `release_id` | int? | ≥1；钉住发布 |
| `scope` | object? | `org_codes` / `entity_types` 各 ≤32 项；`max_security_level` ∈ L1/L2/L3 |

**响应体**（`KnowledgeQueryResponse`，**裸 DTO 无信封**）：

`question` / `domain` / `release`（`KnowledgeReleaseRef`：id/version/manifest_hash/degraded）/
`answer_draft`（**确定性摘要，不是 LLM 生成的答案**）/ `entities` / `evidence` /
`route_results`（每路 channel/status/item_count/degraded_reason/warnings）/ `conflicts` / `warnings`。

⚠️ **`answer_draft` 的形态是「口径版本 X；图谱路命中 N 条；…」**
（`facade.py:343-351`）—— Facade **不调 LLM**（`facade.py:19-21`）：
产出的是「证据 + 确定性编排摘要」，LLM 生成留在 chat / research / agent 通道。

⚠️ **降级时 `release.id/version/manifest_hash` 必须为空**（`knowledge_schemas.py:194-204`）——
「不许挂一个版本号骗人」；⚠️ **`Cache-Control: no-store`**（`knowledge_facade.py:41-43`）：
知识查询结果含业务语义口径，不进浏览器 / 代理缓存。

### 采购薄别名 `POST /api/v1/procurement/knowledge/query`

`backend/app/api/v1/procurement_knowledge.py`：**全文件不许有任何业务逻辑**
（判据 G5-2）。源码里**不许出现 `if` / `for` / `while` / `match`** ⇒ 由
`app/tests/unit/test_knowledge_procurement_alias.py` 的 AST 守卫钉住。
请求体少一个 `domain` 字段（`ProcurementKnowledgeQueryRequest`），
`toCanonicalRequest()`（`knowledge_schemas.py:181-191`）补上固定域 `PROCUREMENT`。

### 启动期鉴权校验（三条同族守卫）

`backend/app/config.py` 里的三个**纯函数** + `backend/app/main.py` 的 lifespan 接线：

| 函数 | 位置 | 触发条件 | 风险 |
|---|---|---|---|
| `semanticRegistryNl2sqlAuthMisconfiguration` | `config.py:534` | `ENABLE_SEMANTIC_REGISTRY_NL2SQL=true` | 问答链路按已发布快照作答 ⇒ 治理 IP 对匿名可达 |
| `semanticRegistryRagAuthMisconfiguration` | `config.py:561` | `ENABLE_SEMANTIC_REGISTRY_RAG=true` | 过滤维度来自可伪造的身份 ⇒ 治理维度收窄形同虚设 |
| `knowledgeFacadeAuthMisconfiguration` | `config.py:585` | `ENABLE_KNOWLEDGE_FACADE=true` | 域可见性按可伪造身份推导 ⇒ 域级隔离形同虚设 |

共同判定逻辑（`_stubHeadersUnreachable` `config.py:491-506`）：
只有当 stub 头**真的可达**时才告警——stub 分支可达条件是
`(AUTH_MODE != "real" or ALLOW_STUB_WHEN_REAL) and AUTH_STUB_ENABLED`。
⚠️ 用 `AUTH_STUB_ENABLED` 单变量判断会漏三件事：① `AUTH_MODE=real` +
`ALLOW_STUB_WHEN_REAL=false` 时头已在解析前被拒（403）；② 该变量只在落到 stub 分支后才检查；
③ 否则「real 模式本地栈全开开关」会刷 5 条假 ERROR，让真告警失去信号价值。

**处置口径：只 `logger.error` 告警，不阻塞启动**（`main.py:195-213`）——本地开发与测试套件依赖 stub 鉴权。
⚠️ 注意这与生产硬闸不同：`validateProduction()`（`main.py:178-180`）在生产是 **fail-fast**
（stub 鉴权 ⇒ 进程起不来）。
**另有一道 RAG 就绪探针**（`main.py:231-277`）：`ENABLE_SEMANTIC_REGISTRY_RAG` 打开时启动期探一次
v2 就绪度，**三种情形分别处置**（`main.py:241-273`）：① 探不到（Milvus 不可达）② 集合为空/缺失
③ 行在但维度全空。理由（`main.py:228-230`）：v2 缺失/空 ⇒ 带过滤的召回「**安静地**」返回空
（fail-closed），没有任何降级痕迹 ⇒ 用户只看到「查不到实体」⇒ 启动期就喊出来。
探针放线程 + 限时 `RAG_READINESS_TIMEOUT_SECONDS = 10.0`（`main.py:36`），否则 Milvus 不可达会拖住启动；
**探针不许把启动带崩**（`main.py:276-277`）。

### A5 只读 API

`GET /api/v1/retrieval-evals`（`limit` 1..200，默认 50，`run_at` 降序，**列表不含 failures**）、
`GET /api/v1/retrieval-evals/compare?a=&b=`（返回 `{a, b, deltas}`，任一 id 不存在 ⇒ **404**，
`delta = b - a`，正 = 改善）、`GET /api/v1/retrieval-evals/{runId:int}`（完整快照含 failures，不存在 ⇒ 404）。

⚠️ **路由顺序**：`/compare` 必须早于 `/{runId:int}` 注册（`retrieval_eval.py:16-19`）——
虽然 int 转换器本身不会吞掉 `compare`，显式顺序可避免将来把路径放宽成 str 时被误捕获。
⚠️ **只读**：不写库、不触发评估。表内容由 `scripts.eval.run_eval` 落盘，本模块仅做 camelCase 投影
（`run_at` → ISO 8601，**时区原样保留**，`retrieval_eval.py:50`）；
登录可读；响应只含指标快照，**不含文档内容**（`retrieval_eval.py:20-21`）。

### A5 前端

`frontend/src/pages/RetrievalEvalPage.tsx`：

- **只读页**，不提供任何写操作（`RetrievalEvalPage.tsx:7`）；对比**必须恰好两次**
  （`MAX_COMPARE_ROWS = 2`，`RetrievalEvalPage.tsx:35`），勾选超过两个时其余行 checkbox 禁用
  （`RetrievalEvalPage.tsx:131-138`）。
- ⚠️ **a/b 方向按 `runAt` 归一**（`orderComparePair` `RetrievalEvalPage.tsx:46-61`）：
  列表是 `run_at` 降序，若按勾选顺序取 a/b，用户先点最新行就会把 a/b 语义翻转
  ——**真实改善会显示成红色负 delta**。非法时间（NaN）时保持勾选顺序，避免比较结果为 false 造成意外翻转。
- ⚠️ **`None` 指标显示「—」而不是 0%**（`formatPercent` `frontend/src/utils/retrievalEvalFormat.tsx:30-33`）——
  「无样本」与「0 分」在 UI 上必须可区分；`git_sha` 只展示前 12 位（`RetrievalEvalPage.tsx:38`）。

---

## 规则与约束

### 硬约束

1. **四路权限判定必须同源** ⇒ 只造一个 `KnowledgeScope`，路由只读（`facade.py:9-11`、`route_input.py:9-16`）。
2. **一次查询只定一个发布** ⇒ 四路看到的口径一致，引用回溯到的版本也一致（`release_context.py:5-7`）。
3. **每路都自带状态** ⇒ 路由挂了 / 查不到 / 降级 / 无权查，必须落在 `routeResults[].status`
   与 `degradedReason` 上，**不许静默**（`facade.py:16-17`）。**Facade 不调 LLM**（`facade.py:19-21`）。
4. **域不可见 ≠ 403**（`knowledge_facade.py:8-11`）；**发布不可用 ≠ 直读治理表**（`release_context.py:8-16`）。
5. **RAG 路 fail-closed**（`rag_route.py:11-15`）；**请求侧 scope 只能收窄**（`permission.py:13-14`）。
6. **`primary_org_id IS NULL` 的域对非 admin 不可见**（fail-closed，`permission.py:15-16`）：
   没有主组织 = 不知道归谁 ⇒ 不能因为「查不到归属」就放行。
   代价登记为 L-P4-1：存量域若没补主组织，需管理员补齐后才可被普通用户查询。
7. **admin 判定与仓内其它门禁同口径**：`"admin" in user.roles`
   （同 `getAdminOnlyActor` / `requireAdmin`，`permission.py:17-19`、`permission.py:202-204`）。

### 开关清单

| 开关 | 默认 | 位置 | 作用 |
|---|---|---|---|
| `ENABLE_KNOWLEDGE_FACADE` | **关**（`config.py:281`） | `main.py:870-877` / `_testapp.py:445-451` | 关闭时**整组路由不注册**（404）⇒ 未部署时对外完全不存在 |
| `ENABLE_SEMANTIC_REGISTRY_RAG` | **关**（`config.py:273`） | `semantic_registry_rag_gate.registryRagEnabled` | RAG 路能力；关 ⇒ RAG 路降级 |
| `ENABLE_SEMANTIC_REGISTRY_NL2SQL` | **关**（`config.py:265`） | NL2SQL 链路 | **不影响 Facade 的 SQL 路**（见坑 1） |
| `CHAT_DOC_CONTEXT_UNIFIED` / `AGENT_PROCUREMENT_UNIFIED` / `PROCUREMENT_DOCUMENTS_UNIFIED` | **全关**（`entry_adapter.py:62-66`） | 统一编排入口级旁路 | 与 `ENABLE_KNOWLEDGE_FACADE` **互相独立** |
| `UNIFIED_RETRIEVAL_ONTOLOGY` | **关**（`entry_adapter.py:75`） | 统一编排 | 本体路是否参与 |
| `UNIFIED_RETRIEVAL_USER_WHITELIST` | 空（不限） | `entry_adapter.py:70` | 灰度到人 |
| `DOCUMENT_VECTOR_COLLECTION` | `v1`（`run_eval.py:85`） | A5 归档 provenance | v1/v2 归档**不可比**，必须入档 |

### A5 的口径陷阱（**最容易误判为回归的地方**）

#### ⚠️ 陷阱 1：基线口径 = 「集合仅含语料」

`run_eval.py:220-230` 的 `_corpusScope` 文档串写死了原因：
限定必须发生在 **Milvus 侧**（检索范围），**不是命中后过滤**——
命中后过滤会让**非语料文档先占满 top-K 窗口**，语料文档被挤出窗口 ⇒ **指标依旧随环境漂移**。

⇒ **共享集合里的非语料文档会压低 v1 对照，看起来像回归但其实不是**：实测负样本 `n-003` 的 top1
被历史文档 `DOC-784B23A7F7A5`（采购与供应商控制程序.pdf，0.5147）占据
（`Harness/wiki/document-pipeline.md:602-603`）；提高 HNSW `ef`（64→256→1024）**也解决不了**——
那不是召回质量问题，是**口径问题**。

⇒ 修复：`--corpus-only`（`run_eval.py:733-740`），把检索限定在 golden 声明的语料集合内。
**默认关**（保持既有门槛语义与退出码语义不变）。

⇒ **每次归档新增 `corpusOnly` 标记 ⇒ 跨环境对差先比这一项**（`run_eval.py:428-431`）——
口径不同的两次 run 不可直接比较。同理还有 `gitDirty` 与 `vectorCollection`
（`run_eval.py:422-427`）：跨环境对差**必须先比这三项**。
（`gitDirty` 存在的理由：`gitSha` 只记录 HEAD，**不含未提交改动**——
脏树上跑出的归档拿 gitSha 复现会得到不同结果；`git status --porcelain` 取证失败按**脏**处理，fail-closed。）

#### ⚠️ 陷阱 2：v2 态必须 **purge → reseed**，否则不是「部分退步」而是「大面积不达标」

`Harness/wiki/document-pipeline.md:512-539`：**仅全新播种成立**，存量目录仍是混合态。
不 purge/reseed 直接跑，v2 态 A5 会**远低于门槛**，极易被误判为回归。

**操作纪律（必按此顺序）**：`--purge-corpus` → `--seed-corpus` → `--run`
（`document-pipeline.md:560-563`）。
purge 清旧目录 ⇒ seed 重建 ⇒ run。

⚠️ **`--seed-corpus` 按业务编号幂等跳过**（`run_eval.py:600-605`）⇒
**语料内容改了但编号没变 ⇒ 静默评旧内容**。这是 `--purge-corpus` 存在的唯一理由。
⚠️ `--purge-corpus` **保留 MinIO 源对象**（内容寻址全局共享，仓库红线，`run_eval.py:640-643`），
返回值 `{"purged": N, "minioSourceRetained": true}`。
⚠️ **补链路径不止一条**：手动向量化也能补，但**建议走 purge→reseed**（脚本化、可重复、
不依赖逐篇 ACL 放行）（`document-pipeline.md:534-539`）。

#### ⚠️ 陷阱 3：删除后须**延迟复查**（segment 未 sealed 的行会重现）

`document-pipeline.md:661-667`（挂账）：`deleteDocumentChunksV2ByRun`（按 `index_run_id` 删）
对「**已写入但 segment 未 sealed**」的行，在随后的**批量 insert** 中会重新出现
⇒ purge→reseed 后出现过同一 `(document_id, chunk_id)` 的重复行。
⇒ **删完不等于删净**，必须延迟复查。

#### ⚠️ 陷阱 4：门槛会被 `--write-baseline` 改写

`run_eval.py:684-689`：回填值 = 本次 metrics × **0.95**（`BASELINE_SCALE = 0.95`）。
⇒ **跑一次 `--write-baseline` 就等于把门槛下调 5%**，
且 `None` 指标不写（无样本 ≠ 0 分）。
⇒ 门槛文件是**会被人为改写的**，不是固定基线；跨环境比较指标时也要看 `thresholds` 快照
（归档里存了 `thresholds`，`run_eval.py:436`）。

#### ⚠️ 陷阱 5：默认检索**不过滤密级**

`run_eval.py:488-491`：默认 = 管理员/全密级口径（不过滤）——
基准要衡量**检索质量本身**，而不是「提问人恰好能看多少篇」。
`--security-level` 显式给定时才过滤；golden 用例自带的 `securityLevel` **保留作元数据，默认不参与检索**。

#### ⚠️ 陷阱 6：A5 只测**文档检索**，不测 Facade 的四路

A5 走的是 `RagService.searchDocuments`（`run_eval.py:252-261`），
评的是**文档向量检索**的质量。
**Facade 的 GRAPH / METRIC / RAG / SQL 四路不在 A5 的度量范围内**——
四路的度量是另一套：**金标**（`services/knowledge/goldset.py`，P1-02 T02/T07，
固定 identity / departments / topK，Top5 与 Top10 两档，**宏平均不是命中数求和**）
与**试点跑批判据**（`services/knowledge/pilot_eval.py`，
三条判据同时成立才算通过：权限结果 / 证据命中 / 引用可回溯）。
⇒ **不要把 A5 的数字当作 Facade 的质量证明，反之亦然。**

### 已知缺口（登记在代码里）

| 编号 | 内容 | 位置 |
|---|---|---|
| L-P4-1 | `primary_org_id IS NULL` 的域非 admin 看不见（fail-closed 的代价） | `permission.py:22-24` |
| L-P4-4 | 指标路不提供治理视图（治理最新态仍由治理界面提供） | `metric_route.py:9-10` |
| L-P4-6 | GRAPH 路不直读业务实体子图（无发布版本 ⇒ 与引用可回溯冲突） | `graph_route.py:3-5` |
| L-P4-8 | 用户级安全等级无权威来源 ⇒ `maxSecurityLevel` 本批不消费 | `permission.py:25-28` |
| L-P4-9 | RAG 路**记录 token 用量日志但不落库计量**（Facade 是无会话入口，`TokenUsageService.recordUsage` 需要 sessionId / modelConfigId / cost）⇒ **本批不伪造计量数据** | `rag_route.py:26-31` |
| — | SQL 路的 `source_ref` 只回填 `object`；`datasourceId`/`queryId`/`sqlHash`/`paramsSummary`/`executedAt` **待真跑查询后回填** | `sql_route.py:115-116` |

---

## 相关条目

- [[nl2sql-engine]] — NL2SQL 的 SSOT；本条目的 SQL 路**刻意不走**它的闸门（坑 1），读前必看。
- [[document-pipeline]] — 检索链路的 SSOT；A5 的语料/门槛演进史、v2 切换验收、
  「基线口径 = 集合仅含语料」的完整实测数据都在那页。
- [[research_evidence_contract]] — 证据契约（研究域）；本条目的 `evidenceId` 内容确定、
  `source=RELEASE/LIVE` 语义与之同源。
- [[semantic-release]] — 语义发布（发布面）：Facade 的「按发布读」依赖它；
  `release_context.py` 的钉住授权规则以它为准。
- [[data-permission]] — 数据权限模型；`resolveKnowledgeScope` 的域/组织/业务对象推导依赖它。
- [[config-reference]] — 全部开关的索引（含 `ENABLE_KNOWLEDGE_FACADE` 等四个默认值）。
- [[architecture]] — 全局组件图与鉴权分层。
- [[research-workspace]] — 兄弟新条目：研究工作台的业务流与工程约束（孤儿任务 reaper 等）。
- [变更 SSOT：feat-knowledge-facade](../changes/feat-knowledge-facade/summary.md) —
  P4 知识 Facade D32–D37 的验收判据（G5-1..G5-5）与设计评审。
- [变更 SSOT：feat-wiki-knowledge](../changes/feat-wiki-knowledge/summary.md) —
  企业 Wiki 本体（M1–M8），Wiki Chat 的知识底座。
- [变更 SSOT：2026-12-03-batch3b-publish-and-retrieval-cutover](../changes/2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md) —
  发布与检索切换 v2：A5 的 purge→reseed 纪律与语料口径开关的落地记录。
