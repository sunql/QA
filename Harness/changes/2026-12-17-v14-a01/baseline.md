# A01 · V1.4 统一检索与业务域隔离 —— 基线

- **日期**：2026-12-18
- **作者**：Claude（phase3-reconciler 会话）
- **基线 commit**：`926c6a24`（`origin/main`，含 #224 A01 V1.3 与 D01 角色快照）
- **代码 commit**：`bce8d644`（本包改动）
- **分支**：`feat/v14-a01`（worktree `.worktrees/v14-a01`）
- **状态**：**in-review**（代码已提交；**未合并 main**、**未 push**、**未开 PR**）

## 1. 基线里已经有的（复用，不重做）

| 资产 | 位置 | 本包怎么用 |
|---|---|---|
| **#224 A01 V1.3 三入口适配** | `backend/app/services/knowledge/entry_adapter.py` | **直接复用**：`EntryRetrieval` / `retrieveEntryEvidence` / 六类状态口径 / DENIED 不外抛 / 权限口径不可解析 ⇒ fail-closed |
| **统一编排层** | `backend/app/services/knowledge/unified_retrieval.py` | 复用：一次 scope + 预算 + 分批扩召 + 融合排序 + 冲突透出 |
| **取数预算** | `backend/app/services/knowledge/budget.py` | 复用：`planExpansion`（fetchK = topK×5，预算 = 扩召可达的最大窗口） |
| **融合排序** | `backend/app/services/knowledge/fusion.py` | 复用：`stableKey`（含 release_id / release_version）⇒ 不同版本不互相覆盖 |
| **D01 角色快照** | `Harness/changes/2026-12-17-v14-d01/role-snapshot.{json,csv,md}` | **夹具输入**：两数据源 × 三档位 × 授权来源 |
| **D01 夹具支撑** | `backend/app/tests/_v14_d01_support.py` | **直接复用** `seedSnapshotWorld` / `resolveScope`（不重建一套世界） |
| **A02 执行上下文契约** | `backend/app/services/retrieval_execution_port.py` | **只实现它的协议**（不改它的文件）⇒ 本包新增 `entry_retrieval_port.py` |
| **A03 locator 契约** | `normalized-0-1-top-left` | 本包**不涉及**引用定位（引用与展示归 A03） |

## 2. 基线里**没有**的（本包补上）

| 缺口 | 证据 | 本包处置 |
|---|---|---|
| 三个业务入口**只取 `evidence`** ⇒ 「查不动」与「查不到」对外不可区分 | `chat_document_context.py`（旧）/ `agent_tools_procurement.py:490`（旧）/ `procurement_knowledge_documents.py:73`（旧） | **需修改**（最小修改，§3 A01.03） |
| A02 的 `RetrievalPort` 协议在生产代码里**无任何实现** | `grep -rn "RetrievalPort\|TwoPhaseRetrievalCoordinator" app/` 只命中协议本身与 `app/tests/unit/test_v13_a02_execution_context.py` | **需修改**（新增 A01 侧实现，不动 A02 文件） |
| 「四返回」契约没有落到 A01↔A02 的可消费形态 | 无 | **需修改**（`entry_retrieval_port.py`） |
| 角色边界（W1 优先项）没有跨层取证 | 无 | **仅补测** + 取证脚本 |

## 3. 基线里**已确证存在**的缺口（本包只取证，不越界改）

| 缺口 | 归属 | 处置 |
|---|---|---|
| **文档表没有组织 / 数据源维度**（`document_catalog` 无 org / datasource 列；`document_entity_relation.entity_key` 只到本体 / 业务对象语义键） | **D02 / D03 / C02** | 登记 + 固化现状用例（`test_v14_a01_role_boundary.py`） |
| **文档密级闸只按密级放行**（`document_clearance.buildClearanceFilter` 只看 roles / l3_acl / restricted_access，**不读 `user.departments`**） | 同上 | 同上 |
| 召回候选层把资产键的 `database` 段丢弃（`recall_datasource_filter.filterClassesByAssetKeys`） | D01（既有设计） | 登记 + 固化现状用例；边界在执行层（整串比较） |

## 4. 隔离纪律（本次实测遵守）

| 项 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v14a01` @ `localhost:5434`（**专属可销毁**；`alembic upgrade head` → 0218） |
| 禁连 | `qa_metadata` / `qa_metadata_test` / 其它线的 `qa_metadata_test_v14*` —— **本轮未连** |
| Neo4j | `bolt://localhost:7688`（独立实例） |
| Milvus | 共享实例，库名隔离 `qa_v14a01`；**本包不写向量**（召回为替身） |
| pytest | 串行（`/tmp/qa_pytest_lock.py` fcntl 排他锁）⇒ `backend/run_a01_tests.sh` |
| 业务源 | **未连**（采购样例只读；Oracle 本机无实例） |
| 生产 | **未部署**、**未外发**、**未代签** |
| 迁移 | **零迁移**（本包不改 schema）⇒ 不占迁移号 |

## 5. 本包改动的文件（代码 commit `bce8d644`）

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/services/knowledge/entry_adapter.py` | 改 | 新增对外状态词表 `publicStatusOf`（DENIED ≡ EMPTY） |
| `backend/app/services/knowledge/entry_retrieval_port.py` | **新增** | A01↔A02 四返回契约桥（实现 A02 的 `RetrievalPort`） |
| `backend/app/services/chat_document_context.py` | 改 | 注入块标「可能不完整」 |
| `backend/app/services/agent_tools_procurement.py` | 改 | 工具输出带 `retrievalStatus` / `retrievalIncomplete` |
| `backend/app/api/v1/procurement_knowledge_documents.py` | 改 | 响应头带检索状态（**体不变**） |
| `backend/app/tests/_v14_a01_support.py` | **新增** | 角色边界夹具（复用 D01 世界 + 同名文档歧义） |
| `backend/app/tests/unit/test_v14_a01_entry_consumption.py` | **新增** | 入口消费度审计（12 例，含源码级守卫） |
| `backend/app/tests/unit/test_v14_a01_role_boundary.py` | **新增** | 角色边界（9 例，真实 PG） |
| `backend/app/tests/fixtures/v14_a01_entry_cases.json` | **新增** | 9 个对照用例（V1.3 五例 + V1.4 四例） |
| `backend/scripts/v14_a01_route_diff.py` | **新增** | 三入口对照测量 + 消费度取证 + D07 样本产出 |
| `backend/run_a01_tests.sh` | **新增** | 本地跑测入口（隔离环境变量 + 互斥锁） |
