# P0-02 V1.2 回退方案

## 触发条件

1. 归属核验**误拒**正常候选（合法批次的 `document_id` / `version_id` 与预期不符）；
2. 归属核验造成发布链性能退化（对账多取一个字段）。

## 回退步骤（本包无迁移、无接口变化）

| 情形 | 动作 | 回退后行为 | 风险 |
|---|---|---|---|
| 归属核验误拒 | 把 `_ownershipMatches` 的返回值短路为 `True`（或把 `_reconcileForPublish` 的 `expectedDocumentId` / `expectedVersionId` 传 `None`） | 对账回到「数量 + chunk_id 集合」两关 | **X01 污染候选可发布**（跨文档泄露面恢复） |
| 性能退化 | 只保留 `version_id` 核验（去掉 `document_id` 核验） | 版本维仍受保护 | 文档维污染面恢复 |

```bash
git revert <本批提交>          # 整体回退（仅服务文件 + 新测试文件）
# 或局部回退（推荐：只回退服务文件，保留归档证据）
git checkout <base> -- backend/app/services/document_index_publish_service.py
```

回退**不影响**既有 C01–C04 行为（那两关未改）。

## 回退后复验

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_batch1_recheck.py \
  app/tests/integration/test_p0_02_acceptance.py
```

- 既有 `test_p0_02_acceptance.py` 应保持既有结果（本包未改那两关）；
- 新增的 X01/X02 三条预期失败（已知风险），「归属齐整仍能发布」一条应仍通过。

## 残留风险

回退后**污染候选（正确 chunk_id 集合但错文档 / 错版本 / 缺归属）可被发布** ⇒
指针切到污染批次 ⇒ 检索可能返回他人文档内容。属**安全降级**，须登记并限期修复。
