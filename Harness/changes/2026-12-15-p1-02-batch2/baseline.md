# P1-02 统一知识服务 —— 基线（baseline）

## 工作包信息

| 项 | 值 |
|---|---|
| 工作区 | `.worktrees/b2-p102/`（分支 `feat/p1-02-knowledge-service`） |
| 冻结基点 | `6bbbcb82`（= V1.2 批次 1 全部合入后的 main：#197–#207） |
| 任务书 | `docs/1211/QA_Harness_PhaseB_P009_V1.1/P1-02_统一知识服务_Harness_V1.1.md` |
| 设计依据 | `docs/1211/03_P1详细设计_V1.0.md` §P1-02 |
| 批次纪律 | `docs/1211/1214/QA_Batch2_5_Harness_V1.2/00_批次2_派单说明_V1.2.md` |
| 归档目录 | `Harness/changes/2026-12-15-p1-02-batch2/` |
| 专用测试库 | `qa_metadata_test_p102`（head `0213`） |
| 开关 | `ENABLE_KNOWLEDGE_FACADE`（**默认关**，本包**保持默认关**） |

⚠️ **与任务书评估点的差异**：任务书 §1 给的主线评估点是 `009a6c1d`
（PR #190 补充核查点 `5940180d`）；本包实际起点是批次 2 派单规定的冻结基点
`6bbbcb82` ⇒ **评估点上的既有实现未直接核对**，只核对冻结基点上的现状。

## 1. 现状：三条入口各自为政（只读定位实测）

只读定位命令（任务书 §1）与命中结果：

```bash
git grep -nEi 'KnowledgeFacade|resolveKnowledgeScope|searchProcurementDocuments|runRagRoute|buildDocumentContext' -- backend/app backend/scripts
```

### 1.1 既有**统一编排**（P4 知识 Facade）

| 位置 | 事实 |
|---|---|
| `app/services/knowledge/facade.py:131` `KnowledgeFacade.query` | 编排四路（GRAPH/METRIC/RAG/SQL），**scope 只推导一次**（`permission.resolveKnowledgeScope`）、**发布面只解一次**（`release_context.resolveKnowledgeRelease`） |
| `app/services/knowledge/facade.py:85` `_ROUTE_RUNNERS` | 四路同形协议 `RouteInput` → `RouteOutcome`（状态/证据/实体/警告/降级原因） |
| `app/services/knowledge/facade.py:93` `_dedupeEvidence` | 去重键 = **`(channel, kind, ref)`** ⇒ 跨路同一条知识**不合并**；同版本同片段在不同路各留一条 |
| `app/api/v1/knowledge_facade.py:46` | `POST /api/v1/semantic/knowledge/query`，受 `ENABLE_KNOWLEDGE_FACADE` 门禁（默认关 ⇒ 整组 404） |

### 1.2 既有**文档检索**（另一条平行链）

| 位置 | 事实 |
|---|---|
| `app/services/knowledge/document_search.py:149` `searchProcurementDocuments` | 普通文档检索：Milvus chunk 召回 → **先取后滤**（catalog 状态/类型/实体/生效期）→ 契约证据。**无预算、无扩召、无跨路融合** |
| `app/services/knowledge/document_search.py:75` `filterDocumentHits` | 已知限制（模块自述）：「Milvus 侧不支持按文档类型/实体过滤 ⇒ 先按 topK 取回后内存过滤，**过滤后条数可能少于 topK**」 |
| `app/services/knowledge/document_search.py:202` | 人工开关 `ai_context_enabled` 生效（运营关掉的文档不参与检索） |
| `app/services/knowledge/rag_service.py:144` `_filterHitsByPointer` | **P0-02 有效版本指针**过滤：命中批次必须 == `catalog.published_index_run_id`；指针 NULL ⇒ **丢弃**（fail-closed） |
| `app/services/knowledge/rag_service.py:112` `_filterHitsByCatalogVisibility` | 目录状态复核（`ACTIVE` + `ai_context_enabled`） |

### 1.3 **同一份检索的三个调用方**（口径漂移的实证）

| 调用方 | 位置 | 现状口径 |
|---|---|---|
| Chat 答案阶段 | `chat_document_context.py:109` | `topK=3` **写死**；无预算/扩召/融合 |
| Chat 计划阶段 | `chat_service.py:419` / `chat_stream_query.py:473` | 同上（`forSql=True`，独立开关） |
| Chat 计量复跑 | `chat_usage.py:335` | 同上（口径统计侧） |
| Agent 制度合规 | `agent_tools_procurement.py:464` | `topK=min(limit,10)` |
| Agent 制度检索 | `agent_tools_procurement.py:622` | `topK=min(limit,20)` |
| Agent 合同检索 | `agent_tools_procurement.py:662` | `documentTypes=[CONTRACT]`, `topK=min(limit,20)` |
| API 采购文档检索 | `api/v1/procurement_knowledge_documents.py:50` | `documentTypes/entityKeys/effectiveAt/topK≤20` |

⇒ **同一个检索函数，七个调用点，七套 topK 口径，无共享的取数预算**。
完整清单落 `entry-map.csv`（含每条的计划迁移方式与回退点）。

## 2. 三个待收敛的口径缺口（问题陈述）

1. **取数预算无单点事实**：预算封顶、扩召倍数、"结果是否不完整"这件事
   **没有任何地方记录** ⇒ 「先取后滤导致条数少于 topK」这一**已知限制**
   在既有实现里**只能靠人读代码发现**，调用方拿不到「本次结果不完整」的信号。
2. **合并排序不可解释**：既有去重键含 `channel` ⇒ 跨路同一条知识不合并、
   不排融合序 ⇒ 「为什么这条排第一」无法回答；且**各路分值尺度不同**
   （向量路 `1-distance`、词项路「命中词项权重和」、元数据路「命中强度」）
   ⇒ 直接加分数不可行。
3. **无金标**：仓内**没有**「可复跑的答案基准」能对本包做回归判定
   ⇒ 任何改动都只能靠"读代码觉得对"来验收。

## 3. 复用红线（**不另建一套召回**）

本包**只做编排层**（预算/融合/金标），**不新建召回实现**。既有资产一律复用：

| 既有实现 | 位置 | 本包怎么用 |
|---|---|---|
| **P0-01 资产键授权**（`v1:<type>:<database>:<owner>:<name>`） | `app/services/data_asset_key.py` + `data_permission_resolver.py` + `recall_datasource_filter.applyTableAclRecallFilter` | **不另建授权**：数据源层的表级授权仍走既有 `applyTableAclRecallFilter`（三主体并集 + 资产键 + 同 owner 不同 database 的坑都在那一层）。本包**只管知识召回的取数与排序**，不碰数据源授权判定 |
| **P0-02 有效版本指针**（只有 VERIFIED 批次可见） | `rag_service.py:144` `_filterHitsByPointer` + `catalog.published_index_run_id` | **复用既有过滤**（不重写）：本包在编排层**不重复实现**指针过滤，只保证「扩召不绕过既有过滤」⇒ 扩召后的候选**照常**过既有闸 |
| **batch3b v1/v2 检索切换**（v2 现役、语料口径 `--corpus-only`） | `config.py:88` `documentVectorCollection`；`rag_service._searchDocumentsV2` | **不切模式**：本包在既有模式之上编排；v1/v2 的差异由 `RagService` 自己处理 |
| **语义注册表向量路** | `rag_route.py:143` `runRagRoute` | **不复用为文档路**：语义向量路 ≠ 文档片段路（任务书 §1 明写）。二者只在**编排层**并列 |
| **既有四路协议** | `route_input.py` / `route_outcome.py` | **沿用同一形状**（状态/证据/实体/警告/降级原因）⇒ 编排层只有一个调用点 |
| **既有冲突检测** | `conflicts.py:34` `detectConflicts` | 融合**不吞冲突**（同 ref 内容不同 ⇒ 各自保留）⇒ 上层仍能检出冲突 |
| **既有密级闸** | `document_clearance.buildClearanceFilter` | 复用（不改） |

## 4. 与 P0-09 / P0-01 的关系

- **P0-01（统一数据权限）**：本包**不触碰**表级授权判定；只保证「扩召 / 融合
  不扩大权限」（权限过滤在既有闸之后执行，扩召只是多取候选）。
- **P0-09（权限收紧）**：本包**不新增**主体解析口径；主体一律从服务端取
  （`CurrentUser`），与既有口径一致。
- **权限敏感能力最终放行需 P0-09 联合验收通过**（任务书 §1 联调前置）——
  本包**只做到本地可复跑**，联合验收由主控统一安排。

## 5. 环境事实（实测）

| 项 | 值 |
|---|---|
| PostgreSQL | `localhost:5433`（`qa_metadata_test_p102`，head `0213`） |
| Neo4j | `bolt://localhost:7688`（**7687 是生产端口**） |
| Milvus | `localhost:19530`（本机**没有** `flock` ⇒ 共享状态用例**留给 CI**） |
| Python | `backend/.venv/bin/python -m pytest`（**不用** `uv run`） |

⚠️ **共享库陷阱（实测）**：`qa_metadata_test`（共享）已被并行 P1-07 包迁到 `0214`，
而本工作区代码只到 `0213` ⇒ `alembic upgrade head` 报
`Can't locate revision identified by '0214'` ⇒ 用例在**收集期**就全 ERROR
（不是用例红，是环境错）。⇒ 本包**只用** `qa_metadata_test_p102`。
