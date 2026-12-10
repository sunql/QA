# 数据表权限（数据源 → 表级访问控制）—— 实施结果汇总

- **日期**：2026-12-09 ~ 2026-12-10
- **分支**：`feat/data-table-permission`（基线 `main @ 42768e95`，alembic 0199）
- **设计 SSOT**：[docs/superpowers/specs/2026-12-09-data-table-permission-design.md](../../../docs/superpowers/specs/2026-12-09-data-table-permission-design.md)
- **生产 runbook**：[deploy-prod.md](./deploy-prod.md)
- **Wiki**：[Harness/wiki/data-permission.md](../../wiki/data-permission.md)
- **状态**：P0–P6 全部实施 + 端到端验收全绿；**生产动作未执行**（由用户按 runbook 执行）

## 一、改了什么

把「菜单权限」的多态主体 + 三主体合集语义下沉到数据维度：
`用户 → 数据源 → 表`。同时补强两个已核实的现存缺口：

1. L0 数据源可见性（`data_source.visible_roles`）**在服务端强制**（此前只在前端）；
2. Agent / 确定性 SQL 路径**绕过 schema 过滤**的问题，由**执行层守卫**兜住。

### 提交清单

| 任务 | 提交 | 内容 |
|---|---|---|
| P0 | `be4fbef0` | L0：`isDatasourceVisible` 单一来源 + `GET /datasources` 列表过滤 + 入口守卫 |
| P1 | `2cb3c552` | 迁移 **0201**：`data_permission_grant` + `data_source.table_acl_enabled` + 表名归一/抽取纯函数 |
| P1 修 | `b7f5e591` | CTE 排除按作用域/引号感知（修复空集授权绕过） |
| P2 | `ea876a79` | `RequestScope` ContextVar + 执行层唯一边界 `assertTablesAllowed`（三主体并集） |
| P2 修 | `d6166bf2` | Oracle 适配器在**规整后**抽取表 + 函数式表源 fail-closed |
| P3 | `40016411` | Agent 工具层身份贯通 + 元数据库表白名单（拒绝 seed 业务表副本） |
| P3 修 | `6052bbde` | 复审 F1–F8：边界归属 / 凭据 deny-list / 三态解析器 / 编排**暂停** |
| P2b | `c57fe06f` | 迁移 **0202**：`agent_schedule.user_id`（调度补执行身份；不可还原 ⇒ 跳过） |
| P1b | `c8bf9a43` | seed 业务表**物理迁到独立库 `qa_business`**（元数据库 public 不再含业务表） |
| P5 后端 | `cab19557` | 表权限管理 API（三主体 set-replace + effective + ACL 开关） |
| P5 前端 | `2a50ec4e` | 授权矩阵（按主体分组 + 并集提示）+ `DataSourceRead.tableAclEnabled` |
| P5 修 | `3889666e` | 复审 Minor：审计断言排序 + 去掉测试的全局 console 静音 |
| P4 | `4cbe1f7f` | 召回层按授权表过滤（纵深第二层）+ 三态披露 |
| P4 测 | `fda33e68` | 零授权边界用例（开关开 + 有身份 + 零授权行 ⇒ 全滤） |
| P6 | 本提交 | 端到端 8 项验收 + wiki + 发版记录 + spec 同步 |

代码规模（`git diff <merge-base>..HEAD`）：**68 files changed, 7901 insertions(+), 323 deletions(-)**
（含测试与前端；后端核心 7 个模块 + 2 个迁移）。

## 二、影响面

### 行为面

| 面 | 变化 | 默认值 / 兼容性 |
|---|---|---|
| 执行层 | 两个 `execute_read_only` 实现体首行接入守卫 | `table_acl_enabled=false` ⇒ **零行为变化** |
| 数据源列表 | 按当前用户角色过滤（L0） | `visible_roles` 为 NULL/空 ⇒ 全员可见（存量兼容） |
| Agent 工具 | `list_tables` 等按授权过滤；`execute_sql` 活路径走业务 adapter | 开关关闭 ⇒ 不过滤 |
| 召回层 | 候选类按授权表收敛 + 披露字段 | fail-open + 三态披露（不是安全边界） |
| 调度 / 编排 | 必须能还原执行身份 | 不可还原 ⇒ 调度跳过、编排暂停（不回落 system） |
| 元数据库边界 | Agent API 面只允许平台自有表，凭据/用户内容表拒绝 | 活路径仍由执行层守卫兜底 |

### 结构面

- 新表 `data_permission_grant`（0201），`data_source.table_acl_enabled`（0201）；
- `agent_schedule.user_id`（0202）；
- 本地/测试业务表物理迁到独立库 `qa_business`（`business` schema）；
- 前端数据源页新增「表权限」Tab（授权矩阵 + 开关）。

### 明确不做

行级过滤 / 列级脱敏 / 数据域授权 / 文档知识库权限（走 `document_clearance`）/
多进程即时撤销广播（TTL 60s 接受）。详见 [wiki](../../wiki/data-permission.md)。

## 三、上线步骤（摘要，生产命令见 [deploy-prod.md](./deploy-prod.md)）

> ⚠️ **生产动作由用户执行**；本批只产出方案 + 本地验证。

1. **迁移 0201**：发版后 backend 启动自动 `alembic upgrade head`（0201）；
2. **迁移 0202**：同一 `upgrade head` 继续到 0202（补 `agent_schedule.user_id` + 回填）；
3. **部署**：后端镜像 + worker 同镜像一起切换，再切前端（`--no-build --no-deps --force-recreate`）；
4. **灰度**：先全部源保持 `table_acl_enabled=false`（上线零影响）→ 单个数据源开开关 + 配授权
   （先内部账号验证）→ 逐个源推开；
5. **L0**：上线即生效；发版前先核对存量 `visible_roles`（NULL/空 = 全员可见）。

迁移可逆性：0201 纯新增（downgrade 删表/删列）；0202 含**数据回填**
（`agent_schedule.user_id`）⇒ 发版前必须 `pg_dump`（见 runbook 回滚锚点）。

## 四、回滚步骤

**第一线（无需发版，立即生效）**：

- 关表权限：`PATCH /api/v1/datasources/{id}/table-acl {"enabled": false}`
  ⇒ 该源立即回到上线前行为（仍做 L0）；
- L0 误伤：按角色放宽 `visible_roles`（或置空 = 全员可见）。

**整体回滚（需要发版）**：

1. `qa_compose stop backend`；
2. 用**新镜像**执行 `alembic downgrade <PRE_VER>`（0202→0201→…；`PRE_VER` = 发版前实测版本）；
3. 复核 `alembic current`；
4. 把 `pre-<标识>` 镜像 tag 换回引用名，`--force-recreate backend agent-orchestration-worker`
   （再前端）；
5. 冒烟：health / 登录 / 一条普通 NL2SQL。

> ⚠️ 旧镜像起不来 0202 库（`Can't locate revision`）⇒ **必须先降库再换镜像**。

## 五、验收证据（本地实测）

### 发版前收尾批（Task 9，2026-12-10）

- `test_l0_entry_guards.py` 24 passed（8 入口 × deny/pass + 默认源过滤 + KPI NULL 跳过 + user=None 回归）
- `test_data_permission_feature_access.py` 9 passed（fullAccess / 部分授权 missingTables / 类未绑定 / 开关关 / 404 / 身份不可解析 / 与 /effective 口径一致）
- 前端 FeatureAccessGating + DataPermission 测试通过、tsc 干净
- 合并后统一复跑：**118 passed**（两新套件 + 既有 ACL 套件，无夹具争用）
- 审查：Spec ✅ / Approved（无 Critical/Important；4 Minor 均为已声明取舍）

### 端到端 8 项（新增 `backend/app/tests/integration/test_table_acl_end_to_end.py`）

命令（真实 PG 5433 / `qa_metadata_test` + 真实执行漏斗 + 真实 HTTP）：

```
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test \
TEST_NEO4J_URI=bolt://localhost:7688 \
  backend/.venv/bin/python -m pytest app/tests/integration/test_table_acl_end_to_end.py -q
```

结果：**9 passed**（8 项验收 + 1 条灰度隔离用例）。逐项：

| # | 验收项 | 断言 |
|---|---|---|
| 1 | 开关开 + 只授权 PORDER ⇒ NL2SQL 查 BPSUPPLIER | `TableAccessDenied`，`tables=["BPSUPPLIER"]`，`statusForError=403` |
| 2 | 同源关开关 ⇒ 同查询通过 | 返回 `[{"c": 1}]`（真实执行成功） |
| 3 | Agent `execute_sql` 禁表 / `list_tables` | 工具错误含 `TableAccessDenied` + 表名；trace `status=error`；列表不含禁表 |
| 4 | 确定性路径（待到货跟踪）引用禁表 | **HTTP 403**，错误体含 `DWD_PURCHASE_ORDER_DTL` / `DWD_GOODS_RECEIPT_DTL` |
| 5 | 三主体并集 | USER / ROLE / ORGANIZATION 单独授权均可访问；ROLE=BPSUPPLIER + USER=PORDER ⇒ 两者都可达；改用户授权不覆盖角色 |
| 6 | L0 | `GET /datasources` 不含不可见源；`POST /chat` 建会话 403 `DATASOURCE_ACCESS_DENIED` |
| 7 | 元数据库不可用 | `TableAclUnavailable` → `statusForError=503`（注入必抛 session factory 的替身） |
| 8 | 撤销 ≤60s | 写路径 `PUT`（`commitGrantWrite`→`clearCache`）后**无 sleep 立即**拒绝；`DEFAULT_CACHE_TTL_SECONDS=60.0` |

> 第 7 项的替身说明：测试不杀元数据库（会破坏夹具）。按 brief 的「连接失败的会话」
> 近似实现，断言 503 语义；不是“没报错就算过”。

### 定向回归

```
pytest test_data_access_guard test_data_permission_api test_data_permission_migration \
       test_agent_tool_acl test_data_permission_service test_recall_table_acl -q
⇒ 96 passed (67.92s)
pytest test_datasource_api test_chat_api test_pending_delivery_summary_api -q
⇒ 45 passed (58.58s)
```

### 迁移 round-trip

```
alembic downgrade 0201   # 0202 -> 0201（0202 down）
alembic downgrade 0200   # 0201 -> 0200（0201 down）
alembic upgrade head     # 0200 -> 0201 -> 0202
alembic current          # 0202 (head)
```

`alembic check`：**FAIL（既有 drift，与本批无关）**。报出项为
`procurement_object_reconciliation_journal` / `ck_document_intent_state` /
`entity_mapping`/`feature_definition` FK / `procurement_chase_*` 时间列 NOT NULL /
`uq_chase_draft_id` 等；**没有** `data_permission_grant` / `table_acl_enabled` /
`agent_schedule.user_id`。按全局约束**不修**（drift 绿 ≠ `alembic check` 绿）。

### A5 检索基准

```
APP_ENV=test DATABASE_URL=…/qa_metadata python -m scripts.eval.run_eval --run
⇒ passed=True, hit@3=0.987654（门槛 0.933）, hit@5=0.987654,
  mrr=0.982853, pageHitRate=1.0, negativeRejectRate=0.75
  存档 scripts/eval/results/run-20261210T084312Z.json
```

### 前端

```
npx vitest run    ⇒ 308 test files passed / 2985 tests passed (54.61s)
npx tsc --noEmit  ⇒ 无输出（clean）
```

### Lint

```
ruff check app/tests/integration/test_table_acl_end_to_end.py ⇒ All checks passed
```

## 六、灰度演练结论（本地验证；生产由用户执行）

| 演练项 | 结果 |
|---|---|
| 单源开开关 ⇒ 新行为只在该源生效 | ✅ `test_gray_switch_isolates_one_source`：开开关源拒绝、同用户另一源照常执行 |
| 关开关 ⇒ 立即回到上线前行为（回滚路径） | ✅ `test_nl2sql_passes_when_switch_off_same_source`：`PATCH …/table-acl {enabled:false}` 后同查询通过 |
| 写路径撤销 ⇒ 立即生效 | ✅ `test_revocation_is_immediate_after_write_path_clear_cache`：无 sleep 即拒绝 |
| 多进程撤销延迟 | ⏳ 设计接受 ≤60s（TTL 兜底）；未做跨进程演练（见挂账） |

## 七、挂账 / 已知限制

1. `scope.datasource_id` 未贯通 ⇒ 执行层「作用域/执行源一致性」交叉校验当前惰性（follow-up）；
2. 多进程撤销最坏 60s（无 Redis pub/sub 广播）；
3. 表名归一抹掉 schema/owner ⇒ 多 schema 同名表无法区分；
4. **存量调度必须人工补执行身份（终审 I1）**：`agent_definition.owner` 实为
   组织/部门 code（非 username）⇒ 0202 迁移内回填在生产**匹配不到行** ⇒
   存量调度 `user_id` 全为 NULL ⇒ 部署后首次执行被**跳过**（定时任务静默停跑）。
   运维须按 deploy-prod.md 的核查/补救步骤手动补 `agent_schedule.user_id`；
   新建调度默认落创建者，无此问题；
5. 确定性功能对受限用户的体验：**已闭环**（发版前收尾批 Task 9，`16a69c09`+`94282162`）——
   前端按 `GET /data-permissions/feature-access` 隐藏入口（copilot chips / 待到货页 /
   催货页；请求失败 fail-open 放行，执行层 403 兜底）；L0 入口守卫扩面至 8 个数据源入口
   （research / local_import / procurement_analytics / data_quality×2 /
   ontology_discovery 注册+快照 / chat L1 KPI 按 `kpi.datasource_id`）。
   残余：`data_quality` 的**无 datasourceId** 路径（`GET /rules` 全量、
   `POST /scores/compute` 全量计算）在入口层不判可见性（L3 执行层仍兜底）；
   `data_quality_rule_params` / `procurement_bindings` 只读端点按 Task 1 裁定后置；
   前端 `THBI_DATASOURCE_ID=1` 是后端硬规则的镜像常量（放开数据源选择时须同步）。

## 八、测试环境

- 元数据库：真实 PostgreSQL `localhost:5433/qa_metadata_test`（Alembic 建 schema）；
- 业务库：本地用**测试库自身**作 PG 业务库替身（真实 asyncpg + 真实只读事务）；
- 生产 Oracle 不可达；测试**未发起任何真实 Oracle 连接**（conftest 禁令）。
