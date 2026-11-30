# 批 2b-i：PDF 引擎对决 + 逐页路由 + B3/B2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `qa-parse-engine` sidecar（Docling/PaddleOCR 双候选）+ Worker 逐页路由 + 预算 + B3 打标 + B2 表格双表征 + 栅格化对决基准，路由开关指向五维判定胜者。

**Architecture:** 新 FastAPI sidecar 容器承载两引擎（HTTP `/parse`，统一 JSON 输出）；Worker PARSE 段改为逐页路由（文字层页直抽、无文字页调 sidecar、不可达降级 pytesseract）；B3/B2 在落块前处理；对决基准扩展 A5（栅格化语料 + engine 维度）。

**Tech Stack:** FastAPI + reportlab/pypdf（已有）+ Docling + PaddleOCR（新镜像内依赖，钉版本）+ SQLAlchemy async + 真实 PG。

**Spec:** `docs/superpowers/specs/2026-11-30-pdf-engine-batch2b-design.md`

## Global Constraints

- **迁移 `0179`**：`down_revision = "0178"`；`document_block` 加 `is_boilerplate`（Boolean 非 NULL default false）+ `table_data`（JSONB 可空）；`document_parse_run` 加 `engine`（String(32) 可空）；`block_type` CHECK 扩 `('text','table','table_row')`（drop 旧 CHECK + 重建）；downgrade 对称
- **预算（config 默认值，env 可覆盖）**：`PARSE_PAGE_TIMEOUT_S=20`、`PARSE_DOC_TIMEOUT_S=600`、`PARSE_MAX_PAGES=400`、`PARSE_DPI=150`
- **路由开关**：`PARSE_ENGINE_URL`（默认 **空 = 现状行为**，部署即灰度）+ `PARSE_ENGINE_NAME`（docling|paddle）
- **sidecar 不可达 ⇒ 整档降级 pytesseract**（sourceMethod 标 `tesseract_fallback`）——不比现状差是底线
- **sourceMethod 枚举**：`text_layer | engine_ocr | failed | tesseract_fallback`；空解析不冒充
- **B3**：跨页重复率 >60% 且页首/尾 10% 区域且 <80 字符 ⇒ `is_boilerplate=true`；**不删除**，切分排除
- **B2**：表格 = `block_type=table` + `table_data` JSONB + 行级化 `table_row` 块（「列名: 值」+表头上下文）
- **对决平局规则（事先写死）**：hit@3 高者优先；差 <2pp 看 CER；再平看耗时；败者代码保留镜像
- **`PARSE_ENGINE_URL` 空 ⇒ 行为与现状逐字节一致**（回归底线：A5 原 golden 不退步）
- **对决裁决可输出「都不用」**：两引擎都低于现有基线 ⇒ 开关不指向任何新引擎
- 新镜像 `docker/Dockerfile.parse-engine`：版本钉死（docling/paddleocr/torch 具体版本写入文件）；生产离线 = `docker save/load` 单镜像
- 新路由双注册 main.py + _testapp.py（若有 API）；compose 新服务 healthcheck
- 真实 PostgreSQL；`camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast；单文件 ≤800 行；禁新增 **backend** 依赖（sidecar 依赖在其自身 requirements）
- 前端不动（本批无 UI 变化）；`Harness/wiki/document-pipeline.md` 引擎节在 Task 5 后更新状态
- 基线红不算：catalog 2 匿名 403、ruff B008、alembic check 3 红

## 文件结构图

```
backend/
  app/domain/document_pipeline_models.py   # + is_boilerplate/table_data/engine 列
  alembic/versions/0179_pdf_engine_batch2b.py
  app/config.py                            # + 6 个 PARSE_* 配置键
  app/services/parse_engine_client.py      # 新：sidecar HTTP 客户端（预算/重试/降级判定）
  app/services/document_parser.py          # 逐页化重构（per-page text 探测 + 引擎调用点）
  app/workers/document_worker.py           # PARSE 段接线 + B3/B2 落块
  app/services/chunk_splitter.py           # 排除 is_boilerplate 块
docker/
  parse_engine/                            # sidecar 应用（独立 requirements.txt）
    main.py                                # FastAPI /health /parse
    engines/docling_engine.py
    engines/paddle_engine.py
    requirements.txt                       # docling==x.y paddleocr==x.y 钉版本
  Dockerfile.parse-engine
  docker-compose.yml                       # + parse-engine 服务
scripts/eval/  (backend/scripts/eval/)
  build_corpus.py                          # + --rasterize
  golden-raster.json                       # 对决基准（提交入仓）
  run_engine_duel.py                       # 对决脚本（五维判定 + 平局规则）
Harness/wiki/document-pipeline.md         # Task 5 后更新引擎节状态
```

---

### Task 1: 迁移 0179 + 模型列扩展

**Files:**
- Modify: `backend/app/domain/document_pipeline_models.py`（DocumentBlock +2 列；DocumentParseRun +1 列）
- Create: `backend/alembic/versions/0179_pdf_engine_batch2b.py`
- Test: `backend/app/tests/unit/test_document_pipeline_models.py`（追加）、`backend/app/tests/integration/test_pdf_engine_migration.py`（新建）

**Interfaces:**
- Produces: ORM `DocumentBlock.is_boilerplate: bool`（default False）、`DocumentBlock.table_data: dict | None`、`DocumentParseRun.engine: str | None`；`block_type` CHECK 含 `table`/`table_row`。后续任务全部经 ORM 列消费。

- [ ] **Step 1: 写失败测试**（追加）

```python
def test_document_block_engine_columns_exist() -> None:
    cols = {c.name for c in DocumentBlock.__table__.columns}
    assert {"is_boilerplate", "table_data"} <= cols


def test_document_parse_run_engine_column() -> None:
    assert "engine" in {c.name for c in DocumentParseRun.__table__.columns}


def test_block_type_check_includes_table_types() -> None:
    checks = [c.sqltext for c in DocumentBlock.__table__.constraints
              if isinstance(c, CheckConstraint)]
    assert any("table_row" in str(sql) for sql in checks)
```

集成 `test_pdf_engine_migration.py`：照 `test_document_parse_migration.py` 模式（downgrade 0178 → upgrade head + 列存在 + CHECK 负例插入 `block_type='table'` 在 0178 会失败/0179 成功断言——round-trip 时注意 downgrade 后 CHECK 回旧值）。

- [ ] **Step 2: RED** → **Step 3: 实现**（列定义照 0177 惯例；`is_boilerplate` server_default false；CHECK 用 drop_constraint+create_constraint 同名重建）

- [ ] **Step 4: round-trip + `alembic check` 无新 drift** → **Step 5: Commit**

```bash
git add backend/app/domain/document_pipeline_models.py backend/alembic/versions/0179_pdf_engine_batch2b.py \
  backend/app/tests/unit/test_document_pipeline_models.py backend/app/tests/integration/test_pdf_engine_migration.py
git commit -m "feat(eval): 迁移 0179 —— 块表 is_boilerplate/table_data + run.engine + block_type 扩展"
```

---

### Task 2: `qa-parse-engine` sidecar 容器

**Files:**
- Create: `docker/parse_engine/main.py`、`docker/parse_engine/engines/__init__.py`、`docker/parse_engine/engines/docling_engine.py`、`docker/parse_engine/engines/paddle_engine.py`、`docker/parse_engine/requirements.txt`
- Create: `docker/Dockerfile.parse-engine`
- Modify: `docker/docker-compose.yml`（+ `parse-engine` 服务）、`backend/app/config.py`（+ 6 个 PARSE_* 键）
- Test: `docker/parse_engine/test_parse_engine.py`（sidecar 自测：两引擎 mock + 契约）、`backend/app/tests/unit/test_parse_engine_config.py`（config 键默认值）

**Interfaces:**
- Produces:
  - HTTP `GET /health` → `{"status":"ok","engines":["docling","paddle"]}`
  - HTTP `POST /parse` body `{pdf_b64, engine: "docling"|"paddle", options:{dpi?:150, lang?:string}}` →
    `{"blocks":[{blockId?, type:"text"|"table"|"table_row", text, page, sectionPath?, tableData?, bbox?}],
      perPage:[{page, sourceMethod:"engine_ocr"|"failed", chars, ms}], engine, ms, warnings:[...]}`
  - 每页 20s 超时 ⇒ 该页 `failed`；总 600s；400 页截断（warning）
  - config 键：`PARSE_ENGINE_URL=""`、`PARSE_ENGINE_NAME="docling"`、`PARSE_PAGE_TIMEOUT_S=20`、`PARSE_DOC_TIMEOUT_S=600`、`PARSE_MAX_PAGES=400`、`PARSE_DPI=150`

- [ ] **Step 1: sidecar 契约测试先写**（`docker/parse_engine/test_parse_engine.py`：pytest + httpx TestClient；两引擎模块 monkeypatch 成假引擎返回固定 blocks；断言：契约字段/每页超时标 failed/400 页截断 warning/engine 参数校验 400）
- [ ] **Step 2: RED** → **Step 3: 实现 main.py + 两引擎适配器**（docling：`DocumentConverter.convert` → export 遍历页/表格；paddle：PPStructureV3 推理 → 结构映射；两者都把输出归一到统一 JSON 形状；**真实调用不在单测里跑**——mock + 真实镜像冒烟验收）
- [ ] **Step 4: Dockerfile.parse-engine**（base `python:3.12-slim`；`pip install -r requirements.txt` 版本钉死；模型权重构建期预下载（docling 默认模型 / paddle 模型）— 构建耗时长属预期；`EXPOSE 8100`；CMD uvicorn）
- [ ] **Step 5: compose 服务 + config 键**（parse-engine：`healthcheck curl /health`、无外部依赖 depends_on；backend 侧 config 键加默认值测试）
- [ ] **Step 6: 本地构建镜像 + 冒烟**：`docker build -f docker/Dockerfile.parse-engine -t qa-parse-engine:latest docker/` → `docker compose up parse-engine` → curl /health → 用 1 篇 A5 语料真调 /parse（两引擎各一次）确认输出形状。**构建耗时（模型下载）属预期，放后台。**
- [ ] **Step 7: Commit**（sidecar 应用 + Dockerfile + compose + config 分两个 commit：`feat(parse-engine): sidecar 应用与镜像` / `feat(eval): PARSE_* 配置键`）

---

### Task 3: Worker 逐页路由（PARSE 段改造）

**Files:**
- Modify: `backend/app/services/document_parser.py`（抽 `extractTextLayerPerPage(pdf_bytes) -> dict[page→TextBlock]`——现 Step1/2 逻辑逐页化）、`backend/app/services/parse_engine_client.py`（新建 HTTP 客户端：调 sidecar /parse，预算参数注入，`EngineUnavailableError`）
- Modify: `backend/app/workers/document_worker.py`（`_executePipeline` PARSE 段接逐页路由）
- Test: `backend/app/tests/integration/test_page_routing.py`（新建）、`backend/app/tests/unit/test_parse_engine_client.py`

**Interfaces:**
- Consumes: Task 1 列；Task 2 config 键与契约
- Produces:
  - `parsePdfRouted(content: bytes, mime: str, filename: str) -> RoutedParseResult`（frozen：`blocks: list[TextBlock|dict]`, `perPage: list[dict]`, `engineUsed: str | None`, `fallbackUsed: bool`）
  - 行为：`PARSE_ENGINE_URL` 空 ⇒ 现状三段式路径逐字节等价（**回归底线**）；非空 ⇒ 逐页路由

- [ ] **Step 1: 写失败测试**（integration，真实 PG 可不需要——本任务主要是 parser 层单测 + worker 接线冒烟）：
  - 纯文字层 PDF + URL 空 ⇒ 输出与现状 `parse_document` 一致（对比 fixture）
  - 混合文档（page1 文字层 + page2 图片页）+ URL 指向 mock sidecar ⇒ page1 `text_layer`、page2 `engine_ocr`
  - sidecar 连接拒绝 ⇒ 降级 pytesseract 路径（monkeypatch `_parsePdfWithOcr` 计数）
  - 单页超时（mock sidecar 慢）⇒ 该页 failed 其余照常
- [ ] **Step 2: RED** → **Step 3: 实现**：
  - `document_parser.py` 把现 Step1/2 重构成 per-page（pymupdf/pdfplumber 按 `page.load()` 迭代），保留三段式整体入口为 `parse_document`（行为不变）；新增 `extractTextLayerPerPage`
  - `parse_engine_client.py`：httpx client，`timeout=PAGE_TIMEOUT`，`doc_pdf_b64` 上限校验；`EngineUnavailableError(ConnectionError/HTTPError)`；`parsePages(pdf, pagesNeedingOcr, engine, dpi)` 
  - worker：`PARSE_ENGINE_URL` 非空时走 `parsePdfRouted`，`run.engine = PARSE_ENGINE_NAME or fallback`；空时走 `parse_document` 且 `run.engine=None`
- [ ] **Step 4: GREEN + A5 回归防线**：`uv run pytest app/tests/integration/test_document_parse_api.py app/tests/integration/test_document_worker.py` 全绿 + **真实 A5 语料 1 篇对比现状输出**（`PARSE_ENGINE_URL=` 空 vs 现状 main 输出一致）
- [ ] **Step 5: Commit** `feat(eval): Worker 逐页路由 —— 文字层直抽 + sidecar OCR + pytesseract 降级`

---

### Task 4: B3 打标 + B2 表格双表征（落块改造）

**Files:**
- Modify: `backend/app/workers/document_worker.py`（`_persistParseRun`：块行写 `is_boilerplate`/`table_data`；新增 `_markBoilerplate(blocks, perPage)` 与 `_expandTableRows(tableBlocks)`）、`backend/app/services/chunk_splitter.py`（排除 `is_boilerplate`；`table_row` 块直接过）
- Test: `backend/app/tests/unit/test_boilerplate.py`、`backend/app/tests/unit/test_table_dual_representation.py`

**Interfaces:**
- Consumes: Task 1 列、Task 3 的 RoutedParseResult（blocks 含 type/table_data/bbox）
- Produces: 落块时 `is_boilerplate`/`table_data` 正确持久化；切分不含 boilerplate 文本；table_row 块进向量

- [ ] **Step 1: 写失败测试**：
  - `_markBoilerplate`：构造 5 页 fixture（每页首行相同 60 字符「XX公司机密 第N页」）⇒ 标 true；重复率 50% 的边界 ⇒ false；页中间的重复文本 ⇒ false
  - `_expandTableRows`：3×4 表格（表头+3 行）⇒ 3 个 `table_row` 块（每块「列名: 值」+ 表头前缀）+ 1 个 `table` 块（tableData）
  - `split_by_paragraphs` 跳过 `is_boilerplate=True` 的块
- [ ] **Step 2: RED** → **Step 3: 实现**（B3 纯启发式：按页分组 → 页首/尾 10% 区域文本行 → 跨页出现率 >60% → 标记；B2：引擎 table 块 → tableData 保留 + 展开行级块，`locator.page` 继承）
- [ ] **Step 4: GREEN + 回归**（parse/worker/versions 全绿；A5 原语料重跑 `--run` 对比基线——B3 排除不应使 hit@3 下降，语料无页眉页脚噪声时块数不变）
- [ ] **Step 5: Commit** `feat(eval): B3 页眉页脚打标 + B2 表格双表征`

---

### Task 5: 对决基准（栅格化 + run_engine_duel）+ 文档收尾

**Files:**
- Modify: `backend/scripts/eval/build_corpus.py`（+ `--rasterize`：选 10-15 篇合同/制度 → pdftoppm 150/200DPI 栅格化 → 重建无文字层 PDF；+2-3 篇噪声挑战：水印文字叠加/低 DPI 72）
- Create: `backend/scripts/eval/golden-raster.json`（栅格语料用例，继承 A5 golden 的页标签）、`backend/scripts/eval/run_engine_duel.py`
- Modify: `backend/alembic/versions/0179...`（无——engine 列已在 Task 1）；`run_eval.py`（+ `--engine` 参数写 run.engine）
- Modify: `Harness/wiki/document-pipeline.md`（引擎节状态 → 实施中/对决结果回填）
- Test: `backend/app/tests/unit/test_engine_duel.py`（判定函数纯单测）

**Interfaces:**
- Consumes: Task 2 sidecar（两引擎真实运行）、Task 3 路由、A5 指标
- Produces:
  - `run_engine_duel.py --engine docling|paddle --corpus golden-raster.json`：跑评测 → 结果 JSON（含 CER/表格还原/耗时）
  - `verdict(metricsA, metricsB) -> {winner, reason}`（平局规则实现：<2pp 看 CER → 耗时）
- [ ] **Step 1: 栅格化实现 + golden-raster 生成**（锚点机制复用：栅格化后文字层消失，锚点用 OCR 金标——先跑现状 pytesseract 对栅格语料抽文本，确认页标签可继承；写 report 说明继承验证）
- [ ] **Step 2: 判定纯函数测试**（五维表 + 平局规则边界：0.02 差刚好打平进 CER、CER 平进耗时、hit@3 差 0.03 直接定胜）
- [ ] **Step 3: duel 脚本**（调 sidecar 两引擎 → 指标 → verdict 表 + `retrieval_eval_run` 写行 engine=候选名）
- [ ] **Step 4: 真实对决**（sidecar 起两引擎，栅格语料各跑一遍；**输出五维判定表写进 report 与 wiki**；路由开关 `PARSE_ENGINE_NAME` 指向胜者）
- [ ] **Step 5: A5 回归**：`--run`（原 golden）确认不低于基线门槛（hit@3 ≥0.933）
- [ ] **Step 6: Commit + wiki 更新** `feat(eval): 引擎对决基准 —— 栅格化语料 + 五维判定 + 平局规则`

---

## 验证清单

- [ ] 迁移双向 0178↔0179 + `alembic check` 无新 drift
- [ ] sidecar 镜像构建成功（模型权重预下载）+ /health + 两引擎真实 /parse 冒烟
- [ ] `PARSE_ENGINE_URL=`（空）时 A5 原 golden `--run` 与基线一致（**逐字节回归底线**）
- [ ] `PARSE_ENGINE_URL` 指向 sidecar + 混合文档路由正确（perPage.sourceMethod 分布合理）
- [ ] 预算三路径测试绿（20s/600s/400 页）
- [ ] B3/B2 落块断言绿；A5 重跑无退步
- [ ] 对决判定表产出 + 路由开关指向胜者（或「都不用」结论成立）
- [ ] 前端全量不受影响（本批无前端改动）；后端全量相关套件绿
- [ ] `Harness/wiki/document-pipeline.md` 引擎节更新为对决结果

## 明确不做（后续批次）

Word/Excel/PPT（2b-ii）、MinerU 第三候选、OFD/印章/邮件、B4 样板去重、C1 要素抽取、复核门控、Milvus v2（批 3）、前端对照抽屉的表格渲染优化（tableData 已入库，渲染是 2b-ii 顺带）。

## 关键陷阱（写给实现者）

1. **`PARSE_ENGINE_URL` 空 = 逐字节现状**：重构 `document_parser` 为 per-page 时，Step1/2 的输出必须与旧三段式对齐（同页序同文本），否则 A5 回归会"合法地"退步——用现状输出 fixture 对拍。
2. **栅格化语料的 golden 继承依赖 OCR 金标**：先跑现状 pytesseract 确认栅格页可读再写 golden-raster；若 OCR 读不出锚点，栅格 DPI/质量要先调。
3. **sidecar 每页 20s 超时由 sidecar 强制**（asyncio.wait_for），worker 端 600s 是整档护栏——两层预算不要混在一个地方实现。
4. **对决需要两引擎同时可用**：镜像里两套并存（含 torch），构建一次耗时 20-40 分钟属预期——放后台跑，不要在 CI 里构建此镜像。
5. **降级路径必须真的走过一遍测试**：monkeypatch sidecar 连接拒绝 ⇒ pytesseract 被调用（计数断言），这是"不比现状差"底线的唯一证据。
6. **`table_row` 块的 locator 继承表格页号**；`table_data` 的行列结构与引擎输出对齐（docling/paddle 结构不同 ⇒ 适配器层归一）。
7. **engine 列写值规则**：走路由 ⇒ `PARSE_ENGINE_NAME`；降级 ⇒ `tesseract_fallback`；现状路径 ⇒ NULL。
8. **compose 的 parse-engine 不加 `depends_on` 强依赖**（sidecar 挂了 worker 降级而不是起不来）。
