# B02 · 验证（verification）

> 只登记真实执行命令、退出码与结果；mock/替身/未跑逐项标注，不把 SKIP/BLOCKED 当 PASS。
> 共同条件：基线 `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`；分支 `feat/b02-fusion-permission-rules`；
> 测试库 `qa_metadata_test_b02@localhost:5434` + Milvus `qa_b02_test`（**未用 D01 库跑 pytest，避免 TRUNCATE 身份**）；
> 共享 `5433` 仅只读；Milvus 写作仅在隔离库 `qa_d01`/`qa_b02_test`。

## 1. 静态检查

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `ruff check` 9 个变更/新增 py 文件 | 0 | All checks passed! |
| `python -m py_compile` 6 个生产 py 文件 | 0 | compile-ok |
| `git diff --check` | 0 | 无空白错误（见 §6） |

## 2. 单测 + 集成（真实 PostgreSQL）

命令（在 `.worktrees/b02/backend`，经 `qa_pytest_lock.py` 加锁）：

```bash
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_b02 \
MILVUS_TEST_DB_NAME=qa_b02_test TEST_NEO4J_URI=bolt://localhost:7688 \
python3 ~/.qa-tools/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v10_b02_identity_and_rules.py \
  app/tests/unit/test_v15_int03_roster.py \
  app/tests/unit/test_v15_int03_generation.py \
  app/tests/unit/test_v14_b04_registry_invalidation.py \
  app/tests/unit/test_business_db_pool_readonly.py \
  app/tests/integration/test_v10_b02_identity_resolution.py \
  app/tests/integration/test_v10_b02_modeling_review_decided_time.py \
  app/tests/integration/test_v15_int03_fusion.py
```

| 时点 | 范围 | 退出码 | 结果 |
|---|---|---:|---|
| 首轮（组合） | 上述 8 文件 | 1 | **141 passed, 1 skipped, 1 failed**。失败项=`test_v10_b02_identity_and_rules.py::test_runner_evalUser_no_fabricated_identity_source_guard`：守卫测试把 `_evalUser` **docstring** 里的旧实现说明（含 `dbUserId=0` 字样）误判为代码；已改为剥离 docstring 后断言代码体不含 `CurrentUser(`/`dbUserId` 且调用 `resolveEvalUser`（**测试口径修正，未降级断言**）。日志 `artifacts/pytest-b02-first-run.log` |
| 重跑（守卫修正后） | `test_v10_b02_identity_and_rules.py` | 见 §2.1 | 见 §2.1 |

- skipped 1 = 既有 `test_v15_int03_fusion.py::TestRealModelFusion`（未配 `V15_INT03_MODEL_*`，非本包引入）。
- 集成用例均走真实 PG（`dbSession`）+ 真实服务/API；`test_v10_b02_identity_resolution` 4 passed；
  `test_v10_b02_modeling_review_decided_time` 1 passed；`test_v15_int03_fusion` 既有 18 passed/1 skipped。

### 2.1 守卫修正后重跑

- 单文件重跑（守卫修正 + 新增规则/身份边界用例 + 安全审查修订后）：
  `test_v10_b02_identity_and_rules.py` → **24 passed**（退出码 0，16.66s）。
- 组合最终回归（8 文件；含集成 identity 多角色投影 / modeling merge+void decided_time / 既有 fusion）：
  **148 passed, 1 skipped, 1 warning in 68.93s（exit 0）**；日志 `artifacts/pytest-b02-final.log`。
  skipped 仍为既有 `TestRealModelFusion`（未配模型凭据）。

## 3. 真实身份矩阵（O-12 / R17-N2）

命令：`tools/verify_identity_matrix.py --base-url http://127.0.0.1:18001 --map identity-map.json --out-json deliverables/identity-matrix-live.json --out-csv deliverables/identity-matrix-live.csv`
（口令只经 `/tmp/qa_d01/d01.env` 环境变量注入，证据无口令/token）

| 身份 | evalUser 解析（真实 DB） | JWT `/auth/me` roles/组织 | 管理面 `/api/v1/users` | 数据源内省 | 结论 |
|---|---|---|---|---|---|
| purchaser → `d01_buyer_proc` | dbUserId=4, roles=`d01_buyer_proc`, org=`d01_org_proc` | 一致 | 403 | 200 | PASS |
| legal → `d01_legal_proc` | dbUserId=5, roles=`d01_legal_proc`, org=`d01_org_legal` | 一致 | 403 | 400 | PASS |
| user → `d01_user_plain` | dbUserId=6, roles=`d01_user_plain`, org=`d01_org_plain` | 一致 | 403 | 400 | PASS |
| reviewer → `d01_reviewer_b` | dbUserId=7, roles=`d01_reviewer`, org=`d01_org_review` | 一致 | 403 | 400 | PASS |
| admin → `d01_admin_a` | dbUserId=2, roles=`admin`, org=`d01_org_admin` | 一致 | 200 | 200 | PASS |
| 未映射 `role=purchaser;org=A+B` | `IDENTITY_UNMAPPED` | — | — | — | PASS（负例） |
| 未映射 `role=purchaser;org=A;user=甲` | `IDENTITY_UNMAPPED` | — | — | — | PASS（负例） |
| 撤权（admin_a 摘 `d01_buyer_proc` 角色） | `IDENTITY_ROLE_REVOKED` | roles=[] | 403 | 400 | PASS（负例） |
| 回滚（重新授予角色） | 恢复 `d01_buyer_proc` dbUserId=4 | — | — | — | PASS |

证据：`deliverables/identity-matrix-live.json`（`summary`：`identitiesPass=5/5`、`unmappedPass=2/2`、`revocationPass=true`、`restoreOk=true`）、`deliverables/identity-matrix-live.csv`。

## 4. 规则合同（O-11）

命令：`tools/verify_rules_contract.py --r13-file Harness/changes/2026-12-27-v152-r13/approved-rules.json --out-dir artifacts`

- **R13 真实文件**：`rulesCount=0`，`issueCodes=['EMPTY_RULES']`，`passed=False` ⇒ **不通过**（业务未批准；不代签）。
- 合成 11 例 + 真实例 = **12 例，失败 0**（退出码 0）：
  - `valid-active`：active=1/passed=True；
  - `expired` → `EXPIRED`、`not-yet-effective` → `NOT_YET_EFFECTIVE`；
  - `conflict-overlap` / `conflict-duplicate-version` → `CONFLICT`（active=0）；
  - `revoked-top-level` / `revoked-entry-level` → `REVOKED`（active=0）；
  - `invalid-revocation-non-utc` → `INVALID_REVOCATION`（active=0）；
  - `missing-six-fields` → `MISSING_FIELDS`；`invalid-utc-window` → `INVALID_UTC_WINDOW`；
  - `plain-string-draft-list` → `INVALID_SHAPE`。
- 证据：`artifacts/r13-real-validation.json`、`artifacts/rules-contract-summary.json`、`artifacts/rules-contract-summary.csv`、`artifacts/rules-cases/`。

## 5. 真实检索 + 版本关联 + 权限负例（O-13）

命令：`tools/real_retrieval_evidence.py --map identity-map.json --out artifacts/real-retrieval.json`
（共享 5433 只读 + MinIO 只读 + 隔离 qa_d01 Milvus；真实 oMLX `bge-m3-mlx-8bit` 1024 维；证据不含正文/chunk_text）

| 项 | 结果 |
|---|---|
| 文档（真实源，复制到隔离库） | `DOC-EVAL-001` L1（1 block / 2 chunk / 1 页）；`DOC-EVAL-002` L2；`DOC-EVAL-003` L3（2 block / 3 chunk / 2 页） |
| MinIO 版本关联 | 3/3 `object_exists=true`、`size_matches=true`、`sha256_matches=true`（只读） |
| Milvus default 库存 | 7 个集合（ontology_* / query_embeddings）；**无 `document_embeddings` / `document_embeddings_v2`**（缺索引事实） |
| Milvus qa_d01 | 新建 `document_embeddings_v2`；queryRows=14（3 份 doc × 新旧版本）；default 未写 |
| 真实召回（query=`预付款比例与逾期交货扣款比例`, topK=10） | 采购/法务/普通：各命中 2 条，全部 L1（DOC-EVAL-001），L2/L3 零命中；管理员命中 5 条含 L1/L2/L3 |
| topK/版本/anchor | 命中含 version_id/index_run_id/parse_run_id/chunk_sequence/page_number/block_ids；`anchors_ok` 全 True（与隔离库 document_block locator 对账） |
| 旧版本负例 | 旧 SUPERSEDED 版本/旧 index_run 提前写入 Milvus；检索按 `published_index_run_id` 过滤 ⇒ `old_version_leak=[] / zero_leak=true` |
| 撤权负例 | `ai_context_enabled=false` ⇒ 命中 0、无泄漏（`zero_leak=true`）；恢复后正常 |
| 缺发布指针负例 | `published_index_run_id=NULL` ⇒ 命中 0（fail-closed，`fail_closed=true`）；恢复后正常 |
| 证据 | `artifacts/real-retrieval.json`（退出码 0；`失败 0`） |

mock vs 真实区分：R17/运行器的 `policySearchStub` 只替换「向量召回」；本节**未安装任何 stub**，
直接走生产 `RagService.searchDocuments`（`DOCUMENT_VECTOR_COLLECTION=v2`）+ `searchProcurementDocuments`
（真实 embed → 真实 Milvus qa_d01 → 生产指针/密级/目录闸）。拒绝/缺指针/撤权/旧版本/无授权结果均明确。

说明：正式 40×4 复跑仍受业务批准（0/40）阻塞，见 `baseline.md`。

## 6. O-14 授权快照分母（只读对账）

命令：`D01_SHARED_PG_URL=<只读共享库> tools/o14_snapshot_denominator.py --out artifacts/o14-snapshot-denominator.json`（退出码 0）

- 固定真值集 `PROCUREMENT_TRUTH`：11 条（OBJECT 3 / PROPERTY 6 / TERM 2）；
- int-03 固定快照：3 表 / 13 列 / 2 外键 = 18 项；真值覆盖 7 列 / 0 外键；
- 共享真实 run #325（只读）：`table_names` 20 张表 ∩ `metadata_snapshot` = 20 表 / 848 列 / 0 外键 = 868 项；
  16 条真实候选 sourceRefs 覆盖 10 表 / 9 列；快照分母未覆盖 10 表 + 839 列；
- 真值分母打分：`totalRecommended=16 / totalCorrect=1 / totalMissed=10 / totalFalsePositive=15`；
- **结论**：遗漏分母仍是真值集而非授权快照 ⇒ **未对齐（O-14 BLOCKED：业务 + C4 版本化真值名册）**；
  `buildBaseline(truth=...)` 注入点已存在，业务名册就绪后可无代码重构复算。
- 证据：`artifacts/o14-snapshot-denominator.json`。

## 7. O-15 真实人拒绝

命令：`tools/o15_real_rejection.py --base-url http://127.0.0.1:18002 --out artifacts/o15-real-rejection.json`（退出码 0）

- 真实候选来源：共享 5433 `modeling_run` 最新运行（#325，16 候选）复制到 D01 隔离库（新 id；discovery_source 授权根镜像仅用于读面可见性）；
- 非 admin 负例：`d01_buyer_proc` POST reject ⇒ **403**，候选状态不变；
- 真实驳回：`d01_admin_b` POST `/api/v1/ontology-modeling/candidates/17/reject`（fresh copy id=17）⇒ **200 REJECTED**；
- 真实 PG 回读：`decided_by=d01_admin_b`、`decided_time` 非空（修复前为 NULL）、REJECTED 事件 + snapshot；
- baseline：`decided` 0→**1**、`adopted=0`、`adoptionRate=0.0`；
- 证据：`artifacts/o15-real-rejection.json`。

## 8. O-17 跨库运行链安全

命令：`tools/o17_crossdb_security.py --out artifacts/o17-crossdb-security.json`（退出码 0）

- SQL 守卫 15/15：允许 SELECT/WITH；拒绝 INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE、多语句、`FOR UPDATE`、CTE 隐藏写、`INTO OUTFILE`、MySQL 可执行注释、SLEEP/BENCHMARK 时序侧信道；
- 真实 MySQL 只读（`127.0.0.1:3306/wms_demo`，`qa_readonly`）：`SELECT 1 AS ok` → `[{"ok":1}]`；可见 3 表；未执行写动作；
- `SHOW GRANTS FOR CURRENT_USER()`：`GRANT USAGE ON *.*` + `GRANT SELECT ON wms_demo.*`（仅 SELECT，最小权限）；
- 超时包装：慢依赖替身下 `execute_read_only` 抛 `TimeoutError`（0.201s > 0.2s 阈值），fail-closed（明确标注替身非真实库延迟）；
- D01 引用（只读）：`mysql_readonly_probe` 写探针 INSERT/UPDATE/DELETE/CREATE 全部 1142；
  `business_datasource_connectivity` Oracle 19.29 / SRM-TH-01 MySQL 8.0.34 连通；
- **Oracle 真实查询与 Oracle/MySQL 各 15 项样本分数：BLOCKED（B04）**；证据 `artifacts/o17-crossdb-security.json`。

## 9. O-18 双 registry 热更新

命令：`tools/dual_registry_hot_update.py --out artifacts/o18-dual-registry.json --out-csv artifacts/o18-dual-registry.csv`（退出码 0）

- 真双进程：PID 75952 / 75953（各持独立 `FeatureRuleRegistry` + `FeatureRuleCacheMonitor` + PG LISTEN 连接；见 `artifacts/o18-dual-registry.json` `pids`）；
- 步骤（双实例每步均收敛）：
  1. `create` ⇒ 两实例均出现 `B02_HOT_RULE:priority=100`（audit=1）；
  2. `update`（version+1） ⇒ 两实例 priority=200（audit=2）；
  3. `conflict_rollback`（乐观锁 version=1 撞当前 2） ⇒ 抛 `FeatureRuleVersionConflictError`、回滚、不广播；两实例保持 200；audit 不变；
  4. `disable`（toggle false） ⇒ 两实例规则消失（audit=3）；
  5. `reenable_rollback` ⇒ 两实例恢复 priority=200（audit=4）；
  6. `delete_rollback` ⇒ 两实例规则消失（audit=5）；
- `audit_outbox` 保留 5 条：`feature_rule_created`、`feature_rule_updated` ×3、`feature_rule_deleted`；
- 证据：`artifacts/o18-dual-registry.json`、`artifacts/o18-dual-registry.csv`。

## 10. 未执行 / 阻塞项（不写成通过）

| 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|
| 正式 40×4 复跑（O-13/A04） | 业务批准 0/40、12 争议未裁定、规则 `rules=[]`、`user=甲` 无真实映射 | A04/D03 | D03 审批发布 + 名册签认后按 K 锁定复跑 |
| R13 规则数据（O-11） | `approved-rules.json rules=[]` | 业务 + D03 | 四眼审批发布后回填 rules[] 重跑 |
| O-14 版本化真值名册 | 业务+C4 未批准 | 业务建模 + C4 | 交付名册后注入 `buildBaseline(truth=...)` |
| Oracle 真查 / 跨库 15+15 样本（O-17） | 禁止重连生产业务库/外部写动作；样本分数归 B04 | B04 | 三库齐备环境执行 |
| 真实多容器部署双副本（O-18） | 本机不允许部署；用真双进程+真 PG LISTEN/NOTIFY 等价覆盖 | D 线 | 部署两副本后复跑同脚本 |
| `TestRealModelFusion`（1 skipped） | 未配 `V15_INT03_MODEL_*` | 环境方/A03 | 配模型凭据后跑 |

## 11. 审查与安全修订（code-reviewer / security-reviewer）

审查发现已处理并复跑：
- 规则合同：强制 `schemaVersion=v152-r13/1.0`；`loadApprovedRules` 仅当 `passed=True` 才返回（未知撤销目标/非法撤销/缺字段等整份 fail-closed）；`_parseUtc` 拒绝 `YYYY-MM-DD+08:00` 误解析；非 UTF-8 文件不崩溃（`INVALID_JSON` / `CODE_MAP_INVALID`）；R17 测试窗口 2027→2099 避免时间炸弹。
- 身份：DB 核对授予后**最小权限投影**只带声明 `roleCode/orgCode`（多角色/多组织不隐式提权；新增多角色 integration 用例）。
- 工具：O18 强制回环 `qa_metadata_test*` 库 + worker 经 env 传 URL（不进 argv）+ 真实 host 记录 + 快照错误不伪装收敛；O12 工具回环/精确库校验 + 负例断言 `CODE_UNMAPPED` + 撤权前快照 roleIds 并按原角色回滚；O13 断言非空命中/锚点长度/未知文档/密级；O15/O14 只读源与库名校验；O17 上游探针脱敏内部 endpoint + 错误脱敏；规则合同样例标注 TEST-ONLY；revoke 探针 `try/finally` 必恢复原件并记录 `identity_map`。
- 新增测试：`test_v10_b02_modeling_review_decided_time.py` 增 merge/void 断言；`identity` 多角色投影断言；非法 schema/offset date/未知撤销/非 UTF-8 单测。

## 12. 执行记录（补记）

- 2026-12-29 首次组合 pytest：141 passed, 1 skipped, 1 failed（守卫测试误读 docstring；已修正测试并重跑）。
- 2026-12-29 单文件重跑 `test_v10_b02_identity_and_rules.py`：24 passed（exit 0）。
- 2026-12-29 安全/代码审查修订后最终组合回归：**148 passed, 1 skipped（exit 0）**（`artifacts/pytest-b02-final.log`）。
- 2026-12-29 `ruff check` 变更文件：All checks passed（exit 0）；`git diff --check` exit 0。
