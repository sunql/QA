# INT-07 · V1.5 —— 验收证据

**基线** `00fd8735`　**分支** `feat/v15-int07`　**迁移 head** `0225`（唯一，零迁移）
**环境** `qa_metadata_test_v15d@localhost:5434`（专用空库）／Neo4j `bolt://localhost:7688`／
Milvus `qa_v15d` + `127.0.0.1:19531`（**死端口**，本包不需要真实 Milvus）
**纪律** 真实 PostgreSQL + 完整 API 链路；pytest **串行**（`/tmp/qa_pytest_lock.py`）；
未触碰生产；未代签。

---

## 1. 环境准备（可复现）

```bash
cd .worktrees/v15-d/backend
uv sync --frozen --extra dev                                   # exit 0
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v15d"
export DATABASE_URL="$TEST_DATABASE_URL"   # ⚠️ alembic 读 .env 的 DATABASE_URL；TEST_DATABASE_URL 对 alembic 无效
export TEST_NEO4J_URI=bolt://localhost:7688
export MILVUS_TEST_DB_NAME=qa_v15d
export MILVUS_URI=http://127.0.0.1:19531
.venv/bin/python -m alembic upgrade head   # exit 0 ⇒ 0225（唯一 head）
.venv/bin/python -m alembic heads           # ⇒ 0225 (head)
```

`.venv/bin/python -m ruff check <三个新文件>` ⇒ **All checks passed**。
`git diff --cached --check` ⇒ **无空白错误**（CSV 一律 LF，无 CRLF）。

---

## 2. 实测结果（逐批次 · 命令 / 退出码 / 通过数）

### 批次 ①　11 项矩阵既有判据（8 套件）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d07_layers.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_v13_d07_doc.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p103_dependency_contract.py
```

⇒ **67 passed**，**exit 0**（98.34s）。覆盖 J01/J02/J03/J04/J04b/J05/J06/J07/J08、X01/X02/X02b/X03
的既有判据节点 + D07 的 3 组拒绝层归属用例（M1/M2/M3 变异**沿用 V1.4**，本轮未改动该路径）。

### 批次 ②　引用导出 / 缓存撤权 / 历史归属 / 工具停用三层 / 运行可见性单测

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_a03_citation_export_and_revoke.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/integration/test_v14_d06_history_ownership.py \
  app/tests/integration/test_v14_d08_tool_disable_matrix.py \
  app/tests/unit/test_agent_run_visibility.py
```

⇒ **34 passed, 1 skipped**，**exit 0**（43.47s）。
跳过项 = `P103_V14_A03_EVIDENCE_DIR` 未设（不落交付物），**非失败**。
⇒ 覆盖 P-04（工具停用三层次，含**真实子进程**跨副本层）、P-05（缓存命中 + 撤权后策略版本失效）、
#269 组合版的历史与缓存面。

### 批次 ③　后台租约 / 失主拒写 / D05 legacy 撤权 / 会话守卫 / P0-08 C05

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_agent_orchestration_worker_claim.py \
  app/tests/integration/research/test_v14_c03_research_task_lease.py \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_08_c05.py
```

⇒ **83 passed**，**exit 0**（143.86s）。
⇒ 覆盖 P-02（编排租约：活跃任务不被接管 / 非 owner 不得续租 / 过期不可续 / 失主拒写）、
P-03（研究任务租约：失主不得覆盖 / 只被回收一次 / 续租失败不复活）、
J05/X02 的 **legacy 口径**、J07 的角色矩阵。

### 批次 ④⑤⑥　**本包新增** 3 个文件（13 条）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_int_07_run_visibility.py \
  app/tests/integration/test_v15_int_07_wiki_audit.py \
  app/tests/integration/test_v15_int_07_int05_rejection.py
```

| 文件 | 用例 | 单独跑结果 | exit |
|---|---|---|---|
| `test_v15_int_07_run_visibility.py` | 6 | **6 passed**（11.64s） | 0 |
| `test_v15_int_07_wiki_audit.py` | 5 | **5 passed**（15.77s） | 0 |
| `test_v15_int_07_int05_rejection.py` | 2 | **2 passed**（9.75s） | 0 |
| **三文件合并跑（最终态）** | **13** | **13 passed** | **0** |

### 2.1 合计

| 项 | 数 |
|---|---|
| **通过（passed）** | **197** |
| **跳过（skipped）** | **1**（`P103_V14_A03_EVIDENCE_DIR` 未设 ⇒ 不落交付物，**非失败**） |
| **失败（failed）** | **0** |
| **阻断性越权（越权内容被观察到外泄）** | **0** |

### 2.2 逐条新增用例 ↔ 断言

| # | 用例 | 关键断言 |
|---|---|---|
| N01 | `test_run_list_isolates_revoked_run` | 列表面 200；`finalAnswer == ISOLATED_HISTORY_CONTENT`；旧聚合值不再出现；**前置对照**（收窄前可见） |
| N02 | `test_run_steps_denied_after_full_revocation` | 轨迹面 **403**；`details.code == "TABLE_ACCESS_DENIED"`；响应体不含旧内容 |
| N03 | `test_run_steps_isolated_output_after_narrowing` | 轨迹面 **200**（会话级放行）+ 占位观测；**响应不含 `policyDependency`** |
| N04 | `test_malformed_dependency_snapshot_fails_closed` | 畸形 `policyDependency` ⇒ `finalAnswer` 被隔离（fail-closed） |
| N05 | `test_legacy_run_without_dependency_snapshot_keeps_answer` | 存量无依赖历史 ⇒ **维持既有口径（不隔离）**（口径哨兵，见 §3 D-04） |
| N06 | `test_admin_bypasses_revalidation` | admin 完全撤权后仍可见（刻意豁免） |
| N07 | `test_wiki_create_records_owner_but_no_audit_row` | `created_by_user_id == 操作人`；**无** `audit_log` 行（待决 D-05） |
| N08 | `test_wiki_update_without_dimension_records_no_operator` | 不带 dimension 的更新 ⇒ **无** `learning_feedback`、**无** `audit_log`（待决 D-05） |
| N09 | `test_wiki_update_with_dimension_records_operator` | `learning_feedback.feedback_user_id == 操作人`（已实现面） |
| N10 | `test_wiki_delete_writes_audit_row_with_actor` | 恰好一条 `audit_log` DELETE 行；`actor` 非空 |
| N11 | `test_any_authenticated_user_can_write_wiki_page` | 非 admin 用户可改可删；审计记真正操作人（待决 D-06） |
| N12 | `test_int05_rejection_code_mapping_contract` | 5 条拒绝逐条对照 (状态, 错误码, 类别)；**领域端口零调用** |
| N13 | `test_int05_wiki_write_surface_not_reachable_externally` | 外部 REST 无 Wiki 路由（404）；外部 MCP 清单无写工具；点名调用 `isError` + `SCOPE_INSUFFICIENT`；`wiki_page` 行未被改动 |

---

## 3. 待决项（本包**如实记录**，**不代签**）

| # | 待决 | 现状（实测） | 责任人 | 复跑条件 |
|---|---|---|---|---|
| D-01 | J04「数字按权限展示」vs 整条隔离 | 整条隔离（更严） | A 线 INT-03 + 签署人 | A 线交 J04 样本后复跑 `test_p0_09_v13_d07_doc.py` |
| D-02 | J07 治理角色不存在 | 治理读 = admin + 审计 | 签署人 | 角色落库后补角色矩阵用例 |
| D-03 | J08 消息侧「缺依赖一律隔离」口径 | 口径 A（沿用资产级） | 签署人 + 业务责任人 | 裁决后复跑 `test_p103_dependency_contract.py` / `test_p103_t02_legacy_baseline.py` |
| **D-04** | Agent 运行侧存量无依赖历史不隔离 | N05 实测 = 不隔离 | 签署人 + 业务责任人 | 裁决后改写 N05 断言并复跑 |
| **D-05** | Wiki 写工具审计缺口 | N07/N08 实测 = 无审计行 / 无操作人 | Wiki 治理线 + 发布负责人 | 方案批准后补「创建/更新必须留痕」断言 |
| **D-06** | Wiki 写面无角色门 | N11 实测 = 任意已认证用户可写删 | 业务责任人 + 发布负责人 | 门禁批准后补非授权用户写被拒用例 |
| **D-07** | 流式后续片段无撤权复查 | `chat_stream*.py` 零复查；边界由 `sensitive_access_gate.py:16-20` 声明 | 发布负责人 + 安全责任人 | 策略核定后补「中途撤权」用例 |

---

## 4. 恢复对账（T08）

| 场景 | 恢复前 | 恢复后（重跑关键正反例） | 审计保留 | 结论 |
|---|---|---|---|---|
| 导出交付前撤权（J05/X02） | PDF 已生成 | 交付前复核失败 ⇒ 403、**0 字节** | 撤权与审计行**保留**（本包未做任何清理） | ✅ |
| Agent 运行历史重验（#269） | 旧回答可见 | 完全撤权 ⇒ 403；收窄 ⇒ 占位；畸形依赖 ⇒ fail-closed | 步骤 `output_json` 保留结构（状态/计量字段） | ✅ |
| Wiki 写面 | 创建/更新/删除 | 删除有审计行；创建/更新的审计缺口**如实保留**（未擅自补） | `audit_log` / `learning_feedback` / `created_by_user_id` 均未被本包改动 | ✅ |
| 开放面 | 无凭据 / 过期 / 委托未启用 | 逐条拒绝码与契约表一致；**领域端口零执行** | `audit_outbox` 决策审计由生产代码写（本包未改） | ✅ |

**未覆盖的环境与角色**（明确列出）：

- **环境**：生产 / 预发（**未连**）、**真实多副本部署**（本机 compose 副本数 = 1）、
  **真实 Milvus**（本包用死端口，未跑依赖 Milvus 的用例）、
  **真实外部客户端凭据**（INT-05 只跑拒绝路径）。
- **角色**：非 admin 已认证用户（已覆盖）、admin（运行面豁免已覆盖）、
  **「经授权治理人员」（角色在仓库中不存在 ⇒ 覆盖不到，D-02）**、
  Wiki 侧**知识负责人/审核人**角色（不存在，D-06）。

---

## 5. 未跑 / 跳过的项（**单列**）

| 项 | 状态 | 原因 | 责任人 / 复跑条件 |
|---|---|---|---|
| A03 证据落盘那一条用例 | **跳过 1** | `P103_V14_A03_EVIDENCE_DIR` 未设 ⇒ 不落交付物 | 设置该环境变量后复跑 |
| 依赖真实 Milvus 的用例 | **未跑** | 本包不需要真实 Milvus（死端口） | 需要向量检索时在有真实 Milvus 的环境跑 |
| 真实多副本部署验证（D08 `REAL-MULTI-REPLICA`） | **未跑** | 本包不部署生产/多副本 | 两个及以上后端副本共享同一 PG + 受控窗口 |
| **独立门禁**（CI 之外的独立检查） | **未跑** | 需合并后按 B03-P0-06 口径执行 | 合并负责人 |
| **同版三轮** | **未跑** | 本包**不另跑三轮**（等 B 线 INT-08） | B 线交同版三轮记录 |
| 真实外部客户端的**成功路径** | **不可达** | 领域端口未绑定 + 委托开关默认关 | INT-04 交付已发布应用 + 测试身份 + 授权委托 |

---

## 6. 纪律核对（逐条自查）

| 项 | 状态 | 证据 |
|---|---|---|
| **未改 `baseline.csv`** | ✅ | `git diff --stat 00fd8735..HEAD -- Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` ⇒ **空** |
| **未触碰生产** | ✅ | 未连生产库；未部署；未改配置；**未轮换任何密钥**（`SECRET_KEY` 绝不轮换）；未改 `docker/`、未动 `system_config` |
| **未代签 G1～G5** | ✅ | `g1-checklist.md` §5 只给**签署建议**，标题明写「供签署人裁决，本包**不代签**」 |
| **生产未知项未写 0 / 未写成已核对** | ✅ | `prod-pending.csv` 13 行的生产状态全部是 `UNKNOWN` / `待用户吊销` / `待裁决` / `未核对` / `PENDING`，**无一项写成「已核对」或 0** |
| **未 push / 未开 PR / 未合并** | ✅ | `git log` 仅 3 个本地提交，分支 `feat/v15-int07` 仍与 `origin/main` 同点 |
| **零生产代码改动** | ✅ | `git diff --stat 00fd8735..HEAD -- backend/app` ⇒ 只有 3 个 `tests/integration/test_v15_int_07_*.py` |
| **零迁移** | ✅ | `alembic heads` ⇒ `0225 (head)`，与基线一致；本包无 DDL |
| **未重复开发各模块权限引擎** | ✅ | 只新增**测试**与**归档**；跨线需求以 R-01～R-07 交回上游（`g1-checklist.md` §6） |

## 7. CI 基线重算义务（**本包新增 integration 文件 ⇒ 需重算**）

| # | 新增文件 | 用例数 |
|---|---|---|
| 1 | `backend/app/tests/integration/test_v15_int_07_run_visibility.py` | 6 |
| 2 | `backend/app/tests/integration/test_v15_int_07_wiki_audit.py` | 5 |
| 3 | `backend/app/tests/integration/test_v15_int_07_int05_rejection.py` | 2 |
| | **合计** | **13** |

⇒ 按「integration 分片 = 排序后下标 mod 4」规则，这 3 个文件会让**其后文件归属轮转一位**
⇒ **需重算 CI 基线**。

**本包未改 `baseline.csv`**（纪律：交 **B 线 INT-08 / 合并负责人** 与当批其它新增文件
**一次**重算；**禁止**分批重算）。

重算命令见 `Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py`
用法与 `Harness/rules/测试规范.md`「目录分片稳定性 ④」。
