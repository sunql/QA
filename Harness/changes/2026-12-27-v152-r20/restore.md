# B5 · R20 · restore（恢复与对账）

- **SHA**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（基线；代码提交 `10321d0d（编排器代码 2528a1ee）`）
- **环境**：PG `127.0.0.1:5434/qa_metadata_test_v152_r20`（独立测试库）；Neo4j `bolt://localhost:7688`；Milvus `http://127.0.0.1:19530`（单实例）
- **开关**：默认 `QA_TEST_PG_RESET=full`、`WIKI_BATCH_VECTOR_DELETE_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=true`
- **迁移头**：`0233 (head)`（`evidence/alembic-heads.txt`）
- **未触碰**：生产；5433 的 `qa_metadata`；Milvus `default` 库；既有容器未起停

## 1. 恢复执行记录

| # | 动作 | 命令 | 期望 | 实际 | 证据 |
|---|---|---|---|---|---|
| 1 | 默认开关核对 | `env -i PATH="$PATH" python3 scripts/ci/b03_experiment_guard.py restore-check --json` | exit 0 / ok=true | `full/false/true`，exit 0 | `evidence/guard/restore-check-default.json` |
| 2 | 负例核对 | `env -i PATH="$PATH" QA_TEST_PG_RESET=selective python3 scripts/ci/b03_experiment_guard.py restore-check --json` | exit 2 | ok=false，`QA_TEST_PG_RESET 必须恢复 full`，exit 2 | `evidence/guard/restore-check-selective.json` |
| 3 | 测试库可查/迁移头 | `docker exec qa-pg-a1 psql -U qa_user -d qa_metadata_test_v152_r20 -tAc "select current_database()||'|'||(select version_num from alembic_version);"` | 库名 + `0233` | `qa_metadata_test_v152_r20|0233`，exit 0 | `evidence/restore-db-check.txt` |
| 4 | 服务/快照对账 | `docker ps` 快照比对 | 与执行前一致 | 既有容器未起停/未新建/未销毁；PG/Neo4j/Milvus 容器仍在（Up 3 days） | `evidence/docker-ps.txt` |
| 5 | 既有资产未改写 | `git diff --stat fe2fe77e -- scripts/ci/b03_experiment_guard.py scripts/ci/analyze_three_rounds.py scripts/ci/ci_perf_rounds.py scripts/ci/ci_perf_report.py Harness/changes/2026-12-27-v152-int-08` | 无差异 | 空，exit 0 | `evidence/unchanged-check.txt` |
| 6 | 新工具关闭态 | `git grep -n 'int08_group_runner\|int08_group_matrix' -- .github` | 无引用 | none | `evidence/unchanged-check.txt` |

## 2. 隔离资源与快照说明

- 本包**没有**创建新 PG 库/逻辑库/集合/Neo4j 实例，也没有启动/停止/重建既有容器；只在本包独立测试库
  `qa_metadata_test_v152_r20` 上运行既有 pytest 夹具（其既定行为是每测试 TRUNCATE 该测试库）。
- 四组隔离实例**尚未供给**（T04 待验），因此不存在四组快照可恢复/对账；不把单实例共享冒充四组恢复。
- 恢复四组隔离实例后的对账条件（环境方 + D 线 + B5）：四套 PG/Milvus/Neo4j 各自独占端口/库名；先 `restore-check` 与
  `b03_experiment_guard.py matrix` 确认四组隔离与开关矩阵，再按 `summary.md` §6 执行；保留每轮每组 env 快照。

## 3. 数据残留与审计

- 未写入业务生产数据；未清理/改写任何既有审计或历史归档；失败记录（RED 日志、PG 清理环境名差异、守卫拒绝输出）均保留。
- 无新增/修改迁移；`alembic heads` 仍为单头 `0233`。
