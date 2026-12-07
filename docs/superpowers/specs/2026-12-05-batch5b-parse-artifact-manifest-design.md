# 批 5b：解析产物清单 / coverage（交付 2 §5 缺项）—— 设计

> 2026-12-05。V0.1 设计稿 §5 PostgreSQL 行要求 `document_parse_run` 含
> `artifact_key, artifact_hash, coverage`（「解析版本及产物清单」），MinIO 行要求
> 「派生产物放 `documents/{catalogId}/{versionId}/{parseRunId}/`，按运行保存结构化 JSON、
> 预览、截图」「原件和解析产物分别校验哈希，成功的产物清单作为该次解析的读取依据」；
> §4 要求「解析记录同时保留解析器输出和标准化输出」，并给出
> `schemaVersion / documentVersionId / parseRunId / parser / blocks[...]` 的统一 JSON 示例。
>
> 本批只做「清单 + coverage + 标准化 JSON 落盘」，**不改检索/切分/发布链的读取口径**。
> 与批 5a（`contract_clause_candidate.contract_no`、Neo4j `Fact`/`EVIDENCED_BY`）**无文件依赖**：
> 不读不写 5a 的候选列、事实节点与证据边；迁移号排在 5a 落地后的下一个可用号（不在本文写死）。

## 目标

1. **每次 READY 解析运行都有可定位、可校验的产物清单**：MinIO 中固定目录、
   `manifest.json`（清单）+ `parse.json`（标准化输出），运行行记录
   `artifact_key`（清单对象键）与 `artifact_hash`（清单字节 SHA-256）。
2. **产物与原件分别校验**：清单内登记原件对象键 + 原件 SHA-256、标准化 JSON 的
   SHA-256 与体积；读取时先验清单哈希、再验条目哈希，任一不符即拒读。
3. **coverage 可量化「解析到多少」**：按 `per_page_summary` / 块行计算逐页来源分布、
   页覆盖率、块类型计数、空文本/样板/表格计数；`quality_status=READY` 只表示落块成功，
   不再被误读为「所有页都解析到了」。
4. **明确权威关系**：PG `document_block` 仍是**生效内容与检索/重建的唯一权威**；
   MinIO 产物是**解析时点的不可变快照**（审计、导出、灾备、校验），不参与在线检索。
5. **复核、删除、降级语义一次说清**：复核不重写解析快照（快照由不可变 `original_text`
   生成，哈希稳定）；删除文档时派生产物按派生数据回收；引擎降级仍产出产物并在 coverage 标注。

## 现状（实测定位）

| 位置 | 现状 |
|---|---|
| `backend/app/domain/document_pipeline_models.py:222-271` | `DocumentParseRun` 仅 `id/version_id/run_no/parser_name/parser_config_hash/schema_version/block_count/page_count/quality_status/supersedes_id/error_code/error_message/engine/per_page_summary`，**无 `artifact_key/artifact_hash/coverage`** |
| `backend/app/services/document_parse_persistence.py:34-193` | 落盘 = run 行 + 分批 `document_block`；先提交 PENDING，落块后置 READY；失败只把「重查仍为 PENDING」的 run 降级 FAILED（`:163-193`） |
| `backend/app/workers/document_worker.py:552-591` | Worker 解析后调 `persistParseRun`；`page_count` 取块内最大页码（`:573-575`），不是物理页数 |
| `backend/app/services/document_sync_index_service.py:183-214, 351-353` | 同步路径（`POST /upload` / 手动向量化）走同一 `persistParseRun`，当前不传 `catalogId`/来源信息 |
| `backend/app/services/document_parser_routing.py:52-70` | `RoutedParseResult.perPage` 产出逐页证据 `{page, sourceMethod, chars, ms}`；`sourceMethod` 四态 + 图片页 `engine_ocr/chars=0`（`:359-370`）+ `failed`（`:372-379`）+ 整档降级 `tesseract_fallback`（`:398-450`） |
| `backend/app/services/document_parse_persistence.py:94` | `per_page_summary = perPage or None`；非 PDF / 现状路径为空 ⇒ SQL NULL |
| `backend/app/infrastructure/object_storage.py:62-67, 105-132, 214-233` | 原件按内容寻址 `sources/<hash[:2]>/<hash>/<name>`；只有单对象 put/get/delete，**无按前缀列举/删除** |
| `backend/app/services/document_preview_cache.py:20-26` | 预览缓存为 `previews/<converterVersion>/<hash[:2]>/<hash>.pdf`（按内容寻址，与运行无关） |
| `backend/app/services/graphic_persistence.py:55` / `backend/app/services/image_evidence_service.py:183-184` | 媒体对象前缀 `media/...`；与建议的 `documents/...` 不冲突 |
| `backend/app/api/v1/document_versions.py:578-632, 215-229` | 块分页读 **PG 块行**；run 序列化（`_runToDict`）不暴露产物/coverage |
| `backend/app/api/v1/document_versions.py:664-763` | 复核 CAS 改 `text` + `revision` + `review_status`，`original_text` 不可变（`:736-740`） |
| `backend/app/services/document_reindex_service.py:95-100, 165-204` | INDEX_ONLY 重建读**最新 READY run 的 PG 块行**，不读 MinIO |
| `backend/app/services/document_service.py:421-635` | 删除文档：先清向量/图，再按删除序清块/run/版本；**MinIO 源对象不动**（`:625-628`） |
| `backend/app/tests/unit/test_document_pipeline_models.py:173-180` | 用**精确集合**钉住 `DocumentParseRun` 列名；加列后必须同步更新 |

## 缺口分析（逐条对照 §4/§5）

| 要求 | 现状 | 缺了会怎样 |
|---|---|---|
| `artifact_key` / `artifact_hash` | 无 | 无法定位/证明某次解析到底产出了什么；复核后无法区分「解析快照」与「当前生效文本」；跨系统交付只能重跑解析；对象存储里的字节无法被运行行引用与校验 |
| `coverage` | 无 | `quality_status=READY` 与「全部页解析成功」被混为一谈：扫描页 OCR 失败（`sourceMethod=failed`）、整档降级 tesseract、页码截断都不可见；无法按覆盖率做验收/告警/复核优先级 |
| MinIO 派生产物目录与结构化 JSON | 只有 PG `document_block` 行，无任何 MinIO 结构化 JSON | 解析结果不可导出、不可离线审计；PG 行是唯一副本，跨系统/归档缺少自包含证据；V0.1 §4「同时保留解析器输出和标准化输出」无法兑现 |
| 产物清单与「读取依据」 | 无清单；哪些对象属于哪次 run 只存在于路径约定里 | 预览/截图/JSON 无法被运行行一次性枚举与校验；无法判断「这次 run 的产物是否完整」；对象缺失不可发现 |
| 与 `document_block` 的权威关系 | 未定义 | 若把 JSON 当在线权威，会出现双写/双读分裂：复核 CAS 在 PG、检索在 PG，而 JSON 滞后；若把 PG 当权威又不说明，产物会被误当作最新文本 |
| 复核修订后的更新与哈希 | 未定义 | 若每次复核重写 JSON，会产生对象存储/PG 双写与并发覆盖；若不说明，审计者会把解析快照误当生效文本，或认为哈希失效 |
| 删除/降级语义 | 删除只清 PG 与向量/图；MinIO 只声明源对象不动 | 派生的合同全文 JSON 是敏感数据，文档硬删后若继续留存即违反删除预期；删除失败又可能留下半删除态；FAILED run/半提交的孤儿对象无回收口径 |
| 原件哈希与产物哈希分别校验 | `document_version.sha256` 存在（`document_pipeline_models.py:194`），但解析侧不回验；产物无哈希 | 源对象被替换/版本行与内容脱钩时，解析产物仍会以「成功」落盘，证据链指向错误原件；产物被篡改/截断无法发现 |

## 设计决策

### D1 字段定义

在 `document_parse_run` 增加三列（均**可空**，零回填；旧 run 自然为 NULL）：

| 列 | 类型 | 可空 | 约束/语义 |
|---|---|---|---|
| `artifact_key` | `VARCHAR(512)` | 是 | **清单对象键的精确值**：`documents/{catalogId}/{versionId}/{parseRunId}/manifest.json`。NULL = 旧 run 或本批之前/产物写入失败 |
| `artifact_hash` | `VARCHAR(64)` | 是 | `manifest.json` **存储字节**的 SHA-256（小写十六进制）；与 `artifact_key` 必须同生同灭 |
| `coverage` | `JSONB` | 是 | 解析覆盖统计（见 D3）；必须 `JSONB(none_as_null=True)`（可空 JSONB 仓库规则，见 `document_pipeline_models.py:266-271` 注释），NULL = 旧 run / 无可用证据 |

CHECK（ORM 与迁移逐字一致，避免本仓已知的 schema drift）：

- `ck_document_parse_run_artifact_pair`：`(artifact_key IS NULL) = (artifact_hash IS NULL)`。
  理由：只有 key 没有 hash 无法校验，只有 hash 没有 key 无法定位；半记录是坏状态，
  必须在 DB 层直接拒绝，而不是靠服务层自觉。
- `ck_document_parse_run_artifact_hash`：
  `artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'`。
  理由：SHA-256 固定形态；避免把截断/大写/非十六进制哈希写进审计列。
- `ck_document_parse_run_coverage`：
  `coverage IS NULL OR jsonb_typeof(coverage) = 'object'`。
  理由：coverage 是对象；数组/标量是调用方 bug，DB 层 fail-fast。JSONB 内部键形状由服务层
  `buildCoverage` 保证，不做脆弱的逐键 CHECK。

**不建索引**：现有读取都按主键或 `version_id`（`document_versions.py:650-656`），
`artifact_key` 从不作为查询条件；它是指针而非检索键。加索引只增加写放大，没有收益。

**测试同步**：`test_document_pipeline_models.py:173-180` 的精确列集合必须加入三列，
并新增可空性/CHECK/none_as_null 断言；这是本批的硬验收项（该测试就是为「拼写错误在
ORM 元数据阶段暴露」而设的）。

### D2 产物目录、清单与标准化 JSON

目录与对象命名（数值 ID 取 DB 主键，不复用业务编号，避免歧义）：

```
documents/{catalogId}/{versionId}/{parseRunId}/
  manifest.json      # 清单：artifact_key 指向它；artifact_hash = sha256(文件字节)
  parse.json         # 标准化输出（解析时点快照，不可变）
  previews/...       # 预留：本批不生成（见「取舍与不做项」）
  screenshots/...    # 预留：本批不生成
```

`documents/` 是本批新增前缀，与 `sources/`、`previews/`、`media/` 均不冲突
（`object_storage.py:62-67`、`document_preview_cache.py:20-26`、`graphic_persistence.py:55`）。
`catalogId` 由调用方传入（Worker 的 `_executePipeline` 已有 `catalogId`，同步链的
`runSyncChainForCatalog` 有 `catalog`）；`parseRunId` 在 PENDING run 提交后已获得
（`document_parse_persistence.py:98-102`），因此路径在写对象前是确定的。

**`manifest.json` schema（camelCase，与 §4 示例一致）**：

```json
{
  "artifactFormat": "qa-parse-artifact/v1",
  "schemaVersion": 1,
  "catalogId": 318,
  "documentVersionId": 42,
  "parseRunId": 912,
  "runNo": 1,
  "generatedAt": "2026-12-05T10:00:00+00:00",
  "parser": {
    "name": "text-blocks",
    "configHash": "<parser_config_hash>",
    "engine": "docling",
    "version": null,
    "profile": null
  },
  "source": {
    "key": "s3://qa-knowledge-sources/sources/ab/.../合同.pdf",
    "sha256": "<document_version.sha256 或 null>",
    "verified": true
  },
  "counts": {"blocks": 34, "pages": 6},
  "coverage": { "...": "与 D3 的 coverage 列逐字相同" },
  "artifacts": [
    {
      "role": "standardized",
      "path": "parse.json",
      "mediaType": "application/json",
      "sha256": "<parse.json 字节 SHA-256>",
      "sizeBytes": 123456,
      "blockCount": 34
    }
  ]
}
```

- `artifact_hash` = `sha256(manifest.json 存储字节)`；清单内每个条目再带自己的 `sha256`
  ⇒ **单列哈希通过清单传递性地承诺全部条目**。这是只用规范给出的一个 `artifact_hash`
  就覆盖多文件的最简做法。
- `parser.name` 取 `run.parser_name`（当前恒为 `text-blocks`，见
  `document_parse_persistence.py:85`），`configHash` 取 `run.parser_config_hash`，
  `engine` 取 `run.engine`。`version`/`profile` 目前**没有持久化来源**，写 `null`，
  不臆造（§4 示例中的 `"version":"pinned-release"`、`"profile":"contract"` 在现状代码里
  不可得；等有来源再加）。
- `source.verified`：`true` = 已回读 MinIO 字节并与 `document_version.sha256` 比对一致；
  `null` = 没有期望哈希（同步路径伪键/无 sha）或本路径不重读字节。**不会写 `false`**：
  不一致会在落产物前直接失败（见 D4）。

**`parse.json` schema**（标准化输出；字段来自 PG 块行与 run，不新增解析能力）：

```json
{
  "artifactFormat": "qa-parse-standardized/v1",
  "schemaVersion": 1,
  "catalogId": 318,
  "documentVersionId": 42,
  "parseRunId": 912,
  "parser": {"name": "text-blocks", "configHash": "...", "engine": "docling"},
  "pages": [
    {"page": 6, "sourceMethod": "engine_ocr", "chars": 120, "ms": 830}
  ],
  "blocks": [
    {
      "blockId": "b_1_0004",
      "order": 4,
      "type": "text",
      "sectionPath": ["交付要求", "逾期处理"],
      "clauseNumber": null,
      "text": "逾期交货按本条约定处理。",
      "originalText": "逾期交货按本条约定处理。",
      "sourceMethod": "engine_ocr",
      "locator": {
        "page": 6,
        "paragraphNo": 4,
        "sectionName": "逾期处理",
        "pdfRegion": [0.12, 0.37, 0.86, 0.45],
        "type": "pdf_region",
        "bbox": [0.12, 0.37, 0.86, 0.45]
      },
      "tableData": null,
      "isBoilerplate": false
    }
  ]
}
```

映射规则（逐条给出理由，避免第二套真相）：

- **`text` 与 `originalText` 都写 `DocumentBlock.original_text`**。`parse.json` 是解析时点
  快照；`original_text` 自批 2a 起明确不可变（`document_pipeline_models.py:277-279, 309`，
  复核只改 `text`，见 `document_versions.py:736-738`）。因此快照在复核后仍可从 PG
  确定性重建，哈希稳定。生效文本只在 PG `text`，不写入快照——否则「快照」就不再是快照。
- **`order` = `block_no`**（1-based，与 `uq_document_block_no` 一致，
  `document_pipeline_models.py:284`）；`blockId` 取 `block_id`（`b_{runNo}_{blockNo:04d}`，
  落库规则见 `document_parse_persistence.py:133`）。
- **`type` = `block_type`**（`text/table/table_row/image`）；`tableData` 取
  `table_data`（`none_as_null=True`，非表格为 null）；`isBoilerplate` 取 `is_boilerplate`。
- **`sectionPath` / `locator` 原样取 PG 列**（`document_pipeline_models.py:310-311`），
  只做**加法归一**：`locator.type` 在缺失时按形态推导（有 `pdfRegion` ⇒ `pdf_region`；
  有 `sheet` ⇒ `xlsx_cell`；否则 `text`），`locator.bbox` 在缺失时由 `pdfRegion` 复制。
  已有同名键不覆盖。理由：§4 示例要 `locator.type/bbox`，但删除原始键会丢失
  `paragraphNo/sectionName/sheet/cellRange` 等定位信息；加法归一既满足示例又不丢数据。
- **`sourceMethod`**：优先用 `per_page_summary` 中**同页**的 `sourceMethod`；`block_type=image`
  固定 `image_ocr`（图片块由图片管线产生，见 `image_evidence_service.py`）；`table_row`
  继承同页方法，缺省 `derived`；其余无证据时 `unknown`。**不伪造**逐块置信度或方法。
- **`clauseNumber`**：除非 `locator` 里已有 `clauseNumber`，否则 `null`。本批不新增条款抽取；
  条款语义属于 5a 的候选层（`contract_clause_candidate`），不在块 JSON 里造字段。

**确定性序列化（哈希可复现）**：

- `json.dumps(..., ensure_ascii=False, sort_keys=True, separators=(",", ":"))`
  后按 UTF-8 编码；`parse.json` 与 `manifest.json` 都走同一函数。
- `generatedAt` 用 `run.created_time`（DB 时间，稳定），**不用墙钟**；coverage 的
  `computedAt` 同值。⇒ 同一 run 的块行/`per_page_summary` 不变时，重建产物得到**逐字节
  相同**的 JSON 与相同 `artifact_hash`，便于对账与修复。
- 注意异步会话的过期属性：`run.created_time` 在 PENDING 提交后可能过期，须在
  `flush()` 之后、`commit()` 之前取到局部变量（`document_parse_persistence.py:97-102`
  已在提交前保存 `runId/runNo`，同法保存 `createdTime`），避免在异步会话里隐式懒加载。

**体积上限**：`parse.json` 含全文，但有硬守卫 `MAX_ARTIFACT_BYTES = 64 MiB`（与「实施切分」表一致）。
超过上限时**不写、不截断**：截断会让产物谎称完整；此时 run 仍 READY，产物列为 NULL，
日志 ERROR（`artifact skipped: too_large`），coverage 照常落库。上传 50 MB 边界与
`PARSE_MAX_PAGES`（`document_parser_routing.py:226-234`）是间接上限，64 MiB 是兜底护栏。

### D3 coverage 结构与计算口径

`coverage` 是**解析时点**统计，只算一次、复核不重算（复核改变的是生效文本，不是
「解析覆盖了多少」）。形态固定为：

```json
{
  "source": "per_page_summary",
  "pageCount": 6,
  "blocksMaxPage": 6,
  "pagesDelivered": 6,
  "pagesWithText": 5,
  "pagesTextLayer": 4,
  "pagesEngineOcr": 2,
  "pagesFallback": 0,
  "pagesFailed": 0,
  "imageOnlyPages": 1,
  "pageCoverage": 1.0,
  "pageLimitTruncated": false,
  "blockCount": 34,
  "blockTypeCounts": {"text": 30, "table": 2, "table_row": 1, "image": 1},
  "emptyTextBlocks": 0,
  "boilerplateBlocks": 2,
  "tableBlocks": 2,
  "computedAt": "2026-12-05T10:00:00+00:00"
}
```

计算口径：

1. **有 `per_page_summary`（PDF 路由路径）**：
   - `source = "per_page_summary"`；`pageCount` = `totalPageCount`（见下）或
     `len(per_page_summary)`；
   - `pagesTextLayer/pagesEngineOcr/pagesFallback/pagesFailed` = 按 `sourceMethod` 计数；
     **未知 `sourceMethod` 归入 `pagesFailed`**（既不冒充已交付也不冒充成功）⇒
     四态之和恒等于逐页证据条数；
   - `imageOnlyPages` = `engine_ocr` 且 `chars=0` 的页数（图片页有内容但无文本，
     `document_parser_routing.py:359-370`）；
   - `pagesWithText` = `chars > 0` 的页数；
   - `pagesDelivered` = `text_layer + engine_ocr + tesseract_fallback`（图片页计入
     `engine_ocr`，所以算已交付）；`pageCoverage = pagesDelivered / pageCount`，
     保留 4 位小数；`pageCount=0` 时为 `null`。
2. **无 `per_page_summary`（非 PDF / 同步路径 / 旧 run）**：
   - `source = "blocks"`；`pageCount` = `totalPageCount`（**已知时优先**，见下），
     未知时回落块 `locator.page` 的最大值（没有则 `null`）；
   - `blocksMaxPage` = 块 `locator.page` 的最大值（两条分支都产出）：它只是**下界**
     （块可能来自被截断的子集），**单列成字段**以免被误当物理页数；
   - `pagesWithText` = 有非空文本块的**不同页数**；`pagesDelivered` 同值；
   - `pageCoverage` 在 `pageCount` 已知时 = `pagesWithText / pageCount`，否则 `null`。
   - 局限必须诚实：没有逐页证据时**看不到空白页**，所以这是**下界**；`pagesTextLayer`
     等来源计数一律为 `0`，不冒充。
   - **`pageLimitTruncated` 照实透传**（不因本档没有逐页证据而吞掉）：截断是**运行级**
     事实，与本档是否有逐页证据无关。
3. **降级路径的语义**：`tesseract_fallback` 是**整档**降级，`per_page_summary` 会把所有
   考虑页都标成 `tesseract_fallback`（含原本有文字层的页，见
   `document_parser_routing.py:420-438`）。因此 `pagesTextLayer` 在降级时为 0，
   `pagesFallback=pageCount`；这是「本次运行走了降级」，不是「每页都用 tesseract」。
   该口径写进 UI 文案，避免误读。
4. **页数截断**：`RoutedParseResult` 增加带默认值的 `totalPageCount: int | None` 与
   `pageLimitTruncated: bool`（在 `document_parser_routing.py` 已知 `totalPages` 与
   是否超 `maxPages`；其余构造点用默认值，不影响既有测试）。
   coverage 的 `pageCount` 优先取 `totalPageCount`，`pageLimitTruncated` 原样记录
   —— **两条 coverage 分支都如此**（逐页分支与 blocks 分支）。
   理由：现状 `run.page_count` 是「块内最大页码」（`document_worker.py:573-575`），
   截断时物理页数不可得，不能在 coverage 里继续用一个会误导的数字。
   `totalPageCount` 传物理总页数（**截断前的**页数），不是被截断后的考虑页数。
5. **块统计**：`blockCount` = 块行数；`blockTypeCounts` 按四类枚举；`emptyTextBlocks`
   （`text.strip()` 为空）；`boilerplateBlocks`（`is_boilerplate=True`）；
   `tableBlocks`（`table_data` 非空）。
6. **不改 `quality_status` 语义**：READY 仍只表示「run 行 + 块行已持久化」
   （`document_pipeline_models.py:222-227`）。`pagesFailed>0` / `pageCoverage<1`
   由 UI 与验收规则消费，不反过来改状态机。理由：状态机是持久化事实，coverage 是质量
   事实；混在一起会让既有发布/重试逻辑产生假失败。

### D4 落盘时机与失败语义

`persistParseRun` 的现有两段式事务（`document_parse_persistence.py:97-161`）扩展为：

1. 建 PENDING run 行 → flush → **局部保存 `runId/runNo/createdTime`** → commit；
2. 分批插入 `document_block` 行，同时收集与行**同源**的标准化块字典（同一个
   `locator`/`block_id`/`original_text`，避免「DB 写一套、JSON 写另一套」）；
3. 计算 coverage（纯函数，输入块字典 + `perPage` + 页数信息）；
4. 序列化 `parse.json`，计算其 SHA-256；序列化 `manifest.json`，计算
   `artifact_hash`；写对象存储（`putSourceObject`，与媒体写入同款同步调用，
   见 `graphic_persistence.py:126-140`）；
5. 成功后把 `coverage / artifact_key / artifact_hash / block_count / page_count`
   与 `quality_status=READY` 在同一次 commit 写入；
6. 若第 4 步失败（对象存储不可用/序列化异常/超上限）：**吞掉异常、记 ERROR、
   `artifact_key/artifact_hash` 保持 NULL**，第 5 步照常提交 READY。索引/检索只依赖
   块行，产物失败不得让解析失败。

**源件哈希回验**：Worker 在 `readSourceBytes` 之后、解析之前（`document_worker.py:541-547`）
用 `hashContent(content)`（`object_storage.py:36-38`）与 `version.sha256` 比对；
不一致抛 `SourceHashMismatchError(ValueError)`，job 按既有失败路径记
`DOCUMENT_PIPELINE_FAILED` + `error_message`（以 `SOURCE_HASH_MISMATCH` 开头），
**不创建 run、不写产物**。理由：产物是「对这份原件」的证明，原件不符时落产物只会制造
伪证。同步路径的版本哈希脱钩已由 `ensureSyncVersion` 拦截
（`document_sync_index_service.py:116-155`）；该路径落 manifest 时记
`source.sha256=version.sha256`、`source.verified=null`（不在持久化时重读字节）。

**失败与孤儿**：

| 情形 | 行为 |
|---|---|
| 对象存储不可用 / 写超限 / 序列化失败 | run 仍 READY，产物列 NULL，日志 ERROR；检索/重建不受影响 |
| 产物写完、最终 READY commit 失败 | 现有失败契约把「重查仍为 PENDING」的 run 降级 FAILED（`:163-193`）；本次对象成为孤儿，由对账命令按 FAILED run 前缀清理（D7） |
| 模糊提交（服务端 READY 已落地、客户端 commit 抛错） | 现守卫保留 READY（`:179-187`）；产物与列是同一次提交，二者一致 |
| 引擎降级 `tesseract_fallback` | 照常写产物；coverage 记 `pagesFallback`，manifest `parser.engine=tesseract_fallback` |
| FAILED run | 不写产物（产物只在最终 READY commit 前写） |
| 旧 run（本批前） | 三列 NULL；读取按「无产物」降级（D6），不回填 |

### D5 复核修订后的更新与哈希

**决策：复核不重写 run 产物，`artifact_hash` 不变。**

- `parse.json` 由 `original_text` 生成；`original_text` 在复核时不可变
  （`document_versions.py:736-738` 只改 `text`）。所以复核后解析快照仍然有效、
  仍然可重建、哈希仍然成立。
- 生效文本的唯一权威是 PG `document_block.text`（CAS/审计/分页都在行上，
  `document_versions.py:664-763`）。块 API 返回 `text` 与 `revision`
  （`_blockToDict`，`:232-244`），消费方据此知道当前文本与修订号。
- 若再写一份「effective.json」并更新哈希，会引入：
  1. 复核请求里的对象存储同步写（交互延迟 + 失败面）；
  2. PG 事务与对象存储无法同事务 ⇒ 双写分裂；
  3. 并发复核两个块时，后写清单可能覆盖先写结果；
  4. 运行行哈希不再代表解析快照，审计语义变模糊。
  这些成本换来的只是「一份可被误认为最新的 JSON」，不值得。
- **需要生效文本导出时**：由块 API 按 `revision` 分页读取，或由审计/导出工具在读取侧
  用 `text` 现场拼装（不落对象、不进 `artifact_hash`）。本批不新增 effective 产物列/文件。

因此「复核后产物如何更新与哈希」的答案是：**解析快照不更新、哈希稳定；生效内容在 PG 行，
随 `revision` 演进，不进入产物哈希**。清单里 `text/originalText` 的写法（D2）让这一点
在数据结构上自解释。

### D6 读取入口与权威关系

**权威关系（单一事实源）**：

| 消费方 | 读取对象 | 理由 |
|---|---|---|
| 块分页 API（`document_versions.py:578-632`）、复核 CAS（`:664-763`） | PG `document_block` | 行级分页/过滤/锁/CAS/审计都依赖关系行；JSON 无法提供并发控制 |
| INDEX_ONLY 重建（`document_reindex_service.py:95-100, 165-204`）、切分/向量化 | PG 块行 | 重建必须与复核后的 `text` 一致；且不能在 MinIO 故障时阻断重建 |
| 检索/问答/SQL 证据链 | PG + Milvus/Neo4j（本批不新增读取） | 产物不参与在线召回 |
| 审计/导出/完整性校验 | MinIO 产物（清单 + `parse.json`） | 自包含、可哈希验证、可离线交付 |
| 灾备重建（PG 块行丢失） | MinIO `parse.json` | 标准化输出含 `original_text`、定位、表格结构；这是产物的「读取依据」价值 |

**run 序列化**：`_runToDict`（`document_versions.py:215-229`）增加

```json
{
  "artifactKey": "...",
  "artifactHash": "...",
  "artifactStatus": "AVAILABLE | MISSING",
  "coverage": { ... } | null
}
```

`artifactStatus` 是派生字段（非新列）：`artifact_key` 非空 ⇒ `AVAILABLE`，否则
`MISSING`（旧 run 或写入失败），UI 不再靠猜。`GET /runs` 与 `GET /blocks` 的 `run`
字段同源，自动获得。

**产物读取端点**（新增，挂在既有 versions 路由下）：

`GET /api/v1/documents/{catalogId}/versions/{versionId}/runs/{runId}/artifact`

- 默认返回 `manifest.json`；`?name=parse.json` 返回清单中登记的条目。
- ACL 与块 API 同口径：`getCurrentUser` + `service.getDocument`（密级闸）+ 版本归属
  （`_loadVersionForCatalog`，`:247-265`）。产物内容与块行同敏感级，不额外要求 admin。
- 校验顺序：`run.artifact_key` 非空 → 读 manifest → `sha256(bytes) == run.artifact_hash`
  → 解析清单 → `name` 必须命中 `artifacts[].path`（**允许列表，拒绝 `..`/绝对路径**）
  → 读条目 → `sha256(bytes) == entry.sha256`。任一步不符返回 `409`
  （`ARTIFACT_HASH_MISMATCH`），**不返回可疑字节**。
- 对象不存在 ⇒ `404`（`ARTIFACT_NOT_FOUND`）；对象存储故障 ⇒ `503`。区分口径复用
  `document_source_service.py:173-176` 的 not-found 判定。
- `artifact_key` NULL ⇒ `404`（旧 run 无产物）。块 API 照常可用，不因产物缺失报错。

**清单作为「读取依据」的准确含义**：清单枚举并校验该 run 的全部成功产物；产物端点只在
校验通过后返回，所以返回的 JSON 可以作为该次解析的受信快照。但**在线生效内容与检索
仍以 PG 块行为准**（D5）。两者职责不重叠。

### D7 删除、降级与对账

- **删除文档**（`document_service.py:421-635`）：在删除块/run 行之前，先查出该 catalog
  全部版本下的 `artifact_key`（`versionIds` 子查询，`:529-531`），对每个非空 key 取
  `dirname` 前缀，调用新增的 `object_storage.deleteObjectsByPrefix(prefix)`
  （现有只有单对象删除，`:196-211`）。产物是**按文档私有、内容含全文的派生数据**，与
  内容寻址共享的原件不同，硬删文档后必须回收。
  - 删除顺序与既有向量/图一致：**在 DB commit 之前清影子侧**（`:440-467` 的先例），
    失败标记 `_artifactsDeleteFailed` 写进 DELETE 审计（`:468-485`）；DB 删除照常。
    理由：产物可由 PG 块行重建（D2 的确定性），先删影子侧即使 DB 删除失败也可重建；
    反之先提交 DB 再删对象，失败后就没有行可枚举，只能靠前缀扫描。
  - **原件对象不动**：`sources/` 是内容寻址、可能被其他文档引用，现有注释已钉死
    （`:625-628`）；本批不改变。
- **版本 SUPERSEDED / 历史 run**：产物随 run 保留，供历史引用与审计；本批不做自动清理
  （保留期策略另批）。没有单独删除 run 的 API；若将来新增，复用同一前缀删除函数。
- **FAILED run**：无产物；若存在「对象先写、最终 commit 失败」的孤儿，对账命令按
  FAILED run 的路径前缀删除。
- **对账/修复命令**（运维 CLI，不放 API 写面）：
  1. `rebuild`：对 `quality_status=READY AND artifact_key IS NULL` 的 run，用块行
     `original_text` + `per_page_summary` 重建 `parse.json/manifest.json` 并更新三列
     （确定性 ⇒ 重建后哈希可核对）；
  2. `verify`：逐 run 比对 `artifact_hash` 与对象字节、条目哈希与清单；
  3. `prune`：删除 FAILED run 的残留前缀。
  命令必须幂等；`rebuild` 遇到超上限/序列化失败时保持 NULL 并报告，不写半份产物。
- **降级语义**：
  - 引擎不可达 ⇒ `tesseract_fallback`：产物照写，coverage 标 `pagesFallback`；
  - 产物写失败 ⇒ 解析不降级（READY），只是审计产物缺失（`MISSING`）；
  - 源件哈希不符 ⇒ 解析失败（不降级），因为产物会伪证。

## 取舍与不做项

| 问题 | 决策 | 理由 |
|---|---|---|
| coverage 维度到哪 | 只做页级来源/覆盖率 + 块级类型/空文本/样板/表格计数 | 这些信号已有来源（`per_page_summary`、块行）；章节覆盖率、表格单元格覆盖率、OCR 置信度、条款抽取率当前**没有可靠来源**，硬造会制造假指标 |
| 是否单独产物清单表 | **不建** | 清单是每次 run 的不可变 JSON，运行时只需 2 个指针列；建表会增加迁移、FK 删除序、双写同步面，而没有任何按条目查询的需求。`artifact_key IS NOT NULL` 就足够筛「有产物的 run」 |
| JSON 是否含全文/体积上限 | **含 `originalText` 全文**；`64 MiB` 上限，超限跳过而非截断 | 产物要能作为标准化输出导出/灾备；截断会谎称完整。上传 50 MB + 页数上限是间接边界，64 MiB 是兜底 |
| 是否存原始引擎载荷 | **不存** | sidecar 原始响应含 base64 图片与重复文本，体积大且无独立消费者；标准化 JSON + `per_page_summary` + `engine` 已能审计「谁解析了什么」。`§4` 的「解析器输出」以 `originalText + sourceMethod` 形态保留 |
| 预览/截图 | **本批不生成**；目录与清单 `role` 预留 | 现状没有页级渲染生产者：PDF/图片预览直接回源（`documents.py:314-321`），Office 是服务端 HTML 现渲染（`document_preview_renderer.py`）。为 5b 造一套页截图管线会把「清单」批次扩成渲染批次，且截图不含额外审计信息。已有 `media/` 对象在清单里以 key+sha 引用即可，不复制 |
| 旧 run 无产物怎么读 | 三列 NULL；块 API 不变；产物端点 404；`artifactStatus=MISSING`；**默认不回填**，提供 opt-in `rebuild` | 回填会批量写对象、增加部署风险，而在线路径不依赖产物；需要审计时再按需重建 |
| 是否让产物参与检索/重建 | **不** | 块行是事务性、可复核、可分页的权威；对象存储不在事务里，依赖它会让 MinIO 故障阻断检索重建 |
| 复核后是否更新产物 | **不更新**（D5） | 避免双写/并发覆盖；`original_text` 快照语义清晰；生效文本走 PG 行 |
| `clauseNumber` | 只透传 locator 已有值，默认 null | 本批不新增条款抽取；条款语义属于 5a 候选层，不在块 JSON 造字段 |
| 产物加密/对象级 ACL | **不做** | 桶是内网对象存储，产物只经 API 出口（带文档 ACL）；对象级 ACL 与现有 `sources/` 口径不一致，单独立项才有意义 |
| retention | 只随文档硬删回收；历史 run/SUPERSEDED 保留 | 保留期策略牵涉合规与回滚窗口，另批处理 |
| 迁移号 | 取 5a 落地后 `alembic heads` 的下一个可用号 | 5a 占用 0195；本文不写死数字，避免并行开发撞号 |

## 实施切分（6 任务）

| 任务 | 内容 | 验收点 | 依赖 |
|---|---|---|---|
| **T1 迁移 + ORM** | `document_parse_run` 加 `artifact_key/artifact_hash/coverage` + 3 个 CHECK；ORM 双向一致；更新 `test_document_pipeline_models.py` 精确列集合 | 真实 PostgreSQL upgrade/downgrade 对称；`alembic check` 无 drift；列名/可空/CHECK/`none_as_null` 断言通过；半记录（只有 key 或只有 hash）被 DB 拒绝 | 无（迁移排在 5a head 之后） |
| **T2 产物与 coverage 纯函数** | 新增 `app/services/document_artifact_service.py`：`buildStandardizedPayload`、`buildCoverage`、`canonicalJsonBytes`、`buildManifest`、`artifactObjectKey`、`verifyManifest`、`MAX_ARTIFACT_BYTES`；`RoutedParseResult` 加 `totalPageCount/pageLimitTruncated`（带默认值） | 单测覆盖：逐页四态/图片页/降级/无 perPage/截断；块类型/空文本/样板计数；JSON 确定性（同输入两次哈希相同）；超上限走跳过；`originalText` 快照不随 `text` 变 | T1（类型） |
| **T3 落盘接线** | `persistParseRun` 增加 `catalogId/sourceKey/sourceSha256/totalPageCount/pageLimitTruncated` 参数；块行与 JSON 同源生成；READY 前写产物、同提交写三列；写失败降级；Worker 源哈希回验；同步链传 `catalog.id` 与版本元信息 | Worker 全量解析后产物存在且三列非空；同步上传同样产出；对象存储故障 ⇒ READY + 产物 NULL + ERROR 日志；源哈希不符 ⇒ job 失败且无 run/产物；既有块行测试零改动通过 | T2 |
| **T4 读取面** | `_runToDict` 增加 `artifactKey/artifactHash/artifactStatus/coverage`；新增产物读取端点（manifest/清单内条目、哈希校验、允许列表、404/409/503）；ACL/归属复用既有逻辑 | `GET /runs` 返回三列；默认取 manifest；篡改对象字节 ⇒ 409 且不返回内容；`?name=../x` ⇒ 400/404；跨 catalog 版本 ⇒ 404；旧 run ⇒ 404 + `MISSING` | T3 |
| **T5 复核/删除/对账** | 复核不重写产物（回归测试钉住 `artifact_hash/coverage` 不变）；`object_storage.deleteObjectsByPrefix`；删除文档按前缀回收 + `_artifactsDeleteFailed` 审计；CLI `rebuild/verify/prune` | CORRECT 后产物哈希与 coverage 不变、`original_text` 不变；删除文档后前缀对象不存在，失败时审计标记为真且 DB 删除完成；`rebuild` 可重建出相同哈希；`prune` 只删 FAILED run 前缀 | T3 |
| **T6 真栈回归 + 文档** | 端到端：上传含扫描页 PDF → coverage `pagesEngineOcr>0`、`pagesFailed` 符合样本；A5 检索回归（产物写入不在召回路径）；更新 `Harness/changes` 与 V0.1 §5 回填说明 | 真 PostgreSQL + 真 MinIO：产物清单可下载并逐条校验；删除文档后无残留；A5 指标与基线逐项一致（产物不影响召回） | T4、T5 |

顺序：T1 → T2 → T3 →（T4、T5 可并行）→ T6。T4/T5 不互相依赖，可并行派发；但都必须
在 T3 的落盘契约稳定后开始，避免接口漂移。

## 迁移说明

- **只做加列 + 加 CHECK**，不改既有列、不建表、不建索引、零数据回填。
- 目标表：`document_parse_run`；新增 `artifact_key VARCHAR(512) NULL`、
  `artifact_hash VARCHAR(64) NULL`、`coverage JSONB NULL`；三个 CHECK 如 D1。
- `down_revision` 取**实施当时**的 `alembic heads`（5a 的迁移落地后即为其 head；
  不写死版本号）；`revision` 取下一个可用号。迁移文件照 `0180_document_parse_per_page_summary.py:31-39`
  的纯加列/downgrade 对称写法。
- ORM 与迁移必须双向一致（本仓已知 drift 坑，见 `document_pipeline_models.py:85-91`
  的注释先例）；`test_document_pipeline_models.py:173-180` 的精确集合必须同步。
- `downgrade()` 先 drop 三个 CHECK，再 drop 三列；对象存储中的产物**不回滚删除**
  （降级只回退 schema，产物可按前缀人工清理）。
- 迁移本身不依赖 5a 的任何表/列；只是版本号串行排在 5a 之后。

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §4、§5、§6、§7
- 批 5a（并行，仅共享迁移串行号）：`docs/superpowers/specs/2026-12-05-batch5a-multi-evidence-facts-design.md`
- 批 2a 落盘：`docs/superpowers/specs/2026-11-29-document-parse-batch2a-design.md`
- 批 3b 同步真链：`docs/superpowers/specs/2026-12-03-batch3b-publish-and-retrieval-cutover-design.md`
- 关键实现位置：`backend/app/services/document_parse_persistence.py`、
  `backend/app/services/document_parser_routing.py`、`backend/app/infrastructure/object_storage.py`、
  `backend/app/api/v1/document_versions.py`、`backend/app/services/document_service.py`
