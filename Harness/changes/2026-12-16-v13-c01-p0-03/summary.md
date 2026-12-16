# C01 · P0-03 PDF 表格恢复与混排验证 —— 总结（summary）

> 2026-12-16 · 分支 `feat/v13-c01-p0-03`（基点 `origin/main` @ `3271b723`）
> 代码提交：`d63dfc18` + `35731574`（+ 归档提交）
> 专用测试库 `qa_metadata_test_v13c01`（5433，head `0216`）· 真实引擎 `qa-parse-engine`（Paddle 3.7.0）

## 1. 一句话

批 2 的「混排 86.95% / 表格 37.50% / 图纸 43.33%」**不是引擎能力**，而是**合成语料本身没触发被测能力**
（表格组没有网格线、图纸组没有图片、真值与渲染内容不一致）；本轮重建语料并补上
**T05 表格恢复**（行列边界 / 跨行跨列 / 跨页续表 / 旋转页）+ **T06 页状态与单页重试**
+ **T07 分组与结构线质量口径**，在**真实 Paddle sidecar** 上重跑 30 份 / 54 页。

## 2. 改了什么（文件 + 符号）

| 文件 | 改动 |
|---|---|
| `backend/app/services/pdf_table_recovery.py`（新） | `extractPageContent` / `extractDocumentTables` / `mergeCrossPageTables` / `isContinuation` / `headerSignature` / `rotateGrid` / `rotateSpans` / `authorSpaceBBox` / `renderRowsMarkdown` |
| `backend/app/services/pdf_page_status.py`（新） | `classifyPages` / `selectRetryPages` / `isPublishable` / `summarize` / 四态常量 |
| `backend/app/services/document_region_service.py` | +`retryFailedRegions`（按「页 + 区域」重试，成功块不重复） |
| `backend/app/services/document_parser_routing.py` | `parsePdfRouted` 收尾链：`_appendRecoveredTables` → `_appendRegionBlocks` → `_annotatePageStatus`；逐页证据 +`status` |
| `backend/app/config.py` | +`parseTableRecoveryEnabled`（`PARSE_TABLE_RECOVERY_ENABLED`，默认开） |
| `backend/scripts/eval/pdf_region_samples.py`（新） | 五组样本构造（真表 + 网格 + 跨列 + 光栅批注） |
| `backend/scripts/eval/pdf_region_truth.py`（新） | 真值模型 v2（页 = 文字 + 表格 + 区域坐标） |
| `backend/scripts/eval/pdf_region_corpus.py` | 重构：manifest 增 `cell_count`/`region_count`/`corpus_kind`；truth.json v2 |
| `backend/scripts/eval/pdf_region_group_metrics.py`（新） | 分组文字线 + 结构线逐表核对 + `cells.jsonl` |
| `backend/scripts/eval/run_pdf_region_eval.py` | 产物 v2（pages/tables/statuses）+ 新旧策略对照 + `page-diff.csv` |
| `backend/scripts/eval/pdf_region_screenshots.py`（新） | 脱敏定位截图（**只允许合成语料**） |
| `backend/scripts/eval/pdf_region_metrics.py` | 兼容读取 truth v2（`flatText` 作分母）；扫描页真值正文置空避免重复计 |
| 测试 | +`test_pdf_table_recovery.py` / +`test_pdf_page_status.py` / +`test_pdf_region_retry.py`；改 `test_pdf_region_corpus.py` / `test_p0_03_acceptance.py` |

> 收尾修正（`35731574`）：表格恢复先于区域 OCR（避免区域块被吞）、无文字层页跳过表格恢复；
> 补 2 个回归用例（单测 154）。

## 3. 复用了什么（文件 + 符号）

`pdf_region_router.py`（`detectPageRegions` / `isDuplicateOfNativeText` /
`mapEngineBboxToPage` / `normalizeTextForCompare`）、`pdf_region_crop.py`
（`bakePageRotations` / `buildRegionCropPdf`）、`document_parser.py`、
`document_table_blocks.py`、`document_boilerplate.py`、
`scripts/eval/duel_metrics.py`（CER 口径）—— **一律未改**。

## 4. 实测命令与退出码

见 `verification.md` §2（逐条命令 + 退出码）。

## 5. 质量结论（逐组，如实）

见 `verification.md` §3 与 `quality-report.md`。**合成件口径**，不代表业务准确率。

## 6. 交接物

`manifest.csv`、`page-diff.csv`、`cells.jsonl`、`quality-report.md`、
`parsed.json` / `parsed-baseline.json`、`screenshots/`（含 `screenshots.csv`）
⇒ 接收方：B01（版本对照）/ A03（定位消费）/ A05（质量边界）。

## 7. 能否交接 / 能否验收 / 是否可启用

见 `verification.md` §6 的逐项判定与 `tasks.md` §2 的遗留问题（L1–L5）。
