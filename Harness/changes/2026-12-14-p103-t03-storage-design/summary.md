# P1-03.T03 设计存储 — 汇总（设计稿）

任务书（P1-03 T03）：

> 基于现有表评估兼容扩展或关联表；只存最小依赖和摘要，必要时加唯一键及版本索引。
> 扩展先行、兼容双读、延迟清理。
>
> **完成判据**　迁移可重复在空库与旧副本验证，旧读者保持兼容，失败不会发布无来源关键结论。

基线：`origin/main` = `d4dfb459`（P1-03.T01 + J03 已合）。
上游：P1-03.T02（PR #193）记录了「引用在四条生成链路上何时丢失」与三个
残余面；本设计按其结论收口。

---

## 0. 结论先行

- **一律扩展现有表，不建关联表。** 三个缺口都能用「现有表 + 可空新列」补上；
  新建关联表会引入**第二份事实**（同一个执行号存两处 ⇒ 漂移）。
- **连接键是「执行号」（execution id），不是 message_id。** 决定性约束：
  **证据行在执行时落库，消息行在轮次末落库** ⇒ 执行那一刻拿不到 message_id
  ⇒ 只能用执行号连接。
- **执行号统一为 UUID**：单步自建（执行时生成，ContextVar 传递），
  多步**复用 `multi_step_run.id`**（T01 契约夹具已预留
  「多步 run id」）。
- **迁移只加列 + 建索引，绝不回填。** 回填「当前策略算出的指纹」=
  判据 A 明令禁止的伪造 ⇒ 存量行永远是 unknown（不可证），只能标记。
- **新列全部可空** ⇒ 旧读者零影响；新读者遇 NULL ⇒ 语义 = unknown，
  与 T02 的状态口径一致 ⇒ 不会「缺列 ⇒ 误判为已收窄/已放行」。

## 1. 现状盘点（只列与证据链相关的列）

| 表 | 现有（证据链相关） | 缺 |
|---|---|---|
| `session_message` | `sql_generated` / `chart_option` / `table_option` / `steps_snapshot` / `citations`；0209 起的 `policy_fingerprint` / `policy_version` / `policy_assets` | **执行号**；制度解释的来源（T05 维度） |
| `session_query_state` | `last_sql` / `last_plan` / `recent_rounds`(JSONB) / `last_result_columns` / `datasource_version` / `semantic_release_id`；唯一键 `(user_id, datasource_id, session_id)` | **执行时指纹**（⇒ 续问路径判不了收窄）；**最后一轮的执行号** |
| `evidence` | `claim_id`(→`knowledge_claim`) / `source_type` / `source_id` / `page_number` / `content_hash` / `payload{sql,result_hash,row_count,execution_time_ms,datasource_id}` / `session_id` | 与「哪条回答 / 哪次执行」的关联 |
| `nl2sql_wiki_trace` | 计划阶段 wiki 规则注入：`question` / `ontology_*` / `chunk_id` / `prompt_position` / `injected_chars` / `score` / `session_id` | 与消息/执行的关联（**只覆盖计划阶段**，非制度解释） |
| `multi_step_run` | `id`(UUID) / `session_id` / `question` / `status` / `version` / `idempotency_keys` | 与消息的关联（**天然的执行号候选**） |
| `multi_step_step` | `run_id` / `step_index` / `sql` / `sql_hash` / `data` / `chart_option` / `attempt_count` | 每步的执行时指纹 |
| `knowledge_claim` | 结论实体：`claim_text` / `claim_type` / `subject_id` / `predicate` / `object_value` / `confidence` / `page_id` | —（**「一条结论多证据」已由 `evidence.claim_id` 支持**） |

## 2. 三个缺口 × 「扩展 vs 关联表」的取舍

### 缺口 ①：证据 ↔ 回答的关联

| 选项 | 做法 | 评价 |
|---|---|---|
| A. 新关联表 | `message_evidence(message_id, evidence_id, role)` | ✗ **同一事实存两处**（执行号既在 `evidence` 又在关联表）⇒ 漂移；且 message_id 在执行时拿不到 |
| B. 扩展 `evidence` | 加 `execution_id` | ✅ 一个连接键一处存；NULL 可空 ⇒ 旧行兼容 |

⇒ **选 B。** 「一条结论多证据」本来就由 `evidence.claim_id`（多行 → 一个 claim）
支持，**不需要**新的关联表；「一条证据供多个结论」则是同一 `evidence` 行被多个
claim 引用 ⇒ 需要 `evidence` ↔ `knowledge_claim` 多对多 —— **本批不扩**，
留待 T04（记录事实）按需决定。

### 缺口 ②：执行号本身

- **多步**：`multi_step_run.id` 已是稳定 UUID ⇒ 直接当执行号
  （T01 契约夹具 `executionId` 的注释就写着「多步 run id 预留」）。
- **单步**：目前一次 SQL 执行是**匿名事件**（证据行写完就散）⇒ 需要新号。
- **生成点**：与执行守卫的判定快照同一个位置（`data_access_guard` 判定通过处）
  ⇒ ContextVar 传递 ⇒ 证据落库处与消息落库处都取得到。
- **号的形式**：UUID（与 `multi_step_run.id` 同族，避免两种 id 语义）。

⇒ **结论：统一执行号 = UUID。单步自建，多步复用 run id。**

### 缺口 ③：续问路径的执行时指纹

`stateForPrompt` 的 `last_sql` 兜底分支与 `recent_rounds` 分支拿不到指纹
（`session_query_state` 上没有这一列）⇒ 收窄判定被跳过。

⇒ **扩展 `session_query_state`**：加 `policy_fingerprint`（最后一轮的）
与 `last_execution_id`。
※ 只存**最后一轮**：`recent_rounds` 是 JSONB，往里塞每轮指纹会让该列膨胀；
且「上一轮」才是续问真正会注入的那一轮（T02 已确认主路径走
`lastAssistant`，带指纹）。

## 3. 设计（最小依赖 + 摘要）

### 3.1 新增列（全部可空）

| 表 | 列 | 类型 | 说明 |
|---|---|---|---|
| `session_message` | `execution_id` | `UUID` | 该 assistant 行对应的执行号（单步自建 / 多步 = `multi_step_run.id`） |
| `evidence` | `execution_id` | `UUID` | 证据 ↔ 执行 ↔ 回答的连接键 |
| `session_query_state` | `policy_fingerprint` | `String(16)` | 最后一轮的执行时指纹（续问判收窄用） |
| `session_query_state` | `last_execution_id` | `UUID` | 最后一轮的执行号 |

> 为什么不在 `evidence` 上加 `message_id`：证据在**执行时**写、消息在**轮次末**
> 写 ⇒ 执行时 message_id 还不存在 ⇒ 只能事后回填，而回填需要「同一轮的唯一
> 标识」——那正是执行号。

### 3.2 唯一键与索引

| 表 | 键 | 用途 |
|---|---|---|
| `session_message` | UNIQUE `(session_id, execution_id)` | 同一执行只落一条 assistant 行 ⇒ **重复投递幂等**（T06 的幂等要求有了落点） |
| `evidence` | INDEX `(execution_id)` | 按执行取证据（续问 / 证据详情 / 审计） |
| `session_query_state` | INDEX `(last_execution_id)` | 按执行号反查会话状态 |

> `session_query_state` 已有唯一键 `(user_id, datasource_id, session_id)`
> ⇒ **不新增** session 级唯一键。

### 3.3 兼容双读

| 读者 | 遇到旧行（NULL） | 遇到新行 |
|---|---|---|
| 旧版本应用 / 不认新列的代码 | 新列不存在 ⇒ 不受影响 | — |
| 新代码 | `execution_id IS NULL` ⇒ **unknown（不可证）**，按 T02 口径**不放行也不误判** | 正常判 |

⇒ 新列**全部可空 + 无 NOT NULL / 无 CHECK 依赖** ⇒ 加列本身对旧读者零影响。

### 3.4 延迟清理

- 孤儿（有 `evidence.execution_id` 但无 `session_message.execution_id`，或反之）
  **不立即删** ⇒ 保留窗口 ≥ 一个审计周期，清理只删**超过保留期**的行。
- 清理**不按「无引用就删」**执行 ⇒ 避免「证据刚写、消息还没落」的窗口被误删
  （证据先写、消息后写 ⇒ 存在**天然窗口**！）。

### 3.5 迁移形状

```
0210_evidence_execution_link
  session_message      + execution_id UUID NULL
  session_query_state  + policy_fingerprint VARCHAR(16) NULL
                      + last_execution_id UUID NULL
  UNIQUE (session_id, execution_id) ON session_message   ← NULL 行不参与唯一性（PG 语义）
  INDEX (execution_id) ON evidence
  INDEX (last_execution_id) ON session_query_state
```

- **纯加列 + 建索引 ⇒ 可逆、可重跑**（`downgrade` 只删索引与列）。
- **不回填任何数据**（见 §4）。
- PG 的 UNIQUE 把 NULL 视为互不相等 ⇒ **旧行（NULL）不受唯一约束影响** ⇒
  加唯一键不会因存量重复而失败。

## 4. 迁移可重复性（完成判据的前半）

| 场景 | 验证方式 |
|---|---|
| **空库** | `alembic upgrade head` 从零跑通（`alembic check` 绿） |
| **旧副本** | 0209 状态的库 → upgrade 0210 → downgrade → upgrade（幂等），exit 0 |
| **唯一键不炸存量** | 旧行 `execution_id` 全 NULL ⇒ UNIQUE 不生效 ⇒ upgrade 不失败 |
| **迁移不写数据** | 迁移脚本内**无** `UPDATE` / `INSERT`（只 `op.add_column` / `op.create_index`）⇒ 用 AST/文本守卫钉住 |

⇒ 由此同时满足「旧读者保持兼容」（可空加列）与
「**失败不会发布无来源关键结论**」（迁移不产生任何「看起来有来源」的数据）。

## 5. 「失败不会发布无来源关键结论」的实现口径

| 情形 | 语义 |
|---|---|
| 执行号生成失败 | 该条回答的 `execution_id` 为 NULL ⇒ 证据**不可绑定**到该回答 ⇒ 不得标「已证实」 |
| 指纹未记录（存量 / 无身份 / 无执行） | `policy_status = unknown`（**不可证**）⇒ 按 T01 既定决策**不改放行**，但**不得**被标为已证实 |
| 证据存在但消息行缺失（写入中途失败） | 证据**待绑定**（`execution_id` 有、消息行无）⇒ 延后绑定，不删除（见 §3.4） |

⇒ 「已证实」这个标记**只能在证据与结论都绑上之后**打；绑定不上 ⇒ 「缺证」
单列（T07 的判据）。

## 6. 本批不做（留给后续）

- **不建 `message_evidence` 关联表**（见 §2 缺口 ①）。
- **不扩 `evidence ↔ knowledge_claim` 的多对多**（T04 的「一条证据供多个结论」）。
- **不写 `execution_id` 的写入链**（生成点 / ContextVar / 落库）—— 那是 **T04
  记录事实**的范围；本批只把**存储形状**定下来（列 / 键 / 索引 / 兼容策略）。
- **不碰制度解释来源**（chunk / document / 页码 / 坐标）—— 那是 **T05 定位原文**。
- **不改 `nl2sql_wiki_trace`**（它只覆盖计划阶段，且与制度解释不同源）。
- **不把执行号做成「每步一个」**：多步的逐步指纹随 T04 一并裁决（行级单指纹
  覆盖不了全部步骤 ⇒ T02 已把这类回答标为 unknown）。

## 7. 待验证（本批后续任务要跑的）

1. 空库 upgrade / 旧副本 upgrade→downgrade→upgrade（exit 0）。
2. `alembic check` 绿。
3. 唯一键在存量 NULL 行上的行为（不炸）。
4. 「迁移无 INSERT/UPDATE」守卫。
5. 旧读者兼容：新列可空 ⇒ 旧代码路径逐字不变（回归 T01/T02 套件）。

---

## 附：与上游任务的关系

| 任务 | 交付 | 本设计如何承接 |
|---|---|---|
| P1-03.T01 | 三列快照（0209）+ 契约夹具 | 沿用；本批在其上补**执行号**与**续问指纹** |
| P1-03.T02 | 证据丢失地图 + 三态标记 + 三个残余面 | 缺口 ①②③ **正是** T02 登记的三个残余面 |
| P1-03.T04 | 写依赖快照、数字↔执行、指标版本 | 本批给出存储形状 |
| P1-03.T05 | 原文定位（页码/坐标/哈希） | 本批只留列位，不定来源形状 |
| P1-03.T06 | 幂等 / 预览 / 缓存消费当前授权 | `UNIQUE(session_id, execution_id)` 是幂等落点 |
| P1-03.T07 | 缺证拒答单列 | §5 的语义 |
