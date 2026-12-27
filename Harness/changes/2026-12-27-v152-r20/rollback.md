# B5 · R20 · rollback（回退与恢复）

## 1. 本包改动范围

- 新增离线脚本：`scripts/ci/int08_group_matrix.py`、`scripts/ci/int08_group_runner.py`（均**未接入 CI workflow**，处于关闭态）。
- 既有测试文件追加 7 个节点：`backend/app/tests/unit/test_v15_int08_experiment_guard.py`。
- 零生产代码、零迁移、零开关默认值、零 CI 配置、零 `baseline.csv` 改动。

## 2. 代码回退

```bash
# 代码提交回退（在 feat/v152-r20 上；代码提交 = 10321d0d（编排器代码 2528a1ee））
git revert 10321d0d（编排器代码 2528a1ee）

# 或仅移除工具文件、保留测试（工具可按需保留在关闭态）：
git rm scripts/ci/int08_group_runner.py scripts/ci/int08_group_matrix.py
```

- 回退后：既有守卫 `b03_experiment_guard.py`、三轮分析器 `analyze_three_rounds.py`/`ci_perf_*`、
  `Harness/changes/2026-12-27-v152-int-08/` 与 `2026-12-22-v15-int08/` 均**原样未动**（V-19 `evidence/unchanged-check.txt`）。
- 不影响任何 CI job / 门禁 / 分片归属（工具不参与任何 job；unit 测试文件按路径哈希分片，文件归属不变）。

## 3. 默认开关与隔离资源恢复

| 项 | 恢复值 | 核对 |
|---|---|---|
| `QA_TEST_PG_RESET` | `full` | `restore-check` exit 0（`evidence/guard/restore-check-default.json`） |
| `WIKI_BATCH_VECTOR_DELETE_ENABLED` | `false` | 同上 |
| `WIKI_VECTOR_SYNC_ENABLED` | `true`（不得关闭） | 同上；`selective` 等负例 exit 2（`restore-check-selective.json`） |
| 本包测试库 | `qa_metadata_test_v152_r20`（仅既有 pytest 夹具按测试 TRUNCATE；未新建/删除库） | `evidence/restore-db-check.txt`（可查、迁移头 0233） |
| 服务/快照 | 未新建/未起停/未销毁；`docker ps` 既有容器状态不变 | `evidence/docker-ps.txt` |
| 生产 / 5433 `qa_metadata` / Milvus `default` | 未触碰 | 本包全程未连接 |

## 4. 回退判定

- 发现共享实例被放行、12 行被伪造、混 SHA 被放行、凭据写入 CSV/日志、或既有守卫/分析器/归档被改写 ⇒ 立即
  `git revert` 本包提交并停用 `int08_group_runner.py`，保留失败原件，不删除证据。
- 四组实机执行前若已有 `group-matrix.csv`，编排器会拒绝覆盖（不混历史数据）；回退不自动删除外部已产出的记录。
- 本包不触碰生产、不代签 G1–G5。
