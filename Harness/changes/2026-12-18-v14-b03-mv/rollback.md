# 回退

1. 设置 `WIKI_BATCH_VECTOR_DELETE_ENABLED=false`（默认即 false），重启相关进程，验证逐页删除行为。
2. M3.3 检索安全保护独立于批量开关，回退批量优化时保留该保护。
3. 回退不自动修复历史孤儿向量：运行 `uv run python scripts/audit_wiki_vector_orphans.py` 只读核对，按分类人工处置，禁止回放原批删请求或盲目重删。
