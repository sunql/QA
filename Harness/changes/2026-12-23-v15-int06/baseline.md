# INT-06 · 基线

| 项 | 值 |
|---|---|
| 工作包 | **INT-06 · Oracle、MySQL、PostgreSQL 三库执行对照**（V1.5.1 · B_数据与语义 · 第 2 批 · P0） |
| 基线 | `origin/main` = `8d4cd0bd`（第九次重算 CI 基线） |
| 分支 | `feat/v15-int06`（工作区 `.worktrees/v152-e`） |
| 迁移 head | **0226**（唯一）⇒ 本包**零迁移** |
| 前置已合并 | **INT-01**（#288 `bf152f67`）统一语义查询服务 + C4 方言生成；PG 已有实测 |
| 新增开关 | **无**（未新增任何开关 ⇒ 回退面 = 既有逐入口开关） |
| CI 基线 | 本包新增 **1 个 integration 文件** ⇒ **需重算基线**（见 verification.md §5） |

## 起点取证

| 项 | 结论 |
|---|---|
| 已有方言能力 | `procurement_query_utils.SqlDialect`（oracle / mysql / postgresql 三分叉） |
| 已有受控 SQL | `object_instance_query.buildControlled{Summary,Count,Lines}Sql`（含分页 / 排序 / 聚合） |
| 已有 PG 实测 | INT-01 集成夹具（`_v14_ont04_support.seedOnt04World` + API 链路） |
| **缺口 1** | **无「同一快照可装载到三库」的底座** ⇒ 本包新建 |
| **缺口 2** | **Oracle 12c 分页子句顺序非法**（`FETCH FIRST n ROWS ONLY OFFSET m`）⇒ 本包修 |
| 外部阻塞 | **无 Oracle / MySQL 获准隔离实例** ⇒ 两库只能「编译通过、运行待验」 |

## 环境（本轮实测）

```
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152e
TEST_NEO4J_URI=bolt://localhost:7688
MILVUS_TEST_DB_NAME=qa_v152e   MILVUS_URI=http://127.0.0.1:19531
venv：backend/.venv（主工作区共享；PYTHONPATH=. 指向 worktree 源码）
```

- Python 3.12 · pytest（`-p no:randomly`）· sqlglot 30.22.0
- 驱动齐备：asyncpg / aiomysql / oracledb（**本机无对应实例**）
