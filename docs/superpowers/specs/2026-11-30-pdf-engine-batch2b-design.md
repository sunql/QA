# 批 2b-i：PDF 引擎对决 + 逐页路由 + B3/B2 —— 设计

## 背景

现有 PDF 解析三段式（文字层 → pdftoppm 150DPI **整档**渲染 JPEG + pytesseract，300s 超时）：
扫描页与文字页一起跑、无逐页路由、无预算分级、页眉页脚噪声污染每一块、表格只有 markdown 一副面孔。
设计稿 §4 要求「逐页检测文字层与可用性，无文字页补 OCR」；盲区分析风险 #4 要求 OCR 逐页化后
落实页数/像素/时长预算；A5 基准已就绪 ⇒ 引擎选型可以数据驱动。

**用户已定方向**：Docling vs PaddleOCR 基准对决选型；2b-i = PDF 全家桶（引擎 + 逐页路由 +
B3 打标 + B2 表格双表征）；2b-ii（Word/Excel/PPT 适配器）另行。

## 目标

1. `qa-parse-engine` 独立 sidecar 容器：Docling 与 PaddleOCR PP-StructureV3 两候选并存（pinned）
2. Worker PARSE 段逐页路由：文字页直抽、无文字页调引擎、sidecar 不可达降级现有 pytesseract
3. B3 页眉页脚打标（纯启发式）+ B2 表格双表征（tableData + 行级化）
4. 引擎对决基准：栅格化 A5 语料 + 五维判定 + 平局规则，路由开关指向胜者
5. 统一 JSON 扩展（批 2a 形状兼容）：block_type/locator/sourceMethod/engine

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 拆分边界 | **2b-i = PDF 全家桶**（引擎对决 + 逐页路由 + B3 打标 + B2 双表征）；Word/Excel/PPT ⇒ 2b-ii |
| 部署形态 | **独立引擎容器** `qa-parse-engine`（两候选并存，backend 镜像不膨胀；生产离线部署 = 单镜像传输） |
| 对决输入 | **栅格化 A5 语料**（10-15 篇栅格化成图片型 PDF + 2-3 篇噪声挑战，golden 标签免费继承）；真实扫描件后续补测 |
| 对决判定 | **五维 + 平局规则**（hit@3 → CER → 耗时；规则事先写死）；路由开关指向胜者，败者代码保留回滚用 |
| 预算 | **单页 OCR 20s；文档总时长 600s；页数上限 400 页**（DPI 150 可配，栅格输入测 150/200 两档） |

## 架构：独立引擎容器 + 逐页路由

```
qa-parse-engine（新容器，HTTP sidecar）
  ├─ Docling（候选 A，pinned 版本 + 模型权重预构建进镜像）
  ├─ PaddleOCR PP-StructureV3（候选 B，同镜像并存）
  └─ POST /parse  {pdf_b64, engine, options{dpi, lang, tables}}
       → {blocks:[统一 JSON 形状], perPage:[{page, sourceMethod, chars, ms}], engine, ms}

backend/worker  _executePipeline PARSE 段：
  每页探测文字层（pdfplumber）→ 有文字页直接抽（现状逻辑）
  → 无文字/图片页才调 sidecar OCR → 合并统一 blocks
sidecar 不可达 ⇒ 降级现有 pdftoppm+pytesseract 整档兜底（不比现状差）
```

- 路由开关：`PARSE_ENGINE_URL`（**空 = 现状行为，默认空 ⇒ 部署即灰度**）；
  `PARSE_ENGINE_NAME`（docling|paddle，对决后指向胜者）
- 镜像：`docker/Dockerfile.parse-engine`（torch + docling + paddle 同镜像，版本钉死）；
  生产 DMZ 离线部署 = 单镜像 `docker load`
- compose：新服务 `parse-engine`，healthcheck（/health），worker 侧 `depends_on` 可选

## 预算（设计稿 §4「解析端限制页数/总像素/时长」落地）

| 预算 | 值 | 超限行为 |
|---|---|---|
| 单页 OCR | **20s** | 该页跳过，标 `sourceMethod: failed`，不拖垮整档 |
| 文档总时长 | **600s** | 已完成页照常返回，未完成页标 failed |
| 页数上限 | **400 页** | 截断 + 明确标记（不冒充完整） |
| DPI | 150（可配） | 栅格化输入对决时 150/200 两档各测 |

## 逐页路由与 sourceMethod

`perPage[].sourceMethod ∈ {text_layer, engine_ocr, failed}`：
- 文字层页（pdfplumber 抽到 ≥ 阈值字符）⇒ `text_layer` 直抽（现状逻辑，零引擎调用）
- 无文字/图片页 ⇒ `engine_ocr`（sidecar）
- 引擎超时/失败页 ⇒ `failed`（明示，不冒充）
- sidecar 整体不可达 ⇒ 整档降级 `pytesseract` 兜底（sourceMethod 全 `tesseract_fallback`）

## B3 页眉页脚打标（worker 侧，落块前，纯启发式）

- 规则：跨页重复率 >60% 且位于页首/尾 10% 区域的短文本行（<80 字符）⇒ `is_boilerplate: true`
- **不删除**，切分时排除；UI 对照抽屉可见（灰显）
- `document_block` 加列 `is_boilerplate`（迁移 0179）

## B2 表格双表征

- 引擎识别的表格块：`block_type=table` + `table_data` JSONB（行列/表头/单元格）
- 同时产出**行级化文本块**（`block_type=table_row`，每行「列名: 值」+ 表头上下文）供向量检索
- 展示/证据用 `table_data`（对照抽屉渲染表格）；A5 付款/交付条款表用例直接受益
- `document_block` 加列 `table_data` JSONB

## 统一 JSON 扩展（批 2a 形状兼容）

- `block_type` CHECK 扩 `('text','table','table_row')`
- `locator` 增 `pdfRegion`（bbox 归一化，引擎可提供时）
- 迁移 `0179`：`document_block` 加 `is_boilerplate` + `table_data`；`document_parse_run` 加 `engine` 列

## 对决机制（scripts/eval/ 扩展）

- `build_corpus.py` 加 `--rasterize`：10-15 篇合同/制度栅格化成图片型 PDF（栅格化后文字层抹除）
  + 2-3 篇噪声挑战（水印/低 DPI）⇒ golden 标签免费继承（页号/内容不变），产出 `golden-raster.json`
- `run_engine_duel.py`：两引擎 × 栅格语料 → **五维判定表**：
  hit@3 / MRR / 页命中率（A5 指标复用）+ CER 字符准确率（对文字层金标）+ 表格结构还原（单元格数/表头命中）
  + 页均耗时 / 内存
- **平局规则（事先写死）**：hit@3 高者优先；差 <2pp 看 CER；再平看耗时
- 结果入 `retrieval_eval_run`（新增 `engine` 维度）；路由开关指向胜者；败者代码保留在镜像（回滚用）

## 错误处理

| 场景 | 行为 |
|---|---|
| sidecar 不可达 | 整档降级 pytesseract 兜底（sourceMethod 标 `tesseract_fallback`） |
| 单页 OCR 超时（20s） | 该页 `failed`，其余页照常 |
| 文档超 600s | 已完成页返回，未完成页 `failed` |
| 超 400 页 | 截断 + 明确标记 |
| 引擎返回空块 | 该页 `failed`（不冒充） |
| 对决两引擎都低于现有基线 | 保留现状 pytesseract 路径，路由开关不指向任何新引擎（对决结论=都不用） |

## 测试与验收

- sidecar 契约测试（两引擎 mock）+ 真实镜像冒烟
- 逐页路由单测：混合文档（文字页直抽 + 扫描页引擎）、全扫描档、全文字档
- 预算三路径：单页超时 / 总时长 / 页数截断
- B3 启发式：构造页眉页脚 fixture（重复率边界 60%）
- B2 双表征落块断言（tableData 结构 + 行级化块数）
- 对决验收：栅格语料两引擎各一跑 → 五维判定表 → 路由开关切换 → A5 原 golden 回归不退步
- 镜像：`docker build` + 离线传输演练（docker save/load）

## 影响面与部署

- 新容器 `qa-parse-engine`（compose 新服务 + `Dockerfile.parse-engine`）
- 迁移 `0179`（两列 + 一列 + CHECK 扩展）
- Worker PARSE 段逐页路由改造（`PARSE_ENGINE_URL` 默认空 = 行为不变）
- config 新键：`PARSE_ENGINE_URL` / `PARSE_ENGINE_NAME` / 预算三项（默认如上）
- 部署顺序：引擎镜像先于开关打开；灰度 = 只传镜像不开关

## 非目标（后续批次）

Word/Excel/PPT 适配器（2b-ii）、MinerU 第三候选（两候选打平才拉入）、OFD/印章/邮件（盲区 ★ 项）、
B4 样板条款去重（批 3 后）、复核门控主链、C1 合同要素抽取（批 4 前置）、B1 chunk_profile A/B（依赖本批的引擎稳定）。

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §4（按格式路由）、§7（引擎镜像离线部署）
- 盲区分析：`docs/analysis/QA-System_文档上传解析_设计稿之外盲区分析_2026-11-28.md` §B1-B3、风险 #4
- 批 2a 统一 JSON：`docs/superpowers/specs/2026-11-30-document-parse-batch2a-design.md`
- A5 基准：`docs/superpowers/specs/2026-11-29-retrieval-eval-a5-design.md`
