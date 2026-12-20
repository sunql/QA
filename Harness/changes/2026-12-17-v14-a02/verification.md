# 验证 —— A02 · V1.4（Chat 编排真实绑定与回退）

- **环境别名**：`v14-a02`
  - PostgreSQL：**`qa_metadata_test_v14a02`** @ `localhost:5434`（`qa-pg-a1` 隔离实例；**非** 5433 的开发库）
  - Neo4j：**`bolt://localhost:7688`**（`qa-neo4j-test` 隔离实例）
  - Milvus：`MILVUS_TEST_DB_NAME=qa_v14a02`（共享 Milvus ⇒ **只写隔离库**，未 drop `default`）
  - 业务源：**未连接**（采购只做脱敏只读演示）；未部署生产；未外发业务内容；未 push / 未开 PR
  - `alembic upgrade head` ⇒ **head = 0219**（ONT-03 已占 0219 ⇒ 本包**零迁移**）
- **代码版本**：分支 `feat/v14-a02`，基线 `8b443fae`，本包提交见 `summary.md` §5
- **样本指纹**：检索实现用**替身**（不连 Milvus / 不连外部模型）；业务库适配器用替身；
  真实 PostgreSQL 行（消息 / 用量 / 证据 / Agent / 用户 / 工具配置）全部真写真读
- **角色**：Chat 走 stub 头（`X-User-Id`）；Agent 走 `X-User-Id: test-admin` + `X-User-Roles: admin`
  （并在 `users` 表种真实用户行，见 §4 结论 3）

---

## 1. 起始套件（任务书 §5）

```bash
cd backend
suites=(app/tests/integration/test_p101_chat_event_baseline.py \
        app/tests/integration/test_p103_dependency_contract.py \
        app/tests/integration/test_v13_a02_p101_contracts.py \
        app/tests/integration/test_v13_a02_shadow_replay.py \
        app/tests/unit/test_v13_a02_execution_context.py)
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly "${suites[@]}"
```

| 时点 | 结果 | 退出码 |
|---|---|---|
| 改动**前**（基线） | **58 passed** in 46.88s | **0** |
| 改动**后**（+ 本包 5 个新文件） | **87 passed** in 51.98s | **0** |

⚠️ **pytest 串行**：同机有别的线在跑 ⇒ 一律经 `/tmp/qa_pytest_lock.py`（flock）执行。

---

## 2. 新增测试清单

| 文件 | 用例数 | 覆盖 |
|---|---:|---|
| `backend/app/tests/unit/test_v14_a02_retrieval_port_binding.py` | 10 | 开关形状 / 端口生效 / 总闸覆盖 / 阶段计数 / 执行号绑定 / 参数不丢 / 结果映射 |
| `backend/app/tests/integration/test_v14_a02_entry_retrieval_wiring.py` | 6 | **四入口**接线实测（Chat 同步 / Chat 流式 / Agent 直调 / 直接 API） |
| `backend/app/tests/integration/test_v14_a02_execution_binding.py` | 4 | 执行号/尝试/证据绑定 + 重试 ≠ 新问答 + 真实模型请求 vs 计量 + 重复请求 |
| `backend/app/tests/integration/test_v14_a02_cancel_disconnect.py` | 6 | 断连探测 / 取消后迟到响应 / 取消 ⇒ 无业务写入 / 旧事件基线对照 / 落库次数对照 |
| `backend/app/tests/integration/test_v14_a02_rollback_drill.py` | 3 | 逐入口切回矩阵（产物 `rollback-drill.csv`）+ 总闸 + 开关现读 |
| `backend/app/tests/integration/_v14_a02_support.py` | （支撑模块） | 四入口共用的观测装置（检索替身 / 阶段计数 / SSE 解析 / API 测试 app 夹具） |

**合计新增 29 个用例**，全部 **真实 PostgreSQL + 完整 API 链路**（HTTP → 路由 → 依赖 → service → 真实 PG）；
只有**检索实现**与 **LLM / 业务库适配器**用替身。

⚠️ **新增 integration 测试文件 3 个**（`test_v14_a02_entry_retrieval_wiring.py` /
`test_v14_a02_execution_binding.py` / `test_v14_a02_cancel_disconnect.py` /
`test_v14_a02_rollback_drill.py`，共 4 个）⇒ **CI 基线必须重算**（本批累计待重算）。

---

## 3. 回归（受影响路径）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_a01_entry_consumption.py \
  app/tests/unit/test_v13_a01_entry_cases.py \
  app/tests/unit/test_v13_a01_entry_adapter.py \
  app/tests/unit/test_v13_a01_review_fixes.py \
  app/tests/unit/test_v14_a01_role_boundary.py \
  app/tests/unit/test_chat_document_context.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_agent_tools_procurement_policy.py \
  app/tests/integration/test_p101_execution_id_entries.py \
  app/tests/integration/test_p103_t04_execution_link.py \
  app/tests/integration/test_p103_t04_claim_evidence_binding.py
```

| 结果 | 退出码 |
|---|---|
| **141 passed** in 57.67s | **0** |

⇒ A01 的入口消费用例（`monkeypatch.setattr(模块, "retrieveEntryEvidence", ...)` 替身缝）
**未破**（本包用 `retrievalFn=` 参数把调用方的模块级引用透传给绑定层 ⇒ 替身仍生效）。

- `git diff --check` ⇒ **exit 0**
- `ruff check`（本包**新增/改动**文件）⇒ 仅剩 `procurement_knowledge_documents.py` 路由签名上
  **既有**的 2 处 `B008`（`Depends` 在参数默认值里，**非本包引入**）；本包新增文件 **All checks passed!**

---

## 4. 四条入口的 RetrievalPort 接线实测

| 入口 | 入口路径 | 注入是否生效 | 计划检索次数 | 回答检索次数 | 计数键 | 执行号 |
|---|---|---|---|---|---|---|
| Chat 同步 | `POST /api/v1/chat` | **生效**（开关开 ⇒ 经协调器） | **1**（`forSql=True`，子问题 + 召回对象键） | **1**（`forSql=False`，原问题 + 无对象键） | `chat_sync:plan=1` / `chat_sync:answer=1` | 回答阶段 **有**；计划阶段 **无**（见结论 2） |
| Chat 流式 | `POST /api/v1/chat/stream` | **生效** | **1** | **1** | `chat_stream:plan=1` / `chat_stream:answer=1` | 回答阶段 **有**（= `done.executionId`） |
| Agent 直调 | `POST /api/v1/agents/{code}/run` | **生效** | 0（Agent 无计划阶段检索） | **1**（`entry=agent`） | `agent:answer=1` | **有**（= 响应 `executionId`） |
| 直接 API | `POST /api/v1/procurement/knowledge/documents/search` | **生效** | 0 | **1**（`entry=api`） | `api:answer=1` | 入口级执行上下文（`ENTRY_API_KNOWLEDGE`），无会话 ⇒ 号为空 |

**结论 1 —— 计划与回答检索确实是两次**（不是一次）：两阶段的问题文本与对象键不同 ⇒
协调器的共享缓存**不命中** ⇒ 计数如实记 2 次（不假装共享）。

**结论 2 —— 计划阶段的检索没有执行号**：`beginExecution` 在 **EXECUTE 阶段**才取号
（`chat_service.py` 的 `with executionStage(STAGE_EXECUTE): beginExecution(...)`）⇒
计划检索发生在取号之前 ⇒ 痕迹 `executionId=None`；回答阶段检索在取号之后 ⇒ 挂上本轮号。
本轮**不**改取号时机（会破坏「无数据执行 ⇒ `executionId` 为 null」的既有契约与旧基线）⇒ 登记为口径。

**结论 3 —— Agent 直调的身份链**：`POST /agents/{code}/run` **不传** `user=` ⇒
工具侧密级闸靠 `ctx.actor` 回查 `users.username`（`buildCurrentUserForUserId`）⇒
**查不到就 fail-closed（不检索）**。本轮实测：未种用户行时检索**一次都没发生**；
种了真实 `users` 行（`username=test-admin`, `enabled=true`）后才跑通检索 ⇒
⇒ **这是 Agent 入口文档类工具能否检索的前置条件**，已登记。

**结论 4 —— 开关关闭时行为逐字不变**：参数与调用点与改动前一致（**只多一次计数**）；
事件序、响应体、响应头、落库次数全部一致（见 §5、§6）。

---

## 5. 验收矩阵（任务书 §4）

| 用例 | 条件与动作 | 判定依据 | 结果 | 证据 |
|---|---|---|---|---|
| **A02-C01** | 同请求并发重放 | 只有一次逻辑回答落库，计量按实际调用 | **PASS** | `test_repeated_request_does_not_duplicate_messages`：同 `Idempotency-Key` 两次 ⇒ 同一执行号、assistant 行 **1** 条、消息 **2** 条（1 user + 1 assistant）、计量不重复 |
| **A02-C02** | 流式客户端提前断开 | 停止后继工作且无成功尾事件 | **PASS（部分：断连的 HTTP 层模拟不可得）** | `test_cancel_during_sql_stops_later_model_calls_and_writes_nothing`（取消后**不再调模型**、无 `done`、消息/查询状态/证据全 0）+ `TestDisconnectWatcher`（真实 watcher 置位/不置位）；⚠️ `httpx.ASGITransport` 只在响应结束后发 `http.disconnect` ⇒ 中途断连**无法**在 HTTP 层模拟（已登记） |
| **A02-C03** | 四入口独立运行 | 执行号可贯通检索、证据和用量 | **PASS** | §4 表格 + `test_evidence_message_usage_share_execution_id`（检索痕迹 / 消息 / 证据 / 用量 **同一把号**） |
| **A02-C04** | 候选超时切回 | 旧入口可用且没有重复消息 | **PASS** | `rollback-drill.csv`：四入口逐个切回 ⇒ 下一次请求即旧路径、落库次数一致；⚠️ 「候选超时」本身（统一编排超时）属 A01 侧，本包只验**切回**动作 |

**原包回归边界**

| 边界 | 结果 | 证据 |
|---|---|---|
| 同步 / 流式 / Agent / 直调 API 各自对外执行号与持久化记录一致 | **PASS** | `test_v13_a02_p101_contracts.py`（既有，**未改断言**）+ 本包 §4 |
| 断流取消无后续工具调用 | **PASS** | `test_cancel_during_sql_stops_later_model_calls_and_writes_nothing`（模型调用停在 2 次）+ 既有 `test_cancel_stops_l4_model_and_tools` |
| 重复请求无重复消息与业务写入 | **PASS** | A02-C01 |
| 依赖变更后续问重新核权 | **PASS**（既有） | `test_p0_08_c05`（403 且不泄内容）—— 本包未改该路径 |
| 旧客户端可以忽略新增字段 | **PASS**（既有） | `TestV1303OldClientCompatibility`—— 本包**未新增任何响应字段** |
| 开关关闭回到旧事件顺序，保留计量和权限检查 | **PASS** | `test_event_order_matches_legacy_baseline_with_port_switch` + `test_persist_counts_identical_with_and_without_port_switch` + 既有 `TestV1304LegacySwitchOff` |

---

## 6. 业务写入核对（断连 / 取消 / 重复请求）

| 场景 | `session_message` | `session_query_state` | `evidence` | `session_token_usage` |
|---|---|---|---|---|
| 正常单轮（Chat 同步） | 2（1 user + 1 assistant） | 1 | 0（替身适配器不落证据；真实链路会落 `SQL_QUERY`） | 4 行（plan+sql / chart / answer …） |
| 执行期取消 | **0** | **0** | **0** | 仅**实际发生**的调用（不补记） |
| 取消后迟到响应 | 同上（无成功消息） | 0 | 0 | 同上 |
| 同 `Idempotency-Key` 重复投递 | **2**（不增） | 1（不增） | 0（不增） | **不增**（计量按实际调用） |
| 切回旧路径（开关 1→0） | 与候选路径**逐项一致** | 一致 | 一致 | 一致 |

⚠️ **计量诚实性**：取消那一轮**只**记已测得的调用；断连时刻未完成的答复 token
（只在 `isDone` 终块到达）**不补记**（既有口径，见 `chat_stream_persist.py` 的说明）。

---

## 7. 未执行 / 外部待验

| 项 | 状态 | 原因 | 复跑条件 / 命令 |
|---|---|---|---|
| 正式联调（G1/G2 已核验候选 + 第四批 P1-04 实际交付 + G3 回归证据） | **未执行** | G1/G2 **未签署**；P1-04 第四批交付未到位 ⇒ 总控 §1 明确「不得替代签署、不得把模拟结果计入 G3」 | 签署后：① 重跑本目录 §1/§3 两组套件；② 用签署版 G1/G2 候选替换替身重跑 `test_v14_a02_entry_retrieval_wiring.py`；③ 把 G3 回归证据交 D07 |
| 真实 Milvus / 真实 embedding 下的检索命中与耗时 | **未执行** | 本轮检索实现用替身；Milvus 共享实例 ⇒ 少插向量（flush 配额 0.1 qps） | `MILVUS_TEST_DB_NAME=qa_v14a02` + 去掉 `installRetrievalSpy` 后重跑 |
| 真实业务库（Oracle）下的采购只读演示 | **未执行** | 本包不连业务库；采购只做脱敏只读演示 | 演示窗口另行安排（只读、限行、留痕） |
| 生产冒烟 / docker compose | **未执行** | 本包不部署生产 | 发版窗口 |
| 全量 unit 套件 | **未执行** | 仓库已知 IO 挂起 ⇒ 全量 unit **不作门禁** | — |
| 覆盖率（全量） | **未执行** | 本机未跑全量覆盖率（CI 分片给出，80% 门槛不变） | CI |

---

## 8. 证据文件

| 文件 | 内容 | 生成方式 |
|---|---|---|
| `rollback-drill.csv` | 逐入口切回记录（入口 / 版本 / 恢复耗时 µs / 残余缓存 / 是否双写） | **实跑生成**（`V14_A02_WRITE_ARTIFACTS=1`），默认模式断言产物 == 当前行为 |
| `event-contract.md` | 专项交付：检索阶段 / 端口 / 计数的对外契约（给 A03 / A05） | 本包编写 |
| `../2026-12-16-v13-a02-p1-01/shadow-diff.jsonl` | 七场景 × legacy/candidate/shadow 归一化 diff | **既有产物**；`test_v13_a02_shadow_replay.py` 本轮**仍绿** ⇒ 当前行为 == 签入产物（**未漂移**） |
| `../2026-12-16-v13-a02-p1-01/persist-count.csv` | 每场景每模式持久化计数 | 同上（未漂移） |

⚠️ **未重录** `shadow-diff.jsonl` / `persist-count.csv`：本包改动**默认关** ⇒ 旧产物仍然成立
（既有回放测试断言「当前行为 == 签入产物」，本轮 **passed** ⇒ 无漂移）。
