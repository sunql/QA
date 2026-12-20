# 变更：v14-a02（Chat 编排真实绑定与回退）

- **日期**：2026-12-20
- **作者**：Claude（phase3-reconciler 会话）
- **Phase**：V1.4 前四周 · A 线（统一问答与融合评测）· 工作包 **A02**
- **状态**：**in-review**（代码已提交，**未 push / 未开 PR / 未部署生产**；待负责人验收与签署后联调）
- **关联变更**：[2026-12-16-v13-a02-p1-01](../2026-12-16-v13-a02-p1-01/summary.md)（执行上下文 / 幂等 / 阶段壳 / 七场景回放）· [2026-12-17-v14-a01](../2026-12-17-v14-a01/summary.md)（四返回契约桥）· [2026-12-17-v14-d07](../2026-12-17-v14-d07/summary.md)（G1 汇总）
- **迁移版本**：**无**（零 DDL / 零新表 / 零新列；`alembic head = 0219` 未动）
- **MEMORY**：[qa-system-v14-a02-chat-binding.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-a02-chat-binding.md)
- **环境**：`v14-a02`（隔离 PG `qa_metadata_test_v14a02` @ 5434、Neo4j 7688、Milvus `qa_v14a02`；**未连业务源**；未部署生产）

---

## 1. 需求

**背景**：A01 交付了入口检索适配（`entry_adapter.retrieveEntryEvidence`）与四返回契约桥
（`knowledge/entry_retrieval_port.py`）；A02（V1.3）交付了编排侧契约
（`retrieval_execution_port.TwoPhaseRetrievalCoordinator`）。
⚠️ **两侧从未接上**：协调器在生产代码里**零调用方** ⇒ 两阶段取证（计划 / 回答共享同一份
检索结果）在生产**不可达**；每次检索也没有「计划 vs 回答」的次数记录。

**验收标准（可测量）**：

1. 沿**同步 / 流式 / Agent / 直接 API** 四条路，能实测到**实际注入的 RetrievalPort**
   是否生效，且**计划检索与回答检索分别计数**；
2. 检索 / 证据 / 消息 / 用量**同一把执行号**；**重试不是新问答**；
3. 与旧事件基线**逐字对照**（顺序 / 错误 / 引用 / 落库次数），并新增**断连**、
   **取消后迟到响应**、**重复请求**三个场景，核对**业务写入**；
4. **隔离环境逐入口切回**：记录入口 / 版本 / 恢复耗时 / 残余缓存，且**新旧路径不得双写**。

**本包明确不做**：不部署生产、不外发业务内容、不代签验收、不 push / 不开 PR；
采购只做脱敏只读演示；不替业务签核。

---

## 2. 设计评审

6 个决策点，每个都有否决方案（详见 [design.md](design.md)）：

| # | 决策 | 采纳 | 否决项与理由 |
|---|---|---|---|
| D1 | 接线放在哪一层 | 新增 A02 自有模块 `retrieval_port_binding.py`，改 3 个调用点 | ❌ 改 `entry_adapter` 内部（A01 的文件 + 两套语义混层）；❌ 只包 `chat_service`（覆盖不全 + 仍要动 4 个别人的文件） |
| D2 | 端口实现 | A02 侧 `EntryPortAdapter`（**全参数**） | ❌ 直接用 A01 的 `EntryRetrievalPort`（**丢** `documentTypes` / `effectiveAt` / `budget` ⇒ 合同检索的类型限制会被放宽 = 越权面） |
| D3 | 两阶段要不要共享检索结果 | **不共享**，如实记 2 次 | ❌ 强行共享（计划用子问题+对象键、回答用原问题+无对象键 ⇒ 口径不同 ⇒ 回答拿到错口径证据） |
| D4 | 计数落在哪 | `ExecutionContext.shared`（请求级）+ 痕迹 `retrieval.call` | ❌ 写 DB（零迁移原则 + 诊断量不值一条迁移） |
| D5 | 开关怎么设计 | 总闸 + **逐入口**开关（**默认关**） | ❌ 复用 A01 的入口旁路开关（两者**正交**：那组管「检索实现」，本组管「要不要走端口契约 + 计数」） |
| D6 | 怎么保证不双写 | **结构上不可能**（单一入口函数，一次检索 = 一次调用）+ 落库次数断言 | ❌ 靠约定 |

---

## 3. 数据模型变更

**无**。零迁移、零新表、零新列、零索引。

- 计数落 `ExecutionContext.shared["v14_a02.retrievalCounts"]`（**内存，请求级**）。
- `execution_context.py` 新增**入口常量** `ENTRY_API_KNOWLEDGE`（采购文档检索 API 的入口标识）
  ⇒ 复用既有 `V13_A02_API_MODE` 分流模式 ⇒ **不新建执行号体系**。
- `alembic head` 保持 **0219**（ONT-03 已占用）⇒ 本包**不占迁移号**。

---

## 4. 接口契约变更

**对外契约零破坏**：响应体 / 响应头 / SSE 事件帧**一个字段都没加** ⇒
旧客户端可忽略；旧事件基线 `docs/1211/1214/P1-01/chat-event-baseline.json` **未改**。

| 类型 | 变更 | 兼容性 |
|---|---|---|
| 环境变量 | **新增** `V14_A02_RETRIEVAL_PORT`（总闸，默认 1）+ `V14_A02_RETRIEVAL_PORT_{CHAT_SYNC,CHAT_STREAM,AGENT,API}`（**逐入口，默认 0**） | 加性；默认关 ⇒ 行为逐字不变 |
| 执行上下文 | 新增入口常量 `ENTRY_API_KNOWLEDGE` | 加性 |
| 内部痕迹 | 新增 `retrieval.call`（带 `executionId`）+ 端口开启时的 `retrieval.phase` / `retrieval.result` | **不落库**（请求级内存） |
| 计数 | `ExecutionContext.shared["v14_a02.retrievalCounts"]` | **不落库** |

⚠️ 跨包触碰（**默认关 ⇒ 行为不变**，已在 `tasks.md` §1 登记「需主责复核」）：
`chat_document_context.py` / `agent_tools_procurement.py` / `procurement_knowledge_documents.py`
各 1 个 import + 调用点替换（检索实现**仍是** `retrieveEntryEvidence`）。

---

## 5. 实现要点

| 文件 | 作用 |
|---|---|
| **新增** `backend/app/services/retrieval_port_binding.py` | `EntryPortAdapter`（全参数端口）+ `retrieveForPhase`（**唯一入口函数**）+ 阶段计数 + `retrieval.call` 痕迹 + 开关读取 |
| `backend/app/services/chat_document_context.py` | Chat 同步 / 流式的检索改走 `retrieveForPhase`（+ `retrievalFn=` 保持既有替身缝） |
| `backend/app/services/agent_tools_procurement.py` | 3 个文档类工具的检索同上 |
| `backend/app/api/v1/procurement_knowledge_documents.py` | API 入口同上 + 一次入口级执行上下文 |
| `backend/app/services/execution_context.py` | 新增 `ENTRY_API_KNOWLEDGE` + 分流映射 |
| **新增** `backend/app/tests/integration/_v14_a02_support.py` | 四入口共用观测装置（检索替身 / 阶段计数 / SSE 解析 / API 测试 app 夹具） |

**关键算法**（`retrieveForPhase`）：

1. 判定 `phase`（`forSql` ⇒ plan / answer）与 `routeEntry`；
2. 开关**每次调用现读**（总闸 + 逐入口）⇒ 切回**立即**生效；
3. 关 ⇒ 直接 `retrieveEntryEvidence`（**参数逐字不变**）；开 ⇒ `TwoPhaseRetrievalCoordinator(EntryPortAdapter(...), legacyRetriever=...)`
   （⚠️ 带旧路径回落 ⇒ 端口异常时**不丢证据**）；
4. 记计数（`context.shared`）+ 记痕迹（`retrieval.call`，含 `executionId`）。

---

## 6. 测试

**新增 29 个用例**（真实 PostgreSQL + 完整 API 链路；只有检索实现与 LLM / 业务库适配器用替身）：

| 文件 | 用例数 |
|---|---:|
| `backend/app/tests/unit/test_v14_a02_retrieval_port_binding.py` | 10 |
| `backend/app/tests/integration/test_v14_a02_entry_retrieval_wiring.py` | 6 |
| `backend/app/tests/integration/test_v14_a02_execution_binding.py` | 4 |
| `backend/app/tests/integration/test_v14_a02_cancel_disconnect.py` | 6 |
| `backend/app/tests/integration/test_v14_a02_rollback_drill.py` | 3 |

**实测结果**：

| 套件 | 结果 | 退出码 |
|---|---|---|
| 起始套件（改动前基线） | 58 passed | 0 |
| 起始套件 + 本包新增 | **87 passed** in 51.98s | **0** |
| 受影响路径回归（A01 / 幂等 / 证据 / Agent 工具 / 文档上下文） | **141 passed** in 57.67s | **0** |
| `git diff --check` | — | **0** |
| `ruff check`（本包新增/改动文件） | 仅 2 处**既有** `B008`（非本包引入）；新增文件 All checks passed | — |

⚠️ **新增 integration 测试文件 4 个 ⇒ 需重算 CI 基线**（本批累计待重算）。
⚠️ 覆盖率：全量覆盖率**未跑**（CI 分片给出，80% 门槛不变）。

**验收矩阵**：A02-C01 **PASS** / A02-C02 **PASS（部分：HTTP 层中途断连不可模拟，已登记）** /
A02-C03 **PASS** / A02-C04 **PASS**（详见 [verification.md](verification.md) §5）。

---

## 7. 安全审查

- **触发条件**：用户输入进入检索参数、权限判定路径、外部 API 调用 ⇒ 已按安全清单自查
  （未单独派 `security-reviewer` ⇒ **待负责人复核**）。
- 结果：**CRITICAL 0 / HIGH 0 / MEDIUM 0 / LOW 2**。
  - LOW-1：跨包触碰 3 个别的包的文件（默认关 ⇒ 行为不变）⇒ 已登记「需主责复核」。
  - LOW-2：Agent REST 直调**不传** `user=` ⇒ 文档类工具靠 `ctx.actor` 回查 `users.username`
    ⇒ **查不到就 fail-closed（不检索）** ⇒ 本轮**未改**该行为（不越界），但已实测登记为前置条件。
- **权限面不变**：端口层**不做**任何权限判定（判定仍在 A01 的 `entry_adapter` / `permission`）；
  密级闸、fail-closed、`DENIED` 不外抛等全部沿用。
- 无密钥 / 凭据硬编码；未外发业务内容；未连生产库；未连业务库。

---

## 8. 部署验证

- **未部署生产 / 未外发业务内容 / 未 push / 未开 PR / 未代签验收**。
- 测试环境：真实 PostgreSQL（`qa_metadata_test_v14a02`）+ 完整 FastAPI 链路（ASGITransport）
  + 真实 ORM / 唯一键 / 事务；外部 LLM / 检索 / Milvus / Neo4j 用替身或隔离命名空间。
- **回退演练仅测试环境执行**（逐入口切回，产物 [rollback-drill.csv](rollback-drill.csv)）。
- 产物：`shadow-diff.jsonl` / `persist-count.csv` **未重录** ⇒ 既有回放测试本轮**仍绿**
  ⇒ 当前行为 == 签入产物（**无漂移**）。
- **真实数据验证脚本**：本包**无**真实 SQL / DB 结构改动 ⇒ 按
  [开发流程规范](../../rules/开发流程规范.md) 不适用（**不涉及**真实业务表读写）。

---

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A02_Chat编排真实绑定与回退_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`
- 上游变更：[2026-12-16-v13-a02-p1-01](../2026-12-16-v13-a02-p1-01/summary.md) ·
  [2026-12-17-v14-a01](../2026-12-17-v14-a01/summary.md) · [2026-12-17-v14-d07](../2026-12-17-v14-d07/summary.md)
- 本包文档：[tasks.md](tasks.md) · [design.md](design.md) · [verification.md](verification.md) ·
  [rollback.md](rollback.md) · [event-contract.md](event-contract.md) · [rollback-drill.csv](rollback-drill.csv)
- Wiki：[Harness/wiki/procurement-knowledge.md](../../wiki/procurement-knowledge.md) §5.2 ·
  [Harness/wiki/operations-runbook.md](../../wiki/operations-runbook.md)（新开关表）
- Rules：[Harness/rules/测试规范.md](../../rules/测试规范.md) ·
  [Harness/rules/变更记录强制规范.md](../../rules/变更记录强制规范.md) ·
  [Harness/rules/开发流程规范.md](../../rules/开发流程规范.md)
- MEMORY：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-a02-chat-binding.md`

---

## 10. 本包提交

| 提交 | 内容 |
|---|---|
| `6eed6593` | feat(a02)：A02.01 四入口检索接进 RetrievalPort 契约（接线 + 阶段计数） |
| `30328e0b` | test(a02)：A02.01 四入口接线实测 |
| `61823956` | test(a02)：A02.02 执行号/尝试/证据绑定 + 重试 ≠ 新问答 |
| `f0635aac` | test(a02)：A02.03 断连 / 取消后迟到响应 / 旧基线对照 / 业务写入核对 |
| `90d6c45b` | test(a02)：A02.04 逐入口切回演练 |
| `f75bfa21` | style(a02)：lint 修正 |
| `5ac0ada1` | test(a02)：A02.04 回退演练产物（实跑生成） |

---

## 11. 结论（可交接 / 可验收 / 可启用）

| 维度 | 结论 | 依据 |
|---|---|---|
| **能否交接** | ✅ **能** | 代码已提交、档案六件套齐、逐项结论与复跑条件明确；跨包触碰已登记待主责复核 |
| **能否验收** | ⚠️ **本包范围内能；整体不能** | A02-C01–C04 本包范围 **PASS**；**正式联调待 G1/G2 签署 + P1-04 第四批交付**（总控 §1：不得替代签署、不得把模拟结果计入 G3）⇒ 见 [verification.md](verification.md) §7 |
| **能否启用** | ⚠️ **不能整体启用** | 开关**默认全关** ⇒ 上线即等价于旧行为（安全）；**要启用**需：① G1/G2 签署；② 正式联调复跑；③ 逐入口灰度（runbook 已写灰度顺序）；④ **CI 基线重算**（新增 4 个 integration 文件） |
