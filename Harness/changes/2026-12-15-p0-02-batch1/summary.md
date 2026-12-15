# P0-02 知识版本与索引一致性 — V1.2 批次汇总

## 工作包信息

```
工作包  P0-02 知识版本与索引一致性（派单序号 07/09，V1.2 增量）
基线    main 8a8ab85e
分支    feat/p0-02-index-consistency（未 push）
结论    发布链「写错不许发」从「数量 + chunk_id 集合」扩展到
        「数量 + chunk_id 集合 + 片段归属(document_id/version_id)」；
        四态夹具与三张证据表已交付；真实 Milvus 复跑与旧库迁移演练后置
```

## 实际改动文件

| 文件 | 改动 |
|---|---|
| `backend/app/services/document_index_publish_service.py` | 对账输出字段追加 `version_id`；新增 `_ownershipMatches` / `_ownershipSummary` / `_catalogDocumentId`；`_reconcileForPublish` 增 `expectedDocumentId` / `expectedVersionId` 并在集合匹配后核归属（不符 ⇒ 禁止发布、错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH`、指针不动） |
| `backend/app/tests/integration/test_p0_02_batch1_recheck.py`（新） | 4 条验收（X01 错文档 / X01 错版本 / X02 缺归属 / X02 对照组） |

无迁移、无接口契约变化、无生产配置变化。

## 未重写的现有能力（复用）

发布编排（对账 → VERIFIED → 指针 CAS → 保留窗口清理）、指针单调前进 + 版本守卫、
回退目标状态校验（RETIRED / PENDING / 非 VERIFIED 拒绝）、悬挂清扫
（`sweepStaleIndexRuns`，由 `document_index_run_open.py` 接线）、检索侧 fail-closed
批次过滤与目录可见性过滤、双版本夹具与读数工具。

## 测试结果

| 集合 | 结果 |
|---|---|
| `test_p0_02_batch1_recheck.py`（本批新增 4 条） | **4 passed**（修复前 3 failed / 1 passed） |
| 既有 `test_p0_02_acceptance.py`（12 条） | 改动前后同为 **1 failed / 11 passed**（失败项为**既有环境不稳定项**，非本批引入，见 `verification.md §5`） |
| `git diff --check` | exit 0 |

## 专项交付物

| 文件 | 内容 |
|---|---|
| `release-fixture.json` | 四态夹具（有效 / 候选 / 退役 / 不可恢复）+ 不变量 + 可复跑验证节点（交解析、证据、融合检索三方） |
| `pointer-race.csv` | 指针竞争与发布裁决逐场景（场景 / run / 指针前后 / published / 可见集合前后 / 错误码 / 验证节点） |
| `milvus-visibility.csv` | 12 种可见性条件（批次指针 / 目录停用归档 / 归属污染 / 缺归属旧行）× 期望可见性 × 过滤层 × 验证节点 |
| `replay.md` | 恢复路径现状（flush 超时、查询抖动、重复/乱序消息、重启接线）+ 本批修复说明 + 未执行项 |

## 未解除阻塞 / 待决

1. **真实 Milvus 集合**上的可见性 / topK / 归属对账复跑：本批用集合替身（生产同款
   过滤 `_filterHitsByPointer`）⇒ **真实向量可见性未证**（需隔离集合 + 时间窗）。
2. **旧库 0205 → 实际头连续迁移与恢复演练**：属 P0-06 / P0-09 联合批次，本包无迁移。
3. **生产灰度**：禁止在本包执行；`table_acl_asset_mode` 切 `legacy` 的回退路径已
   写明（`rollback.md`）。
4. **既有环境不稳定项**：`test_c04_flush_timeout_without_data_marks_run_failed`
   本地挂住/红（改动前后一致）⇒ 建议单独排查其本地时序敏感性（不属本批范围）。
5. **CI 全量门禁**：本包未 push；合并后由 CI 跑。
