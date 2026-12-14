# ONT-01 本体门户与对象目录 — summary（进行中）

- 分支 `feat/ont-01-directory`（基于 main `6edf8468`，含刚合入的 ontology Milvus 修复 —— 不触碰 ONT-01 工作面，无影响）
- 当前进度：**T01 ✅ T02 ✅ T03 ✅ T04 ✅ T05 ✅ T08 ✅；T06 🟡（阻塞 P0-01）；T07 🟡（C01/C03/C05/C07 节点，C02/C04 阻塞，C06/C08 待补）**
- T01 关键数字：列表 ORM 查询数 10 对象=11 / 30 对象=31（N+1，来自 `buildRead → _loadAttachedDomainIds`）
- 阻塞：对象授权依赖 P0-01 夹具（`scope-fixtures.json`，全权/两对象/无权）未提供

- 本批新增：迁移 0213（header_class_id 可空）；`listObjectReads` 批量装配（10/30 对象均 2 SQL）；
  `scope-expectation.json` 六对象冻结样本；回归 60 passed

- T03/T04：`BusinessObjectPage.tsx` 域导航 + 搜索防抖 + 状态筛选 + 卡片/列表 + URL 参数（domain/q/status/view/page）+ 空态 + 错误重试；前端测试 `src/pages/__tests__/ont_01.test.tsx` 17 passed；tsc exit 0
