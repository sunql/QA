# A01 · V1.4 → D10 同步（V21 / V30 / V32 的实际行为、源码定位与回归结果）

- **日期**：2026-12-18
- **D10 的职责**：V1.4 总控 FIX-07（V27–V38）→ **D10** 维护差异清单
- **本包同步范围**：A01 负责的 **V21**（FIX-05 → A01）；**V30 / V32** 见 §2

## 1. V21 —— 采购知识：统一编排的 fail-closed 与 `matchScore` 中文名缺口

| 半边 | 状态 | 实际行为 | 源码定位 |
|---|---|---|---|
| ① `KnowledgeScopeError` **fail-closed** | ✅ **已确认为正确**（不改） | 权限口径不可解析 ⇒ `entry_adapter._failClosed`：**空 + 降级**，**不回落旧路径**（回落 = 跳过域级授权 = fail-open）。编排层把任何解析异常统一转成 `KnowledgeScopeError` ⇒ **不可能**静默放行 | `backend/app/services/knowledge/entry_adapter.py:300-304`（`except KnowledgeScopeError` → `_failClosed`）、`:323-332`（`_failClosed`）；`backend/app/services/knowledge/unified_retrieval.py:536-550`（`_resolveScope` → `raise KnowledgeScopeError`） |
| ①' 其它异常**回落旧路径** | ✅ **已确认为设计**（不改） | 编排层异常（非权限类）⇒ 回落旧检索 + 记 `degradedReason` ⇒ **增强项不许把问答打挂**（既有行为优先）。⚠️ 回落的是**旧口径**（与统一路径**同闸**：密级 / 目录状态 / P0-02 指针）⇒ 不扩大权限 | `backend/app/services/knowledge/entry_adapter.py:305-319`、`:335-365` |
| ② `matchScore` **只看 enterprise_key ⇒ 中文名命中恒 0.6** | 🔧 **本包已整改**（commit `0a683231`） | 整改前：打分只看 `enterprise_key` / `enterprise_code`，而 `searchMappings` 的兜底条件**含 `name` 的中缀匹配** ⇒ 靠中文名命中的行全落进「其余」桶 ⇒ **恒 0.6** ⇒ 中文名命中之间**全部同分** ⇒ 排序退化为 `enterprise_key` 升序（与相关度无关）⇒ **中文名检索排不出差别**。整改后：`name` 补**全等 0.85 / 前缀 0.75** 两档；**编码侧口径逐字不变**（1.0 / 0.9 / 0.8 / 0.6） | 整改：`backend/app/services/knowledge/entity_search.py:32-72`（`_rowScore`）；命中条件：`backend/app/services/entity_mapping_service.py:200-230`（`searchMappings`）；组内取最大：`backend/app/services/knowledge/entity_search.py:75`（`max(...)`） |

### 1.1 V21 ② 的回归结果

| 命令 | 结果 | 退出码 |
|---|---|---|
| `./run_a01_tests.sh -q app/tests/unit/test_v14_a01_entity_score.py app/tests/unit/test_knowledge_entity_search.py app/tests/unit/test_entity_mapping_service.py` | **41 passed**（新增 6 + 既有 35） | **0** |

新增用例（`backend/app/tests/unit/test_v14_a01_entity_score.py`）：

| 用例 | 断言 |
|---|---|
| `test_codeSideScoresAreUnchanged` | 编码侧 1.0 / 0.9 / 0.8 / 0.6 **逐字不变**（回归守卫） |
| `test_chineseNameExactScoresAboveInfix` | 中文名**全等** = 0.85（整改前恒 0.6） |
| `test_chineseNamePrefixScoresAboveInfix` | 中文名**前缀** = 0.75 |
| `test_chineseNameMatchesAreOrderedByRelevance` | **整改的核心效果**：中文名命中**按相关度排序**（不再靠 key 兜底） |
| `test_sameNameAmbiguityStillTied` | **固化现状**：同名 ⇒ **同分** ⇒ 靠 `enterprise_key` 兜底（跨包缺口，见 `role-boundary.md` §4 的 R-A01-02） |
| `test_nameScoringDoesNotMutateInput` | 打分不改入参（不可变原则） |

⚠️ **接口契约影响**：`GET /api/v1/procurement/knowledge/entities/search` 的
`matchScore` 字段（`float`，0..1）**取值域未变**，但**中文名命中的取值会变**
（0.6 → 0.75 / 0.85）⇒ 若前端按 `matchScore` 做过阈值判断（`>= 0.8` 之类）
需复核。本包**未查前端**（任务书禁止扩大范围）⇒ **登记给 A06 / A03 复核**。

## 2. V30 / V32 —— 本包**未触碰**（不适用 + 理由）

| 编号 | 声明（V1.4 首日台账） | 与 A01 的关系 | 本包结论 |
|---|---|---|---|
| **V30** | `model-router.md` 「降级记 zero-token」「只覆盖 NL2SQL + 回答两步」与现实现不符 | **模型路由**（`model_router_service`）**不属于** A01 的「统一检索 / 业务域隔离」范围 | **不适用**：本包**零改动** `model_router_service` / 模型路由路径 ⇒ A01 不提供该条的实际行为；**请 D10 按自身范围核对**（A01 的相关面仅在「计量/用量」处间接相邻，本包**未改**任何计量代码） |
| **V32** | `chat-service-assessment.md` 「L4 由 AGENT_RUN 单独触发」与代码冲突（L4 走关键词，AGENT_RUN 走 run） | **Chat 编排 / L4 触发**归 **A02**（主编排）⇒ A01 只提供检索侧 | **不适用（但相关）**：A01 本轮**只改** `chat_document_context`（检索结果 → 注入块）与 `chat_usage` 的**旁路**（未改）⇒ **不触及** L4 触发逻辑 ⇒ A01 不提供该条实际行为；**请 D10 向 A02 取**（A02 独占 `chat_service` / `chat_stream_query`） |

⚠️ **说明**：A01 任务书 §6 的「同步给 D10 提供 V30、V32 的实际行为」在本包**不适用**
（两条声明的对象都不在 A01 的代码归属内）⇒ 本包**如实登记「不适用 + 理由 + 指向归属包**」，
**不代做、不臆测**。

## 3. A01 本轮对本台账的其它贡献（供 D07 汇总）

| 项 | 内容 |
|---|---|
| **A01-C01（业务域隔离）** | **BLOCKED**（域层与资产层 PASS；**文档层结构性不满足**）⇒ 缺口交 D02 / D03 / C02（`role-boundary.md` §4） |
| **A01-C02 / C03 / C04** | **PASS**（逐行判定见 `verification.md` §3） |
| **入口消费度** | 三个入口在 V1.3 **都只取 `evidence`** ⇒ 「查不动」与「查不到」对外不可区分 ⇒ **本包已整改**（`entry-map.csv` 有实测列） |
| **D07 可回放样本** | `d07-replay-sample.jsonl`（6 行，仅文档失权，字段集按总控 §4） |
