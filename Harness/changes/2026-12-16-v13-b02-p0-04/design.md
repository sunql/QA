# B02 · P0-04 Excel 模板图片与换版 — 设计（design）

## 契约与数据落点（零迁移）

| 维度 | 落点 | 说明 |
|---|---|---|
| 解析档位 profile | `document_upload_intent.response_ref["parseProfile"]` | 复用既有文档受理实体；换版端点补齐写入与回执；请求指纹纳入档位（同键异档 409） |
| 模板配置实体 | `workbook_template` 行 | 复用既有声明式模板实体；`configVersion` = 模板语义字段（key/name/locate_phrases/column_map/step_band_rule/figure_pattern/enabled）的 SHA-256 前 32 位 |
| 模板配置快照 | `document_parse_run.coverage["workbookConfig"]` | 新增 JSONB 键（零迁移，不动 coverage 既有键）：`{templateKey, configVersion, source, updatedAt}`；`source ∈ AUTO / REASSIGNED / INHERITED / CONFLICT` |
| 合并多级表头路径 | `table_data.headerPaths` / `table_data.headerRows` | 既有 `header` 字段逐字不变；`headerRows>1` 时行级块文本使用 `父/子` 路径；表头行不产数据行块 |
| 原始列坐标 | 块 `locator.colStart/colEnd` | 与既有 `rowStart/rowEnd/cellRange` 成对，1-based 原始坐标 |
| 公式元数据 | `table_data.formulaCells`（table 块，原有）+ 行块 `table_data.formulaCells`（本包新增） | 仅本行公式格；`formulaSupport` 保留 `OOXML` / `UNAVAILABLE` |
| 隐藏页策略 | `table_data.hidden=true` + locator `visible=false` + `is_boilerplate=true` | 块落库保留（审计/复核），默认排除出发布切分（复用 v1/v2 两条切分链既有 `is_boilerplate` 排除通道，未改 B01 索引文件） |
| 图片/锚点 | 复用 `graphic_evidence`（`sheet_name` / `cell_range` / `anchor_type` / `page_coords` / `media_sha256` / `media_key`） | `drawing_extractor.py` 既有；同一 SHA 多处放置 = 多条 evidence + 一份 MinIO 媒体 |
| XLS 转换完整性 | 新模块 `excel_conversion_check.py` | 对照原 BIFF8 与转换 xlsx 的**页签数**与**绘图/图片对象数**；不完整抛 `XlsConversionIncompleteError` 阻断该次解析/发布；缺引擎仅 warning「待验」回退 legacy |

## 配置解析规则（T03）

`workbook_config.resolveTemplateForRun` 顺序：

1. **显式选择**（`templateKey` 参数，即复核页重分配）→ 永远优先，写 `REASSIGNED`；
2. **同 run 已固化显式配置**（`source=REASSIGNED`）→ 保留，不自动重覆盖（X01 延迟旧自动任务）；
3. **兼容继承**：同版本更早 READY run 的 `workbookConfig` 与当前模板行 `configVersion` 一致 → `INHERITED`；
4. **冲突待确认**：配置版本不一致/模板缺失 → `CONFIG_CONFLICT` + `UNKNOWN_TEMPLATE` 问题（detail 记录前后版本），不生成工步；
5. 否则自动识别（`AUTO`；未匹配时按既有 `UNKNOWN/AMBIGUOUS` 留问题）。

`readParseProfileForJob(jobId, catalogId)`：先按 `response_ref.jobId` 命中；未命中且给了 `catalogId` 则按 `response_ref.catalogId` 或 `response_ref.id` 取该文档最近受理 intent；仍无 ⇒ `AUTO`。Worker 调用 `runWorkbookAssociation` 时传 `catalogId`。

## 接口兼容

| 变更 | 兼容性 |
|---|---|
| `POST /documents/{id}/versions` 新增可选 Form `parseProfile`（默认 AUTO） | 旧调用方零改动；回执新增 `parseProfile` 键（**冻结契约测试已同步增加该键断言**）；非法值 422 |
| `office_adapters` 块新增 `headerRows/headerPaths/hidden/colStart/colEnd` 与行块 `formulaCells` | 纯加性；既有 `header/rows/mergedRegions/locator` 形状不变；旧测试均通过 |
| `Excel` 隐藏页块 `is_boilerplate=true` | 隐藏页不再进索引；审计块仍在 DB；`workbook_association` 仍按 locator.visible 排除 |
| XLS 转换结构不一致 | 该候选解析失败（Worker 重试/终态 FAILED ⇒ 版本保持 PENDING、不发布）；原件已先落 `media/orig/{sha}.xls` |
| 零迁移 | 无 Alembic 变更；B03 迁移编号协调无冲突 |

## 依赖与边界

- 消费者：A03/A05 消费 `pairs.csv` / `anchors.jsonl` / `version-diff.csv` / `profile-trace.csv`；B01 发布链消费 `document_version` 状态与 `document_catalog` 指针（本包未改发布服务）。
- 不生产环境变更、不外发业务内容；全部样本为合成最小工作簿（受控范围见 `pairs.csv`）。
