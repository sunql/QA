# Q4-D07 · tasks ｜ L3 反馈、复测与问题双向追踪

> 命令均在 worktree `backend/`（`backend/.venv/bin/python`）或 `frontend/` 下执行；原始日志在 `logs/`。
> 全流程仅写隔离库 `5434/qa_metadata_test_q4d07`；共享 `5433` 只读。

| # | 任务 | 命令 / 工具 | 退出码 | 结果 |
|---|---|---|---|---|
| T1 | 记录共享 5433 逐表行数基线（before） | `psql 5433` 全表 count → `/tmp/q4d07/shared_5433_before.txt` | 0 | 194 行（193 表 + alembic_version） |
| T2 | 5433 只读克隆 → 5434 隔离库 | `pg_dump 5433 -Fc` → `DROP SCHEMA public CASCADE` → `pg_restore 5434` | 0 | 193 表、alembic 0235、23 users |
| T3 | 搭建 D07 隔离世界（身份/组织/KPI/快照/数据集/业务对象/本体） | `tools/d07_setup_world.py` → `logs/setup_world.log` | 0 | users 33 / org 10 / snapshot 3 / dataset_row 12 / kpi 14 / ontology_class 252 |
| T4 | 真实设计器链路发布两应用并试运行 | `tools/d07_provision_apps.py` → `logs/provision_apps.log` | 0 | `procurement-readonly@v1`（digest `0d9adca7…`，真值 2 行 60）+ `production-plan-attainment@v1` |
| T5 | **第 1–2 行**：隔离副本注入错答 + 普通用户负反馈重复提交幂等 | `tools/run_rows_01_02.py` → `logs/run_rows_01_02.log` | 0 | 行 1 通过；行 2 通过（caseId=1, feedbackId=1） |
| T6 | 植入七类正反样本 + 复测/复发/无主样本（仅业务表，不写台账） | `tools/seed_categories.py` → `logs/seed_categories.log` | 0 | 10 组样本 + 复测类/复发评分/无主类 |
| T7 | **第 6 行**：/status 真实 + 隔离故障注入；ops-health unknown；扫描 A/B/C/D 与七类正反对照 | `tools/run_row06.py` → `logs/run_row06.log` | 0 | 通过；443 问题；B 类 ERROR 不关单；重复扫描 created=0 |
| T8 | **第 3–5 行**：trace 回链 / 同对象异版本与 confirm-link / 越权与缺失拒绝 | `tools/run_rows_03_05.py` → `logs/run_rows_03_05.log` | 0 | 行 3 失败（D-Q4D07-01）；行 4 失败（D-Q4D07-01，负例通过）；行 5 通过 |
| T9 | **第 7–8 行**：四类维护者指派 + 规则修订/审批/发布 | `tools/run_rows_07_08.py` → `logs/run_rows_07_08.log` | 1（diff 端点 500 失败点） | 行 7 通过；行 8 在 diff 端点暴露 **D-Q4D07-02** |
| T10 | 复现 D-Q4D07-02（保存 500 原始异常） | `tools/repro_d_q4d07_02.py` → `logs/repro_d_q4d07_02.log` | 0（复现记录） | `TypeError: ... unexpected keyword argument 'to_version'` |
| T11 | 最小修复 D-Q4D07-02 + 回归测试 | `backend/app/api/v1/business_rules.py` 1 处参数名 + B008 noqa；`test_v15_rule_01_rule_lifecycle.py` +C11 | — | 见 T14/T15 |
| T12 | 第 8 行修复后复验 | `tools/run_row08_continuation.py` → `logs/run_row08_continuation.log` | 0 | diff 200；无权 403 零写入；v1/v2 审批发布落库 |
| T13 | 第 8 行结构差异补强（v3） | `tools/run_row08_diff_strengthen.py` → `logs/run_row08_strengthen.log` | 0 | v2→v3 `changedRows=['overdue']` |
| T14 | `ruff check`（改动文件） | `backend/.venv/bin/ruff check app/api/v1/business_rules.py app/tests/integration/test_v15_rule_01_rule_lifecycle.py` | 0 | All checks passed |
| T15 | 规则生命周期相关集成测试（独立验证库 `qa_metadata_test_q4d07_verify`，避免 TRUNCATE 证据库） | `TEST_DATABASE_URL=…q4d07_verify TEST_NEO4J_URI=…7688 pytest -q app/tests/integration/test_v15_rule_01_rule_lifecycle.py` → `logs/pytest_rule_lifecycle.log` | 0 | **10 passed**（含新增 C11） |
| T16 | **第 9/11 行**：复检 + 真实新会话重放 + 复发/运行次数/独立计量 | `tools/run_rows_09_11.py` → `logs/run_rows_09_11.log` | 0 | 行 9 通过（新 exec `ded2adcc…`，case 2）；行 11 通过（REOPENED，runs 5→5） |
| T17 | **第 12/13 行**：跨部门 / 真实会话撤权 / 未知依赖 / 无主历史 / J07-J08 | `tools/run_rows_12_13.py` → `logs/run_rows_12_13.log` | 0 | 行 12 通过（撤权后全 401）；行 13 通过（unknown 独立、ownerless 仅 admin） |
| T18 | **第 10 行** + O-Q4D07-01 观察 | `tools/run_row10_and_observations.py` → `logs/run_row10.log` | 0 | 行 10 失败（D-Q4D07-01）；O-Q4D07-01 记录（201/201） |
| T19 | 前端组件契约测试（回链/深链/撤权清理） | `frontend: npx vitest run GovernanceQualityPanel.test.tsx v15_ops_01.test.tsx governanceQualityApi.test.ts` → `logs/vitest_feedback_quality.log` | 0 | **57 passed** |
| T20 | 汇总 14 行表/回链图/安全/差异/拒绝/未决/缺陷/交 D08 + 脱敏与 5433 只读核验 | `tools/build_report.py` → `logs/build_report.log` | 0 | 11 通过 / 3 失败 / 0 待验 / 0 BLOCKED；5433 unchanged；sanitization clean |
| T21 | 提交前自检 | `git diff --check` | 0 | 无空白错误（见 `verification.md`） |
