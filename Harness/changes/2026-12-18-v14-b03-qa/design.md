# B03-QA 对照回归设计

## 候选与开关

- 组合候选分支 `qa/v14-b03-final` @ `c3c7bd0eae510ffef22c7f0646c974aeeb9d5f7f`
  = `origin/main` `85d10606` + B03-PG `36845dff` + B03-MV `7152a980`（仅本地评估，不推送、不合并）。
- 开关：`QA_TEST_PG_RESET`（`full` 默认 / `selective`）与 `WIKI_BATCH_VECTOR_DELETE_ENABLED`（`false` 默认 / `true`）。
- 实验组：
  - A：`full` / `false`（原行为参照）
  - B：`selective` / `false`（PG 单因子）
  - C：`full` / `true`（Wiki 单因子）
  - D：`selective` / `true`（组合）

## 冻结清单

- 集成测试文件：490 个（`full/manifest/files.txt`、`files.nul`）。
- 四分片（按 `find app/tests/integration -name 'test_*.py' | sort` 下标 mod 4）：
  shard 0=123、shard 1=123、shard 2=122、shard 3=122 个文件。
- 收集节点数：shard 0=1214、shard 1=1278、shard 2=1139、shard 3=1208（共 4839）。
- 文件与节点清单 SHA256：`full/manifest/sha256.txt`。

## 隔离运行环境

本地四分片并行诊断栈（不改 `ci.yml`）：

- PG：4 个独立 `postgres:16-alpine` 容器（`127.0.0.1:5437..5440`），库名均为 `qa_metadata_test`
  （多个迁移测试硬编码要求精确库名，故每个分片独占一个 PG 容器）。
- Neo4j：4 个独立 `neo4j:5.23-community` 容器（`17688..17691`）。
- MinIO：4 个独立 `minio/minio:RELEASE.2023-03-20T20-16-18Z` 容器（`9002..9005`，与 CI 同镜像）。
- Milvus：1 个 `milvusdb/milvus:v2.4.6`（`19531`，挂载 `docker/milvus-user.yaml` 5 QPS flush 配额），
  每分片独占逻辑库 `qa_test_b03_s0..s3`，各库集合隔离、flush 配额按集合计。

## 运行口径

- 运行器：`full/run_full_shard.sh <round> <group> [shard...]`，四分片并行。
- 每分片命令与 ci.yml 一致：
  `.venv/bin/pytest <shard files> -q -p no:randomly -p ci_phase_times --durations=50 --durations-min=1 --junitxml=...`
- 环境变量：`GITHUB_SHA`、`GITHUB_RUN_ID`、`GITHUB_RUN_ATTEMPT`、`QA_SHARD_INDEX`、
  `QA_PHASE_LOG`、`QA_OPS_LOG`、`QA_SESSION_LOG`，所有输出目录为 CI 产物结构
  `<sha>/<run_id>/<attempt>/<shard>/`。
- 分片结束校验：`session.json` 存在、`exit-code.txt` 为 0、四片齐全；缺失/取消判无效。
- 汇总：`scripts/ci/summarize_integration.py` + `full/analyze_full.py`；分片级指标与
  中位数/偏斜/累计执行器收益按 Q4 口径计算，诊断子步骤不与外层 `pg.truncate` 重复相加。
- 说明：服务启动/依赖安装/迁移耗时由预启动的本地栈承担，不混入 pytest 秒数；
  本地栈为诊断环境，不替代 GitHub CI 结果，绝对耗时与 CI 存在环境差异。
