# B03-MV：Wiki 批量删除合并 Milvus flush

- **分支**：`perf/v14-b03-wiki-delete`（基线 `ca419a56`）
- **提交**：M3.3 检索保护 RED `4589cc7f` + GREEN `2cb61abb`；批量删除 RED `3435ea6b` + GREEN（本次提交）
- **开关**：`WIKI_BATCH_VECTOR_DELETE_ENABLED`（默认 `false`），总开关 `WIKI_VECTOR_SYNC_ENABLED` 优先；单命中保持原路径。
- **结果**：200 页正常路径由 200 次 delete + 200 次 flush 降为 1 次 `page_id in [...]` delete + 1 次 flush；200 页既有集成用例 `flag=false` 163.71s → `flag=true` <2.97s；10 页真实 Milvus 样本 15.62s → 7.86s；修正 MV07 测试前提后 `flag=true` 全量套件 **95 passed / 219.88s**（修正前 212.04s 含该测试前提失败，不采信为通过证据）。
- **超时核验**：flush 超时后按 200 ID / 16KB 分块做最多 3 次 Strong 轮询，只重查仍有残余的块；401 ID 分块核验已补单测，不拼接超大表达式。
- **检索安全（M3.3，与批量开关解耦）**：PG 权威查询成功但已缺失的页面不再回退 Milvus 快照输出；PG 核验失败 fail-closed 映射 503。
- **三项判定**：可合入=是（默认关闭，保留原路径）；可启用=待 B03-QA 同清单组合对照与 D07 复核后评审；可发布=待 D07 生产门禁，不在本专项执行。
