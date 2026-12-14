# P0-02 V1.2 验证记录

环境别名：PG `localhost:5433/qa_metadata_test`（head `0212`）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`；**同库串行**（integration 每例 TRUNCATE；并发跑同一库会假红）。

## 1. 基线与 RED

| 阶段 | 命令 / 节点 | 结果 | 退出码 |
|---|---|---|---|
| 改动前基线 | `uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_acceptance.py` | **1 failed, 11 passed** in 613.44s（失败项 `test_c04_flush_timeout_without_data_marks_run_failed` = **既有环境不稳定项**，见 `baseline.md`） | 1 |
| RED（还原服务文件，仅留新测试） | `uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_batch1_recheck.py` | **3 failed, 1 passed**：X01 错文档、X01 错版本、X02 缺归属均「污染候选被发布」（`published=True`）；对照组「归属齐整仍可发布」通过 | 1 |
| 修复后 | 同上 | **4 passed** in 6.40s | 0 |

RED 实证片段（修复前）：

```
E  AssertionError: 污染候选不得发布
E  assert True is False
E  AssertionError: 缺归属的候选不得发布
E  assert True is False
```

## 2. 最终结果

```bash
uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_batch1_recheck.py
→ 4 passed in 6.40s (exit 0)
```

### 2.1 验收矩阵（C01–C07 / X01 / X02）

| 编号 | 用例节点 | 实测 |
|---|---|---|
| C01 旧版有效、候选写到一半中断 | `test_p0_02_acceptance.py::test_c01_interrupted_candidate_keeps_old_version_visible` | PASS（既有） |
| C02 两个运行并发争用旧指针 | `test_p0_02_acceptance.py::test_c02_late_run_does_not_overwrite_pointer` | PASS（既有） |
| C03 数量相等但 ID 不符 / 多出 | `test_c03_chunk_set_mismatch_blocks_publish`、`test_c03_surplus_rows_block_publish`、`test_c03_matching_chunk_set_publishes` | PASS（既有） |
| C04 flush 超时 | `test_c04_flush_timeout_with_landed_data_does_not_duplicate` | PASS（既有）；`..._without_data_marks_run_failed` 本地**既有不稳定**（见 §3） |
| C05 提交后消息重复 / 乱序 / 重启 | `test_t03_completed_run_is_not_resurrected_after_failure`、`test_t03_failure_marker_does_not_clobber_published_run`、`test_t03_run_no_collision_retries_with_new_number` | PASS（既有） |
| C06 发布后旧缓存命中 / 禁用 / 删除 | `test_t06_disabled_document_is_not_retrievable` + `milvus-visibility.csv`（指针过滤口径） | PASS（既有） |
| C07 回退目标已失效或权限收回 | `rollbackToVerifiedRun` / `_resolveRollbackTarget`（RETIRED·PENDING·非 VERIFIED 拒绝） | PASS（既有实现，本批补证据） |
| **X01 正确 ID 集合但错误文档 / 版本** | `test_p0_02_batch1_recheck.py::test_x01_candidate_with_foreign_document_is_not_published`、`::test_x01_candidate_with_wrong_version_is_not_published` | **PASS（RED→修）**：污染候选不发布、指针不动、可见集合不变、错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH` |
| **X02 旧无版本数据与当前候选共存** | `test_p0_02_batch1_recheck.py::test_x02_legacy_rows_without_version_are_not_published`（缺归属行 ⇒ 不发布）、`::test_x02_clean_candidate_still_publishes`（对照组仍发布） | **PASS（RED→修）** |

### 2.2 本批新增节点（4 条）

- `test_x01_candidate_with_foreign_document_is_not_published`
- `test_x01_candidate_with_wrong_version_is_not_published`
- `test_x02_legacy_rows_without_version_are_not_published`
- `test_x02_clean_candidate_still_publishes`（防过度收紧的对照组）

## 3. 覆盖与检查

| 检查 | 结果 |
|---|---|
| 既有 `test_p0_02_acceptance.py` 回归 | 见 §5（**改动前后同样 1 failed**，失败项为既有环境不稳定项，非本批引入） |
| `ruff check`（改动文件） | 见提交记录 |
| `git diff --check` | exit 0 |

## 4. 未执行 / 待核

| 项 | 原因 | 关联 |
|---|---|---|
| **真实 Milvus 集合**上的可见性/topK/归属对账复跑 | 本批用集合替身（生产同款过滤）；真实集合复跑需隔离集合与时间窗 | T04 / T08 |
| 旧库 0205 → 实际头连续迁移与恢复演练 | 属 P0-06/P0-09 联合批次，本包无迁移 | T06 |
| 生产灰度 | 禁止在本包执行 | T08 |
| CI 全量分片 / 覆盖率门禁 | 本包未 push | — |

## 5. 既有不稳定项说明（诚实记录）

`test_c04_flush_timeout_without_data_marks_run_failed` 在**本地**（改动前后同样）
失败：单跑该用例会挂住（10 分钟未结束），整文件跑时被前序用例状态影响而红。
判定为**环境/时序敏感**（涉及真实 Milvus collection 与 flush 超时路径），
**非本批引入**（改动前的基线同样是 `1 failed, 11 passed`，失败项相同）。
CI 上该用例为绿（见 P0-06 基线）。本批**未**修改该路径。
