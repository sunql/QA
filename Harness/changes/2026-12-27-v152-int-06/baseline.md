# B3 · INT-06 三库真实等价与资源释放 · Baseline（V1.5.2 第 2 批）

- **日期**：2026-12-27
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/B_数据与语义/B3_INT-06_三库真实等价与资源释放.md`
- **基线 commit**：`a625768c`（`origin/main`，已含第 1 批 B1 合并 `8fcb18b1` 等）
- **分支 / worktree**：`feat/v152-b3` @ `.worktrees/v152-b3`
- **同主题旧归档（复用证据）**：`Harness/changes/2026-12-23-v15-int06/`（V1.5.1 · PR #296 `f9adb80d`）
- **迁移**：**无新增 / 无修改**；head 实测仍 `0233`（单头）
- **工作区起始状态**：干净（`git status --short --branch` 仅分支行）
- **前置已就绪**：B1（V1.5.2 第 1 批）已合并，`Harness/changes/2026-12-27-v152-int-01/deliverables/query-contract.json`（协议 `v152-int01-query-time-v1`）与 `boundary-diff.csv` 可作样本/时点对齐依据

## 1. 起始环境（本轮实测）

| 项 | 值 |
|---|---|
| 隔离测试库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b3`（专用空库，未触碰 5433 `qa_metadata`） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| PostgreSQL | **16.14**（`qa-pg-a1` 容器；隔离测试库） |
| MySQL（本地演示源） | `qa-mysql-demo` **8.0.46**（`wms_demo` 只读演示源；**非获准隔离夹具实例**，`harness_user` 仅 `wms_demo` 权限） |
| Oracle | **无**（`127.0.0.1:1521` 未监听；实测请求 `DPY-6005 Connection refused`，exit 1） |
| Python | 3.12 · `backend/.venv`（共享符号链接） |
| 驱动 / 依赖 | asyncpg 0.31.0 · aiomysql 0.3.2 · oracledb 4.0.2 · SQLAlchemy 2.0.51 · sqlglot 30.22.0 · sqlparse 0.5.5 · pytest 9.1.1 |
| 固定业务时点 | 工厂当地日期 `2026-12-14`；业务时区 `Asia/Shanghai`（快照时刻固定 `+08:00`，与 B1 契约一致）；单位「件」 |
| 角色 / 账号 | PG 隔离测试库 `qa_user`（夹具 schema owner；**非生产业务只读账号**）；Oracle / MySQL 获准只读业务账号 **缺**（待 DBA） |
| 开关（默认，未新增/未改） | `ENABLE_OBJECT_KNOWLEDGE=false`、`ENABLE_SEMANTIC_QUERY=false`、`UNIFIED_SEMANTIC_QUERY_ENTRIES=""`、`KNOWLEDGE_RELATION_VALIDITY_ENTRIES=""`（B1 引入，默认空）、`RATE_LIMIT_ENABLED=false`（测试） |
| 快照规模 | 订单 18 行（真值 8 + 边集 10）、收货 9 行、影子异 owner 各 1 行；15 个对照场景（3 方言 × 15 = 45 行记录表） |
| 参照摘要 | `deliverables/pg-reference-digests.json`（15 项，与 V1.5.1 参照**逐项相等**——本轮快照只改 E1 `ORDER_DATE` 月末值，未进入任何摘要列） |

## 2. T01 差异表（对照任务书 §4 逐行）

状态口径：**已满足（复用）**＝既有实现+有效证据直接引用；**缺证据（已补测）**＝本轮补断言/补真实执行；**缺能力（已补）**＝本轮最小修改；**阻塞**＝缺获准实例，保留待验。

| 编号 | 处置 | 起始状态（`a625768c` 源码/证据核对） | 本轮动作 | 状态 | 来源 / 责任人 |
|---|---|---|---|---|---|
| INT-06.C01 | 验 | 已有 PG 摘要参照与漂移断言；**缺**「故意漏装一行 ⇒ 摘要差异/行数核对提前阻止」显式用例；`loader.loadSnapshot` 无装载行数核对（V1.5.1 归档描述与实现不符） | 补 `verifyLoadedSnapshot` + `--load` 自动核对；补集成用例「删一行 ⇒ `RuntimeError` 行数不一致 + `_compare` 非零」 | **已满足（PG，本轮补测）**；Oracle/MySQL 阻塞 | 本包 / 业务负责人+DBA（两库实例） |
| INT-06.C02 | 验 | 已有精度、日期边界、时区、空日期（D4）、零分母；**缺**月末样本与「午夜」时刻断言 | 快照 E1 `ORDER_DATE` 改月末日 `2026-11-30`（摘要不变）；补 D2 午夜归一断言（本地 `00:00+08` ⇒ UTC 前一日 `16:00Z`） | **已满足（PG，本轮补测）**；Oracle/MySQL 阻塞 | 本包 / DBA |
| INT-06.C03 | 验 | 已有 D1–D7 真值、冲销、关闭排除、同号跨组织、分页并列值跨页无重漏；PG 实测 | 原样重跑（15 场景 + 9 既有节点全绿）；不改口径 | **已满足（PG，复用+重跑）**；Oracle/MySQL 阻塞 | 本包（复用 #296）/ DBA |
| INT-06.C04 | 验 | 已有 PG 真实：A 不可见 B、影子异 owner 不串库；P0-01 已有同表异 owner/未授权表拒绝（PG 真实、MySQL 演示源只读真实、Oracle 仅编译） | 补「缺 RequestScope/缺少资产归属 ⇒ `TableAclUnavailable` fail-closed，拒绝且不回退全表」真实 PG 断言 | **部分满足（PG 真实；MySQL 仅演示源只读、Oracle 阻塞）** | 本包 + P0-01 / DBA |
| INT-06.C05 | 验 | V1.5.1 全部标「⛔ 待验」（无超时/取消/池归还/行数上限证据）；KPI `truncated` 仅有单测 | 补 3 个真实 PG 集成节点：超时后复用、中途取消慢查询后复用与无残留、`maxRows` 与 KPI `truncated=True`；采集执行前/拒绝时/恢复后原始记录 | **部分满足（PG 真实）；Oracle/MySQL 阻塞** | 本包 / DBA |
| INT-06.C06 | 验 | 旧归档 ⛔ 待验（依赖实例 + 确认语义集） | 不伪造；分母记 `unknown`（未提供确认语义集）；缺库不得算通过 | **阻塞（待验）** | A 线（确认语义集）+ DBA（实例） |
| INT-06.C07 | 验 | INT-01 已有权限不足 403 / 依赖不可用 UNAVAILABLE（引用 B1 已合并重跑）；本包缺身份 fail-closed 已有实现但缺 INT-06 侧断言 | 复用 INT-01 节点并新增 fail-closed 断言；演练 CLI 缺 DSN/未知方言明确退出码 2（不把未知当成功） | **已满足（本包侧 + PG）**；两库实例拒绝待验 | 本包 + A1/D1 |
| INT-06.C08 | 验 | INT-01 已有逐入口回退节点（`UNIFIED_SEMANTIC_QUERY_ENTRIES` / `KNOWLEDGE_RELATION_VALIDITY_ENTRIES`）；本包**零新增开关、零生产代码改动** | 引用 INT-01 逐入口回退节点（B1 已合并重跑）；`rollback.md` 给出禁用不兼容方言入口/保留其他只读服务/审计与撤权步骤 | **本包侧满足（范围限制）**；实例侧待验 | 本包 + 发布负责人 |
| INT-06.C09 | 验 | 已有跨日/时区样本（E_TZ）、空分母样本（`summary_EMPTY` / `count_EMPTY`）、显式窗 `summary_Z_window`；PG 实测 | 复用重跑；补月末/午夜；缺实例只记待验 | **部分满足（PG，复用+补测）**；Oracle/MySQL 阻塞 | 本包 / DBA |

## 3. 复用清单（不改写已有功能）

| 复用项 | 路径 / 证据 |
|---|---|
| 方言中立快照 + 15 场景 + 三驱动装载 | `backend/app/tests/int06/{snapshot,ddl,scenarios,loader}.py`（#296 已合入） |
| Oracle 12c 分页顺序修复 | `backend/app/services/procurement_query_utils.py::SqlDialect.tail`（#296，已合入） |
| 生产受控 SQL builder | `backend/app/services/object_instance_query.py`（不改） |
| V1.5.1 归档证据与参照摘要 | `Harness/changes/2026-12-23-v15-int06/**`（只引用，不改写） |
| INT-01 权限/依赖可用/逐入口回退 | `backend/app/tests/integration/test_v15_int_01_unified_semantic_query.py`（引用 B1 已合并重跑） |
| P0-01 资产归属/异 owner 拒绝（PG 真实 + MySQL 演示源只读） | `backend/app/tests/integration/test_p0_01_acceptance.py`、`test_p0_01_v13_dialect_execution.py`（引用） |
| 业务库只读/行数上限/可截断提示 | `backend/app/infrastructure/business_db_pool.py`（不改）、`backend/app/services/kpi_execution_service.py`（不改，`truncated`） |
| B1 样本与时点契约 | `Harness/changes/2026-12-27-v152-int-01/deliverables/{query-contract.json,boundary-diff.csv}`（同一业务日/时区/单位/D1–D7） |

## 4. 明确不做（登记理由）

| 项 | 理由 |
|---|---|
| 生产达成率口径（110/150 = 73.33%） | 任务书明确「演练假设，正式采用前由生产负责人核定」⇒ 不实现、不固化为断言 |
| 真实 Oracle / MySQL 业务库实测 | 本机无获准隔离实例（Oracle 1521 未监听；MySQL 仅只读演示源）⇒ 保留「待验」，**不用 PG 结果顶替**、不伪造 |
| 新增迁移 / 新增开关 | 迁移 head `0233` 单头不动；本包无生产行为变更 ⇒ 零新增开关 |
| 修改生产代码 | 无必要；本轮仅修**测试/演练工具**（详见 `design.md` §3） |
