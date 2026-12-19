# 异常核对说明

- delete/flush 超时均标记为 unknown，不自动切换逐 ID 重删；仅按 200 ID / 16KB 分块做有界 Strong 查询核对（最多 3 次，间隔 0.5s，仅重查未清块），结果记录于 `WikiBatchDeleteReport.verification`。
- 日志仅包含 requestId、请求/命中/块计数、delete/flush 次数、异常类型与核验状态，不含正文、密钥或原始过滤表达式。
- 同 ID 删除后重建由只读脚本归类为 `rebuilt_review`，禁止自动重删。
- 只读脚本已对真实 PG/Milvus 测试库运行验证：读取 `audit_log.created_at` 与 `wiki_page`/向量 `page_id`，只输出待核对分类，不执行 delete/flush/drop。
