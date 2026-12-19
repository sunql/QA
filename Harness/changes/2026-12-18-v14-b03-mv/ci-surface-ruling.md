# #249 CI Surface 变更书面裁决材料（merge-gate exit 6）

## 触发项

- 修改文件：`backend/app/config.py`（新增 `wikiBatchVectorDeleteEnabled`，默认 `False`，alias `WIKI_BATCH_VECTOR_DELETE_ENABLED`），以及 `milvus_client.py` 的 re-export / 规范化调整。
- merge-gate `/ failure-set-diff` 判定 `CI_SURFACE_CHANGED`（exit 6）：9/9 测试检查通过，非测试失败。

## 默认行为与边界

- `WIKI_BATCH_VECTOR_DELETE_ENABLED` 默认 `false`；`WIKI_VECTOR_SYNC_ENABLED` 总开关优先。
- 默认路径不变：子开关关闭时 `deletePages` 仍逐页 delete + flush；单删、更新重嵌、索引发布路径不改；0 命中零调用、单命中原路径。
- M3.3 检索孤儿保护独立于批量开关：PG 权威查询成功且缺失的向量命中不输出标题/正文/引用；PG 核验失败 fail-closed（503）。
- 不修改 `ci.yml`、分片算法、超时、测试清单；不删除/跳过既有测试；新增 1 个集成测试文件 `backend/app/tests/integration/test_b03_wiki_vector_delete.py`。

## Rebase 核查（C02 交互）

- C02 `e6aec41b` 实际修改的是 `backend/app/services/wiki_import_service.py`（删除无条件重复的 `syncPagesBestEffort` 调用）并新增 3 个测试文件；**未修改** `wiki_page_service.py` 或 `milvus_*`。
- `perf/v14-b03-wiki-delete` rebase 到 `origin/main` `12077da8` **零冲突**。
- 语义叠加核查：C02 只影响 Wiki 导入收尾的向量同步次数；B03-MV 仅改批删调用链与 `searchSemantic` 孤儿过滤，二者无重复调用叠加。
- rebase 后本地回归：`ruff` 通过；`test_milvus_wiki_batch` / `test_wiki_vector_service` / `test_b03_wiki_vector_delete` / `test_wiki_batch_delete_api` / `test_v14_c02_wiki_import_lifecycle` / `test_v14_c02_artifact_reconciliation` / `test_v14_b01_publish_recovery` 合计 **103 passed / 7 skipped**（7 skipped 为 B01 真实 embedding 外部待验，非失败）。

## 请求裁决

- 请确认 `config.py` 仅新增默认关闭的独立子开关，默认 CI 行为不变；请维护者 / bypass 账号对 `CI_SURFACE_CHANGED` 作书面豁免决定。
- **合并后基线重算**：本 PR 与 #248 各新增 1 个 integration 文件（合计 +2）；按 `Harness/rules/测试规范.md`，应在两者都合并后**统一重算一次** CI 基线（`Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`），不要逐 PR 重算（D07 台账“#248 未新增 integration 文件”为笔误）。
