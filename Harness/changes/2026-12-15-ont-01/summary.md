# ONT-01 本体门户与对象目录 — summary（进行中）

- 分支 `feat/ont-01-directory`（基于 main `6edf8468`，含刚合入的 ontology Milvus 修复 —— 不触碰 ONT-01 工作面，无影响）
- 当前进度：**T01 完成**（baseline.md + 测量测试）；T02–T08 待做
- T01 关键数字：列表 ORM 查询数 10 对象=11 / 30 对象=31（N+1，来自 `buildRead → _loadAttachedDomainIds`）
- 阻塞：对象授权依赖 P0-01 夹具（`scope-fixtures.json`，全权/两对象/无权）未提供
