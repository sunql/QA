# 批 2b-iii-a：Excel 作业指导书基础设施 —— 设计

## 背景

批 2b-ii 落地了 Excel 原生网格地基（`mergedRegions` 保留、行级化、`parseProfile=AUTO|WORK_INSTRUCTION` 参数）。
本批落地 `docs/1125/QA-System_Excel作业指导书统一解析方案_V0.2.md` 的**基础设施层**：
绘图/媒体提取、四张业务契约表、图片 OCR、XLS 双轨——为 2b-iii-b（三版式模板关联 + 图文关联 + 复核）
和 2b-iii-c（闭环 + Milvus）铺路。五份真实样本（冲压/三份注塑/装配包装 BIFF8）做金标准。

**样本状态**：用户确认可提供（脱敏后入仓）；V0.2 §7 验证边界已确认 LibreOffice 转换可行
（转换件与原件 9 表名/合并区一致，可提取 72 图片对象/137 形状/30 连线）。

## 目标

1. `drawing_extractor.py`：worker 内标准库绘图提取（zipfile+ElementTree 解析 DrawingML）
2. 四张契约表迁移（V0.2 §5 逐字段）：`graphic_evidence` / `graphic_relation` / `process_step` / `inspection_item`
3. 媒体字节 MinIO 存储（哈希命名）+ 图片 OCR 接 sidecar（新 `/ocr-image` 端点）
4. XLS 双轨：LibreOffice 转换（sidecar `/convert-xls`）+ 原件预览另存
5. 五样本入仓 + 逐样本提取验收（机制层；车间图文确认归 2b-iii-b）

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 样本可得性 | **能提供五样本**（脱敏后入仓作金标准） |
| 拆分策略 | **三批递进**：2b-iii-a 基础设施（本批）/ 2b-iii-b 模板关联+图文+复核 / 2b-iii-c 闭环+Milvus |
| §5 契约表 | **四新表**（工序/检验项/绘图/图文；工作簿文档组 = catalog+version 元数据覆盖，不加表） |
| 绘图提取位置 | **worker 内标准库**（zipfile+ElementTree 解析 DrawingML；无重依赖、媒体不过 HTTP） |
| 2b-iii-a 边界 | **基础设施全含**：网格强化 + 绘图提取 + 四表 + 图片 OCR + XLS 双轨；模板关联/图文/复核 UI 全归 2b-iii-b |

## 架构

```
backend worker（openpyxl 网格读取已就绪，批 2b-ii）
  └─ drawing_extractor.py（新，标准库 zipfile + ElementTree）
       解析 xlsx 包内 xl/drawings/drawingN.xml：
       单锚点/双锚点(editAs)、对象偏移、图形文字、组合、连线、媒体引用
       媒体字节 → MinIO（media/ 前缀，SHA-256 哈希命名）
       BIFF8 XLS → sidecar /convert-xls 转 XLSX 后走同一路径（转换件保留 + 原件预览另存）
sidecar 扩展
  └─ POST /ocr-image   {image_b64} → 位图内文字（复用已装 paddle/tesseract）
  └─ POST /convert-xls {xls_b64} → {xlsx_b64}（LibreOffice headless，禁用宏和外链——
      V0.2 §3「渲染和转换在隔离 Worker 中完成」的隔离要求由 sidecar 承担）
  └─ 预算：媒体 200 对象/文件、总 100MB、单媒体 20MB、转换/渲染 300s
```

## 数据模型（迁移 0182/0183）

四张新表，全部 RESTRICT FK 挂 version/parse_run（删除序遵守批 2a 红线：新表先于 version 删除）：

### `graphic_evidence`（绘图及证据）——本批由绘图提取直接填充

| 字段 | 说明 |
|---|---|
| `id` / `version_id` / `parse_run_id` | BigIntPk / BigIntFk / BigIntFk |
| `sheet_name` / `cell_range` | 工作表身份 / 锚点单元格区间（如 `D8:E12`） |
| `object_id` / `anchor_type` | DrawingML 对象 ID / `one_cell` \| `two_cell` \| `absolute` |
| `page_coords` JSONB | 对象偏移/页面坐标（EMU 原值 + 归一化） |
| `object_role` | 推断角色（照片/示意图/标注/箭头——2b-iii-b 精化，本批记 raw） |
| `media_key` / `preview_key` | MinIO 原媒体 key（哈希命名）/ 预览 key（可空） |
| `source_type` | `native_xlsx` \| `converted_xls` \| `ocr` |
| `confirmation_status` | `AUTO`（本批恒此值；复核状态机归 2b-iii-b） |
| `media_sha256` / `media_size` | 媒体完整性 |

### `graphic_relation`（图文关系，多对多）——建表，2b-iii-b 填充

| 字段 | 说明 |
|---|---|
| `id` / `version_id` | BigIntPk / BigIntFk |
| `step_block_id` | BigIntFk → document_block（步骤块） |
| `figure_no` | 图号（`图1`..`图8`，V0.2 样本语义） |
| `evidence_id` | BigIntFk → graphic_evidence |
| `role` / `match_basis` | 关联角色 / 匹配依据（空间位置/标签/图号——2b-iii-b 填） |
| `review_status` | `CANDIDATE`（候选不参与问答）/ `CONFIRMED` / `REJECTED` |

### `process_step`（工序及工步）——建表，2b-iii-b 填充

字段：version FK、parse_run FK、工序名称、上/下工序、步骤原文（块 FK）、设备、物料、参数、
控制点、警示、原始值与规范化值双列（V0.2「保留原始值及任何规范化值」）。

### `inspection_item`（检验项）——建表，2b-iii-b 填充

字段：父工步 FK（process_step）、检验项目、特性符号、方法、样本量、频次、责任角色、
反应计划、记录要求。

### 工作簿文档组

不加表：catalog + version 元数据覆盖（文件编号缺则以目录内稳定 ID 区分——V0.2 §5 原话）。

## 绘图提取器（drawing_extractor.py）

- 输入：xlsx 字节（原生或转换件）→ zipfile 展开 → `xl/drawings/drawing*.xml` +
  `xl/media/*` + 工作表↔drawing 关系（`xl/worksheets/_rels/`）
- 解析：`twoCellAnchor`（from/to 单元格+偏移，editAs 属性）/ `oneCellAnchor` / `absoluteAnchor`；
  图形文字（`xdr:sp` 的 `a:t`）；组合（`xdr:grpSp`）与连线（`xdr:cxnSp`）记录为对象类型；
  媒体引用（`a:blip r:embed` → 关系文件 → media 字节）
- 输出：`ExtractedDrawing(perPage 证据列表 + 媒体字节列表)`；媒体 → MinIO `media/` 前缀
  （SHA-256 哈希命名，与源内容寻址并存）
- 页号语义：工作表序号（非打印页——V0.2 §7 明确「不能把 PDF 页数当成业务文档页数」）
- BIFF8：sidecar `/convert-xls` 转 XLSX → 转换件走同一提取器；`source_type=converted_xls`；
  原件 .xls 另存 MinIO + 原件预览（LibreOffice 渲染 PDF）`source_type` 标记区分

## 图片 OCR（sidecar `/ocr-image`）

- 输入媒体字节 → paddle/tesseract 位图 OCR → 文本（`source_type=ocr` 的证据文本）
- **视觉判断候选**（箭头指向/复合标注）不在本批（V0.2 §3 归 2b-iii-b）
- 用途：媒体内标注文字进入证据文本，供 2b-iii-b 图文关联匹配

## 预算（V0.2 §3「按文件控制解包大小、内存、页数和执行时长」）

| 预算 | 默认 | 超限行为 |
|---|---|---|
| 媒体对象数 | 200/文件 | 截断 + warning |
| 媒体总大小 | 100MB/文件 | 停止提取 + warning |
| 单媒体 | 20MB | 跳过 + warning |
| 转换/渲染 | 300s/文件 | 失败 + 该文件证据标 failed |

## 错误处理

| 场景 | 行为 |
|---|---|
| DrawingML 结构异常（缺 rel/坏 XML） | 该 drawing 跳过 + warning，其余照常 |
| 媒体哈希重复（同一图片多处放置） | **每次放置及上下文分别保存**（V0.2 FX11 结论：媒体可复用，放置分别记录）——evidence 多行指向同一 media_key |
| XLS 转换失败/偏移 | 保留原 XLS + 预览复核路径（V0.2 §3「必要时补用经验证的 BIFF8 提取器」归 2b-iii-c） |
| 隐藏表 | 默认仅可见业务表进入提取（V0.2 §2）；隐藏表记 warning |
| 图片 OCR 失败 | 证据保留，文本为空，warning |
| 五样本结构缺失（版式字段缺） | 按文件出 warning 清单（不阻塞——缺页/冲突判定归 2b-iii-b） |

## 测试与验收

- 绘图提取单测：合成 xlsx fixture（openpyxl 加图片 + 手工注入 DrawingML 变体：
  单锚点/双锚点/组合/连线/图形文字）→ 断言证据列表与媒体 MinIO 落盘
- 迁移：四表 round-trip + FK 删除序
- 图片 OCR：sidecar 契约测试（mock）+ 真实镜像冒烟
- XLS 双轨：转换冒烟（LibreOffice）+ 原件预览 + `source_type` 区分
- 预算三路径：对象数/总大小/单媒体超限
- **五样本验收**：用户供样 → 逐样本提取 → 证据清单/媒体清单/合并区结构对照 V0.2 §1 适配结论
  （冲压 740 合并区/33 图片；P145 64 合并区/19 图片；FX11 8 图片；E245 14 图片；
  装配包装 BIFF8 9 表/72 图片对象转换件）→ report 逐样本核对表
- A5 回归：既有语料 `--run` 不退步

## 影响面与部署

- 迁移 0182（graphic_evidence）/0183（graphic_relation + process_step + inspection_item，可合并为单迁移——实现时定）
- sidecar：`/ocr-image` + `/convert-xls` + LibreOffice 进镜像（镜像增大属预期；离线部署同批 2b-i 惯例）
- worker：`drawing_extractor.py` + `graphic_persistence.py`（落表）
- 五样本文件入仓（脱敏后）作金标准资产
- 部署顺序：sidecar 镜像先于开关（沿用批 2b-i；`PARSE_ENGINE_URL` 语义不变）

## 非目标（2b-iii-b/c 及后续）

三版式模板关联与图文关联算法、复核问题代码与复核 UI、确认状态机、
图片视觉判断候选（箭头/复合标注）、Milvus 工步/缺陷片段与问答闭环（2b-iii-c）、
OFD/印章、B4 样板去重、Excel 大表行段切块、Milvus v2（批 3）。

## 关联

- V0.2 专项方案：`docs/1125/QA-System_Excel作业指导书统一解析方案_V0.2.md`（全文——本文实现其
  §3 基础设施层 + §5 数据契约表；§4 模板关联/§6 步骤 2-4 归 2b-iii-b/c）
- 批 2b-ii 地基：`docs/superpowers/specs/2026-11-30-format-adapters-batch2bii-design.md`
- 批 2a 复核机制：`docs/superpowers/specs/2026-11-30-document-parse-batch2a-design.md`
- 批 2b-i 引擎架构：`docs/superpowers/specs/2026-11-30-pdf-engine-batch2b-design.md`
