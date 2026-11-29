# 批 2a：统一解析 JSON + parse_run 落盘 + 复核底座 —— 设计

## 背景

批 0/1 落地了异步底座与版本表，但**解析结果完全不入库**：`parse_document` 产出
`TextBlock(text, page_number, section_name, paragraph_no)` → `split_by_paragraphs` 切分 →
chunk 只活在 Worker 内存，Milvus 写完即丢。后果：解析不可见（无原文对照）、不可修正（无复核）、
不可重建（REINDEX 只能重新解析原件）、引用不可定位（差距分析 #9/#10）。

本批是差距分析标注「不能延后」的底座批次：**parse_run + 确定性块 ID + 复核修订链 + blocks 读取**。
基于批 0/1 底座（version 表 + Worker + 换版发布）。格式引擎升级（PDF 逐页 OCR/Docling、
表格结构、bbox 坐标）属批 2b —— 本批只把**现有解析器输出**映射进统一 JSON 形状（向前兼容）。

## 目标

1. `document_parse_run`（解析运行清单）+ `document_block`（块行）两张表，迁移 `0177`
2. Worker PARSE 段落盘：解析 → run 行 + 分批块行 → 继续 chunk/embed/Milvus（切分逻辑不动）
3. blocks 读取 API（分页/过滤/按 run）+ 复核 API（CAS 修订链）+ runs 列表 API
4. 前端抽屉轻对照（run 选择器 + 块列表 + admin 行内修正）
5. REINDEX 天然产生新 run（supersedes 链，旧行保留审计）

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 产物存储 | **DB 块行**（`document_block` 表）：复核修订/分页过滤/重建直读；parse_run 行存清单。MinIO 整 JSON 镜像延到批 3（index_run 引用时再加） |
| 复核门控 | **旁路修正**（不门控索引主链）：解析→落块→照常索引；复核在旁路修正块文本，修正后下次 REINDEX 生效。设计稿 §6 门控式时序留批 3/2b 演进 |
| 对照 UI | **抽屉轻对照**：run 选择器 + 分页块列表 + admin 行内修正；**对照 = 块文本 vs 初始识别文本（original_text）**；原文预览/跳转定位**不进批 2a**（随批 2b 的 locator 坐标一起做） |
| 复核权限 | admin（与换版一致） |
| REPARSE job 类型 | 推迟：REINDEX 已覆盖"重新解析+重建"，单独 REPARSE 是 YAGNI |
| 块 ID | run 内确定性序号 `b_{run_no}_{block_no:04d}`；跨 run 靠 supersedes 链溯源 |

## 数据模型（迁移 `0177`：两张新表，零回填）

### `document_parse_run`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | BigIntPk | |
| `version_id` | BigIntFk → document_version.id | RESTRICT |
| `run_no` | Integer | 版本内序号；UNIQUE `(version_id, run_no)` |
| `parser_name` | String(64) | 引擎标识（批 2a 恒 `text-blocks`） |
| `parser_config_hash` | String(64) | 解析/切分配置指纹（sha256；重建可比对） |
| `schema_version` | Integer | 统一 JSON 形状版本，起步 1 |
| `block_count` / `page_count` | Integer / Integer | 覆盖统计（页数引擎可提供时） |
| `quality_status` | String(16) | `PENDING`（解析中）→ `READY`（落块完成）/ `FAILED`；CHECK 钉住 |
| `supersedes_id` | BigIntFk → document_parse_run.id, nullable | 审计链 |
| `error_code` / `error_message` | String / Text | 失败诊断（批 0 口径） |

### `document_block`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | BigIntPk | |
| `parse_run_id` | BigIntFk → document_parse_run.id | RESTRICT |
| `block_no` | Integer | run 内序号；UNIQUE `(parse_run_id, block_no)` |
| `block_id` | String(32) | 确定性 `b_{run_no}_{block_no:04d}`；UNIQUE `(parse_run_id, block_id)` |
| `block_type` | String(16) | `text` 起步；CHECK `IN ('text')`（批 2b 扩展时迁移加枚举） |
| `text` | Text | 当前文本（复核修正后为新文本） |
| `original_text` | Text | 初始识别文本（不可变；修正链起点） |
| `locator` | JSONB | `{page, paragraphNo, sectionName}`（TextBlock 直映；2b 扩 bbox/region） |
| `section_path` | JSONB | 章节路径数组（可空） |
| `revision` | Integer | 修正版本号，0 起；复核 CAS 用 |
| `review_status` | String(16) | `AUTO` / `CONFIRMED` / `CORRECTED`；CHECK 钉住 |
| `reviewed_by` / `reviewed_at` | String(64) / DateTime | 最近复核人/时间 |

索引：`(parse_run_id, block_no)` UNIQUE、`(parse_run_id, block_id)` UNIQUE、
`(parse_run_id, review_status)`（复核工作集查询）、`(parse_run_id, block_no)` 即分页序。

## Worker PARSE 段改造（`_executePipeline`）

```
parse_document(content) → blocks
  1. INSERT parse_run（PENDING，run_no = COALESCE(MAX,0)+1，
     supersedes = 该版本当前最新 run（**任意状态** —— 审计链不断，含 FAILED））
  2. 分批 INSERT document_block（每批 500，显式 flush）→ run 转 READY + block_count/page_count
  3. split_by_paragraphs（现逻辑不动）→ chunk → embed → Milvus（批 3 才改为读块行切分）
```

- 落块失败 ⇒ run FAILED + error 落库 + job 走批 0 退避；RETRY 重跑产生**新 run**
  （旧 FAILED run 保留审计）
- REINDEX ⇒ 新 run（supersedes 最新 READY run），旧块行**不删**（审计；量可控——
  每 run ≈ 块数百级，重建频率低）
- run/block 写入与 job 无租约耦合（块行是产物不是状态；job 终态仍由批 0 CAS 守卫）

## 统一 JSON 形状（设计稿 §4 批 2a 子集）

```json
{"schemaVersion": 1, "documentVersionId": 318, "parseRunId": 912,
 "parser": {"name": "text-blocks", "configHash": "…"},
 "blocks": [{"blockId": "b_1_0004", "type": "text", "order": 4,
             "text": "…", "originalText": "…",
             "locator": {"page": 6, "paragraphNo": 4, "sectionName": "交付要求"},
             "reviewStatus": "AUTO", "revision": 0}]}
```

`TextBlock → block` 直映射；`type=text` 起步；批 2b 的 `table`/`clause`/`image` 类型与
`locator.pdf_region` 只增不改（schema_version 递增承载）。

## API（挂 `document_versions.py` 路由族，同 prefix/tags/deps）

```
GET  /documents/{catalogId}/versions/{versionId}/blocks
       ?runId（缺省 = 最新 READY run）&page=&blockType=&limit=50&cursor（block_no 游标）
       → {run: {id, runNo, parserName, schemaVersion, blockCount, pageCount,
                qualityStatus, supersedesId}, blocks[], nextCursor}
       ACL：任意有密级权限用户（service.getDocument）

GET  /documents/{catalogId}/versions/{versionId}/runs
       → [{id, runNo, parserName, blockCount, pageCount, qualityStatus,
           supersedesId, createdAt}]（run_no 降序）

POST /documents/{catalogId}/versions/{versionId}/blocks/{blockId}/review
       admin；body {action: "CONFIRM"|"CORRECT", correctedText?, expectedRevision}
       → 200 {blockId, revision, reviewStatus}
       → 409 expectedRevision 不匹配（并发编辑）
       → 404 block 不属于该 version（任意 run 均可，block_id 内含 run_no 天然 run 作用域）/ 目录或版本不存在
       语义：CORRECT ⇒ text=correctedText、original_text 不动、revision+1、
             review_status=CORRECTED；CONFIRM ⇒ 仅 review_status=CONFIRMED（revision 不变）
       审计：AuditService 记录（entity=document_block）
```

## 前端（抽屉轻对照）

- 文档行新增「解析块」（有密级权限即显示）：抽屉 = run 选择器（GET /runs）+
  块分页列表（block_no/页号/章节/文本 + review 标签）+ run 元信息条
  （解析器/schema 版本/覆盖率/状态）
- admin：块行「修正」行内编辑（textarea）→ POST review CORRECT（expectedRevision
  取当前值）→ 409 提示刷新；「确认」按钮 → CONFIRM
- 对照形态 = 块文本（text）vs 初始识别文本（originalText）；**原文预览/跳转定位不进批 2a**（`fetchDocumentPreview` 的对照与高亮随批 2b 的 region 坐标一起做）
- 本批的「对照」= 块文本 vs 初始识别文本（`original_text`）；原文预览/跳转定位**不进批 2a**，
  随批 2b 的 locator 坐标一起做
- 测试 5 用例：抽屉打开拉 run+blocks、分页游标、admin 修正成功链、409 冲突提示、
  非 admin 无修正按钮

## 错误处理

| 场景 | 行为 |
|---|---|
| 落块失败（DB/超长） | run FAILED + error 落库 + job 批 0 退避；RETRY 新 run |
| 解析空白 | 空白解析在 persist **之前**失败 ⇒ **不产 run 行**（job 走批 0 退避，error 落 job；避免无效审计节点）。run FAILED 只用于落块阶段的失败 |
| 复核并发编辑 | 409（expectedRevision CAS） |
| blockId 跨 run 重名 | UNIQUE `(parse_run_id, block_id)` 兜底；run 内序号生成不会撞 |
| 块行数超大 | 500/批分批插入；上限沿用文档 50MB ⇒ 块数上限约数千，可接受 |
| 版本被换版/删除 | 块行随 run 保留（RESTRICT FK；删文档时 parse_run/block 连带删，与批 1 同法） |
| 存量无版本行的文档 | **批 1 之前的目录不产生解析块**——抽屉显示「该文档无已发布版本」；这是批 1 legacy 回落语义的延续，运维/QA 需知 |

## 删除语义

`deleteDocument` 连带删 parse_run + document_block（在批 1 的指针清理/版本行删除同事务内追加）；
MinIO 源对象仍不动（批 1 红线延续）。块行是解析产物不是原件，随版本行同生命周期。

## 测试要点（真实 PostgreSQL）

- 迁移 0177（两表 + CHECK + UNIQUE；downgrade 对称）
- Worker 落块：解析 → run READY + 块行数一致 + 分批插入正确（大文档 mock）
- REINDEX ⇒ 新 run supersedes 旧 run；旧块行保留；run_no 递增
- RETRY（落块失败后）⇒ 新 run；FAILED run 保留
- blocks API：默认最新 READY run、分页游标、page/blockType 过滤、ACL 403、404
- review API：CONFIRM/CORRECT 链、original_text 保留、CAS 409、非 admin 403、审计落库
- 删除：deleteDocument 连带删 run+block 行（指针清理顺序保持批 1 修复）
- 回归：upload-async / worker / versions / processing 全绿
- 前端：5 用例 + 全量套件 + tsc

## 影响面与部署

- 迁移 `0177`（两新表，零回填）；Worker PARSE 段改造；`document_versions.py` +3 端点；
  deleteDocument 追加两行级联；前端抽屉
- 无新容器、无新开关、无新依赖
- 部署顺序：迁移先于新镜像（仓库惯例）

## 非目标（后续批次）

格式引擎与 bbox/表格/clause 类型（批 2b）、复核门控索引主链与复核门槛配置（批 2b/3 演进）、
MinIO artifact 镜像与 index_run（批 3）、chunk 从块行切分（批 3）、REPARSE/REGRAPH job 类型、
跳转定位高亮（批 2b 有坐标后）、复核工作台完整 UI。

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §3（blocks/reviews 契约）、
  §4（统一解析结果）、§5（parse_run 字段）、§6（发布时序 —— 门控部分批 2a 未接）
- 差距分析：`docs/analysis/QA-System_文档上传与解析入库_差距分析_2026-11-28.md` 批 2a 行（不能延后）+ 风险 #9/#10
- 批 0/1：`docs/superpowers/specs/2026-11-28-document-pipeline-batch0-design.md`、
  `docs/superpowers/specs/2026-11-29-document-version-batch1-design.md`（均已合 main）
