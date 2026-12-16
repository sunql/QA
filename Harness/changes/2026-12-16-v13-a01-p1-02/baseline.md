# A01 · P1-02 统一知识检索接入 —— 基线（baseline）

- **日期**：2026-12-16
- **作者**：Claude（phase3-reconciler 会话）
- **工作包**：A01 · P1-02（V1.3 统一问答与融合评测线）
- **任务书**：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/A_统一问答与融合评测/A01_P1-02_统一知识检索接入_Harness_V1.3.md`
- **总控派单**：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md`
- **工作区**：`.worktrees/v13-a01/`（分支 `feat/v13-a01-p1-02`）
- **基点**：`12699c55`（origin/main；含 PR #215–#220 与 **#221**）
- **⚠️ rebase**：开工时 origin/main = `3271b723`；收尾时 origin/main 已前进 1 个提交（`12699c55`，PR #221）⇒ 本分支已 `git rebase origin/main`（**零冲突**：与 #221 的改动文件完全不重叠）
- **本次提交**：`375798ee`（代码先提交，档案后写）
- **前序变更**：[2026-12-15-p1-02-batch2](../2026-12-15-p1-02-batch2/summary.md)（统一编排层，**只交付编排层没接线**）

## 1. 环境事实（实测）

| 项 | 值 | 备注 |
|---|---|---|
| PostgreSQL | `localhost:5433` / `qa_metadata_test_v13a01` | **专用可销毁库**；未连 `qa_metadata` / `qa_metadata_test` / `qa_metadata_test_v13d01` |
| Neo4j | `bolt://localhost:7688`（`TEST_NEO4J_URI`） | 7687 生产实例**未触碰** |
| Milvus | 本机 `qa-milvus`（**共享**） | 本轮**未写**任何集合（向量召回为替身） |
| 业务源 | 本地 THBI Oracle | **只读**；本轮未连 |
| Python | `backend/.venv/bin/python`（`uv sync --frozen --extra dev`） | 禁止用 `uv run`（registry 元数据慢） |
| 生产 | **未部署**、未外发业务内容、未代签验收 | 符合任务书 §1 |

## 2. 批次 2 留下的现状（**核真实调用**，A01.01 的前置）

批次 2 交付了统一编排层 `services/knowledge/unified_retrieval.py`（`UnifiedRetrievalService.retrieve`），
但**仓内没有任何调用方**（`git grep UnifiedRetrievalService` 只命中定义与单测）⇒
批次 2 `tasks.md` 的登记项 **U1「三条入口的接线迁移」未做**。

核实命令（任务书 §2）：

```bash
git grep -nE 'UnifiedRetrievalService|buildDocumentContext|searchProcurementDocuments|ENABLE_KNOWLEDGE_FACADE' \
  -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P1-02|P102'
```

核实结论（**与批次 2 `entry-map.csv` 的差异已订正**）：

| 入口 | 批次 2 记录的基线 | **本轮核实**（基点 `12699c55`） | 差异 |
|---|---|---|---|
| Chat 答案阶段 | `chat_document_context.py:86/109` | 同（`buildDocumentContext` / 检索调用） | 一致 |
| Chat 计划阶段 | `chat_service.py:417` / `chat_stream_query.py:471` | 同 | 一致 |
| Chat 计量侧 | `chat_usage.py:327/335` | 同（`_generateAnswer` 里的**答案阶段注入**，不是「为统计再查一次」） | 措辞澄清：那一处**就是**注入点，本轮改为复用其结果 |
| Agent 制度合规 | `agent_tools_procurement.py:464` | 同（`topK=min(limit,10)`） | 一致 |
| Agent 制度检索 | `agent_tools_procurement.py:622` | 同（`min(limit,20)`） | 一致 |
| Agent 合同检索 | `agent_tools_procurement.py:662` | 同（`documentTypes=[CONTRACT]`, `min(limit,20)`） | 一致 |
| API 采购文档检索 | `procurement_knowledge_documents.py:50` | 同（`topK≤20`） | 一致 |
| 知识 Facade 两行 | `facade.py:85/131` | 同（**本轮未接线**） | 一致 |

⇒ **七个调用点，七套 topK 口径，无共享取数预算**（批次 2 的判断成立）。

## 3. 本轮开工前的三个真实缺口（问题陈述）

1. **入口未接统一编排**：统一编排层无调用方 ⇒ 扩召 / 融合 / 状态口径**只存在于代码里**，
   用户侧拿不到。
2. **C01「第 4 条才相关」在旧路径不可达**：Chat 答案阶段 `topK=3` **写死**，
   而文档检索是**先取后滤**（`document_search.filterDocumentHits` 模块自述的已知限制）
   ⇒ 与目标对象相关的第 4 条**根本没进窗口**（本轮用真实 PG + 替身召回复现，见 `verification.md` §3.1）。
3. **状态口径缺失**：超时 / 零命中 / 预算耗尽 / 拒绝**四者混同**
   （调用方只能看到「有没有证据」）⇒ 「查不动」被读成「查不到」。

## 4. 复用红线（本包**没有**新建召回）

| 既有实现 | 位置 | 本包怎么用 |
|---|---|---|
| `UnifiedRetrievalService.retrieve` | `services/knowledge/unified_retrieval.py` | 直接复用（只扩状态与扩召口径） |
| `budget.planExpansion` | `services/knowledge/budget.py` | 复用（预算语义扩为「扩召窗口上限」） |
| `fusion.fuseEvidence` / `stableKey` | `services/knowledge/fusion.py` | 复用（稳定键纳入发布号/版本） |
| `permission.resolveKnowledgeScope` | `services/knowledge/permission.py` | 复用（**一次查询一次口径**，未重写） |
| `document_search.searchProcurementDocuments` | `services/knowledge/document_search.py` | 复用（旧路径逐字不变；统一路径经注入点调用） |
| P0-02 有效版本指针 / 目录状态闸 | `rag_service._filterHitsByPointer` 等 | **未改**（扩召后照常过闸） |
| 密级闸 `buildClearanceFilter` | `services/document_clearance.py` | **未改** |
| 冲突检测 `conflicts.detectConflicts` | `services/knowledge/conflicts.py` | 复用（统一结果**透出**冲突，不代选） |
| 金标判定 `goldset.evaluateGold` | `services/knowledge/goldset.py` | 复用（A01.05 召回判定） |

## 4.1 代码审查轮（2026-12-16）

- 审查结论：**WARNING（可合入，但 2 个 HIGH 必改）**；
- HIGH-1：白名单属性在真实 `CurrentUser` 上不存在（「灰度到人」是假的）；
- HIGH-2：统一路径多了一道**域可见性闸** ⇒ 普通用户整体返空（见 L-A01-6）；
- 整改明细见 `tasks.md`「代码审查整改」小节。

## 5. 已知限制（**登记**，不粉饰）

| 编号 | 限制 | 影响 | 归属 |
|---|---|---|---|
| L-A01-1 | 文档路**先取后滤**：多轮扩召只在「窗口被填满」时触发（取不满说明召回侧已取尽或被滤空，仓内无法区分） | 过滤掉很多时，扩召不会继续加深 | 既有形态（B01/批 3b 侧可评估下推过滤） |
| L-A01-2 | 超时是**软超时**：Milvus 调用是同步阻塞的 ⇒ 只能在调用返回后观察到超时 | 超时口径是「这一路慢到不该再等」，不是精确掐点 | 既有形态 |
| L-A01-3 | **文档层没有组织维度**：`document_catalog` 无 org 列，`KnowledgeScope` 只约束对象**类型**不约束**键** ⇒ 同一类型下别的组织的文档在**对象未点名时**不可分辨（C03 的 Agent 路径实测可见 B 组织文档，见 `route-diff.csv` 的 `C03-CROSS-ORG,agent`） | 跨组织隔离在**文档层**不成立 | **外部待验**：D01（资产授权）/ D02（业务对象目录授权） |
| L-A01-4 | 本体路（语义发布面）默认**不参与**统一编排 | 文档片段与本体语义结果的合并只在 `UNIFIED_RETRIEVAL_ONTOLOGY=1` 时成立 | 本体路带发布版本口径 ⇒ 语义级变更 ⇒ 需显式灰度 |
| L-A01-6 | **域可见性 ≠ 文档授权**（review HIGH-2 的发现）：文档层**没有域级闸**，域级闸来自 `KnowledgeScope`（域主组织 ⇒ 域可见）。统一编排早期版本把域闸一刀切加在**文档路**上 ⇒ 非域主组织成员**整体返空**（旧路径不会）⇒ 已整改为「**域闸只作用于本体路**」，域不可见的事实由 `domainVisible=False` + `DEGRADED` 透出 | 域级查询（本体路）在域不可见时被拒（整轮 `DENIED`） | 本轮已修 |
| L-A01-5 | 统一编排层会**再推导一次** scope（`resolveKnowledgeScope`）：本体路内部（Facade）还会自己解一次 | 口径同源但**推导次数** > 1 | 批次 2 既有形态；本轮未改（改 Facade 属 D 线） |
