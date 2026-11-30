# 批 2b-ii：Word / Excel / PPT 适配器（通用层）—— 设计

## 背景

批 2b-i 落地了 PDF 引擎与统一 JSON 扩展（`block_type` 含 `table/table_row`、B2 双表征、`locator.pdfRegion`）。
本批把 **Word / Excel / PPT** 三个适配器升级到同一形状，并**对齐 V0.2 Excel 专项方案的地基**
（`docs/1125/QA-System_Excel作业指导书统一解析方案_V0.2.md` §3「原生网格」——作业指导书专项
解析归 **批 2b-iii**，本批为其打地基）。

**现状缺口**：DOCX 表格被静默丢弃（python-docx 的 `doc.tables` 与 `doc.paragraphs` 分离，现解析器只遍历段落）；
PPTX 无页内表格且 `page_number=None`（设计稿 §4 要求真实幻灯片页号）；XLSX 整 sheet 一块 markdown、
无单元格定位、无合并区域保留。

## 目标

1. DOCX：文档流顺序遍历 + 标题层级 `section_path` + 表格 B2 双表征
2. XLSX/XLS：行级化 + 单元格范围 locator + 合并区域保留 + 大表截断标记 + BIFF8 基础读取
3. PPTX：页级拆块（标题/正文/表格）+ `page_number=幻灯片序号`
4. `parseProfile` 上传参数（AUTO 默认；WORK_INSTRUCTION 预留 2b-iii 触发模板管线）
5. A5 语料扩展：新格式 4-6 篇/类 + 用例进 golden（继承去识别化/属性唯一性校验）
6. 验收：五指标不退步 + 新用例首跑出分

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 范围 | **三格式 + A5 语料扩展**（一个批次交付完整格式矩阵） |
| Excel 表征 | **行级化 + 截断**：每 sheet = table 块（tableData）+ 每行 table_row（「列名: 值」，locator 带 sheet+单元格范围）；大表（>2000 行）只出 table 块 + `truncated:true` 明确标记（不冒充全表） |
| Word/PPT 深度 | **按设计稿 §4 全做**：Word 文档流顺序+标题层级+表格 B2+图注/图片跳过记 report；PPT 页级拆块（标题/正文/表格）+ 真实页号 + 备注不取 |
| A5 扩展 | Word 表格合同 4-6 篇 + 真 xlsx 4-6 篇 + PPT 4-6 篇；用例继承 `validateAttributeUniqueness`；Excel 用例 `expectedParagraphs`（行号）、PPT 用例 `expectedPages`（幻灯片号） |
| Excel 专项拆分 | **两层拆分**：本批 = V0.2 §3 原生网格地基（网格/合并区/公式缓存/可见性/打印区域字段进块）；作业指导书专项（模板关联/绘图提取/图文关联/复核，V0.2 主体）⇒ **批 2b-iii** 单独批次，五份真实样本做金标准 |

## V0.2 地基对齐（本批 Excel 适配器须为 2b-iii 预留的字段）

V0.2 §3「原生网格」行要求：读取单元格值/**显示值或缓存**、样式、**合并区间**、**打印区域**、**可见性**，
并记录源地址及显示单位。本批落地：

- `tableData` 增 `mergedRegions: [{range, topLeftValue}]`（合并区间原样保留——专项层的行带/栏目语义载体）
- `locator` 增 `sheet`（sheet 名）、`cellRange`（如 `A3:E3`）、`visible: true|false`（sheet 可见性）、
  `printArea`（可空，工作表打印区域）
- 公式缓存：`data_only=True` 现状保留（取计算结果而非公式串）
- `parseProfile`：`POST /documents/upload-async` 增可选 Form 字段 `parseProfile`（`AUTO`|`WORK_INSTRUCTION`，默认 AUTO）；
  **AUTO = 本批通用行级化**；WORK_INSTRUCTION 本批仅落库记录（worker 忽略，2b-iii 实现模板管线）
- BIFF8 XLS：xlrd（已在依赖）读取单元格值/合并区间/sheet 名 → 与 XLSX 同一输出形状；
  绘图提取/转换预览不在本批（V0.2 §3 BIFF8 列的绘图行归 2b-iii）

## 数据模型

**零迁移**：`locator` 自由形态 JSONB（加 sheet/cellRange 无需迁移）；`block_type` 已扩
`table/table_row`（0179）；`table_data` 已有 `none_as_null`。

## 适配器设计

### DOCX（重写 `_parseDocx`）

- **文档流顺序**：`document.element.body` 迭代（`w:p` 段落与 `w:tbl` 表格按真实顺序交错）——
  修复「表格被静默丢弃」+ 保留段落/表格相对顺序
- **标题层级**：`Heading N` 样式（N=1..6）→ `section_path: [L1, L2, …]` 多级栈（批 2a 已有 JSONB 列）；
  正文块带当前路径；`section_name` = 末级标题（兼容现状）
- **表格**：python-docx `table.rows/cells` 直读 → `block_type=table` + `tableData={rows, header}`；
  Worker 端 `expandTableRows`（批 2b-i）统一展开行级化（一套机制贯穿 PDF/DOCX/XLSX）
- **图注/图片**：跳过（不冒充），report 记录数量

### XLSX/XLS（重写 `_parseXlsx`，保留 raw fallback）

- **每行一块**：`block_type=table_row`，文本「Sheet名 | 列名: 值 | …」；
  `locator = {sheet, cellRange: "A3:E3", rowStart, rowEnd, visible, printArea?}`
- **table 块**：每 sheet 一个 `block_type=table` + `tableData={rows, header, mergedRegions, truncated}`
  + `locator` 同上（`cellRange` = 全表范围）
- **合并单元格**：`merged_regions` 保留原样进 `tableData.mergedRegions`；**值展开到左上角**（其余格空）
- **大表**：>2000 行（沿用 `_MAX_EXCEL_ROWS_PER_SHEET`）⇒ 行级化截断 + table 块 `truncated: true`
  （「明确截断标记，不冒充全表」——设计稿 §4）
- **BIFF8 XLS**：xlrd 2.x（已在依赖，只读 .xls）读单元格值/合并区间（`merged_cells` 属性）/sheet 名/可见性
  → 与 XLSX 同一输出形状；公式缓存概念在 BIFF8 上 = 存储值直读
- **raw fallback**：`openpyxl` 失败降级现状保留

### PPTX（升级 `_parsePptx`）

- **页级拆块**：每幻灯片 → 标题块（`section_name=标题`）+ 正文块（其余文本框合并，现状语义）+
  表格块（`shape.has_table` → tableData，走 Worker 展开）
- **页号修正**：`page_number = 幻灯片序号`（修正现状 None；A5 无 PPT 用例 ⇒ 零回归；
  下游按页切分/页级指标自动受益）
- **备注**：不取（设计稿「需要时提取」推后续）

### Worker 端（复用与边界）

- `expandTableRows`（批 2b-i `document_table_blocks.py`）：对 **所有来源** 的 table 块统一展开——
  PDF 引擎块与 DOCX/XLSX 原生块走同一条路径（一套机制贯穿，正是 B2 的初衷）
- `markBoilerplate`（B3）：**仅 PDF**（页眉页脚是 PDF 特有噪声；docx header 是独立对象、
  xlsx/pptx 无此概念——YAGNI）
- `_persistParseRun`：`run.engine` 对非 PDF 恒 NULL（无引擎路由）；`per_page_summary`
  对非 PDF 落 `[{sourceMethod: "native", ...}]` 或 NULL（实现时选简单者并 report）

## 上传参数

- `POST /documents/upload-async` 增可选 Form 字段 `parseProfile`（`AUTO`|`WORK_INSTRUCTION`，默认 AUTO）：
  落 `document_upload_intent`（JSONB response_ref 或新键——实现时选最小方案并 report）；
  **WORK_INSTRUCTION 本批仅记录**（worker 忽略，2b-iii 实现模板管线时消费）
- 旧 `POST /upload` 不加该参数（兼容期不动）

## A5 语料扩展（build_corpus.py + golden.json）

- **Word 表格合同** 4-6 篇：付款/交付条款表（设计稿点名场景）+ 正文条款，python-docx 生成；
  用例问表格内的具体数值（如违约金率/交付批次），继承去识别化（问题不含业务编号/唯一标题）
- **真 xlsx** 4-6 篇：报价/对账小表（openpyxl 生成，含合并表头与普通行）；
  用例 `expectedParagraphs` 指行级化块所在序号
- **PPT 培训册** 4-6 篇：python-pptx 生成（标题+正文+表格页）；用例 `expectedPages` = 幻灯片号
- `validateAttributeUniqueness` 扩展覆盖新用例；确定性同前（提取文本 + golden 比对，不比字节）
- 验收：五指标不退步（老用例）+ 新用例首跑有分

## 测试与验收

- 三适配器单测：文档流顺序（段落表格交错 fixture）、标题层级栈、合并单元格展开、
  单元格 locator 形状、PPT 页号、大表截断标记、BIFF8 最小 fixture（xlrd 读 .xls）
- Worker 集成：docx/xlsx/pptx 各一走全管线（parse → 落块 → table_row 展开）**DB 级断言**
- A5：语料扩展确定性 → 重跑五指标 → 新用例有分、老用例不退步（hit@3 ≥ 0.933）
- 回归：worker/parse/versions/upload-async 全绿；前端不动
- 明确不做：作业指导书模板关联/绘图/图文/复核（2b-iii）、OFD/印章/邮件、Excel 公式重算、
  PPT 图片 OCR、B3 扩展到非 PDF、Excel 大表行段切块（行级化+截断已覆盖）

## 影响面与部署

- 无迁移；`document_parser.py` 三适配器重写 + `parse_engine_client` 不动（sidecar 仅 PDF）
- `upload-async` +1 Form 字段；A5 语料 +~15 篇/+25 用例（提交入仓）
- 部署顺序无特殊要求（无迁移无新容器）

## 非目标（后续批次）

作业指导书专项（2b-iii：模板关联/绘图提取/图文关联/复核问题代码/五样本金标准）、
OFD/印章/邮件、Excel 公式重算、PPT 图片 OCR/备注、B3 扩展到非 PDF、
Excel 大表行段切块、Milvus v2（批 3）。

## 关联

- Excel 专项方案：`docs/1125/QA-System_Excel作业指导书统一解析方案_V0.2.md`（本批 = 其 §3 原生网格地基；
  §4 模板关联/§5 数据契约/§6 验收 ⇒ 2b-iii）
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §4
- 批 2a 统一 JSON：`docs/superpowers/specs/2026-11-30-document-parse-batch2a-design.md`
- 批 2b-i（B2/B3/引擎）：`docs/superpowers/specs/2026-11-30-pdf-engine-batch2b-design.md`
