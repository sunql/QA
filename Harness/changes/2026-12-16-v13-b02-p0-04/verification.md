# B02 · P0-04 Excel 模板图片与换版 — 验证（verification）

## 环境

见 `baseline.md`（测试库 `qa_metadata_test_v13b02`，Neo4j 7688，Milvus `qa_v13b02`，串行 pytest）。所有命令在 `.worktrees/v13-b02/backend` 执行，Python 用主检出 `backend/.venv/bin/python`。

## 1. TDD 失败先行（RED 记录）

改动前新增用例实测（摘要）：

```bash
# 新增单测（改动前 3 failed / 2 passed）
pytest -q -p no:randomly app/tests/unit/test_p0_04_v13_excel.py
# FAILED test_hidden_sheet_is_retained_but_excluded_from_publish_chunks
# FAILED test_merged_multilevel_header_paths_and_original_coordinates
# FAILED test_formula_row_metadata_keeps_zero_and_missing_distinct

# 新增集成用例（改动前 7 failed）
pytest -q -p no:randomly app/tests/integration/test_p0_04_v13_profile.py
# 换版未保存 parseProfile；runWorkbookAssociation 无 catalogId；配置未持久化
```

## 2. 最终实际运行（改动后）

| # | 命令（相对 backend） | 结果 | 退出码 |
|---|---|---|---|
| R1 | `pytest -q -p no:randomly app/tests/unit/test_office_adapters.py app/tests/unit/test_document_parser.py app/tests/unit/test_excel_cell_semantics.py app/tests/unit/test_p0_04_v13_excel.py app/tests/unit/test_p0_04_v13_excel_conversion.py app/tests/unit/test_drawing_extractor.py app/tests/unit/test_chunk_splitter.py app/tests/unit/test_workbook_association.py` | **121 passed** in 62.03s | 0 |
| R2 | `pytest -q -p no:randomly app/tests/integration/test_p0_04_v13_profile.py` | **7 passed** | 0 |
| R3 | `pytest -q -p no:randomly app/tests/integration/test_workinstruction_biff8.py app/tests/integration/test_workinstruction_pipeline.py app/tests/integration/test_workbook_review_api.py` | **22 passed** | 0 |
| R4 | `pytest -q -p no:randomly app/tests/integration/test_document_versions_api.py app/tests/integration/test_office_pipeline.py` | **20 passed** in 44.33s | 0 |
| R5 | `pytest -q -p no:randomly app/tests/integration/test_p0_02_acceptance.py app/tests/integration/test_graphic_persistence.py` | **17 passed** in 69.49s | 0 |
| R6 | `ruff check --output-format concise <全部改动/新增 py 文件>` | All checks passed | 0 |
| R7 | `git diff --check` | 无输出 | 0 |

> 起始基线（改动前）：`test_office_adapters.py + test_document_parser.py + test_excel_cell_semantics.py` = 49 passed，退出码 0。

## 3. 验收矩阵逐项证据

| 编号 | 结论 | 实测节点/证据 | 说明 |
|---|---|---|---|
| **C01** XLS 转换前后图片或页签数不符 | **通过（机制级）** | `test_p0_04_v13_excel_conversion.py::test_validate_conversion_detects_missing_sheet_and_missing_image`、`::test_incomplete_conversion_blocks_graphics_pipeline`；隔离 soffice 实转探针（2 页签含隐藏 + 1 图，`validateConversion` 返回 `mismatches=()`） | 结构不一致抛 `XlsConversionIncompleteError` 阻断解析/发布；缺引擎 `::test_missing_engine_only_records_pending_not_block` 仅待验 warning；原件先落 `media/orig/{sha}.xls`（既有 biff8 测试 + R3） |
| **C02** 合并标题及隐藏页 | **通过** | `test_p0_04_v13_excel.py::test_merged_multilevel_header_paths_and_original_coordinates`、`::test_hidden_sheet_is_retained_but_excluded_from_publish_chunks`；`test_office_pipeline.py::test_office_xlsx_hidden_sheet_blocks_retained_but_not_indexed`；`test_office_adapters.py::test_xlsx_hidden_sheet_and_print_area_in_locator` | 主格/合并区/原始坐标 `A1:D3`、`colStart/colEnd` 保留；`headerPaths=基本信息/名称…`；隐藏块 `visible=false`+`hidden=true`+`is_boilerplate=true`，DB 落库保留但 v1 插入分片不含隐藏 token |
| **C03** 缓存缺失公式 vs 实际零值 | **通过** | `test_p0_04_v13_excel.py::test_formula_row_metadata_keeps_zero_and_missing_distinct`、`::test_primary_and_fallback_paths_agree_on_formula_semantics`；既有 `test_excel_cell_semantics.py` 8 例 | 真零 `PRESENT/cachedValue="0"`；缺缓存 `MISSING/cachedValue=null` 且网格用原式；主路径与 raw fallback 摘要逐项相等 |
| **C04** 同图两处 | **通过（复用+补测）** | `test_p0_04_v13_excel.py::test_same_image_two_placements_keep_two_positions_and_one_content`；既有 `test_graphic_persistence.py::test_persist_graphics_rows_media_dedupe_and_handoff_decisions` | 两条位置 `D8:E12` / `F13`，媒体 SHA 相同，`media` 仅一份，MinIO 只写一次 |
| **C05** 插行、工作表改名和图片移动 | **通过** | `test_p0_04_v13_excel.py::test_row_insert_sheet_rename_and_image_move_or_replace_keep_versions_isolated`；`version-diff.csv` 样本 `insert_row_rename_sheet` / `image_move_same_hash` | 新锚点随插行/改名更新；旧版重新提取锚点/哈希稳定 |
| **C06** 换版中断重跑 | **复用既有证据（本轮回归通过）** | R4 `test_document_versions_api.py::test_retry_after_failed_change_version_completes_residual_pending`、R5 `test_p0_02_acceptance.py::test_c01_interrupted_candidate_keeps_old_version_visible` | 未完成版本不切换指针/不可检索；重试不重复块；本包未改发布链 |
| **C07** 模板重分配后重索引 | **通过（配置层）** | `test_p0_04_v13_profile.py::test_reassign_persists_config_and_bundle_prefers_explicit_choice`、`::test_reparse_run_inherits_compatible_template_config`、`::test_reindex_job_inherits_catalog_parse_profile` | 配置 `templateKey/configVersion/source` 持久化；bundle 显式优先；重解析兼容继承；旧版/旧 run 数据保留可查 |
| **X01** 旧任务运行期间重新分配模板 | **通过** | `test_p0_04_v13_profile.py::test_late_auto_task_does_not_override_explicit_template` | 晚到自动任务仍保持 injection（REASSIGNED），不覆盖为自动识别 stamping |
| **X02** 同图两处后仅移动一处 | **通过** | `test_p0_04_v13_excel.py::test_row_insert_sheet_rename_and_image_move_or_replace_keep_versions_isolated`；`version-diff.csv`/`anchors.jsonl` | 一份内容、两个定位；移动同哈希只改锚点；原版不漂移 |
| **X03** 主路径与降级路径读同一公式 | **通过** | `test_p0_04_v13_excel.py::test_primary_and_fallback_paths_agree_on_formula_semantics`；`.xls` 既有测试 `formulaSupport=UNAVAILABLE` | openpyxl 主路径与 raw fallback 的原式/缓存/状态/行块元数据完全一致；旧格式显式标不可用 |
| **V13-01** 同图移位原哈希不变、换图哈希改变、旧版位置不漂移 | **通过（实测记录）** | `version-diff.csv` 样本 `image_move_same_hash` / `image_replace_new_hash`；`anchors.jsonl` 6 行（原/修订 × 3 锚点） | 移图 SHA 不变锚点 `D8→E10`；换图 SHA `9fa0f2ae…→36fe6ab7…`；旧版重提取 PASS |
| **V13-02** 转换不完整阻断发布，缺转换引擎仅记待验 | **通过（机制级）** | `test_p0_04_v13_excel_conversion.py` 5 例 + 隔离 soffice 探针 | 页签/图片数不一致抛错阻断；缺引擎 warning「待验」返回原件不抛 |

## 4. 专项文件（真实输出，非空壳）

| 文件 | 生成方式 | 行数 |
|---|---|---|
| `pairs.csv` | `scripts/eval/p0_04_v13_deliver.py` 实际解析/计算哈希 | 9 对样本 |
| `anchors.jsonl` | 同一脚本真实调用 `extractDrawings` 输出锚点/媒体 SHA | 6 行（原/修订 × 3 锚点） |
| `version-diff.csv` | 同脚本对原/修订真实解析结果做差异 + 五路径机制级结论 + 回退列 | 9 行 |
| `profile-trace.csv` | 五路径 + 晚到任务/冲突场景的请求/PG/任务载荷/实际读取/证据节点 | 7 行 |

## 5. 替身与真实性说明

- 合成样本：所有 XLS/XLSX 为脚本/测试内存构造（受控范围列于 `pairs.csv`），**不是**脱敏真实业务工作簿。
- 外部依赖替身：集成测试中 MinIO 用进程内 fake、embedding/Milvus 写入打桩（沿用既有测试约定）；PG 为真实 `qa_metadata_test_v13b02`（Alembic 0216 + 完整 API 链路）。
- B01 真实 Milvus 换版/恢复：本包**未执行**（PR #225 在审未合并、按纪律不移植分支代码）；已读其 `release-fixture.json.handoff`；机制级版本链经 main 的 P0-02 契约测试与版本 API 测试回归通过。
- 真实 sidecar `/convert-xls` HTTP 未联调（本地未起 parse engine）；隔离 soffice 转换探针只验证结构核对器；复跑条件见 `summary.md`。

## 6. 未执行项与复跑命令

| 项 | 原因 | 复跑命令/条件 |
|---|---|---|
| B01 真实 Milvus 换版/回滚（B02.07） | PR #225 未合并，不移植分支代码 | 合并后在隔离库 `MILVUS_DB_NAME=qa_v13b02` + `qa_metadata_test_v13b02` 按 B01 `release-fixture.json.handoff` 5 步复跑 |
| 真实业务脱敏样本（B02.01） | 无业务素材/人工真值 | 提供后替换 `pairs.csv` 并复跑 `scripts/eval/p0_04_v13_deliver.py` + R1/R2 |
| 进程 kill 重启 | 仅跨 session/DB 持久化模拟 | 可补独立进程重启后调用 `GET /workbook/review` + `readParseProfileForJob` |
| 真实 sidecar 转换联调 | 本地未起 parse engine 服务 | 起 sidecar 后跑 `test_workinstruction_biff8.py` 实链并去掉 convertXls 桩 |
| 展示格式 number format | V1.3 未列（batch2 遗留） | 另立批次补 styles.xml numFmt |
