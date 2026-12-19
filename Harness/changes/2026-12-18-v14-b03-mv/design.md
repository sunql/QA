# 设计

1. 新增 `milvus_wiki_batch.py`：严格校验 `page_id`（非空、UTF-8 ≤64 字节、无控制字符），双引号/反斜杠转义后构造 `page_id in [...]`；按 200 ID 与 16KB 表达式字节双上限分块；非法 ID 隔离不污染合法块。
2. `executeWikiPagesDelete` 在请求结束时最多执行一次有界 `collection.flush()`；delete/flush 超时归类为未知，通过最多 3 次 Strong 查询有界核对已清/未清/未知，不盲目重删、不强制 release/reload 共享集合。
3. `WikiVectorService.deletePagesVectors` 单请求一次 `asyncio.to_thread`，`WikiBatchVectorError` 携带脱敏报告（请求号、块号、delete/flush 次数、错误类型与核验状态）。
4. `deletePages` 仅在 PG 提交成功后对保序去重的实际命中 `hit` 调用批量入口；0 命中零调用，单删与更新重嵌路径不变。
5. M3.3 检索保护：`_loadAuthoritativePageMeta` 失败抛 `WikiVectorError`（fail-closed），PG 无记录命中直接剔除；`scripts/audit_wiki_vector_orphans.py` 提供只读孤儿对账，区分 `orphan_with_delete_audit` / `rebuilt_review` / `orphan_without_audit`。
