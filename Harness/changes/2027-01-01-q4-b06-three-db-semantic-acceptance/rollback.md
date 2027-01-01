# Q4-B06 · rollback ｜ 回退方案

日期：2027-01-01 ｜ 分支 `feat/q4-b06-three-db-semantic-acceptance` ｜ 执行 HEAD `f004db42`

---

## 1　回退面（本包动作清单）

| 动作 | 性质 | 回退方式 |
|---|---|---|
| 在隔离库 `localhost:5434/qa_metadata_test_q4b06` 装载 INT-06 夹具（`int06`、`int06_other` schema） | 可逆（仅隔离测试库，public 187 表未改） | `DROP SCHEMA IF EXISTS int06, int06_other CASCADE`（**只对 q4b06**） |
| 生成产物目录 `Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance/` | 可逆（仅 Git 文档/证据） | `git rm -r …` 或 `git revert <commit>` |
| 临时 DSN / 连接 | 无持久对象（DSN 仅运行器进程内从 `.env` 读取，不落盘） | 无操作 |
| 共享 5433（`qa_metadata` / `qa_business`） | **零写入**（全部只读 SELECT） | 无需回退 |
| Oracle / MySQL 实例 | **未登录、未写入** | 无需回退 |
| 产品代码 / 配置 / 授权数据 / 镜像 | **零改动** | 无需回退 |
| `/tmp` 临时文件 | 已清理（`/tmp/q4b06_*` 运行后即删） | `rm -f /tmp/q4b06_*` |

**不存在不可逆动作。**

---

## 2　回退步骤

```bash
# ① 清理隔离库内的 INT-06 夹具（⚠️ 仅对 qa_metadata_test_q4b06 执行；严禁对 5433/生产库执行）
docker exec qa-pg-a1 psql -U qa_user -d qa_metadata_test_q4b06 -c \
  "DROP SCHEMA IF EXISTS int06 CASCADE; DROP SCHEMA IF EXISTS int06_other CASCADE;"

# ② 清理 /tmp 临时产物
rm -f /tmp/q4b06_*

# ③ 清理归档（二选一）
git rm -r Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance/
# 或
git revert <本包 commit SHA>
```

---

## 3　回退后核查表

| 核查项 | 期望 | 实测（运行后 / 清理前） |
|---|---|---|
| 5434 q4b06 无 `int06%` schema 残留 | 空 | 清理前 `int06,int06_other`（步骤 ① 后应为空） |
| 5434 q4b06 `public` 表数未受夹具影响 | 187 | ✅ `evidence/06`：`public_tables=187` |
| 5434 q4b06 alembic 版本不变 | `0235` | ✅ `evidence/01`、`06` |
| 5433 `qa_metadata` / `qa_business` 无 `int06%` schema | 空 | ✅ `evidence/06`：`(none)` / `(none)` |
| 5433 `qa_business` 行数未变 | 19 / 14 / 5 | ✅ `evidence/06`：19 / 14 / 5 |
| 5433 `qa_metadata` 版本/登记未变 | alembic 0235；`llm_config` 7 / 4 active；`agent_tool_config` 17（13/4） | ✅ `evidence/01`、`05`、`06` |
| 外部实例（Oracle / MySQL）无残留对象 | 无 | ✅ 本包零连接（除 TCP 探针） |

---

## 4　建议

- `evidence/` 与 `deliverables/` 即使回退也建议作为**只读证据**保留：
  「PG 腿 15/15 实跑通过、Oracle/MySQL 未获准未执行、300 题空集 unknown」这些事实
  不会因回退而消失；回退代码 ≠ 回退事实。
- 若要重跑，见 `verification.md` §5 复跑方式；重跑会重新装载 `int06`/`int06_other` 夹具。
