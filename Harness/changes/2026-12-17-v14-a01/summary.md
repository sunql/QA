# 变更：v14-a01 —— A01 · V1.4 统一检索与业务域隔离

- **日期**：2026-12-18
- **作者**：Claude（phase3-reconciler 会话）
- **Phase**：Harness V1.4 · W1–2 · A 线（统一检索与业务域隔离）
- **状态**：**in-review**（代码已提交 `bce8d644` + `0a683231`；**未合并 main / 未 push / 未开 PR**）
- **关联变更**：
  [2026-12-16-v13-a01-p1-02](../2026-12-16-v13-a01-p1-02/summary.md)（V1.3 三入口接线 · #224）
  · [2026-12-17-v14-d01](../2026-12-17-v14-d01/summary.md)（D01 角色快照 · 首批交接物）
  · [2026-12-15-p1-02-batch2](../2026-12-15-p1-02-batch2/summary.md)（统一编排层）
- **迁移版本**：**无**（零 DDL / 零新表 / 零新列 / 零数据写入 ⇒ 不占迁移号）
- **MEMORY**：待负责人登记（见 §9）
- **任务书**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A01_统一检索与业务域隔离_Harness_V1.4.md`

---

## 1. 需求

**背景**（V1.4 总控 FIX-05 → A01）：#224（V1.3 A01）已把**统一检索**接到三个入口，
但任务书明写「**检查具体业务入口是否真正消费返回值**」——
本包逐入口核对后发现：**三个入口都只取 `evidence`** ⇒
「查不动（超时 / 降级 / 预算封顶）」与「查不到（零命中）」在对外形态里**完全一样**
⇒ 违反任务书 A01.03「普通超时只允许在同一范围内输出有依据的结果并**标不完整**」。

同时（V21，总控 FIX-05 → A01）：统一编排的 `matchScore` **只看 `enterprise_key`**
⇒ **中文名命中恒 0.6** ⇒ 中文名检索排不出差别。

**验收标准（用户视角、可测量）**：

1. 三入口拿到「不完整」的结果时，**用户与模型看得见**「可能不完整」；
2. 「受限」与「无命中」对外**同词**（不泄露对象存在性）；
3. 跨组织同名对象在检索链上**按层**给出隔离结论（资产键**带 `database` 段**比对）；
4. A02 能拿到**四种返回**（检索结果 / 拒绝 / 空结果 / 部分成功）的可消费契约；
5. D07 拿到**仅文档失权**的**可回放样本**。

## 2. 设计评审

候选方案与取舍（详见 `design.md` §2）：

| 议题 | 采纳方案 | 否决方案与理由 |
|---|---|---|
| 入口消费度 | **C**：单一「对外状态词表」`publicStatusOf` + 各入口按自身契约承载 | A（改 `EntryRetrieval` 形状 ⇒ 污染对外契约）／B（各入口自写表达 ⇒ 漂移）／D（改响应体 ⇒ 破坏性变更） |
| 不完整标记载体 | **B**：注入块 / 工具话术 / 响应头三处，**措辞同源** | A（只记日志 ⇒ 用户看不见）／C（改 `chat_service` 的 prompt 模板 ⇒ **越界**改 A02 的文件） |
| A02 接法 | **B**：A01 侧实现 A02 的 `RetrievalPort` 协议（**A02 文件零改动**） | A（改 A02 的协调器 ⇒ 越界）／C（另造 DTO ⇒ 字段漂移） |
| 跨组织同名的隔离落点 | **C**：取证 + 固化现状 + 交接口需求 | A（加列改 schema ⇒ **跨包**）／B（改 `entity_key` 格式 ⇒ 污染抽取链）／D（召回层补 `database` 段 ⇒ 属 D01 既有设计，本轮只登记） |

## 3. 数据模型变更

**无。** 零迁移 / 零 DDL / 零新表 / 零新列 / 零数据写入。
⚠️ 本包**不占**迁移号（`0219+` 留给后续包；`0217/0218` 已占）。

## 4. 接口契约变更

**对外 API 契约：零破坏**（响应**体**逐字不变）。

| 接口 / 载体 | 变化 |
|---|---|
| `POST /api/v1/procurement/knowledge/documents/search` | 响应**体不变**（`list[KnowledgeEvidenceRead]`）；**新增响应头** `X-Retrieval-Status`（`OK` / `NOT_VISIBLE` / `INCOMPLETE`）与 `X-Retrieval-Incomplete`（`1` / `0`）；404 门禁与请求参数约束原样保留 |
| Agent 工具（`policy_compliance_check` / `procurement_policy_search` / `contract_document_search`） | `ToolResult.data` **新增** `retrievalStatus` / `retrievalIncomplete` / `retrievalIncompleteReason`（自由 dict ⇒ 增量）；`answer` 追加「可能不完整」话术；证据与冲突载荷**不变** |
| Chat 答案 / 计划阶段 | prompt **形态不变**；不完整时注入块**追加**一行「⚠️ 本次检索结果可能不完整……」；**默认态逐字不变** |
| `GET /api/v1/procurement/knowledge/entities/search` | `matchScore` **取值域不变**（0..1），但**中文名命中的取值会变**（0.6 → 0.75 / 0.85，V21 整改）⇒ ⚠️ 前端若按 `matchScore` 做过阈值判断需复核（**登记给 A06 / A03**） |
| **新增（内部）** `services/knowledge/entry_retrieval_port.py` | 实现 A02 的 `RetrievalPort` 协议 + `toRetrievalResult` + `summarizeOutcome`；契约版本 `v14-a01-four-return-v1` |
| **新增（内部）** `services/knowledge/entry_adapter.publicStatusOf` | 对外状态词表（**DENIED ≡ EMPTY**） |

**状态机**（内部 `outcome`，优先级取最严重信号）：
`DENIED` > `TIMEOUT` > `DEGRADED` > `PARTIAL` > `BUDGET_EXHAUSTED` > `EMPTY` > `OK`；
`LEGACY` 不参与判定。**DENIED 不当独立错误码外抛。**

## 5. 实现要点

| 文件 | 关键改动 |
|---|---|
| `backend/app/services/knowledge/entry_adapter.py` | 新增 `PUBLIC_STATUS_*` 三词与 `publicStatusOf(retrieval)`；`incomplete=True` **优先于一切** |
| `backend/app/services/knowledge/entry_retrieval_port.py`（新） | `EntryRetrievalPort`（实现 A02 `RetrievalPort`）· `toRetrievalResult`（逐字段映射）· `summarizeOutcome`（脱敏摘要）· `CONTRACT_VERSION` |
| `backend/app/services/chat_document_context.py` | `formatDocumentContext(..., incomplete=..., incompleteReason=...)` 追加 `_incompleteLine`；`buildDocumentContextResult` 透传 `retrieval.incomplete` |
| `backend/app/services/agent_tools_procurement.py` | `_statusPayload` + `_incompleteNote`；三个 handler 的 `data` 与 `answer` 消费状态 |
| `backend/app/api/v1/procurement_knowledge_documents.py` | 响应头 `X-Retrieval-Status` / `X-Retrieval-Incomplete`（**体不变**） |
| `backend/app/services/knowledge/entity_search.py` | **V21 整改**：`_rowScore` 补 `name` 全等 0.85 / 前缀 0.75 两档（编码侧口径逐字不变） |
| `backend/app/tests/_v14_a01_support.py`（新） | 角色边界夹具：复用 D01 `seedSnapshotWorld` + 两份**同名**文档 + 「仅文档失权」样本 |
| `backend/scripts/v14_a01_route_diff.py`（新） | 三入口对照测量：路由前候选 → 授权后命中 → 重排（排名 + **融合分**）→ 模型输入摘要（sha256 + 长度）；产出 `route-diff.csv` / `recall.jsonl` / `entry-map.csv` / `d07-replay-sample.jsonl` |
| `backend/run_a01_tests.sh`（新） | 隔离跑测入口（测试库 5434 / Neo4j 7688 / Milvus `qa_v14a01` + fcntl 互斥锁） |

**注入点**：`retrieveEntryEvidence(documentSearchFn=…)` · `UnifiedRetrievalService(scopeResolver/documentRoute/ontologyRoute)` ·
对照脚本的 `_stubSearch` / `_scopeStub` · 夹具的 `patchVectorRecall`（**不写 Milvus**）。

**评分规则（已确认，本包未改融合评分）**：`knowledge/fusion.py` = **RRF（K=60）**，
只用**名次**不用分值（`1/(60+rank)`，跨路求和），同分按 `stableKey` 升序兜底；
实测分数 0.016393 / 0.016129 / 0.015873 = 1/61、1/62、1/63 ⇒ 规则吻合。
⚠️ 中文名 / 企业键 / 同名歧义属**不同语义空间**（对象名 vs 对象 code vs 文档关联键）
⇒ 检索链里**不相交** ⇒ 混排会引入不可解释的排序 ⇒ **只记录、只取证，不改**。

## 6. 测试

**新增 27 例**（全部打真实 PostgreSQL；向量召回为替身）：

| 文件 | 条数 | 关键场景 |
|---|---|---|
| `app/tests/unit/test_v14_a01_entry_consumption.py` | **12** | Chat 标不完整 / **旧路径逐字不变** / Agent 状态载荷 / API 响应头 / 四返回内部可区分 / **DENIED ≡ EMPTY**（不泄露）/ `incomplete` 优先 / **源码级 AST 守卫**（入口不得回退到「只取 evidence」） |
| `app/tests/unit/test_v14_a01_role_boundary.py` | **9** | 资产键**只差 `database` 段** / 跨组织可见集合为空 / 业务域按主组织隔离 / 召回层丢弃 `database` 段（**固化现状**）/ 执行层整串比较 / **仅文档失权 ⇒ 三入口都不返回** / 跨组织同名文档不可分辨（**固化现状**）/ 零授权主体仍拿得到 L1 文档（**固化现状**） |
| `app/tests/unit/test_v14_a01_entity_score.py` | **6** | **V21**：编码侧口径不变 / 中文名全等 0.85 / 前缀 0.75 / **中文名按相关度排序** / 同名歧义固化现状 / 不可变性 |

**实测**（命令与退出码见 `verification.md` §1）：

| 套件 | 结果 | 退出码 |
|---|---|---|
| 起始套件 + 本包新增（任务书 §5） | **133 passed** | 0 |
| 相关回归（Agent 工具 / 密级 / 文档检索 / Chat 用量） | **90 passed** | 0 |
| 守卫（R1–R4 / 生产主机 / PG 支撑） | **29 passed** | 0 |
| D01 共享支撑回归 | **43 passed** | 0 |
| ruff（11 个文件） | **All checks passed** | 0 |
| `git diff --check` | 无行尾空白 | 0 |

⚠️ **全量 unit 套件未跑**（仓内已知 IO 挂起，不作门禁）⇒ 定向套件 + CI 分片。
⚠️ **覆盖率本轮未给出**（执行体不跑全量覆盖率）⇒ 由 CI 分片给出，门槛 80% 不变。
⚠️ 本包**未 push** ⇒ CI 全量门禁与覆盖率由合并后 CI 给出。

## 7. 安全审查

- **触发条件**：用户输入、授权判定、外部检索、外部接口契约 ⇒ **按安全清单自查**（本包**未单独派** `security-reviewer`，**待负责人复核**）。
- **结论**：**CRITICAL 0 / HIGH 0 / MEDIUM 2 / LOW 2**

| 级别 | 项 |
|---|---|
| **MEDIUM-1** | **文档层无组织维度** ⇒ 跨组织同名文档在检索层不可分辨；且**零授权**主体仍拿得到 L1 文档（密级闸只按密级，不读 `user.departments`）⇒ **跨包**（D02 / D03 / C02）⇒ 本包只取证 + 固化现状 + 交接口需求（`role-boundary.md` §4） |
| **MEDIUM-2** | 召回候选层丢弃资产键的 `database` 段 ⇒ **纵深不足**（非可利用越权：隔离由授权集的 `datasource_id` 作用域保证，执行层整串比较）⇒ 属 D01 既有设计，本轮只登记 |
| **LOW-1** | 统一编排的**软超时**：Milvus 同步阻塞 ⇒ 只能在调用返回后观察到超时（沿用 V1.3 口径，未变） |
| **LOW-2** | API 新增的两个**响应头**是**新增的对外可观测面**（值域是三词词表，**DENIED ≡ EMPTY** ⇒ 不泄露存在性）⇒ 请 A03 复核前端是否需要展示 |

**越权面复核**：

- 本包**未扩大任何授权面**：扩召只改**取数条数**，过滤仍在既有闸
  （密级 / 目录状态 / P0-02 指针）⇒ 由 `route-diff.csv` 的 legacy / unified 成对对照佐证
  （授权结果**逐项一致**，只有「多召回 + 多标记」，**无反向差异**）；
- 权限口径不可解析 ⇒ **fail-closed**（空 + 降级，**不回落旧路径**）⇒ 未引入 fail-open 路径；
- 对外状态词表**把 DENIED 与 EMPTY 折叠成同词** ⇒ 不引入存在性泄露。

## 8. 部署验证

- **未部署生产**（任务书禁止）；**未外发业务内容**；**未代签验收**；**未 push / 未开 PR**。
- 本地等价验证：专用库 `qa_metadata_test_v14a01`（**5434**）+ `TEST_NEO4J_URI=7688`；
  Milvus **未写**（共享实例，库名隔离 `qa_v14a01`）；业务源 **未连**。
- 对照脚本实测（**替身召回**，`retrievalMode=stub`）：

```bash
cd backend
.venv/bin/python -m scripts.v14_a01_route_diff \
  --cases app/tests/fixtures/v14_a01_entry_cases.json \
  --out-dir ../Harness/changes/2026-12-17-v14-a01 --commit "$(git rev-parse HEAD)"
# → 用例 9 个；对照行 54 行；召回行 54 行；D07 可回放样本 6 行（exit 0）
```

产出：`route-diff.csv` / `recall.jsonl` / `entry-map.csv` / `d07-replay-sample.jsonl`。

**关键实测**：

- `C01-ONLY-4TH`：旧路径命中 **0**（`topK=3` 取不到第 4 条）vs 统一路径命中 **`DOC-4`**（扩召可达）；
- `RB-TIMEOUT-PARTIAL`：内部 `TIMEOUT` + `incomplete=1` + **3 条真实证据照常交付** +
  Chat 注入块长度 **126 → 224 字节**（不完整标记进模型输入）+ Agent/API 对外 `INCOMPLETE`；
- `RB-DOC-REVOKED`：失权文档在**三个入口 × 两条路径**共 6 个组合里**命中 0 条**（D07 样本 6/6 PASS）。

## 9. 关联

- **任务书**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A01_统一检索与业务域隔离_Harness_V1.4.md`
  · 总控 `docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`
- **前序变更**：[../2026-12-16-v13-a01-p1-02/summary.md](../2026-12-16-v13-a01-p1-02/summary.md) ·
  [../2026-12-17-v14-d01/summary.md](../2026-12-17-v14-d01/summary.md) ·
  [../2026-12-15-p1-02-batch2/summary.md](../2026-12-15-p1-02-batch2/summary.md)
- **本包归档**：`baseline.md` · `design.md` · `tasks.md` · `verification.md` · `rollback.md` ·
  专项 `four-return-contract.md` · `role-boundary.md` · `d10-sync.md` ·
  数据 `entry-map.csv` · `route-diff.csv` · `recall.jsonl` · `d07-replay-sample.jsonl`
- **Wiki**：本包**未改** `Harness/wiki/`（建议补一节「统一检索的四返回契约与入口消费度」——
  **待负责人确认 wiki 文件名后补**）
- **Rules**：`Harness/rules/测试规范.md` · `Harness/rules/变更记录强制规范.md` ·
  `Harness/rules/开发流程规范.md` · `Harness/rules/权限与安全规范.md`
- **交接对象**：

  - **A02**（主编排）：`four-return-contract.md`（四返回字段 + 语义 + 消费方式）
  - **A03**（引用与展示）：API 响应头三词词表 + Agent `retrievalStatus`（**展示侧需复核**）
  - **A05**（评测）：`route-diff.csv` / `recall.jsonl`（含 legacy / unified 成对对照）
  - **D07**（跨线验收）：`d07-replay-sample.jsonl`（仅文档失权，可回放）
  - **D10**（差异清单）：`d10-sync.md`（V21 已整改 + V30 / V32 不适用与理由）
  - **D02 / D03 / C02**：接口需求 R-A01-01 / R-A01-02（`role-boundary.md` §4）

- **MEMORY**：待负责人登记（本包事实：入口消费度的实测口径与三词对外状态词表；
  资产键 `database` 段是跨组织同名的唯一区分；文档层无组织维度 ⇒ 跨包缺口；
  召回层丢弃 `database` 段属 D01 既有设计）

---

## SSOT 校验清单（合并前必查）

- [x] frontmatter 元数据齐全（日期 / 作者 / Phase / 状态 / 关联变更 / 迁移版本=无）
- [x] 9 段都非空，无 TBD / TODO / 待补 占位
- [x] 第 2 段 ≥ 2 个候选方案对比（4 个议题 × 3–4 个候选）
- [x] 第 3 段：无迁移（不适用文件名校验）
- [x] 第 4 段：接口契约变更逐项列出（**对外零破坏**）
- [x] 第 6 段：新增用例名 + 实测结果（覆盖率由 CI 给）
- [x] 第 7 段给出 CRITICAL / HIGH / MEDIUM / LOW 结论
- [x] 第 8 段给出实测命令 + 输出（**未做生产部署，如实登记**）
- [x] 第 9 段 ≥ 3 个跨文件链接
- [ ] **相关 wiki 文档已更新** —— ⚠️ **未做**（`Harness/wiki/` 本包未改；建议补「四返回契约与入口消费度」一节 ⇒ **待负责人确认文件名**）
- [ ] **MEMORY 索引已添加** —— ⏳ **未完成**（待负责人登记）
- [x] **真实数据验证脚本可跑** —— `backend/scripts/v14_a01_route_diff.py`（幂等、可复跑、exit 0）；
      ⚠️ 为**替身召回**（`retrievalMode=stub`）⇒ 真实向量验证待 B01 语料（登记为「未执行 + 复跑命令」）
