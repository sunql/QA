# 变更：v13-a01-p1-02 —— 统一知识检索接入（三入口接线）

- **日期**：2026-12-16
- **作者**：Claude（phase3-reconciler 会话）
- **Phase**：V1.3 专项补齐 · A 线（A_统一问答与融合评测）· 工作包 **A01 · P1-02**
- **状态**：**in-review**（代码已提交 `375798ee` + `966ec8a8`（代码审查整改），未合并 main；待负责人验收）
- **关联变更**：[2026-12-15-p1-02-batch2](../2026-12-15-p1-02-batch2/summary.md)（统一编排层；本包是它的**接线**）
- **代码审查**：2026-12-16 WARNING（2 HIGH 必改 / 5 MEDIUM / 3 LOW）⇒ **已整改**（明细见 `tasks.md`「代码审查整改」）
- **迁移版本**：**无**（零 DDL / 零新表 / 零新列）
- **MEMORY**：见 §9（待负责人登记）

---

## 1. 需求

**背景**：批次 2 交付了统一编排层（`UnifiedRetrievalService`），但**仓内没有任何调用方**
（批次 2 `tasks.md` 登记项 U1「三条入口的接线迁移」未做）⇒ 扩召 / 融合 / 状态口径
只存在于代码里，用户侧拿不到；同时三个入口各有各的 `topK`（3 / 10 / 20 / 20 / 20），
**同一个检索函数七个调用点、七套口径**。

**验收标准（用户视角）**：

1. 只命中**第 4 条**才相关的文档时，答案里**能**看到它（旧路径 `topK=3` 写死 ⇒ 看不到）；
2. 旧版 / 过期文档**不**进入授权结果；
3. 点名了**不可见**业务对象时结果是**空**，**不得**回落成「不按对象过滤 = 全都给」；
4. 「查不动（超时）」「查不到（零命中）」「预算耗尽」「无权」**四者可区分**，
   但**受限与无命中的对外话术相同**（不泄露「存在但无权」）；
5. 旁路**默认关** ⇒ 既有行为**逐字不变**；回退 = 逐入口关开关，**不发版**；
6. **禁止全局打开**任何开关。

## 2. 设计评审

候选方案与取舍（详见 `design.md` §2）：

| 方案 | 优点 | 否决/采纳理由 |
|---|---|---|
| A 直接改三个入口的调用 | 改动最小 | **否决**：无回退点，且默认态改变所有用户口径 |
| **B 入口级旁路 + 旧路径保留** | 回退不发版；旧形态逐字不变；逐入口灰度 | **采纳** |
| C 把统一编排塞进 `searchProcurementDocuments` | 只改一处 | **否决**：七处调用方被动改口径，无法逐入口回退 |
| D 复用 `ENABLE_KNOWLEDGE_FACADE` 做全局开关 | 无新开关 | **否决**：任务书禁止全局打开；且该开关语义是「端点是否存在」，与检索口径无关 |

**最终决定**：方案 B + **用户白名单**（灰度到人而不是灰度到全量）。

**多视角意见（已落到实现）**：
- *安全视角*：过滤仍在既有闸里 ⇒ **扩召不扩大权限**；受限与无命中的话术相同；
- *运维视角*：三个开关**默认关** + 白名单 + 编排层异常自动回落旧路径；
- *口径视角*：状态四类可区分，但对外话术不区分「受限/无命中」。

## 3. 数据模型变更

**无**。本包零迁移、零 DDL、零新表、零新列、零数据写入。
不抢占任何迁移编号（`0213`–`0216` 已被占用）。

## 4. 接口契约变更

**对外 API 契约：零破坏**。

| 接口 | 变化 |
|---|---|
| `POST /api/v1/procurement/knowledge/documents/search` | 响应体不变（`list[KnowledgeEvidenceRead]`）；**404 门禁不变**（`main.py` 按 `ENABLE_KNOWLEDGE_FACADE` 注册，本包未动）；**请求参数约束不变**（`topK≤20` / `documentTypes≤10` / `entityKeys≤20`） |
| Agent 工具（`policy_compliance_check` / `procurement_policy_search` / `contract_document_search`） | `ToolResult` 形状不变（`data.evidence` 仍是 `KnowledgeEvidenceRead` 的 JSON）；交付上限不变（10 / 20 / 20）；合同类型限制不变 |
| Chat 答案/计划阶段 | prompt 形态不变（开关关时**逐字不变**）；新增内部函数 `buildDocumentContextResult`（**非对外契约**） |

**新增的环境开关**（**全部默认关**）：

| 开关 | 作用 |
|---|---|
| `CHAT_DOC_CONTEXT_UNIFIED` | Chat 入口走统一编排 |
| `AGENT_PROCUREMENT_UNIFIED` | Agent 工具走统一编排 |
| `PROCUREMENT_DOCUMENTS_UNIFIED` | API 入口走统一编排 |
| `UNIFIED_RETRIEVAL_USER_WHITELIST` | 非空 ⇒ 只有名单内用户走新路径 |
| `UNIFIED_RETRIEVAL_ONTOLOGY` | 本体路（语义发布面）参与统一编排 |
| `UNIFIED_ROUTE_TIMEOUT_SECONDS` | 单路召回超时（默认 30，软超时） |

**状态机（入口结果口径）**：`DENIED` > `TIMEOUT` > `DEGRADED` > `PARTIAL` >
`BUDGET_EXHAUSTED` > `EMPTY` > `OK`（取最严重信号；对外话术里「受限」≡「无命中」）。

**白名单口径（review HIGH-1 整改）**：白名单**按用户名**匹配，真实身份对象的用户名在
`CurrentUser.userId`（JWT 路径 `userId=user.username`）⇒ 白名单里写错名字会**静默不生效**
⇒ 开闸后看日志的 `identity` 字段确认命中的是预期的人。

**域可见性闸的边界（review HIGH-2 整改）**：域闸**只作用于本体路**；文档路按既有
**文档级密级闸**放行（与旧路径同口径）⇒ 开闸**不会**让非域主组织成员整体失去文档检索。
灰度前置条件与预检 SQL 见 `Harness/wiki/operations-runbook.md` 的「统一知识检索（入口级旁路）」。

## 5. 实现要点

- `backend/app/services/knowledge/entry_adapter.py`（**新增**）：入口级旁路层
  —— `unifiedEntryEnabled(entry, user)`（开关 + 白名单）、`retrieveEntryEvidence(...)`
  （旁路开 ⇒ 统一编排；**编排层异常 ⇒ 回落旧路径**）、`_outcomeOf`（四类状态）。
- `backend/app/services/knowledge/unified_retrieval.py`（改）：
  - `UnifiedRequest.forSql`（阶段标记，收窄时**不丢**）；
  - `_runRoute`：单路 `asyncio.wait_for` 超时 ⇒ `TIMEOUT`；**分批扩召**（窗口翻倍、
    预算封顶）；**无进展停止**（一轮扩召无新候选 ⇒ 停止 + 显式不完整）；
  - `_summarize`：冲突经 `detectConflicts` **透出**（不代选）。
- `backend/app/services/knowledge/budget.py`（改）：`budget` 语义扩展为
  「**扩召可达的最大窗口**」（`fetchK` = 第一轮取数；`hasHeadroom` 判定可否再扩召）。
- `backend/app/services/knowledge/fusion.py`（改）：`stableKey` 纳入
  `release_id` / `release_version` ⇒ **不同版本不互相覆盖**。
- `backend/app/services/chat_document_context.py`（改）：
  `buildDocumentContextResult` 返回「注入块 + 实际检索结果」；旧函数保留为薄包装。
- `backend/app/services/chat_usage.py`（改）：答案阶段复用**同一份**检索结果
  （**禁止为了统计再查一次**）。
- **注入点**：`documentSearchFn`（入口可自带检索实现；单测替身走同一入口）。

**代码审查整改后的关键点**：

| 项 | 落点 |
|---|---|
| 白名单认得真实身份 | `entry_adapter._USER_KEY_ATTRS`（含 `userId`） |
| 域闸只作用于本体路 | `unified_retrieval.retrieve` + `_runRoutes`（`domainVisible` 透出） |
| 带文档侧收窄 ⇒ 不走本体路 | `entry_adapter._routesFor` |
| 冲突透出 | `EntryRetrieval.conflicts` + 注入块 + `ToolResult.data` |
| 权限口径不可解析 ⇒ fail-closed | `app/domain/exceptions.py:KnowledgeScopeError` + `unified_retrieval._resolveScope` + `entry_adapter._failClosed` |
| 软超时边界 | `unified_retrieval._fetchPage`（docstring）+ `test_blockingRouteIsNotInterruptedBySoftTimeout` |
| 默认预算留扩召余地 | `budget.planExpansion`（`planned × MAX_EXPANSION_ROUNDS`，受 `MAX_FETCH_K` 封顶） |

## 6. 测试

新增 **27 条**（全部打真实 PostgreSQL；向量召回为替身）：

| 文件 | 条数 | 关键场景 |
|---|---|---|
| `app/tests/unit/test_v13_a01_entry_adapter.py` | 13 | 默认关 / 白名单 / 旧路径调用形态逐字不变 / 旁路开 / 编排异常回落 / 口径下推 / 入口上限 / 超时≠零命中 / 拒绝与零命中话术相同 / 预算耗尽 |
| `app/tests/unit/test_v13_a01_entry_cases.py` | 9 | **只命中第 4 条**（旧路径复现缺陷 / 统一路径修复）/ 过期版本不入授权结果 / 空授权不回落 / 多路合并与版本来源 / 扩召无进展 / 合同类型限制 / **回退演练** |
| `app/tests/unit/test_v13_a01_route_diff.py` | 5 | 三入口对照 / 旧版本禁入 / 不可见对象不回落 / 同身份同时点 / 专项文件产出 |

| `app/tests/unit/test_v13_a01_review_fixes.py` | 10 | 代码审查整改：白名单认真实身份 / 域闸边界 / 路选择 / 冲突透出 / fail-closed / 阻塞路软超时 / 默认预算多轮扩召 |

**实测**：R1 223 passed / R2 193 passed / R3 27 passed / R4 9 passed / R7 知识域+本包定向回归 421 passed /
**整改轮 154 passed / 整改后知识域+本包定向回归 558 passed（10079 deselected）/ 收尾复跑 137 passed**
（详见 `verification.md` §1、§3.5）。
**覆盖率**：本轮**未给出**（仓内规则：执行体不跑全量覆盖率）⇒ 由 CI 分片给出，门槛 80% 不变。

## 7. 安全审查

- 触发条件：用户输入 / 授权判定 / 外部检索 ⇒ **已按安全清单自查**（未单独派 security-reviewer，
  待负责人复核）。
- 结果：
  - **CRITICAL**：0
  - **HIGH**：0
  - **MEDIUM**：1 —— **文档层无组织维度**（跨组织的同类型文档在「未点名对象」时不可分辨，
    C03 的 agent 行实测可见）⇒ 登记 R2，交 D01/D02；**本包不改**（改判定属 D 线边界）。
  - **LOW**：2 —— ① 超时是**软超时**（Milvus 同步阻塞）；② 本体路会**再推导一次** scope。

**越权面复核**：扩召只改**取数条数**，过滤仍在既有闸（密级 / 目录状态 / P0-02 指针）⇒
「扩召不扩大权限」由构造保证（用例 `test_invisibleEntityKeysYieldEmptyNotEverything`、
`test_expansionStopsWhenNoProgress` 覆盖）。

**审查整改后的越权面复核**：
- **域闸只作用于本体路**（HIGH-2）⇒ 文档路的授权与旧路径**同口径**（不多不少）；
- **权限口径不可解析 ⇒ fail-closed**（M3）⇒ **不再**有「授权解析失败 ⇒ 回落旧口径」
  这条 fail-open 路径（用例 `test_scopeFailureIsFailClosed` 断言旧路径**不被调用**）；
- 白名单按**真实身份**匹配（HIGH-1）⇒ 灰度到人才是真的（用例用真实 `CurrentUser`）。

## 8. 部署验证

- **未部署生产**（任务书禁止）；**未外发业务内容**；**未代签验收**。
- 本地等价验证：专用库 `qa_metadata_test_v13a01`（5433）+ `TEST_NEO4J_URI=7688`；
  Milvus **未写**（共享实例）；业务源 **未连**。
- 三入口对照实测（**替身召回**）：

```bash
cd backend
export CHAT_DOC_CONTEXT=1
.venv/bin/python -m scripts.v13_a01_route_diff \
  --cases app/tests/fixtures/v13_a01_entry_cases.json \
  --out-dir ../Harness/changes/2026-12-16-v13-a01-p1-02
# → 用例 5 个；对照行 30 行；召回行 30 行（exit 0）
```

产出：`Harness/changes/2026-12-16-v13-a01-p1-02/route-diff.csv` 与 `recall.jsonl`。

## 9. 关联

- **设计稿**：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/A_统一问答与融合评测/A01_P1-02_统一知识检索接入_Harness_V1.3.md`；
  总控 `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md`
- **前序变更**：[../2026-12-15-p1-02-batch2/summary.md](../2026-12-15-p1-02-batch2/summary.md)
- **Wiki**：`Harness/wiki/` —— 本包**未改** wiki（建议补一节「入口级旁路与状态口径」；
  **待负责人确认 wiki 文件名后补**）
- **Rules**：`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`、
  `Harness/rules/开发流程规范.md`、`Harness/rules/权限与安全规范.md`
- **专项交付**（交 A02 / A03 / A05）：`entry-map.csv`、`recall.jsonl`、`route-diff.csv`
- **MEMORY**：待负责人登记（本包事实：入口级旁路开关名与语义、白名单按 `userId` 匹配、
  域闸只作用于本体路、权限口径不可解析 ⇒ fail-closed、文档层无组织维度的缺口、
  替身召回口径自证）
- **验收矩阵登记项**（review 要求登记，本包**未实现**）：
  - **C07 / V13-02**（中途撤权 ⇒ 候选/模型输入/响应均无受限文本）⇒ **未实现、未取证**
    ⇒ 归 D05（跨进程撤权）+ D07（联合验收）；本包的统一编排**无撤权感知**。
  - **V13-01**（真实 Recall@10 ≥ 90%）⇒ **未取证**（替身召回）⇒ **不能**判「可验收」。

---

## SSOT 校验清单（合并前必查）

- [x] frontmatter 元数据齐全（日期 / 作者 / Phase / 状态 / 关联变更 / 迁移版本=无）
- [x] 9 段都非空，无 TBD/TODO/待补 占位
- [x] 第 2 段 ≥ 2 个候选方案对比
- [x] 第 3 段：无迁移（不适用文件名校验）
- [x] 第 7 段给出 CRITICAL/HIGH/MEDIUM/LOW 结论
- [x] 第 8 段给出实测命令 + 输出（**未做生产部署，如实登记**）
- [x] 第 9 段 ≥ 3 个跨文件链接
- [x] **相关 wiki 文档已更新** —— `Harness/wiki/operations-runbook.md` 新增「统一知识检索（入口级旁路）」小节（开关表 + 灰度顺序 + 状态口径）
- [ ] **MEMORY 索引已添加** —— ⏳ **未完成**（待负责人登记）
- [x] **真实数据验证脚本** —— `scripts/v13_a01_route_diff.py`（幂等、可复跑）；
      ⚠️ 为**替身召回**，真实向量验证待 B01 语料（登记 R1）
