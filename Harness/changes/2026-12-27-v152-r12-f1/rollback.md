# R12 F1 · rollback

## 提交级回退（推荐）

```bash
# 在 fix/v152-r12-f1-ont09-concurrency（或合入后的目标分支）按逆序 revert：
git revert 869aff6a   # fix：预检 excludeDraftKey + _openDraft 并发收敛
git revert 1171ac86   # test：3 个确定性并发回归用例
# docs 提交（归档）可选保留
```

- 无迁移、无 schema/数据变更 ⇒ 回退不涉及数据库变更。
- 回退 `869aff6a` 即恢复原行为：同摘要并发时偶发 409（`CROSS_DOMAIN_REFERENCE` / `DraftError`），其他导入与幂等语义不变。
- 回退 `1171ac86` 将移除新增 3 个测试节点（integration 节点数 -3），合并后需交 B5 重算基线。

## 行为面回退口径

- 修复仅作用于导入确认服务（`ontology_import_service.py` / `ontology_import_policy.py`）对并发建草稿的收敛；`draft_change_service.openDraft` 既有对外 409 语义未改，其他调用方（草稿 API / 画布 / 建模）行为不变。
- 预检 `excludeDraftKey` 只在 `_resolveAndCreate` 解析出本请求目标键后传入；其他批次草稿的跨域冲突照旧 409。若出现冲突被误放行，立即阻断合入并按 `verification.md` 复跑相关用例。
- 归档文件（本目录）随回退保留为历史记录，不删除。
