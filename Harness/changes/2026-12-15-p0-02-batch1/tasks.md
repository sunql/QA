# P0-02 V1.2 任务清单（T01–T08）

| T | 状态 | 本批动作 / 复用 | 证据 |
|---|---|---|---|
| T01 盘点真实状态机（复用） | 完成（复用） | 引用既有状态图与写入者（`document_index_publish_service` / `document_index_service` / `document_sync_index_service`）；本批只标注新增转换：**对账新增「归属核验」关** | `design.md §2`；既有 `tasks.md`（phase-a） |
| T02 构建基线（复用） | 完成（复用） | 沿用原夹具 ID（`_p002_support` 的 V2Store / readChain / expectedChunkIds）；补记真实依赖清单（PG + Milvus 集合替身，**无生产连接**） | `baseline.md`；`pointer-race.csv` |
| T03 隔离候选（补证） | 完成（复用 + 补证） | 候选写入未对账 ⇒ 旧版仍可读、候选命中 0（既有 C01）；补证「归属污染候选同样命中 0」 | `pointer-race.csv`（C01 / X01 / X02 行） |
| T04 核验真正可查（**按失败补修**） | 完成（修复 + 补证） | **修复**：对账新增归属核验（document_id / version_id 逐行）；归属不符 ⇒ 禁止发布（错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH`），指针不动、可见集合不变 | `test_p0_02_batch1_recheck.py`（4 条，RED→GREEN） |
| T05 原子发布（联合验证） | 完成（复用） | 指针 CAS 单调前进 + 版本守卫；晚到旧批次可 VERIFIED 但不覆盖赢家；失败方不退役赢家 | `pointer-race.csv`（C02 / T03 行） |
| T06 治理读路径（按失败补修） | 完成（复用 + 补证） | 停用/归档/关闭 AI 上下文 ⇒ 零命中（既有 T06）；候选与过期批次按指针丢弃（既有 `_filterHitsByPointer`） | `milvus-visibility.csv` |
| T07 验证恢复（补证） | 完成（复用 + 补证） | flush 超时（已落库/未落库）、查询抖动退避重查、重复/乱序消息、消费者重启接线（`sweepStaleIndexRuns`）均复用既有实现；**本批未新增消费者** | `replay.md §1` |
| T08 演练交接（交付） | 完成 | 交付 `release-fixture.json`（有效/候选/退役/不可恢复四态 + 不变量）、`pointer-race.csv`、`milvus-visibility.csv`、`replay.md` | 本目录 |
