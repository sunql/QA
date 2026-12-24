# B03-QA 回退演练（Q5）

在最终组合候选 `c3c7bd0e` 的隔离测试环境（PG 5436 / Milvus 19531 `qa_test_b03_mv` / Neo4j 17689）执行：

1. 每步启动新 pytest 进程（等价重启），读取 `getSettings()` 与 `resolveResetMode()` 核对有效开关，记录于 `full/rollback/{D,C,B,A}.json`。
2. 覆盖用例：PG 下一主键、锁冲突有界失败、检索孤儿保护与 PG 失败 503、单删/批删、审计、级联、搜索、flush 超时恢复与未知删除分类。

| 状态 | QA_TEST_PG_RESET | WIKI_BATCH_VECTOR_DELETE_ENABLED | 有效 PG / Wiki | 结果 |
|---|---|---|---|---|
| D | selective | true | selective / true | 19 passed（82.98s） |
| C | full | true | full / true | 19 passed（87.27s） |
| B | selective | false | selective / false | 19 passed（86.97s） |
| A | full | false | full / false | 19 passed（88.22s） |

- 只读孤儿对账：`scripts/audit_wiki_vector_orphans.py --json` 在真实 PG/Milvus 测试库返回 rc=0，不执行 delete/flush/drop；修复的两个真实缺陷见 PR #249 `6c032ae3`。
- 回退操作：设置 `QA_TEST_PG_RESET=full`、`WIKI_BATCH_VECTOR_DELETE_ENABLED=false`，重启测试进程并复跑上述用例；M3.3 检索保护独立于批量开关，回退优化时不撤销。
- 回退不自动修复历史孤儿向量；需运行只读对账脚本人工核对，禁止回放原批删请求。
