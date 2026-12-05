# 变更：2026-12-05-batch4b-multimodal

- **日期**：2026-12-05
- **作者**：Claude / 7 任务批次（每任务独立审查 + 修复轮；Task 7 控制器执行端到端）
- **Phase**：交付 4 批 4b —— 多模态（PPT 图片 / OCR 通用化 / 扫描页图片对象）
- **状态**：**done**（7 任务收口；真栈冒烟 + A5 回归回填）
- **关联变更**：[批 4a 图谱试点](../2026-12-05-batch4a-graph-pilot/summary.md)（交付 4 第一批）
- **迁移版本**：**0193**（`document_image_object` + `block_type` 扩 `image`）+ **0194**（图片查询索引）
- **设计稿**：`docs/superpowers/specs/2026-12-05-batch4b-multimodal-design.md`
- **计划**：`docs/superpowers/plans/2026-12-05-batch4b-multimodal.md`
- **分支**：`feat/batch4b-multimodal`

---

## 1. 需求

交付 4 第二批。用户裁决：**OCR 文本进检索**、**覆盖 PPT + PDF 扫描页 + 独立图片**、
**仅 OCR 不做视觉 LLM 描述**、**预算制**、**新表 `document_image_object`**、**扩 sidecar `/parse`**。
音视频排除。

红线：OCR 文本带页/块锚点进检索；零 LLM 调用；同 sha 只 OCR 一次；失败不阻塞管线；
MinIO 媒体不随文档删除；同步与 Worker 同服务逐字一致。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 图片对象表 + 迁移 0193 + block_type 扩 image + 删除级联 | done 审查通过（修复轮 1） | `8c47758b` + `7000a08c` |
| 2 | sidecar `/parse` images（paddle 裁剪 image/chart，30/页/2MB） | done 审查通过（修复轮 1） | `19de808d` + `a2f04318` |
| 3 | 提取器：PPTX 图片/备注、独立图片、png/jpeg 魔数 | done 审查通过（修复轮 1） | `ba47d54a` + `1a5069bc` |
| 4 | 通用图片证据服务（去重/预算/熔断/OCR/存储/产块/落表） | done 审查通过（修复轮 1） | `4ed0bd26` + `fd1c3c75` |
| 5 | Worker + 同步路径接入 | done 审查通过（修复轮 2） | `21ed993e` + `f419f6a9` + `33409847` |
| — | **终审修复波**（I1-I5 + 7 Minor：单图容错/上传白名单/同步总预算/错误语义/文档级上限/索引） | done 复审 CLEARED | `739399fb` |
| 6 | 图片只读端点 + 前端「含图」 | done 审查通过（修复轮 1） | `03d72c2a` + `4e43cf15` |
| 7 | 端到端验证 + 收口 | done | 本 commit |

## 3. 关键实现

### 3.1 图片对象表（T1）

`document_image_object`：version/parse_run RESTRICT；page/ordinal/source_kind/bbox/media_key/sha256/
size/mime/ocr_text/ocr_status/ocr_skip_reason；`UNIQUE(parse_run_id,page_number,object_ordinal)`；
`block_type` CHECK 扩 `'image'`（ORM⇄迁移逐字对称）。`deleteDocument` 按 `versionIds` 在删 parse_run
前清行；MinIO 媒体保留。

### 3.2 sidecar（T2）

`EngineResult.images` + `/parse` 响应 `images`；paddle 对 image/chart 版面块按 bbox 裁剪 PNG
（每页 ≤30、单图 ≤2MB，归一化 bbox，page 由调用方回填）；docling 返回空；页循环兼容
`(blocks, images)` 与裸 list。

### 3.3 提取与服务（T3/T4）

- `ImageObject` frozen；`extractPptxImages`/`collectImages`（pdf sidecar base64 解码、pptx、image_doc）。
- PPTX 备注 → `[备注]` 文本块（page=幻灯片号）。
- `processImages`：同 sha 只 OCR 一次（失败也缓存）；<64px 跳过；≤50 张；连接级熔断；
  单图失败继续；存储失败 `media_key=NULL`；产块 `[OCR] …` + locator。
- `persistImageObjects`：按块 locator `(page, imageOrdinal)` 回查 `block_id`（不自己拼 id）。

### 3.4 接线（T5）

Worker：parse → boilerplate → expandTableRows → 图片管线（blocks 并入）→ 空块检查 → 落 parse_run
→ 落图片对象 → 索引链。同步：`ingestDocument` 同管线；`runSyncChainForCatalog` 透传 placements。
纯图 PDF 路由修复：无文字但有 sidecar images ⇒ 返回空 blocks + images，不提前抛错。

### 3.5 端点与前端（T6）

`GET /{key}/images?versionId=&blockIds=`（ACL 同 `/source`；跨文档 404；空 blockIds ⇒ []）；
`GET /{key}/images/{id}/file`（Bearer、归属校验、503）。前端 `fetchImageBlob` 归一 base-relative；
引用卡片「含图」+ 打开原图；i18n 双语。

## 4. 已知限制

- sidecar 冷启动：首个 `/ocr-image` 可能超 `PARSE_PAGE_TIMEOUT_S`（amd64 模拟实测 20s 不够）⇒
  `SKIPPED(engine_unavailable)`；图片文档会得到「引擎不可达/首次加载超时」的可行动错误（终审 I4 拆分）。
  生产原生 amd64 通常更快，仍建议 OCR 预热/部署提示。
- 扫描页是否产图片对象取决于布局标签（纯文字扫描页 ⇒ text 块直接 OCR，不产 image 对象）。
- `image/*` 仅前缀校验；引用卡片逐条请求；同步路径 PDF 不走 sidecar（既有架构）；
  手动向量化未接图片管线；与 `graphic_persistence` 的 OCR 预算实现尚未合并（M6）；A5 归档 `gitDirty=true`
  仅因两个未跟踪用户文档（代码树干净）。

## 5. 影响面

| 层 | 变化 |
|---|---|
| DB | 迁移 0193；删除序 |
| 后端 | 新 `image_evidence_service`；pptx/parser/receive/routing/parse_engine_client；worker + rag/sync；documents 端点；schemas |
| sidecar | `common.EngineResult.images`；paddle 裁剪；docling 契约；`/parse` 序列化 |
| 前端 | api/document、引用卡片、i18n |
| 测试 | 迁移/提取/服务/接线/端点/前端 |

## 6. 硬验收项

- 预算：同图 OCR 1 次（失败也缓存）、<64px 跳过、≤50 张、连接级熔断
- 失败不阻塞：OCR/存储/提取异常 ⇒ job SUCCEEDED（纯图无引擎给可行动错误）
- 落块/检索：`block_type='image'` + page/blockIds；v2 检索命中
- 同步/Worker 逐字一致；删除 DB 零残留、媒体保留
- 端点 ACL/404/空 blockIds；前端含图

## 7. 测试汇总

| 套件 | 结果 |
|---|---|
| 批 4b 新增集成（迁移/提取/服务/接线/端点） | 全部通过（各任务报告逐项） |
| 批 4b 回归（catalog/worker/versions + 新文件） | **114 passed + 2 既有基线红**；终审后定向 **78 + 4** |
| 前端全量 | **296 files / 2912 tests passed**；`tsc --noEmit` 0 |
| sidecar 测试 | **48 passed**（基线 41 + 新增 7） |
| ruff（本批改动文件） | 新文件 0；改动既有文件与 base 逐项相同（净新增 0） |

## 8. 部署验证（真栈冒烟，2026-12-05）

重建 backend/frontend/parse-engine 镜像 + `qa-backend:offline` 重打 + 迁移 0193/0194（终审修复后再次重建并用 PNG 复验）：
含图 PPTX（OCR DONE + 图片块 + 备注块 + 检索命中）、独立 PNG（image_doc DONE + 块 + v2 发布 +
检索第 1 命中）、无文字扫描 PDF（sidecar OCR 文本块）、图表页 PDF（pdf_page 图片对象落表）；
图片端点列表/原图 200；删除 5 份文档后 DB 行 0、MinIO 媒体 `stat_object` 仍通过。
A5（v2 + `--corpus-only`）：0.9877 / 1.0 / 0.9839 / 1.0 / 1.0，逐项等于基线。

## 9. 关联

- 设计：`docs/superpowers/specs/2026-12-05-batch4b-multimodal-design.md`
- 计划：`docs/superpowers/plans/2026-12-05-batch4b-multimodal.md`
- 管线 wiki：`Harness/wiki/document-pipeline.md`「交付 4 批 4b」节
- 缺口分析：`docs/superpowers/specs/2026-12-05-delivery4-graph-multimodal-gap-analysis.md`
