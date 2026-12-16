# A01 · P1-02 统一知识检索接入 —— 任务台账（tasks）

> 分支 `feat/v13-a01-p1-02`（基点 `3271b723`）· 工作区 `.worktrees/v13-a01/`
> 归档目录 `Harness/changes/2026-12-16-v13-a01-p1-02/` · 专用库 `qa_metadata_test_v13a01`

## 逐项登记（任务书 §3）

| 编号 | 事项 | 处置 | 结论 / 证据 |
|---|---|---|---|
| **A01.01** | 读批次 2 `entry-map.csv` 核真实调用；给「只命中第 4 条」「旧版高分命中」「空授权」各写一个**入口级失败用例** | **需修改 + 仅补测** | ① 核实：批次 2 的 `entry-map.csv` 行号与口径**逐条属实**（唯一澄清：`chat_usage.py:335` 那一处**就是**答案阶段注入点，不是「为统计再查一次」）；② 三个入口级用例**全部新增**（`test_v13_a01_entry_cases.py`）：「只命中第 4 条」旧路径**取不到**（复现缺陷）、统一路径**取得到**；「旧版/过期」两条路径都**取不到**；「空授权」两条路径都**为空**（不回落成全给） |
| **A01.02** | `chat_document_context.py` 适配 `UnifiedRequest`：分别传答案与 forSql 开关、身份、时间、对象键、文档类型、预算；保留关闭行为；旁路不改变旧响应；`chat_usage.py` 使用实际证据，禁止为统计再查一次 | **需修改** | 新增 `buildDocumentContextResult`（注入块 **+ 实际检索结果**）与 `UnifiedRequest.forSql`（阶段标记**不被收窄丢掉**）；旧函数 `buildDocumentContext` 保留为薄包装（签名/返回逐字不变）；`chat_usage._generateAnswer` 改用实际检索结果（**一次检索**，日志复用同一份结果）；旁路关时旧路径的**调用形态逐字不变**（只传调用方本来就传的参数） |
| **A01.03** | 替换 `agent_tools_procurement.py` 中合规、制度、合同三路的直接调用；保留合同类型限制与各自上限；缺主体不得搜索；`procurement_knowledge_documents.py` 保留原 404 开关和参数约束 | **需修改** | 三路改走 `retrieveEntryEvidence`；交付上限仍 10 / 20 / 20（常量 `POLICY_COMPLIANCE_TOP_K_CAP` / `POLICY_SEARCH_TOP_K_CAP` / `CONTRACT_SEARCH_TOP_K_CAP`）；合同类型限制**仍然下推**（用例 `test_contractToolKeepsTypeRestrictionUnderUnifiedPath`）；缺主体仍**不检索**（既有 fail-closed 用例全绿）；API 的 404 门禁（`main.py` 按 `ENABLE_KNOWLEDGE_FACADE` 注册）与请求模型约束（`topK≤20` 等）**未动** |
| **A01.04** | 区分超时、零命中、预算耗尽与拒绝；重复候选无进展时停止；文档片段与本体语义结果各自保留版本与来源；多路命中同证据合并 | **需修改** | ① 新增 `TIMEOUT` 状态（**超时 ≠ 零命中**）与 `EntryRetrieval.outcome`（四类可区分，受限与无命中的**对外话术仍相同**）；② 扩召**无进展停止**并标记不完整（X01）；③ 融合稳定键纳入 `release_id` / `release_version` ⇒ **不同版本不互相覆盖**；同版本同片段跨路**合并**（保留来源通道集合）；冲突经 `detectConflicts` **透出**（不代选） |
| **A01.05** | 以相同用户、版本和时点对照三入口，记录扩召前后排名、延迟与真实命中；入口级旁路或白名单；禁止全局打开 | **需修改（工具）+ 部分外部待验（真实向量）** | 新增 `scripts/v13_a01_route_diff.py` + `app/tests/fixtures/v13_a01_entry_cases.json`：同身份 / 同时点 / 同语料跑 5 用例 × 3 入口 × 2 路径 = **30 行对照**（`route-diff.csv` / `recall.jsonl`）；旁路为**入口级开关 + 用户白名单**，`ENABLE_KNOWLEDGE_FACADE` **未打开**（仍默认关）；⚠️ **向量召回为替身**（`retrievalMode=stub`）⇒ 真实向量侧结论**外部待验**（等 B01 有效版本语料） |

## 复用 / 修改 / 新增一览

| 类别 | 文件 |
|---|---|
| **新增** | `backend/app/services/knowledge/entry_adapter.py`（入口级旁路层）<br>`backend/scripts/v13_a01_route_diff.py`（三入口对照测量）<br>`backend/app/tests/fixtures/v13_a01_entry_cases.json`（对照语料）<br>`backend/app/tests/unit/test_v13_a01_entry_adapter.py`（13 条）<br>`backend/app/tests/unit/test_v13_a01_entry_cases.py`（9 条）<br>`backend/app/tests/unit/test_v13_a01_route_diff.py`（5 条） |
| **修改** | `backend/app/services/knowledge/unified_retrieval.py`（TIMEOUT / 扩召无进展 / 冲突 / forSql / 注入点）<br>`backend/app/services/knowledge/budget.py`（预算 = 扩召窗口上限）<br>`backend/app/services/knowledge/fusion.py`（稳定键纳入发布号/版本）<br>`backend/app/services/chat_document_context.py`（适配层 + 实际检索结果）<br>`backend/app/services/chat_usage.py`（复用实际检索结果）<br>`backend/app/services/agent_tools_procurement.py`（三路改走统一编排）<br>`backend/app/api/v1/procurement_knowledge_documents.py`（改走统一编排） |
| **未动（有意）** | `backend/app/services/chat_service.py`、`backend/app/services/chat_stream_query.py`（**A02 独占**）<br>`backend/app/services/knowledge/facade.py`、`rag_route.py`（本体路，本轮不接线）<br>`backend/app/main.py`（404 门禁原样）<br>`backend/app/services/knowledge/document_search.py`（旧检索逐字不变） |

## 未完成 / 登记项（**移交**）

| 编号 | 事项 | 状态 | 责任方 | 复跑条件 |
|---|---|---|---|---|
| R1 | **真实向量**侧的三入口召回对照（真实 Milvus 语料） | 未执行（替身召回） | B01（有效版本语料）→ A05 | B01 发布有效版本语料后，用同一 `--cases` 文件跑 `scripts/v13_a01_route_diff`（把 `retrievalMode` 改成 `vector`） |
| R2 | **文档层的组织维度**（跨组织不可见） | 外部待验 | D01 / D02 | 需「对象键 → 组织」的权威映射；现 `KnowledgeScope` 只约束类型 |
| R3 | 本体路（语义发布面）参与统一编排 | 外部待验 | A05 / D04 | `UNIFIED_RETRIEVAL_ONTOLOGY=1` 后需重跑对照 |
| R4 | 全量后端回归 + 前端回归 | 未跑（本地不作验收依据） | CI | CI 分片裁决 |
| R5 | 生产放行 | **未做** | 发布负责人 | 需 G1/G2 通过 + 发布授权；本包只交接口与待办 |
