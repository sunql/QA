# B02 · P0-04 Excel 模板图片与换版 — 基线（baseline）

## 工作包信息

```
工作包  B02 · P0-04 Excel 模板图片与换版（Harness V1.3 · B_Excel与索引发布）
任务书  docs/1211/1214/QA_Harness_Special_Batch3_V1.3/B_Excel与索引发布/B02_P0-04_Excel_模板图片与换版_Harness_V1.3.md
分支    feat/v13-b02-p0-04（基于 origin/main 8234970b，未 push）
工作区  .worktrees/v13-b02
代码提交 d45ad098d35f46694f70ef9770cd4756f1bf0fe5
归档    Harness/changes/2026-12-16-v13-b02-p0-04/
```

## 环境别名（实际执行值，不含口令）

| 别名 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v13b02`（localhost:5433，隔离库；Alembic head **0216**） |
| `DATABASE_URL` / `TEST_DATABASE_URL` | 同测试库（口令取自本地 `.env`，不落档） |
| Neo4j | `bolt://localhost:7688`（不碰 7687） |
| Milvus | 逻辑库 `qa_v13b02`（不 drop `default`） |
| Python | 主检出 `backend/.venv/bin/python -m pytest`（worktree 复用同一 venv，不联网安装） |
| 测试执行 | 串行、单进程、前台；无后台轮询；未跑全量 unit |

## 起点核对

- 当前 HEAD 与 V1.3 任务书审查基准 `9f2ae687` 在 B02 所属文件上**无差异**（`git diff --stat 9f2ae687..8234970b -- office_adapters.py document_parser.py excel_cell_semantics.py documents.py` 为空）。
- B01 交接物读取自 `.worktrees/v13-b01/Harness/changes/2026-12-16-v13-b01-p0-02/release-fixture.json` 的 `handoff` 段（版本状态/索引标识/配方），**未移植** PR #225 分支代码。
- 未合并 PR #223/#224/#225/#226/#227 均未移植。

## 已有能力与缺口（改动前）

| 项 | 已有证据 | 现状缺口 |
|---|---|---|
| 公式原式/缓存三态 | `excel_cell_semantics.py` + 8 例单测（2026-12-15 batch2） | 行级块未携带公式元数据（仅 table 块有）；主路径/降级路径一致性未组合断言 |
| 表格/坐标/合并区 | `office_adapters.py` 行级化 + `mergedRegions` + `locator` | 多级合并表头只保留左上角；行文本落成 `列N`；无 `colStart/colEnd`；表头多行会被当数据行 |
| 隐藏页 | locator `visible=false` 落库 | 隐藏页块仍进入发布切分（Worker v1 切分只跳过 `is_boilerplate`） |
| 绘图/媒体/锚点 | `drawing_extractor.py` + `graphic_persistence.py`（单/双/绝对锚点、SHA-256、MinIO 复用、隐藏页跳过） | 复用即可；`anchors.jsonl`/移图/换图版本对照未固化 |
| XLS 转换 | sidecar `/convert-xls` + 原件先落 `media/orig/{sha}.xls` | 转换件不做结构核对（丢页签/丢图片仍按成功继续）；缺引擎只 warning 无「待验」语义 |
| parseProfile 五路径 | upload-async 把档位写 intent `response_ref`；Worker 凭 jobId 读 | **换版端点**不接收/不记录 parseProfile；**重解析/重索引**新 jobId 无 intent ⇒ 回落 AUTO；模板重分配的选择**不持久化**（bundle 每次重识别，重跑会覆盖） |
| 版本/发布链 | main 已含 P0-02 契约测试（`test_p0_02_acceptance.py`）与版本 API 集成测试 | B01 真实 Milvus 换版/恢复测试在未合并 PR #225 分支内，本包不移植 |

## 起始基线运行

```bash
# 改动前（worktree backend）
pytest -q -p no:randomly app/tests/unit/test_office_adapters.py \
  app/tests/unit/test_document_parser.py app/tests/unit/test_excel_cell_semantics.py
# 结果：49 passed in 29.56s，退出码 0
```

## 责任边界

- 本包改动：Excel 适配器（`office_adapters.py` / `excel_cell_semantics.py` / 新建 `excel_header_paths.py`、`excel_conversion_check.py`）、换版入口（`document_versions.py`）、Excel 解析配置与模板配置落点（`workbook_config.py` / `workbook_persistence.py` / `workbook_review.py` / `document_worker.py` 仅传参）、XLS 转换落表编排（`graphic_persistence.py`）。
- 未改：B01 发布/索引服务、C01 PDF 模块、A 线检索/证据、D 线权限模型。
- 未新增迁移（零 DDL）；复用 `document_parse_run.coverage` JSONB 新增键 `workbookConfig`。
