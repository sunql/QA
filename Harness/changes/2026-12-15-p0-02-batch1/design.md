# P0-02 V1.2 设计（增量 · 唯一改动归属）

## 1. 改动清单

| 文件 | 改动 | 对应 |
|---|---|---|
| `backend/app/services/document_index_publish_service.py` | ① 对账输出字段追加 `version_id`；② 新增 `_ownershipMatches` / `_ownershipSummary`；③ `_reconcileForPublish` 增 `expectedDocumentId` / `expectedVersionId` 参数并在集合匹配后核**归属**；④ 新增 `_catalogDocumentId` 取目录真值 | T04 / X01 / X02 |
| `backend/app/tests/integration/test_p0_02_batch1_recheck.py`（新） | 4 条验收：X01 错文档、X01 错版本、X02 缺归属、X02 对照组（仍能发布） | X01 / X02 |

**无迁移、无接口契约变化、无生产配置变化。**

## 2. 归属核验口径（P0-02 V1.2 X01/X02）

对账三关（原两关 + 本批新增第三关）：

1. **数量**：行数 == `expected_count` 且首行含 `document_id` / `page_number`；
2. **片段集合**：逐条比对 `chunk_id` 集合 == 期望集合
   （`v{versionId}r{runNo}s{seq:04d}` 独立推导）；
3. **片段归属**（本批新增）：
   - 每行 `document_id` == 该 catalog 的 `document_id`；
   - 每行 `version_id` == 该 run 的 `version_id`；
   - 行**缺归属**（`version_id` 为 0 / 缺失 / 非数字）⇒ 判不符
     （旧 v1 遗留数据不得进入正式结果）。

任一关不过 ⇒ **禁止发布**：批次保持 `WRITTEN`（可重试）、落错误码
`INDEX_V2_PUBLISH_CHUNK_MISMATCH`（归属错配与集合错配同属「写进去了但写错了」）、
**指针不动**、可见集合不变。

## 3. 兼容与边界

- **零回归**：期望值齐整的候选发布路径逐字不变（对照组用例 `test_x02_clean_candidate_still_publishes` 钉住）。
- **查不到 catalog** ⇒ `expectedDocumentId=None` ⇒ 不核文档维（只核版本维）；
  目录行缺失在发布链上游就会被拒（`index_run 不存在` / 指针 CAS 版本守卫）。
- **哨兵 run**（`version_id` 为 NULL / `parse_run_id` 哨兵）⇒ 早于对账被
  `ERROR_CODE_PUBLISH_SENTINEL_REJECTED` 拒绝（既有逻辑，未改）。
- **旧 v1 态集合**（无 `version_id` 字段的行）：本批只在 **v2 发布链** 的对账里
  核归属；v1 集合读路径未改（v1 无 run/版本维度，由 catalog 指针外的既有逻辑管）。
- **不改**检索侧过滤（`_filterHitsByPointer` / `_filterHitsByCatalogVisibility`）——
  那是「读」的 fail-closed 边界，本批改的是「写」的准入边界（**双闸**）。

## 4. 与其它包的关系

- P1-02（统一知识服务）与 P0-03/04（解析）消费本批的发布状态口径 ⇒
  `release-fixture.json` 作为交接 SSOT。
- P0-09 联合验收引用本批的 `pointer-race.csv` / `milvus-visibility.csv` 证据。
- G1 判据：发布链「写错不许发」从「数量 + ID」扩展到「数量 + ID + 归属」。
