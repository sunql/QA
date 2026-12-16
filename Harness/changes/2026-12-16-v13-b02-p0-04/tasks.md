# B02 · P0-04 Excel 模板图片与换版 — 任务清单（tasks）

## 逐项执行清单（B02.01–B02.07）

| 编号 | 状态 | 动作归类 | 实际改动 / 复用 | 证据 |
|---|---|---|---|---|
| **B02.01** T01 版本对 | **部分完成（合成受控样本）** | 需修改 + 新增 | 新增 `scripts/eval/p0_04_v13_deliver.py` 构造 9 对确定性样本（XLS / XLSX / 隐藏页 / 合并多级表头 / 浮动图片 / 缺公式缓存 + 插行改名 / 移图同哈希 / 换图新哈希），列原件哈希/预期差异/受控范围/人工真值；**无真实脱敏业务工作簿** | `pairs.csv`；脚本可复跑 |
| **B02.02** T02 profile 五路径 | **完成（五路径实测）** | 需修改 | 定位并修复 2 处丢配置：换版端点不接收 `parseProfile`；重索引/重解析新 jobId 无 intent 回落 AUTO；另模板重分配选择未持久化 | `profile-trace.csv`；`test_p0_04_v13_profile.py`（7 例） |
| **B02.03** T03 持久化与继承 | **完成（DB 持久化 + 冲突/晚到任务）** | 需修改 | 复用 `WorkbookTemplate` 配置实体 + `document_parse_run.coverage.workbookConfig`；显式优先、兼容继承、冲突 `CONFIG_CONFLICT` 待确认；旧自动任务晚到不覆盖；**未做真实进程 kill 重启**（以新 session/跨会话读取模拟） | `workbook_config.py`；`test_reassign_persists_config_and_bundle_prefers_explicit_choice`、`test_late_auto_task_does_not_override_explicit_template`、`test_reparse_run_inherits_compatible_template_config`、`test_incompatible_template_change_requires_confirmation` |
| **B02.04** T04 表格恢复 | **完成（V1.3 范围）** | 需修改 | 合并多级表头路径 `headerPaths/headerRows` + 原始列坐标 `colStart/colEnd`；多级表头行不再产数据行块；行块消费公式元数据（PRESENT 0 / MISSING null / 旧格式 UNAVAILABLE）；隐藏页默认排除发布（块保留） | `excel_header_paths.py`、`office_adapters.py`；`test_p0_04_v13_excel.py`；`test_office_pipeline.py::test_office_xlsx_hidden_sheet_blocks_retained_but_not_indexed` |
| **B02.05** T05 图像与旧格式 | **部分完成（结构核对已实现实跑；真实业务 XLS 样本待验）** | 复用 + 需修改 | 复用 `drawing_extractor` 原图字节/SHA256/单点/双点/绝对锚点/页签与坐标（`anchors.jsonl` 为真实提取输出）；新增 XLS 转换结构核对（页签数 + 绘图/图片对象数），不完整抛错阻断发布，缺引擎仅 warning「待验」；隔离 soffice 转换探针验证（2 页签含隐藏 + 1 图，结构一致） | `excel_conversion_check.py`、`graphic_persistence.py`；`test_p0_04_v13_excel_conversion.py`（5 例） |
| **B02.06** T06 增量与恢复 | **部分完成** | 复用 + 补测 | 同图两处内容复用+两位置（复用既有 `persistGraphics` 集成测试 + 新单测）；插行/改名/移图/换图新旧锚点测试；断点续跑/重复任务复用既有 Worker 租约/重试/幂等测试；**版本/配置/阶段/区域摘要检查点未新建** | `test_p0_04_v13_excel.py::test_row_insert_sheet_rename_and_image_move_or_replace_keep_versions_isolated`；既有 `test_graphic_persistence.py`、`test_document_versions_api.py`、`test_document_worker.py` |
| **B02.07** T07–08 换版/交付 | **部分完成（机制级五路径 + 解析层回退；B01 真实 Milvus 回退未执行）** | 复用 + 取证 | 旧引用/公式定位/图片锚点逐样本差异见 `version-diff.csv`；五路径机制级结论见 `profile-trace.csv`；发布/版本主链回归 `test_p0_02_acceptance.py` 通过（fake v2 store）；**真实 Milvus 换版/回滚需 B01 PR #225 合并或按其分支复跑，本包不移植** | `version-diff.csv`、`profile-trace.csv`、`verification.md`；`test_document_versions_api.py`、`test_p0_02_acceptance.py` |

## 变更文件

| 文件 | 改动 |
|---|---|
| `backend/app/services/excel_header_paths.py`（新） | 多级合并表头行数推断 + 每列表头路径（纯函数，无 IO） |
| `backend/app/services/excel_conversion_check.py`（新） | BIFF8/xlsx 结构读取 + 页签数/图片对象数对照 + `XlsConversionIncompleteError` |
| `backend/app/services/workbook_config.py`（新） | 模板配置快照/configVersion/继承与冲突解析（复用 `WorkbookTemplate`） |
| `backend/app/services/office_adapters.py` | 接入 headerPaths/headerRows、colStart/colEnd、隐藏页排除标记、行块 formulaCells、多级表头行跳过 |
| `backend/app/services/graphic_persistence.py` | XLS 转换后 `assertConversionComplete`；缺引擎 warning 标「待验」 |
| `backend/app/services/workbook_persistence.py` | `readParseProfileForJob` catalogId 兜底；`runWorkbookAssociation` 传 catalogId；接入模板配置解析/持久化 |
| `backend/app/services/workbook_review.py` | 重分配写 `workbookConfig`（REASSIGNED）；bundle 优先读持久化配置 |
| `backend/app/api/v1/document_versions.py` | 换版 `parseProfile` Form + 指纹 + 回执/intent |
| `backend/app/workers/document_worker.py` | `runWorkbookAssociation(..., catalogId=catalogId)` |
| `backend/app/tests/unit/test_p0_04_v13_excel.py`（新） | 隐藏页/合并多级表头/公式行/主降级一致/同图两处/插行改名移图换图/原生图片锚点 |
| `backend/app/tests/unit/test_p0_04_v13_excel_conversion.py`（新） | 转换结构核对/阻断/缺引擎待验 |
| `backend/app/tests/integration/test_p0_04_v13_profile.py`（新） | 换版 profile、重索引兜底、配置持久化/继承/冲突/晚到任务 |
| `backend/app/tests/integration/test_office_pipeline.py` | 新增隐藏页不索引集成用例 |
| `backend/app/tests/integration/test_document_versions_api.py` | 回执冻结契约同步加 `parseProfile`（默认 AUTO） |
| `backend/scripts/eval/p0_04_v13_deliver.py`（新） | 生成 `pairs.csv` / `anchors.jsonl` / `version-diff.csv` |

## 待办/阻塞

1. 真实业务脱敏 XLS/XLSX 成对样本与业务人工真值缺失 ⇒ `pairs.csv` 全部为合成受控样本。
2. B01 真实 Milvus 换版/回滚取证受 PR #225 在审未合并限制（未移植分支代码）；合并后按其 `release-fixture.json.handoff` 配方复跑（`MILVUS_DB_NAME=qa_v13b02`）。
3. 进程级 kill/重启模拟未做（仅跨会话持久化读取）；断点区域摘要检查点未新建。
4. `.xls` 公式原式仍不可读（xlrd 2.x 限制）⇒ `formulaSupport=UNAVAILABLE` 显式标注，未修好。
5. number format（展示格式）仍不在本包范围（V1.3 清单未列，属 batch2 遗留待办）。
