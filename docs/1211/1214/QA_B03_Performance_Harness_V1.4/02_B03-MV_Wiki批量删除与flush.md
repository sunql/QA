# B03-MV ｜ Wiki 批量删除合并 Milvus flush
V1.4 · P0 · 可单独派给 Codex · 建议分支 perf/v14-b03-wiki-delete

> 在 sunql/QA 最新主干执行 M1–M6。仅优化 Wiki 批量删除命中的页面，保留逐条审计、数据库提交顺序、现有 HTTP 契约和向量同步开关。先 RED 再 GREEN。交付真实 Milvus 对照、跨请求隔离及超时恢复证据。不得整体关闭向量同步、删除单条 flush、修改配额或借助全局缓存合并不同请求。

## M1　追踪真实调用与测试

读适用 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、Harness/rules/测试规范.md 与开发流程。对照 [926c6a24 批删入口](https://github.com/sunql/QA/blob/926c6a24d03bd66b2b5b25bed743a4e717426d10/backend/app/services/wiki_page_service.py#L746) 和 [向量适配器](https://github.com/sunql/QA/blob/926c6a24d03bd66b2b5b25bed743a4e717426d10/backend/app/infrastructure/milvus_client.py)。若已有新实现，按验收矩阵补差。

```bash
git rev-parse HEAD
git grep -nE 'batchDeletePages|deletePages[(]|_deleteVectorBestEffort|deletePageVectors|deleteWikiPageChunks|wikiVectorSyncEnabled|MAX_BATCH_DELETE_PAGE_IDS' -- backend/app
git grep -nE 'isFlushTimeoutError|refreshWikiCollection|queryWikiPageChunks|searchSemantic|test_medium_batch_' -- backend/app
```

POST /api/v1/wiki/pages/batch-delete → api/v1/wiki.py 的 batchDeletePages → services/wiki_page_service.py 的 deletePages → session.commit 后按 hit 循环 → _deleteVectorBestEffort → services/wiki_vector_service.py 的 deletePageVectors → asyncio.to_thread → infrastructure/milvus_client.py 的 deleteWikiPageChunks。现状每个 page_id 各 delete、flush 一次。200 页实测约 101 秒花在 flush。先在真实 PG、隔离 Milvus 复现并计量，不要求新环境耗时绝对相同。

## M2　最小可验证改动

- [ ] 在 backend/app/config.py 或当前 Settings 定义位置按既有约定加入独立开关 wikiBatchVectorDeleteEnabled，映射建议名 WIKI_BATCH_VECTOR_DELETE_ENABLED，默认 false。校验实际别名和缓存刷新方式。原 wikiVectorSyncEnabled（WIKI_VECTOR_SYNC_ENABLED）总开关优先，关闭时零向量操作。子开关关闭时原逐页路径不变。
- [ ] 仅替换 deletePages 已有 commit 成功后的循环。使用原逻辑保序去重并且实际命中的 hit，禁止使用 dto.page_ids、targets 或 missing。保留 notFound、cascade、actor、逐实体 DELETE 审计及一次提交。0 命中不创建集合，1 命中允许原路径。单删 deletePage 和更新 syncPage 的先删再写路径不改。
- [ ] 新增批量 best-effort 包装和 WikiVectorService.deletePagesVectors。复用现有 WikiVectorError 包装、异步线程调度和取消语义。按一个请求一次线程调用执行同步批删，禁止为 200 页创建 200 个任务。基础设施层保持原单删接口，新增 deleteWikiPagesChunks 等独立函数。按仓库文件长度规范拆小模块。
- [ ] 在隔离实例先验证实际 SDK、服务端与集合 schema 支持非主键 page_id in [...]。兼容时用精确集合过滤，单次获取 ensureWikiPageCollection，按建议上限 200 个 ID 并兼顾 UTF-8 表达式长度分块，沿用 VARCHAR 64 字节和现有标识规则。使用已验证的 SDK 参数化或严格字符串字面量编码，空值、非法长度、不安全字符在构造表达式前拒绝或隔离。禁止裸拼、模糊匹配、空条件、跨集合操作。
- [ ] **首要优化是减少 flush**。若批量表达式不兼容，保留逐 ID 精确 delete，在同一集合和同一请求结束时合并 flush。不得因超时未知自动换一种方式再删。正常 200 个合法命中仅 1 次 collection.flush(timeout=flushTimeoutSeconds())。多块时默认整个请求一次，禁止透传无界超时。若可靠性测试要求分段持久化，单列证据、阈值和结果，重新评审后调整。
- [ ] 批量上限 32,767 是 API 参数边界，禁止拼接同样规模的单个表达式。记录成功、明确失败、未尝试和结果未知的块，明确失败不应阻止其他独立合法块。若部分已提交或可能已提交，退出前尝试一次有界 flush。flush 异常不得覆盖先前错误。不能跨请求使用全局 pending 列表。

## M3　失败、可见性与补偿

1. PG 事务失败必须零向量删除。PG 已成功后保持现有尽力同步行为，向量失败不可导致重复执行 HTTP 删除、回滚已提交审计或把未确认状态报为已清理。复用 milvus_timeouts.py 的 isFlushTimeoutError，记录请求号、块号、命中数、delete/flush 次数、异常类型和状态。日志不含正文、密钥或原始表达式。
2. flush 超时可能已经生效。先以有界轮询和版本核对区分已清、未清、未知。现有 queryWikiPageChunks 的 Strong 也可能短时读到旧值。refreshWikiCollection 的 release/reload 仅限独占测试集合最终核验。生产请求不得强制卸载共享集合或无限等待。
3. 单独提交可审查的检索回归。searchSemantic 目前 PG 无记录时仍可使用向量快照。用真实 HTTP 搜索复现删除成功但 Milvus 留有旧条目的窗口。PG 权威查询成功且缺失的 ID 不得输出标题、内容或引用。PG 核验失败与“无记录”区分，无法确认权限或存在性时受控失败，复用现有错误映射。核查现有降级契约，确有冲突则单列兼容性决策，未解决前保持优化关闭。此项安全保护与批量开关解耦，回退优化不得撤销保护。
4. 当前 backfill 只对仍在 PG 的页面做 upsert，不能清除已删除的孤儿。交付只读核对脚本或复用现有对账入口，基于受控的删除审计和隔离样本输出待核对项。重建同 ID、时间戳或版本不确定时禁止重删，不增加无条件自动重试。若无法安全区分旧向量和重建版本，阻断启用并交 C 线核对。不得在生产演练删除。

## M4　新增验收矩阵

新增 backend/app/tests/integration/test_b03_wiki_vector_delete.py；纯表达式与分块守卫可独立在 unit。保留 test_wiki_batch_delete_api.py 全部原断言。真实 PG + HTTP 造数并用原生 SQL 查审计。故障注入允许精确替换 SDK 边界，真实 Milvus 的成功、查询和旁路保护单列执行。原 200 页用例只建 PG 行时不能作为真实向量删除证据。

| ID | 输入/故障 | 必须断言 |
|---|---|---|
| MV01 | 空列表、全缺失、混合缺失、重复、重复请求 | 原状态码、顺序、逐条审计，缺失页不删向量；零命中零 flush |
| MV02 | 1、199、200、201、401 个实际命中 | 分块无漏重，200 页从 200 次到 1 次 flush；合法批量表达式模式 200 页 1 次 delete，兼容方案另报 |
| MV03 | 32,767 与 32,768 请求，特殊字符、引号、反斜线、超长、多字节 | 原边界放行/422，表达式不能扩大范围，非法项不污染其他页 |
| MV04 | 目标页多 chunk、前缀近似页、另一请求保留页、空集合 | 仅目标消失，保留页内容哈希与计数不变，原审计及入站关系语义不变 |
| MV05 | 总开关关、子开关关、单删、更新重嵌、事务失败 | 总开关关或 PG 失败零调用，其余与原路径一致 |
| MV06 | 中间块明确失败、delete 超时、flush 已成功但回执超时、取消 | 分类可追溯，成功块可核对，无盲目重删，无重复审计，原始错误留存 |
| MV07 | 两个请求交错、同 ID 删除后重建、残留命中、PG 回查不可用 | 不跨请求合并，无新版本误删，无已删除正文返回，失败可恢复 |
| MV08 | 固定 200 页、同一环境、开关交替三对 | delete、flush、总时间、查询可见延迟、错误与残留按轮记录，不能只报 mock 调用次数 |

## M5　执行

```bash
set -euo pipefail
cd backend
: "${TEST_DATABASE_URL:?必须指向独占测试库}"
uv run python -c 'from app.tests._pg_support import resolveTestDatabaseUrl; resolveTestDatabaseUrl()'
git grep -nE 'milvus|MILVUS|wikiVectorSyncEnabled' -- app/config.py app/tests/integration/conftest.py
```

按实际配置验证 Milvus 为独占测试实例并在新增夹具中校验目标，保证主开关开启。确认后执行以下命令。每个命令新进程，断言实际读取的开关值。

```bash
set -euo pipefail
export WIKI_VECTOR_SYNC_ENABLED=true
for flag in false true; do
  WIKI_BATCH_VECTOR_DELETE_ENABLED="$flag" uv run pytest -q -p no:randomly \
    app/tests/integration/test_wiki_batch_delete_api.py \
    app/tests/integration/test_b03_wiki_vector_delete.py --durations=30
done
uv run ruff check app/services/wiki_page_service.py app/services/wiki_vector_service.py app/infrastructure/milvus_client.py app/tests/integration/test_b03_wiki_vector_delete.py
```

再按实际路径运行现有语义搜索、索引、向量回填及超时恢复套件和仓库覆盖率门槛。无依赖时完成可执行守卫，真实联验记待验。

## M6　交付与回退

Harness/changes/<日期>-v14-b03-mv/ 交付 summary、design、tasks、verification、rollback、runs.csv、flush-matrix.csv 和异常核对说明。报告请求内真实次数、延迟中位数、可见窗口、审计及孤儿结果。200 页正常路径一次 flush、三对中位耗时下降、零误删、零越权、故障可核对才建议启用。关闭子开关、重启相关进程并验证逐页行为。回退不自动修复历史残留，另跑只读核对；不得回放原批删请求。
