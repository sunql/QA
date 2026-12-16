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

## 代码审查整改（2026-12-16 review：2 HIGH / 5 MEDIUM / 3 LOW + 2 登记项）

> 结论：WARNING「可合入但 2 个 HIGH 必改」⇒ 已按清单整改完毕（**代码提交在前、档案在后**）。

| 编号 | review 意见 | 修法 | 证据（用例 / 文件） |
|---|---|---|---|
| **HIGH-1** | 白名单取的属性在真实 `CurrentUser` 上**不存在** ⇒「灰度到人」是假的 | `_userKeys` 的属性元组加 **`userId`**（真实身份的用户名在 `userId`，JWT 路径 `userId=user.username`） | `entry_adapter.py:_USER_KEY_ATTRS`；用例 `test_whitelistMatchesRealCurrentUser` / `test_whitelistExcludesOtherUsers` / `test_whitelistIsCaseInsensitive`（**用真实 `CurrentUser`**，不用 `SimpleNamespace`） |
| **HIGH-2** | 统一路径多了一道**域可见性闸** ⇒ 普通用户整体返空 | **域闸只作用于本体路**：文档路按既有**文档级密级闸**放行（与旧路径同口径）；域不可见时本体路 route 级 `DENIED`，整体记 `DEGRADED`（`domainVisible=False`）；**纯域级查询**（只有本体路）才整轮 `DENIED` | `unified_retrieval.py:retrieve/_runRoutes`；用例 `test_domainWithoutPrimaryOrgDoesNotReturnEmpty`（真实 PG，`primary_org_id IS NULL`）+ `test_documentRouteIsNotBlockedByDomainGate`；批次 2 的 `test_invisibleDomainIsDenied` **按新语义重写**（`test_invisibleDomainDoesNotBlockDocumentRoute` + `test_ontologyRouteIsDeniedWhenDomainInvisible` + `test_domainOnlyQueryIsDeniedWhenDomainInvisible`） |
| **M1** | 本体路不接请求侧收窄 ⇒ 开本体路时合同类型限制失效 | 入口按**请求是否带文档侧收窄**选路：带 `documentTypes`/`entityKeys`/`effectiveAt` ⇒ **只走文档路**（`entry_adapter._routesFor`） | 用例 `test_ontologyRouteIsExcludedWhenDocumentNarrowing` / `test_ontologyRouteStaysOffByDefault` |
| **M2** | 冲突（C06）在适配层被丢弃 | `EntryRetrieval` 增 `conflicts`；**注入块**与 **ToolResult.data** 都透出「请人工核对，系统不代选」 | 用例 `test_conflictsAreCarriedByAdapter` / `test_chatContextSurfacesConflicts` / `test_agentToolSurfacesConflicts` |
| **M3** | 编排异常回落旧路径 = **fail-open**（跳过域级授权） | 权限口径解析失败 ⇒ 抛 `KnowledgeScopeError` ⇒ 适配层 **fail-closed**（空 + `DEGRADED`），**不回落旧口径**；其他异常才回落 | `app/domain/exceptions.py:KnowledgeScopeError`；`unified_retrieval._resolveScope`；`entry_adapter._failClosed`；用例 `test_scopeFailureIsFailClosed`（断言旧路径**不被调用**） |
| **M4** | 真实检索是**同步阻塞** ⇒ `wait_for` 中断不了，超时用例用协作式 sleep ⇒ 假绿信心 | 保留软超时，但**明确标注边界**（`_fetchPage` docstring：只对**会 await** 的路有效）+ 补**阻塞替身**用例锁住真实行为 | 用例 `test_blockingRouteIsNotInterruptedBySoftTimeout`（`time.sleep` ⇒ 断言「没被中断」） |
| **M5** | `route-diff.csv` 的 X02 **agent 行**未在 verification 列出 ⇒ 呈现漏行 | verification §3 补该行并注明同 L-A01-3/R2；另加**锁行用例** | 用例 `test_agentEntryHasNoObjectNarrowing`（断言 agent 行 = `DOC-1`） |
| **L1** | 4 个函数 > 50 行 | 拆出 `_legacyFallback` / `_failClosed` / `_runRoutes` / `_expandLoop` / `_fetchPage` / `_statusFromRoutes` / `_incompleteReasons` / `_assemble` / `_rowsFor` + `_recallRow` | 复检：改动文件内**所有函数 ≤ 50 行代码**（脚本化 AST 复检） |
| **L2** | 「实际检索结果只进了日志」与文档措辞不符 | 措辞改成「**复用同一份结果并落日志**（命中条数 / 状态 / 是否不完整），**不重复检索**」 | `chat_usage.py` / `chat_document_context.py` docstring + 本档案 |
| **L3** | 默认预算下分批扩召**永不发生**（`hasHeadroom` 死代码） | 缺省预算 = `planned × MAX_EXPANSION_ROUNDS`（受 `MAX_FETCH_K` 封顶）⇒ 第二轮可达 | `budget.py:planExpansion`；批次 2 的 `test_budgetPlanDefaultBudget` **按新口径更新**；用例 `test_defaultBudgetAllowsSecondExpansionRound` |

### 登记项（review 要求登记，**本包未实现**）

| 编号 | 事项 | 状态 | 责任方 | 说明 |
|---|---|---|---|---|
| **C07 / V13-02** | 中途撤权：同一主体经三个入口、中途撤权后**候选 / 模型输入 / 最终响应均无受限文本** | **未实现、未取证** | D05（跨进程撤权）+ D07（联合验收） | 本包的统一编排**没有**撤权感知（撤权窗口内仍可能交付旧字节）⇒ 属 D05 屏障范围 |
| **V13-01** | 只命中第 4 条时扩召可达，**真实 Recall@10 ≥ 90%** | **未取证**（替身召回） | B01（有效版本语料）→ A05 | `recall.jsonl` 的 `retrievalMode=stub` ⇒ **不能**判「可验收」；真实数字等 B01 语料 |

### 验收矩阵对应关系（本轮结论）

| 编号 | 本轮状态 | 证据 / 缺口 |
|---|---|---|
| C01 | ✅ 已修 | 旧路径取不到第 4 条 / 统一路径取得到（真实 PG + 替身召回） |
| C02 | ✅ 已有证据 | 过期/旧版目录行**两条路径都进不来**（既有闸未动） |
| C03 | ⚠️ **部分** | chat/api 侧对象收窄生效；**Agent 路径无对象收窄入参** ⇒ 跨组织不可分辨（L-A01-3 / R2，D01/D02） |
| C04 | ✅ 已补 | 超时/零命中/降级**可区分**（`TIMEOUT` vs `EMPTY`） |
| C05 | ✅ 已补 | 同版本同片段跨路**合并**（通道集合保留）；**版本不同 ⇒ 各自保留** |
| C06 | ✅ 已补 | 冲突**透出**到适配层 / 注入块 / ToolResult（「请人工核对」，不代选） |
| C07 | ❌ **未实现、未取证** | 中途撤权 ⇒ 归 D05 / D07 |
| X01 | ✅ 已补 | 扩召**无进展停止**并标明不完整（默认预算下第二轮扩召**可达**） |
| X02 | ⚠️ **部分** | chat/api 空授权 ⇒ 空（不回落）；**Agent 路径无对象收窄** ⇒ 同 C03 |
| **X03** | ✅ 已补（review M3 连带） | **权限服务（scope）失败 ⇒ fail-closed**（空 + 降级）⇒ 受限片段**不送模型**、也不回落旧口径；用例 `test_scopeFailureIsFailClosed` 断言旧路径**不被调用** |
| V13-01 | ❌ **未取证** | 替身召回 ⇒ 不能判「可验收」 |
| V13-02 | ❌ **未实现、未取证** | 同 C07 |

## 未完成 / 登记项（**移交**）

| 编号 | 事项 | 状态 | 责任方 | 复跑条件 |
|---|---|---|---|---|
| R1 | **真实向量**侧的三入口召回对照（真实 Milvus 语料） | 未执行（替身召回） | B01（有效版本语料）→ A05 | B01 发布有效版本语料后，用同一 `--cases` 文件跑 `scripts/v13_a01_route_diff`（把 `retrievalMode` 改成 `vector`） |
| R2 | **文档层的组织维度**（跨组织不可见） | 外部待验 | D01 / D02 | 需「对象键 → 组织」的权威映射；现 `KnowledgeScope` 只约束类型 |
| R3 | 本体路（语义发布面）参与统一编排 | 外部待验 | A05 / D04 | `UNIFIED_RETRIEVAL_ONTOLOGY=1` 后需重跑对照 |
| R4 | 全量后端回归 + 前端回归 | 未跑（本地不作验收依据） | CI | CI 分片裁决 |
| R5 | 生产放行 | **未做** | 发布负责人 | 需 G1/G2 通过 + 发布授权；本包只交接口与待办 |
