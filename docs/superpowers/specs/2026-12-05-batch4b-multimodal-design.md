# 批 4b：多模态（PPT 图片 / OCR 通用化 / PDF 扫描页图片对象）—— 设计

> 交付 4 第二批。用户裁决（本轮确认）：**OCR 文本进检索**、**覆盖 PPT + PDF 扫描页 + 独立图片**、
> **仅 OCR 不做视觉 LLM 描述**、**预算制**、**新表 `document_image_object`**、**扩 sidecar `/parse`**。
> 音视频仍排除。第一批（批 4a 图谱试点）已合 main（`5ee882fb`）。

依据：缺口分析 `2026-12-05-delivery4-graph-multimodal-gap-analysis.md`（G6-G8）；设计稿 V0.1 §7
交付 4「图内属性直达 + 再纳入 PPT 和图片等」。

## 目标

1. **G6 PPT 图片提取**：`pptx_adapter` 对图片 shape 零处理、备注不读 ⇒ 补「图片 shape → 图片对象」
   与「备注 → 文本块」。
2. **G7 OCR 通用化**：`/ocr-image` 现只有 Excel 绘图一个调用方 ⇒ 抽成通用的「图片对象 → OCR →
   文本块」服务，PPT / 扫描页 / 独立图片共用。
3. **G8 PDF 扫描页图片对象**：paddle sidecar `_SKIP_LABELS = {"image","chart"}` 丢弃版面块 ⇒
   sidecar `/parse` 新增 `images` 字段（裁剪 bbox 位图），后端落对象 + 入块。

**检索目标**：OCR 文本作为 `document_block(block_type='image')` 进既有切块 → v1/v2 向量 → 发布链
⇒ QA 引用带 `pageNumber`/`blockIds`，可定位「第 N 页/第 N 张幻灯片 某图」。

## 架构（方案 A：统一图片对象管线）

```
提取器（三来源，各自只产 ImageObject 列表）
  pptx_adapter       图片 shape + 备注（备注直接产文本块，不进图片对象）
  sidecar /parse     新增 images:[{page,bbox,label,image_b64}]（paddle 裁剪 image/chart；
                     docling 本批产空）
  image 文档解析器    png/jpeg 整图 = 1 个对象
        ↓
image_evidence_service（通用：去重 → 尺寸过滤 → 预算 → OCR → 对象存储 → 产块 → 落表）
        ↓
document_block（block_type='image'，text="[OCR] …"，locator 带 page/bbox/sourceKind/ordinal）
        ↓ 既有链路
切块 → 向量（v1+v2 影子）→ 发布链 → QA 检索命中
```

- 预算/熔断/去重逻辑从 `graphic_persistence` 抽成**一个**共用批处理函数；Excel 绘图链语义**不变**
  （只抽函数、不改调用点行为）。
- 三种来源只差「提取」，下游完全一致 ⇒ 新增来源（如 DOCX 图片）只需加提取器。

### Worker 插入点

`_executePipeline`：解析 blocks 产 → 图片提取（本地/sidecar）→ `image_evidence_service` 产图片块 →
并入 blocks → 既有 `persistParseRun` → 按 block_id 回填 `document_image_object` 行。
**同步路径**（`document_sync_index_service`）调同一服务（否则同步上传的图片文档在 v2 态不可见——
批 3b 真链化教训）。任何图片链路失败**不阻塞**文档管线（warning + 状态落表）。

## 数据模型（迁移 0193）

```
document_image_object
  id              BigIntPk
  version_id      BigIntFk → document_version（RESTRICT）
  parse_run_id    BigIntFk → document_parse_run（RESTRICT）
  block_id        String(32) NULL      -- 产出的图片块（OCR 文本非空时非空）
  page_number     Int NULL             -- 1-based 页/幻灯片号；独立图片恒 1
  object_ordinal  Int NOT NULL         -- 页内序号（1 起）
  source_kind     String(16)           -- CHECK IN ('pptx','pdf_page','image_doc')
  bbox            JSONB NULL           -- 归一化 [x0,y0,x1,y1]（none_as_null=True）
  media_key       String(512) NULL     -- MinIO media/{sha256}.{ext}；写失败 NULL + warning
  media_sha256    String(64) NOT NULL
  media_size      BigInt
  media_mime      String(64)
  ocr_text        Text NULL
  ocr_status      String(16)           -- CHECK IN ('DONE','SKIPPED','FAILED')（行在 OCR 后落库，无中间态）
  ocr_skip_reason String(32) NULL      -- too_small / budget / engine_unavailable / no_engine
  UNIQUE (parse_run_id, page_number, object_ordinal)
```

- `document_block.block_type` CHECK 扩值 `'image'`（ORM⇄迁移逐字对称；既有三值不动）。
- MinIO 媒体对象**不随文档删除**（内容寻址、可被复用；与 `sources/`/`media/` 既有姿态一致）。
- DB 行随 `deleteDocument` 删除序清理：`document_image_object` 挂 version/parse_run（RESTRICT）⇒
  在删 `DocumentParseRun` / `DocumentVersion` 之前删（按 catalog 的 versionIds 子查询，照批 4a
  候选表同位置同写法）。

## 数据流与预算

```
① 去重：同 sha256 多处放置 → 每处一行，OCR 只做一次
② 尺寸过滤：短边 < 64px → SKIPPED(too_small)，落行不产块
③ 预算：每文档最多 OCR 50 张（MAX_OCR_IMAGES_PER_DOC）→ 超出 SKIPPED(budget)
④ OCR：sidecar /ocr-image（PARSE_ENGINE_URL 未配 → SKIPPED(no_engine)，字节仍留存）
⑤ 对象存储：media/{sha256}.{ext}，失败 media_key=NULL + warning
⑥ 产块：ocr_text 非空 → TextBlock(block_type='image', text="[OCR] "+text,
   page=页/幻灯片号, locator={page,bbox,sourceKind,objectOrdinal})
```

成本：纯 sidecar OCR，无 LLM、无 Token 计量；单图超时沿用 `PARSE_PAGE_TIMEOUT_S`。

## 失败语义（总则：不阻塞管线）

| 故障 | 行为 |
|---|---|
| sidecar 连接级不可达 | 熔断：剩余图片 SKIPPED(engine_unavailable)，warning 一次 |
| 单图 4xx/超时 | 该图 FAILED + warning，继续 |
| MinIO 写失败 | media_key=NULL + warning，行照落（sha256/size 保留可补） |
| 提取器异常/坏 shape | 该图跳过 + warning；整体异常 ⇒ 无图片对象，管线继续 |
| 旧 sidecar（无 images 字段） | 视为空列表，不报错 |

## 上传面

- `documents.py` upload / upload-async 接受 `image/png`、`image/jpeg`（魔数校验，禁 gif/webp 本批）。
- 独立图片文档走 `document_parser` 新分支：整图 = 1 个 ImageObject（`source_kind='image_doc'`，
  page=1），OCR 文本产块；预览沿用既有 `KIND_IMAGE`。

## sidecar 契约（`/parse` 响应新增字段，旧后端忽略）

```json
{"blocks": [...], "perPage": [...], "images": [
  {"page": 3, "bbox": [0.1,0.2,0.6,0.5], "label": "image", "image_b64": "..."}
], "engine": "paddle", "ms": 123}
```

- `images` 可选：缺省/旧 client 不受影响。
- 裁剪：`parsePagesWithBudget` 已逐页栅格化 ⇒ 在页循环内按 bbox 裁剪并编码 PNG；每页图片数上限
  （常量，如 30）防爆响应体；单图字节上限（如 2MB）。
- docling 引擎本批不产 `images`（空数组）。

## 影响面

| 层 | 变化 |
|---|---|
| DB | 迁移 0193（新表 + block_type CHECK 扩值）；deleteDocument 删除序 |
| 后端 | 新 `image_evidence_service.py`；`pptx_adapter` 图片/备注；`document_parser` 图片分支；worker + 同步路径接入；`document_image_object` ORM |
| sidecar | `paddle_engine` 裁剪 image/chart；`common.EngineResult` 加 `images`；`main.py` 序列化 |
| API | `GET /api/v1/documents/{documentKey}/images?versionId=&blockIds=a,b`：返回该文档（指定版本）下命中 blockIds 的图片对象（`id/pageNumber/bbox/mediaUrl/ocrText`）；ACL 同 `/source`（密级闸 → catalog 归属强校验）；非图片块 ⇒ 空数组 |
| 前端 | 引用卡片 blockIds 命中图片块 ⇒ 「含图」标记 + 打开原图 |
| 测试 | 提取器/预算/失败不阻塞/同步一致/删除/端点/前端 |

## 测试与验收

- 迁移：结构/CHECK 负例/唯一键/ORM⇄迁移对称/`alembic check` 零新增 diff。
- 提取器：含图 PPTX 与 png（python-pptx/字节构造）对象数/页号/sha256；备注成文本块；伪后缀 400。
- 预算：同图两处 OCR 1 次/行 2；短边 <64px；超 50 张；连接级熔断；旧 sidecar 无字段。
- 落块/检索：OCR 非空 ⇒ block_type='image' + locator.page；空文本不产块；v2 检索命中 ⇒ 引用带
  pageNumber/blockIds。
- 失败不阻塞：sidecar 不可用 / MinIO 失败 / 提取器异常 ⇒ job 仍 SUCCEEDED。
- 删除：图片对象行 0；MinIO 媒体保留；他人文档不受影响。
- 同步路径：与异步产物逐字一致（v2 可检索）。
- 只读端点：密级 403 / 跨文档 versionId 拒绝 / 非图片块空。
- sidecar：裁剪纯函数单测 + `images` 响应形状（monkeypatch pipeline，不跑真模型）。
- 前端：「含图」标记 + 打开原图。
- 真栈冒烟：含图 PPT + 扫描 PDF + png → 三类对象/媒体/OCR 文本齐备 → QA 问到图里的字 → 引用带
  页号并可打开原图 → 删文档 DB 零残留、媒体保留；A5 不退步；前端全量绿。

## 明确不做

视觉 LLM 图片描述；以图搜图/图片向量；PDF 文字层页的内嵌图（仅 sidecar 路由页产对象）；
docling 引擎图片对象；图片内表格结构化；图片复核工作台；png/jpeg 以外格式；跨文档图片去重；
音视频；页内高亮。

## 任务切分（7 任务）

1. **T1 表 + 迁移 0193 + 删除级联 + block_type CHECK 扩值**
2. **T2 sidecar 裁剪与 `/parse` 契约**（纯函数 + 响应形状 + 上限）
3. **T3 提取器**（pptx 图片/备注 + 独立图片分支 + 上传魔数校验）
4. **T4 通用图片证据服务**（去重/尺寸/预算/OCR/存储/产块/落表；抽取共用批处理函数）
5. **T5 Worker + 同步路径接入**（两条路径逐字一致）
6. **T6 只读端点 + 前端「含图」标记与打开原图**
7. **T7 端到端冒烟 + A5 + 文档收口**

## 关联

- 缺口分析：`docs/superpowers/specs/2026-12-05-delivery4-graph-multimodal-gap-analysis.md`
- 批 4a 设计/收口：`docs/superpowers/specs/2026-12-05-batch4a-graph-pilot-design.md`、
  `Harness/changes/2026-12-05-batch4a-graph-pilot/summary.md`
- 既有 OCR/绘图：`app/services/graphic_persistence.py`、`app/services/parse_engine_client.py::ocrImage`
- sidecar：`docker/parse_engine/{main.py,engines/common.py,engines/paddle_engine.py}`
