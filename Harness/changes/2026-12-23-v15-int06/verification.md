# INT-06 · 验证

## 1. 测试命令与结果（全部本轮实跑）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152e"
export TEST_NEO4J_URI=bolt://localhost:7688
export MILVUS_TEST_DB_NAME=qa_v152e MILVUS_URI=http://127.0.0.1:19531
PYTHONPATH=. ../backend/.venv/bin/python -m pytest -q -p no:randomly <套件>
```

| # | 套件 | 结果 | 退出码 |
|---|---|---|---|
| 1 | `app/tests/unit/test_v15_int_06_dialect_equivalence.py` | **14 passed** | 0 |
| 2 | `app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | **9 passed** | 0 |
| 3 | 回归：`test_v14_ont04_query_contract.py` + `test_agent_tools_procurement.py` + `test_agent_tools_procurement_policy.py` + `test_refine_dialect.py` + `test_chat_refine_dialect_wiring.py` + `app/tests/prompts/test_nl2sql_dialects.py` | **114 passed** | 0 |
| 4 | 回归：`app/tests/integration/test_v15_int_01_unified_semantic_query.py`（INT-01 API 链路） | **9 passed** | 0 |
| 4b | 合跑（本包 unit + integration + 套件 3 回归） | **137 passed** | 0 |
| 5 | `ruff check`（本包新增 / 修改文件） | All checks passed | 0 |
| 6 | `git diff --check` | 无输出 | 0 |

**未跑**：全量套件（配额受限 + 执行体纪律：只跑定向）；Oracle / MySQL 实例测试
（**无实例**）。

## 2. RED → GREEN 证据（Oracle 12c 分页顺序）

| 阶段 | 断言 | 实测 |
|---|---|---|
| **RED**（修复前） | `SqlDialect("oracle").tail(10, 5) == "OFFSET 5 ROWS FETCH FIRST 10 ROWS ONLY"` | ❌ 实得 `"FETCH FIRST 10 ROWS ONLY OFFSET 5"`（⇒ **ORA-00907**，Oracle 12c 非法顺序） |
| **GREEN**（修复后） | 同上 + `test_oracle_controlled_lines_sql_orders_row_limiting_clause` | ✅ 通过 |

**回归证据**：修复只动「dialect = oracle 且 offset > 0」分支；`offset = 0` 分支
（`FETCH FIRST n ROWS ONLY`）与 MySQL / PG 分支**逐字未变** ⇒ 套件 3（114 passed）
与套件 4（9 passed）全绿。

## 3. 验收矩阵（C01–C09 逐行回填）

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 | 证据 |
|---|---|---|---|---|---|
| INT-06.C01 | T02 | 三库相同行集，故意漏装一行 | 摘要差异提前阻止对照 | ✅（PG）/ ⛔ 两库待验 | `test_pg_digests_match_checked_in_reference`（PG 摘要 vs 入库参照）；`loader.loadSnapshot` 行数核对；两库 ⛔ 无实例 |
| INT-06.C02 | T03 | 测试月末、午夜、空日期与零分母 | 三库按同一业务时区和批准精度输出 | ✅（PG）/ ⛔ 两库待验 | `test_c02_precision_and_date_boundary`、`test_c02_timezone_normalizes_to_same_instant`、`test_c09_empty_denominator_is_empty_not_zero` |
| INT-06.C03 | T04 | 分页边界有同值行及同号不同组织 | 无重复漏行，D1～D7 对账一致 | ✅（PG）/ ⛔ 两库待验 | `test_c01_c03_truth_d1_d7_matches_task_anchors`、`test_c03_pagination_tie_rows_have_no_duplicate_or_missing`、`test_c03_reversal_and_missing_date_and_closed_excluded` |
| INT-06.C04 | T05 | 授权 A 查 B 或缺少资产归属 | 各库均拒绝，不能回退全表 | ✅（PG）/ ⛔ 两库待验 | `test_c04_same_name_other_owner_does_not_leak`（影子行已装载 1 行，真值仍 120.00 ⇒ 不串库）；A 不可见 B（同号跨组织） |
| INT-06.C05 | T06 | 中止慢查询后发正常请求 | 连接可复用，无失控后台查询，截断有提示 | ⛔ **待验** | **需实例 + 慢查询样本**；本轮不猜、不写零 |
| INT-06.C06 | T07 | 以确认语义集逐题对照独立真值 | 列出分母、错误题、识别率与 95% 目标差距，缺库不能算通过 | ⛔ **待验** | 运行时指标依赖实例 + 确认语义集 ⇒ **缺库不能算通过**；本轮只交底座与逐库报告模板 |
| INT-06.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | ✅（口径）/ ⛔ 两库待验 | 未知一律记「待验」；本包零扩权、零新增开关 |
| INT-06.C08 | T08 | 禁用不兼容的方言入口，保留其他数据库只读服务 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | ✅（本包侧）/ ⛔ 实例侧 | 本包**零新增开关** ⇒ 回退面 = 既有逐入口开关；恢复步骤见 `rollback.md` |
| INT-06.C09 | Δ | 三库回放同一跨日样本和空分母样本 | 排序归一后行键与业务值等价，缺实例只记待验 | ✅（PG）/ ⛔ 两库待验 | `summary_EMPTY` / `count_EMPTY` / `summary_Z_window`；记录表 45 行（3 方言 × 15 场景），两库 `conclusion=待验（编译通过、运行待验）` |

## 4. 等价夹具覆盖矩阵

| 覆盖项 | 样本 | 期望 | 状态 |
|---|---|---|---|
| 空值 | D4 `EXP_RCV_DATE=NULL` | `MISSING_DATE_LINES=1`；不计逾期 | ✅ PG |
| 日期边界（左） | E3 `ORDER_DATE=2026-11-14`（显式窗当日） | 纳入 | ✅ PG |
| 日期边界（右） | E4 `ORDER_DATE=2026-12-14`（显式窗当日） | **排除**（左闭右开） | ✅ PG |
| 日期边界（窗左） | E9 `2025-12-14` / E8 `2025-12-13` | 纳入 / 排除 | ✅ PG |
| 时区 | E_TZ 本地 `12-14 07:00+08` | 归一 `2026-12-13T23:00:00.000Z`（UTC 日期差一天） | ✅ PG |
| 精度 | E2 `10.554` / `0.054` | 落库 `10.55` / `0.05` ⇒ 未交 `10.50` | ✅ PG |
| 冲销 | D6 `+60` / `−10` | 净收 `50.00` ⇒ 未交 `30.00` | ✅ PG |
| 聚合 | 按 `UNIT` 分组 | `UNIT=件`；单单位不跨单位加总 | ✅ PG |
| 分页 | E5/E6/E7 未交均为 `20` | 并列值组**跨页**；4 页无重复无漏行 | ✅ PG |
| 同名字段 / 同名异 owner | 影子 owner 同表名同 `PO_NO` | 影子 1 行已装载；真值仍 `120.00` | ✅ PG |
| 空分母 | 无行组织 | 汇总 0 行 + 计数 0（**不降级 0%**） | ✅ PG |
| 同号跨组织 | D1（A/PO01/10） vs D5（B/PO01/10） | A 不可见 B | ✅ PG |

## 5. CI 基线

⚠️ **本包新增 1 个 integration 文件** ⇒ **需重算 CI 基线**（交 INT-08 统一核，
本包**不自行调分片**）：

- `backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py`（9 个用例）

新增 **unit** 文件（路径哈希分片 ⇒ **无需**重算基线）：

- `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py`（14 个用例）

> `baseline.csv` **未改**。

## 6. 真实阻塞（责任人 / 缺件 / 复跑条件）

| 编号 | 阻塞 | 责任人 | 缺件 | 复跑条件 |
|---|---|---|---|---|
| B-01 | **Oracle 隔离实例 + 只读账号** | 业务负责人 + 运维 | 实例、账号、`INT06`/`INT06_OTHER` owner | 到位后按 `deliverables/crossdb-runbook.md` §1 跑 `--dialect oracle`，摘要须与 PG 参照逐项相等 |
| B-02 | **MySQL 隔离实例 + 只读账号** | 业务负责人 + 运维 | 实例、账号 | 同上 `--dialect mysql` |
| B-03 | 绑定参数类型推断对照 | 本包 + 适配器负责人 | 实例（B-01/B-02） | 在适配器层补一轮带绑定参数的对照 |
| B-04 | 超时 / 取消 / 连接释放 / 行数上限 | 本包 + 适配器负责人 | 实例 + 慢查询样本 | 实例到位后按 C05 场景复跑 |
| B-05 | 标准语义识别 ≥95% | A 线 + 本包 | 实例 + 确认语义集 | 实例与题集同时到位后另跑；**缺库不算通过** |
| B-06 | 生产达成率口径核定 | 生产负责人 | 超产 / 零计划 / 返工 / 单位 / 时区规则 | 核定后另开工作包（本包**不代签**） |

## 7. 结论

- **可交接**：等价夹具（三库可移植）、编译级对照结论、逐库运行手册与记录表、
  PG 腿实测摘要参照。
- **可验收**：C01–C04、C08（**本包侧**：PG 腿 + 编译级）；Oracle / MySQL 两腿
  **只到「编译通过、运行待验」**。
- **不可启用**：**不得**据本包结论宣布「三库执行对照通过」或 G3 通过。
- **未代签**：G1–G5 全部未代签；C05 / C06 / C07（实例侧）未验收。
