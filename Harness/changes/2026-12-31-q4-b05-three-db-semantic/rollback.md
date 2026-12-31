# Q4-B05 · rollback ｜ 三库语义集与只读环境准备

> 候选：`84167252972da724d04ee12684adc4aa5e906a82`
> **本包无不可逆动作。** 回退 = 丢弃本包产物 + 清理隔离库内 INT-06 夹具 schema。

---

## 1　本包做了什么（回退面清单）

| # | 动作 | 落点 | 可逆？ | 回退动作 |
|---|---|---|---|---|
| A1 | 新建归档目录（6 件套 + 2 目录） | `Harness/changes/2026-12-31-q4-b05-three-db-semantic/` | ✅ 完全可逆 | `git rm -r Harness/changes/2026-12-31-q4-b05-three-db-semantic/`（或 `git revert <commit>`） |
| A2 | 隔离库装载 INT-06 夹具 | `localhost:5434/qa_metadata_test_q4b05` 的 `int06` / `int06_other` schema（4 张表：18/9/1/1 行） | ✅ 完全可逆 | `DROP SCHEMA IF EXISTS int06 CASCADE; DROP SCHEMA IF EXISTS int06_other CASCADE;`（**仅本包专用隔离库**） |
| A3 | 临时 CSV / 日志 | `/tmp/q4b05_int06_pg.csv`、`/tmp/q4b05_sem_empty.csv`、`/tmp/q4b05_pg_run.log` | ✅ | `rm -f /tmp/q4b05_*`（**不随归档，天然丢弃**） |
| A4 | 5433 只读 SELECT | `qa_metadata` / `qa_business` | ✅ 无写入 | **无需回退**（只读） |
| A5 | 外部实例只读元数据探测 | Oracle `192.168.205.70`（4 条 SELECT）、MySQL `10.10.101.55`（只读元数据）、本地 demo MySQL（账号/授权清单） | ✅ 无写入 | **无需回退**（只读；无账号创建、无授权变更、无建/删表） |

## 2　明确**没有**发生的动作（回退无对象）

| 项 | 状态 |
|---|---|
| 生产代码 / 迁移 / 开关改动 | **零** |
| `.github/workflows/` / CI 基线文件改动 | **零** |
| 5433 上的 INSERT/UPDATE/DELETE/TRUNCATE/DDL | **零**（全程 SELECT） |
| 外部实例上的 CREATE/DROP/GRANT/账号创建 | **零** |
| 临时账号 / 临时库 / 临时 schema（外部实例侧） | **零**（未创建 ⇒ 无回收对象） |
| `git push` / PR / 合并 / 标签 | **零** |
| `qa_readonly` 等账号的开通或授权变更 | **零**（本包**只核实其存在性**，未开通、未改授权） |
| Oracle 11g `ROWNUM` 分页分支 | **未做**（本包不写代码） |

## 3　回退步骤（按序）

```bash
# ① 清理隔离库内的 INT-06 夹具（本包专用库；⚠️ 只对 qa_metadata_test_q4b05 执行）
PGPASSWORD=<redacted> psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4b05 -c \
  "DROP SCHEMA IF EXISTS int06 CASCADE; DROP SCHEMA IF EXISTS int06_other CASCADE;"

# ② 清理 /tmp 临时产物
rm -f /tmp/q4b05_*

# ③ 清理归档（本包提交若已落地）
git rm -r Harness/changes/2026-12-31-q4-b05-three-db-semantic/
# 或：git revert <本包 commit SHA>
```

**回退后核查**

| # | 核查项 | 命令 | 期望 |
|---|---|---|---|
| R1 | 隔离库无 int06 残留 | `psql -p 5434 -d qa_metadata_test_q4b05 -Atc "select nspname from pg_namespace where nspname like 'int06%';"` | 空 |
| R2 | 隔离库 `public` 未受影响 | `psql -p 5434 -d qa_metadata_test_q4b05 -Atc "select count(*) from information_schema.tables where table_schema='public';"` | 187（回退前后相同） |
| R3 | 5433 未被写 | `psql -p 5433 -d qa_metadata -Atc "select version_num from alembic_version; select count(*) from business_object_release_publication;"` | `0235` / `0`（与 `evidence/04` §4 一致） |
| R4 | 外部实例无残留对象 | Oracle：`SELECT count(*) FROM user_objects WHERE object_name LIKE 'DWD_%'`；MySQL：`SHOW DATABASES` | 无 int06 相关对象；库列表与 `evidence/04` §2.4 一致 |
| R5 | 工作区干净 | `git status --short` | 仅本包目录（或全空） |

## 4　回退后**仍需**保留的东西

| 项 | 为什么 |
|---|---|
| `evidence/*.log` | 是 D01 → B05 → B06 的授权状态证据链；**回退代码不等于回退事实**（Oracle/MySQL 未获准、300 题空集这些事实不会因回退而消失） |
| `deliverables/b06-precheck-table.md` | B06 的输入；B06 若未收到，W4 会重复踩同一个坑 |

⇒ **建议**：即使回退，也把 `evidence/` 与 `deliverables/` 作为**只读证据**保留在归档中，
只回退代码类改动（本包为零）。

## 5　不可逆项

**无。**

本包唯一涉及「外部状态」的动作是隔离测试库内创建 `int06` / `int06_other` schema，
且它们由 `int06_crossdb_drill.py --load` **幂等重建**（脚本每次先 `DROP SCHEMA ... CASCADE`），
删掉即回到本包开工前的状态。
