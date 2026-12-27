# R19 · 语义识别率与 Oracle/MySQL 两库实机腿 · Baseline（V1.5.2 第三批）

- **日期**：2026-12-27
- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/B线/R19_语义识别率与两库实机腿.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_总控与派单顺序.md`
- **审计对照**：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_补充_代码审计未闭环项.md`
- **基线 / 分支 / worktree**：`origin/main` = `fe2fe77e0ed325085945ef8c921f41dd30149e36`；分支 `feat/v152-r19` @ `.worktrees/v152-r19`
- **代码提交**：`560978b5`（`feat(r19): 补 INT-06 确认语义集识别率度量脚本与正反例单测`）；归档另以 `docs(r19)` 提交
- **同主题旧归档（复用证据）**：`Harness/changes/2026-12-27-v152-int-06/`（V1.5.2 第 2 批 B3；PG 参照 15/15）
- **迁移**：**无新增 / 无修改**（迁移文件清单未变更；head 仍 `0233_v152_int02_semantic.py`）
- **工作区起始状态**：干净（`git status --short --branch` 仅分支行）；未 rebase / 未 merge / 未 checkout main / 未 push / 未开 PR
- **前置开放 PR**：本 worktree 基于已合并主线（PR #329～#332 已入 baseline；本轮未查新开 PR，不改主线）

## 1. 事实（先核对，再决定是否改）

| 项 | 实况 |
|---|---|
| 已有 15 场景对照 | `backend/scripts/int06_crossdb_drill.py` + `backend/app/tests/int06/{ddl,loader,scenarios,snapshot}.py`（15 场景、三方言、Δ-01～Δ-06 已修） |
| PG 参照 | `Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json`（15 项，PG 15/15 一致） |
| Oracle / MySQL 两腿 | 旧归档 `summary.md` §4 记待验；本轮实际探测仍无获准隔离实例（见 `verification.md` §3） |
| 确认语义集 | **仓库内无任何确认语义集**；A5 最新归档 `Harness/changes/2026-12-27-v152-int-03/artifacts/approved-roster.csv` 记 40 题 `review_status=candidate`、批准 0（R17 O 清单，与本单独立编号） |
| 语义识别率实现 | **不存在**（`git grep` 仅见旧归档文字描述，无脚本/函数/输出） |

## 2. 起始环境（本轮实测）

| 项 | 值 |
|---|---|
| 隔离测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r19`（专用空库；未触碰 5433 `qa_metadata` 生产库） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| PostgreSQL | 16.14（`localhost:5434`；集成套件复跑用） |
| MySQL | 本机 `127.0.0.1:3306` 仅 `qa-mysql-demo` MySQL **8.0.46**（库：`asset_demo`/`information_schema`/`mysql`/`performance_schema`/`srm`/`sys`/`wms_demo`；**无 `int06`/`int06_other`**；非获准隔离实例） |
| Oracle | **无**（`127.0.0.1:1521` 无监听；实测 `DPY-6005 Connection refused`，exit 1） |
| Python / 依赖 | Python 3.12.16 · `backend/.venv`（符号链接）；asyncpg 0.31.0 · aiomysql 0.3.2 · oracledb 4.0.2 · SQLAlchemy 2.0.51 · pytest 9.1.1 · ruff 可用 |
| 串行锁 | `python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest …`（同机多线共用） |
| 固定业务时点 | 工厂当地日 `2026-12-14`、`Asia/Shanghai`、单位「件」（沿用 INT-06 / B1 契约） |
| 开关 | **零新增 / 零修改**（沿用默认：`UNIFIED_SEMANTIC_QUERY_ENTRIES=""`、`ENABLE_OBJECT_KNOWLEDGE=false`、`ENABLE_SEMANTIC_QUERY=false`） |
| 生产代码 / 前端 | **零改动** |

## 3. T01 差异表（R19.Δ：每项标复用 / 缺证 / 缺实现 / 外部阻塞）

| 编号 | 处置 | 起始状态核对（`fe2fe77e`） | 本轮动作 | 结论 | 来源 / 责任人 |
|---|---|---|---|---|---|
| R19.C01 | 缺证（本轮补） | 旧归档存在但非本单基线；无 R19 baseline | 固定 SHA/分支/worktree/环境/复用清单/差异表 | **通过** | 本单（B3） |
| R19.C02 | 外部阻塞 + 缺证 | 无确认语义集（A5 40 题批准 0，且为 R17 O 清单）；无盘点工具 | 盘点记录空集；明确空集/未批准/仅候选意图不进分母；分母 `unknown` 原样记录 | **待验（分母 unknown）**；工具侧正反例已测 | A5 / 业务负责人（供确认语义集）；B3 |
| R19.C03 | 缺实现（本轮补） | `int06_crossdb_drill.py` 只做三库摘要对照，不读语义集、无识别率输出 | 新增 `backend/scripts/int06_semantic_accuracy.py`（`--semantic-set`、`--emit-csv`）；先写失败测试再实现，15 个新单测 | **通过（实现侧）**；真实语义集结果仍 `unknown` | B3 |
| R19.C04 | 外部阻塞 | 旧归档 Oracle 仅编译/dry-run；本轮 1521 未监听（DPY-6005，exit 1） | 实测探测入档；`dialect-execution-record.csv` Oracle 15 行 `待验`；Oracle 11g 不适用项单列 | **待验（缺获准隔离实例）** | DBA / 业务负责人（供实例与账号）；B3 |
| R19.C05 | 外部阻塞 | 旧归档 MySQL 仅编译/dry-run + 演示源只读；本轮 3306 仅 `qa-mysql-demo`，无 `int06`/`int06_other` | 实测探测入档；MySQL 15 行 `待验`；缺 DSN/未知方言退出码 2 沿用原脚本并已测 | **待验（缺获准隔离实例）** | DBA / 业务负责人（供实例与账号）；B3 |
| R19.C06 | 外部阻塞 | 缺三库（Oracle/MySQL 两腿）+ 缺确认语义集 | 度量实现就绪但输入为空 ⇒ 正式 `semantic-accuracy.csv` 全 `unknown`（exit 3），**不以编译级/PG 单库/合成样例充当通过** | **待验（阻塞）** | A5 / 业务负责人 + DBA；B3 |
| R19.C07 | 缺证（本轮补） | 无本单资源释放记录 | 未申请/未创建两库临时账号/库；核查前后端口、演示库列表、测试库 schema；见 `resource-release.md` | **通过（本单无两库资源可释放；两库实例到位后按其流程补验）** | B3 |
| R19.C08 | 缺证（本轮补） | 需保原 15 场景对照与 PG 参照不变 | 新增独立脚本、未改 `int06_crossdb_drill.py`/夹具/生产代码；`rollback.md` 给出回退与移交 | **通过（本包侧）** | B3 → A5 / R18 |
| R19.C09 | 缺证（本轮补） | 无本单归档 | 六件套 + `semantic-accuracy.csv` + `dialect-execution-record.csv` + `resource-release.md` + 交接件；未实测项单列指定复跑人 | **通过（交接范围）** | B3 → A5 / R18 / B5 / DBA |

## 4. 复用清单（不改写已有功能）

| 复用项 | 路径 / 证据 | 本轮是否改动 |
|---|---|---|
| 15 场景 + 方言中立快照 + 生产 builder | `backend/app/tests/int06/**`、`backend/app/services/object_instance_query.py` | 否 |
| 三库演练 CLI（含 `--dry-run`/env/DSN 修复） | `backend/scripts/int06_crossdb_drill.py` | 否 |
| PG 参照摘要 15 项 | `Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json` | 否（只读引用） |
| 旧两库探测与记录表 | `Harness/changes/2026-12-27-v152-int-06/deliverables/{dialect-execution-record.csv,oracle-connect-failure.txt,mysql-demo-probe.txt}` | 否（只读引用；R19 重测并另存） |
| 语义类别词表 | `backend/app/domain/enums.py::IntentType`（13 类） | 否（只读导入） |
| 既有单测/集成测试文件 | `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py`、`backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | 仅向既有 unit 文件追加 15 个节点；integration 未改 |

## 5. 明确不做（登记理由）

| 项 | 理由 |
|---|---|
| 生成/伪造确认语义集 | 任务书要求 A5 / 业务负责人提供；空集须写 `unknown`，**不得算 0 或算通过** |
| 用合成样例充当正式语义集 | 合成样例仅放 `deliverables/synthetic/` 且文件名/README 明示，仅验度量逻辑 |
| 改动 15 场景对照逻辑 / PG 参照 / 生产代码 / 迁移 / 开关 | 任务书边界；仅新增独立度量脚本与既有 unit 文件测试 |
| 用 PG 或演示 MySQL 代替 Oracle/MySQL 获准隔离实例 | 缺实例即待验，不造数、不降门槛 |
| 连接/写入 5433 生产库 | 红线；测试库仅用 5434 专用库 |
| 代签 C06 / G3 | 缺三库与确认语义集；审批权在业务负责人 / D / A5 |
