# C01 · P0-03 PDF 表格恢复与混排验证 —— 设计（design）

> 分支 `feat/v13-c01-p0-03`（基点 `origin/main` @ `3271b723`）· 工作区 `.worktrees/v13-c01`
> 专用测试库 `qa_metadata_test_v13c01`（5433，alembic head `0216`）· Milvus 库 `qa_v13c01`
> 真实引擎 `qa-parse-engine`（Paddle sidecar，`qa-system_default` 网络内）

## 1. 本轮定位（与批 2 的关系）

批 2（P0-03）交付了**区域路由**（混排页的缺字图片区域补 OCR）与**页级路由**，
但其归档 `Harness/changes/2026-12-15-p0-03-batch2/tasks.md` 明确写着：

- **T05 恢复表格 = 未完成**（表格组准确率 0.375）；
- **T01 取样标注 = 部分满足**（30 份是**合成件**，非授权脱敏业务件）；
- 混排 0.8695 / 图纸 0.4333 **未达 95%**。

本轮（C01）做三件事：

1. **把「合成件失真」这件事查清楚**（而不是把 86.95% 当成引擎能力）⇒ 重建语料；
2. **补上 T05**（表格恢复：行列边界 / 跨行跨列 / 跨页续表 / 旋转页）；
3. **补上 T06/T07 的可核对口径**（页状态四态 + 分组 + 结构线逐格核对）。

## 2. 语料重建（为什么批 2 的分数不能当业务准确率）

对批 2 的合成集与本轮合成集做**同口径能力覆盖量测**（`pdfplumber` 逐页
`find_tables()` / `images`）：

| 组 | 旧合成集：可检出表格 / 有内容表格 / 图片区域 | 新合成集：可检出表格 / 有内容表格 / 图片区域 |
|---|---|---|
| text | 0 / 0 / 0 | 0 / 0 / 0 |
| scan | 0 / 0 / 12 | 0 / 0 / 12 |
| mixed | 0 / 0 / 12 | 0 / 0 / 12 |
| **table** | **0 / 0 / 0** | **18 / 18 / 0** |
| **drawing** | 6 / **6** / **0** | 6 / **0** / **6** |

结论（**缺陷，非引擎问题**）：

1. 批 2 的表格组用 `drawString` 画纯文本行，**没有网格线** ⇒ `extract_tables()`
   检不出表 ⇒ **T05 从未被测过**，「表格 37.5%」只是「文字行换行差异」；
2. 批 2 的图纸组只有矢量矩形 + 原生文字，**没有任何图片** ⇒
   「图纸批注单独裁剪 / 原生正文与扫描注释并存」**从未被测过**；
3. 批 2 的图纸组被 pdfplumber 误检出 **6 张「有内容的表」**（矢量图形 + 图内文字）
   ⇒ 旧链路会把**图形当表格**；
4. 批 2 的真值与渲染内容**不一致**（真值少「样本 {id} 」前缀）⇒ CER 分子里混着
   构造噪声。

⇒ 重建语料（`backend/scripts/eval/pdf_region_samples.py`）：表格组用
reportlab `Table` + `GRID` 真网格 + `SPAN` 跨列；图纸组补**光栅批注**；批注改用
Pillow 自带**可缩放**字体（ASCII）⇒ 跨平台可复现且**真的可读**。

## 3. 数据契约

| 产物 | 形状 | 说明 |
|---|---|---|
| `manifest.csv` | 30 行 × 14 列 | 增加 `cell_count` / `region_count` / `corpus_kind` |
| `truth.json` | **version=2** | 逐页 = `text` + `tables[]`（表头/行/跨格）+ `regions[]`（文本 + 归一化坐标框） |
| `parsed.json` | v2 | `{样本: {pages, tables, statuses, blockCounts, chars}}` |
| `page-diff.csv` | 逐页 | 新旧策略的块数/字符/表数/状态差异 |
| `cells.jsonl` | 逐格 | 真值 ↔ 实测（可回查） |

- 真值兼容：读取端同时支持 v1（纯字符串页真值）与 v2（结构化页真值）；
- **无迁移**：结构化表格落进既有 `document_block.table_data` JSONB 列；
  新字段（`sourcePages` / `frames` / `rowPages` / `spans`）与既有
  `header` / `rows` **同层共存**，旧消费方零改动。

## 4. 流程

```
parsePdfRouted（PDF 专用入口，批 2b-i 起）
  ├─ 页级路由（既有）：有文字层 → 文字抽取；无文字层 → 整页 OCR
  ├─ 区域路由（批 2）：缺字图片区域 → 裁剪 → sidecar OCR → 坐标逆变换 → T04 去重
  │    └─ **本轮新增**：失败区域按「页 + 区域」单点重试（成功块不重复）
  ├─ **本轮新增**：表格恢复（pdf_table_recovery）
  │    逐页 pdfplumber find_tables → 网格 + 跨格 → 旋转页转回作者空间
  │    → 跨页合并（列数相同 + 表头相同 ⇒ 续表；重复表头不入数据行）
  │    → 每来源页各出一个 table 块（行留在物理所在页）
  │    → 表格区域**不再**以普通文字出现（避免同一内容两份）
  └─ **本轮新增**：逐页证据补 status（四态）+ 发布判据
```

## 5. 关键判据（为什么不靠文字分数）

| 判据 | 实现 | 位置 |
|---|---|---|
| 续表 | 列数相同 **且** 表头归一化后相同 | `pdf_table_recovery.isContinuation` |
| 表头归一 | NFKC + 折叠空白 + casefold（**不**抹内容差异） | `pdf_table_recovery.headerSignature` |
| 跨行跨列 | 单元格 bbox × 行/列边界 ⇒ `rowSpan` / `colSpan` | `pdf_table_recovery._pageTables` |
| 旋转页 | `/Rotate` ⇒ 网格**逆**旋转 + 框回作者空间 | `pdf_table_recovery.rotateGrid` / `authorSpaceBBox` |
| 图形误检 | 整表无有效文字 ⇒ 丢弃 | `pdf_table_recovery._hasContent` |
| 页状态 | complete / partial / blank / failed 四态 | `pdf_page_status.classifyPages` |
| 发布判据 | 存在 failed 页 ⇒ 不可发布 | `pdf_page_status.isPublishable` |

## 6. 依赖方 / 配置

- 引擎：`PARSE_ENGINE_URL`（sidecar 不可达 ⇒ 退出码非 0，**不静默降级**）；
- 新开关：`PARSE_TABLE_RECOVERY_ENABLED`（默认开；**回退演练** = 置 false）；
- **B01 独占发布指针**：「未通过候选不得发布」的**接线点**在 B01（版本指针切换），
  本包只提供判据与逐页状态字段 ⇒ 见 `tasks.md` 的「外部待验」。

## 7. 迁移决定

**无迁移**（沿用 `document_block.table_data` JSONB）⇒ 与批次内其它包无迁移号冲突。
