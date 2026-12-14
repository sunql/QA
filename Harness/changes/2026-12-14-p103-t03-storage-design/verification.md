# P1-03.T03 验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test`
（`alembic_version` = `0210`）。
空库/旧副本验证另建 scratch 库 `qa_metadata_test_t03`（**用完已 DROP**）。

> ⚠️ **alembic 的 URL 来源**：`alembic/env.py` 用 `getSettings().databaseUrl`
> ⇒ 读的是 **`.env` 的 `DATABASE_URL`**，**不是** `TEST_DATABASE_URL`。
> ⇒ 想对**指定库**跑迁移必须改 `DATABASE_URL`（本次空库/旧副本验证即如此），
> 否则会打到 `.env` 指向的库（本地开发库 `qa_metadata`）。

## 1. 完成判据逐条

| 判据 | 验证 | 结果 |
|---|---|---|
| **迁移可重复在空库验证** | 新建空库 → `alembic upgrade head` | **exit 0**，`alembic_version` = `0210` |
| **迁移可重复在旧副本验证** | 降到 0209 + 插入 3 条存量行 → `upgrade head` | **exit 0**，存量行存活（`execution_id` 全 NULL） |
| **旧读者保持兼容** | 新列全部 `nullable=YES`（information_schema 核对 4 列） | ✅；且新列**不在**任何 CHECK / NOT NULL 依赖里 |
| **失败不会发布无来源关键结论** | 迁移**零数据写入**（AST 守卫） | ✅ 见 §2 |

### 空库（从零）

```
CREATE DATABASE qa_metadata_test_t03;   -- 空
DATABASE_URL=…/qa_metadata_test_t03 alembic upgrade head
→ exit 0；alembic_version = 0210
```

落地结构（information_schema / pg_indexes 核对）：

```
evidence.execution_id              uuid          nullable=YES
session_message.execution_id       uuid          nullable=YES
session_query_state.last_execution_id uuid       nullable=YES
session_query_state.policy_fingerprint varchar   nullable=YES
ix_evidence_execution_id
ix_session_query_state_last_execution_id
uq_session_message_session_execution
```

### 旧副本（0209 + 存量数据）

```
alembic downgrade 0209              → exit 0
INSERT 3 条 session_message（同一 session 两行 + 另一 session 一行，均无执行号）
alembic upgrade head                → exit 0      ★ 加 UNIQUE 键没有炸存量
select count(*), count(execution_id) from session_message → 3 | 0
```

⇒ **PG 的 UNIQUE 把 NULL 视为互不相等** ⇒ 存量行（`execution_id IS NULL`）
不受新唯一键约束 ⇒ 迁移不需要任何数据清洗，也不会因为存量重复而失败。

### 往返（幂等）

```
downgrade 0210 → 0209   exit 0
upgrade   0209 → 0210   exit 0     （再一轮同样 exit 0，行数与 NULL 数不变）
```

## 2. 守卫（`app/tests/unit/test_p103_t03_migration_guard.py`，7 passed）

| 用例 | 断言 |
|---|---|
| `test_upgrade_only_changes_structure` | `upgrade()` 只出现 `add_column` / `create_index` / `create_unique_constraint` |
| `test_downgrade_only_undoes_structure` | `downgrade()` 只出现 `drop_*` |
| `test_migration_writes_no_data` | 无 `op.execute`；源码里无 `INSERT INTO` / `UPDATE ` / `DELETE FROM` |
| `test_new_columns_are_nullable` ×4 | 4 个新列都**显式** `nullable=True` |

★ 这条守卫是**实质**的，不是形式主义：给存量行补一个「按当前策略算出的
`policy_fingerprint`」看起来能把 unknown 变 complete，但那是**把当前规则伪装成
当时的指纹**（P1-03 判据 A 明令禁止）⇒ 存量行永远「一致」⇒ J03 收窄判定永远
不触发 ⇒ 整条证据链失效而**没有任何一行代码报错**。

## 3. ORM ↔ schema 一致性

`alembic check` 在本仓**当前就是红的**（既有债，与本批无关）：测试库里躺着
2026-09-30 的备份表（`session_message_bak_20260930` /
`evidence_20260930` / `knowledge_claim_20260930` / `wiki_page_20260930` …），
ORM 不声明它们；另有 `procurement_chase_*` 的 nullable 漂移与
`wiki_compile_task` 的索引漂移。

⇒ 判定方式：**对比漂移集合**（改模型前后各跑一次 `alembic check`）：

| | 漂移里出现「我的新列/新索引/新唯一键」 |
|---|---|
| 改模型**前** | ✅ 6 处（DB 有、模型无 ⇒ 该改） |
| 改模型**后** | **0 处** ⇒ **模型与迁移后的 schema 完全一致** |

## 4. 静态检查

```
ruff check（models.py / wiki_models.py / 0210 迁移 / 守卫测试）→ 新增 0 条告警
（models.py 改前改后各 11 条，逐条 diff 一致；wiki_models.py 全绿）
```

## 5. 本批明确不做

- **写入链**（执行号生成点 / ContextVar / 落库）—— 属 **T04 记录事实**；
  本批只把**存储形状**定下来（列 / 键 / 索引 / 兼容策略）。
- **制度解释来源**（chunk / document / 页码 / 坐标）—— 属 **T05 定位原文**。
- **多步逐步指纹** —— 行级单指纹覆盖不了全部步骤（T02 已把这类回答标为
  unknown）；逐步指纹随 T04 裁决。
- **`evidence` ↔ `knowledge_claim` 多对多**（一条证据供多个结论）—— 属 T04。
- **回填** —— 一律不做（见 §2）。
