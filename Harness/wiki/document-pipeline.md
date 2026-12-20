# 文档管线（上传 → 解析 → 索引 → 检索）

## 概述

文档上传与解析入库的完整管线：异步上传（幂等）→ 独立 Worker 解析（逐页路由 + 引擎 sidecar）
→ 块落库（统一 JSON）→ 向量索引 → 检索（A5 基准守护质量）。本页是文档域的架构与决策 SSOT，
批次历史见 `Harness/changes/`。

## 批次演进

| 批次 | 内容 | 状态 |
|---|---|---|
| 批 0 | 异步上传底座：`document_upload_intent`（幂等）+ `document_processing_job`（租约任务）+ 独立 Worker + `upload-async` + 前端轮询 | ✅ 已合 main |
| 批 1 | 版本表 `document_version` + 发布指针 + 换版 API + Worker 成功后原子发布切换 + 存量回填 | ✅ 已合 main |
| 批 2a | 解析产物落盘：`document_parse_run` + `document_block`（统一 JSON）+ blocks/review API（CAS 修订链）+ 抽屉轻对照 | ✅ 已合 main |
| A5 | 检索评估基准：合成语料 55 篇 + golden 85 用例 + 五项指标门槛 + `run_eval.py` + 只读页 | ✅ 已合 main（首跑基线 hit@3=0.982；批 2b-ii 扩展后 hit@3=0.988） |
| 批 2b-i | PDF 引擎对决（Docling vs PaddleOCR sidecar + **现役基线对照臂**）+ 逐页路由 + B3 打标 + B2 表格双表征 | ✅ 已合 main `fa10adbd`（对决=Paddle 胜，**待签核**；三臂同跑归档 `duel-20261130T060534Z.json`） |
| 批 2b-ii | Word/Excel/PPT 适配器通用层：DOCX 文档流+标题层级+表格 B2；XLSX/XLS 行级化+单元格 locator+合并区保留+截断标记；PPT 页级拆块+真实页号；parseProfile 参数；A5 语料 +15 篇/+25 用例 | ✅ 已合 main `b15e8219`（验收 hit@3=0.988，老用例零退步） |
| 批 2b-iii-a | Excel 作业指导书基础设施：DrawingML 绘图提取器 + 四契约表（0182/0183/0184）+ 媒体 MinIO 哈希存储 + sidecar `/ocr-image` + BIFF8 `/convert-xls` + 五样本逐样本验收 | ✅ 已合 main `2e97ecf0`（结构验收见 `sample_report.py`；A5 不回退） |
| 批 2b-iii-b | 声明式模板配置（`workbook_template` 0185 三版式种子）+ 问题代码（`workbook_issue` 0186 六码）+ Worker 自动关联 + 复核 API（CAS）+ 最小复核页 + 五样本金标准验收 | 🟡 本分支实施完成（五样本全实证；A5 hit@3=0.9877；详见下文） |
| 批 3a | 版本化向量底座：集合名 SSOT + 测试隔离闸门（G7）+ 切分器版本化（chunk_id 稳定口径 + block_ids 真链）+ `document_index_run`（0188/0189）+ `document_embeddings_v2` 集合与 V2 函数 + Worker/内联/回填三路径影子写 + 存量回填脚本 | 🟡 本分支实施完成（v1 行为零变化、v2 影子写；真实栈冒烟 + 回填实证；详见下文） |
| 批 3b | 发布与检索切换 v2：发布链（对账→VERIFIED→指针 CAS→保留 2 清理）+ 检索开关 v1\|v2（指针 fail-closed 过滤）+ REINDEX_INDEX/回退 + 台账收尾（回填谓词/删除清 v2/sweep/构建雷） | 🟡 本分支实施完成（待合 main；容器冒烟全链 + 开关两态实证；**A5 v2 态两次真跑逐项 = 基线**：hit@3=0.9877 / hit@5=1.0 / mrr=0.9839 / pageHitRate=1.0 / negativeRejectRate=1.0；详见下文） |

## 数据模型（迁移 0175-0181）

```
document_catalog ──(published_version_id)──> document_version ──(version_id)──> document_parse_run
                                                   │                              │(parse_run_id)
                                                   │                              ▼
                              document_upload_intent                        document_block
                              document_processing_job（catalog_id 挂靠）    retrieval_eval_run（独立）
```

- **部分唯一索引三处**：job `(catalog_id) WHERE state IN ('QUEUED','LEASED','RUNNING')`；
  version `(catalog_id) WHERE status='PENDING'`（⚠️ PENDING-only，非 PENDING∪PUBLISHED——
  换版期间旧 PUBLISHED + 新 PENDING 共存是原子切换的前提）；run 无部分索引但 `(version_id, run_no)` UNIQUE。
- **删除顺序红线**：block → parse_run → version → catalog（全部 RESTRICT FK）；
  `deleteDocument` 必须**先清 `published_version_id` 指针**（NO ACTION FK）再删版本行；
  **MinIO 源对象一律不动**（内容寻址全局共享）。
- **跨表 id 序列**：`document_version.id` 与 `document_catalog.id` 是独立序列——任何跨表比较
  必须经子查询解析（曾两次踩坑：批 1 索引谓词、批 2a 删除谓词）。

## Worker 行为

- **领取**：`FOR UPDATE SKIP LOCKED`，立即 commit 租约，**事务外执行**分钟级解析。
- **失败退避**：非终态失败（attempt<3）回 QUEUED，`next_run_at = now + 2^attempt × 60s`；
  `attempt≥3` ⇒ FAILED 终态；RETRY 接口把 attempt **归 0**（重试即完整阶梯）。
- **换版发布**：Worker 成功后同事务原子切换——旧 PUBLISHED→SUPERSEDED、PENDING→PUBLISHED
  （CAS `WHERE status='PENDING'`）、catalog 指针 + 投影（version/storage_url/content_hash/effective_date/
  mime/file_size/vectorized_at）一起刷。切换前检索命旧版本。
- **解析落盘**（批 2a）：`_persistParseRun` 两阶段 commit（run 行先 PENDING 落库再分批 500 插块；
  异常路径只把 PENDING 翻 FAILED——模糊提交时 READY 保留）；supersedes 指向该版本最新 run（任意状态）。

## 检索与质量守护（A5）

- `RagService.searchDocuments` 返回含 `page_number/paragraph_no/section_name`（A5 起加入）。
- **A5 基准**：`backend/scripts/eval/` —— 合成语料 40 篇（`DOC-EVAL-###` 业务编号）+ golden 60 用例
  （全部去识别化，靠内容属性唯一定位）+ 五项指标（hit@3/hit@5/MRR/pageHitRate/negativeRejectRate，
  `delta = b - a` 正=改善）+ 门槛退出码 0/1/2/3/4。
- **用法**：`--seed-corpus`（幂等）→ `--run --write-baseline`（首跑已出基线：hit@3=0.982/MRR=0.967/
  pageHitRate=1.0/negativeRejectRate=0.75）→ 任何切分/引擎/模型改动后 `--run` 看红绿；
  语料重生成先 `--purge-corpus`（否则幂等跳过 = 静默评旧内容）。
- **生产拒绝**：`APP_ENV=production` 且无 `--allow-prod` ⇒ 退出码 4。

## 引擎（批 2b-i，已实施）

- **形态**：独立 sidecar `qa-parse-engine`（Docling 2.69.1 + PaddleOCR PP-StructureV3 3.7.0 同镜像，
  HTTP `/parse`）；worker 逐页路由——文字层页直抽、无文字页调引擎、sidecar 不可达整档降级
  pytesseract（`sourceMethod` 四态 `text_layer/engine_ocr/failed/tesseract_fallback`）。
- **预算**：单页 OCR 20s / 文档总 600s / 页数 400 / DPI 150 可配（sidecar 侧强制；worker 600s 是外墙）。
- **路由开关**：`PARSE_ENGINE_URL`（默认空 = 现状行为）+ `PARSE_ENGINE_NAME`（对决胜者，**待签核**）。
- **B3**：页眉页脚 `is_boilerplate` 打标（跨页重复率 >60% + 页首尾 10% 区域 + <80 字符），切分排除。
- **B2**：表格双表征——`table_data` JSONB + 行级化 `table_row` 块（向量检索）。

### ⚠️ 生效范围 = 异步 Worker 管线（不是全部摄入路径）

`PARSE_ENGINE_*` 三个键**只**被 `document_worker` 的逐页路由路径读取。
`POST /upload` → `RagService.ingestDocument` → 现状同步 `parse_document`
这条**默认上传路径完全不经过 sidecar**；`document_vectorize_service` 与
`rag_service` 两条摄入路径同样直接调 `parse_document`，**不读** `PARSE_ENGINE_*`。

⇒ **只设 `PARSE_ENGINE_URL` 而不开 `DOCUMENT_ASYNC_ENABLED=true`，什么都不会变**
（开关空转）。要真正路由到引擎，两个开关必须一起开：

| 开关 | 作用 | 缺了会怎样 |
|---|---|---|
| `DOCUMENT_ASYNC_ENABLED=true` | 上传走异步管线（`document_worker` 消费） | 上传走同步路径，**sidecar 永不被调用** |
| `PARSE_ENGINE_URL=http://parse-engine:8100` | 逐页路由到引擎 | 走现状 `parse_document`（= 整档 pytesseract） |

同理，**B3/B2 的生效范围也 = 异步 Worker 管线**（打标与行级化在
`document_worker` 里做）：同步上传路径的块**不带** `is_boilerplate` / `table_data`。

**对照抽屉的字段现状**：B3/B2 的结果**已入库**（`document_block` 的 JSONB 里有
`is_boilerplate` / `table_data`），但 **API 未暴露**——`/blocks` 响应的字段集被
brief 冻结为 9 个（`blockId/blockNo/blockType/text/originalText/locator/
sectionPath/revision/reviewStatus`），不含这两项 ⇒ **对照抽屉今天无法灰显样板、
也无法渲染表格 ⇒ 渲染待前端批次**。

### sidecar 的暴露面

- **不映射宿主端口**：只在 compose 网络内以 service 名可达（`http://parse-engine:8100`）。
  与 `docker-compose.centos.yml` 的 ollama 同一姿态（不映射宿主端口）。
  本机直连调试另起**只绑回环**的容器（`-p 127.0.0.1:8100:8100`），不要绑 0.0.0.0。
- **无鉴权**是内网服务的既定姿态（与 ollama 一致）；残余风险由**请求体上限**兜底：
  编码后 > 64 MiB（≈ 48 MiB PDF）或解码后 > 48 MiB 的请求，在**解码前**即 413 拒绝
  （`docker/parse_engine/main.py` 的 `MAX_ENCODED_REQUEST_BYTES` /
  `MAX_DECODED_PDF_BYTES`），不进引擎、不占解码内存。
- **worker 的读超时**必须**大于** sidecar 的整档预算：sidecar 的截止线是
  `started + doc_timeout_s`（`started` 取在 warmup 之前，模型加载计入文档预算），
  截止后还要序列化响应体 ⇒ 客户端 `read = docTimeoutS + pageTimeoutS`
  （`parse_engine_client.computeReadTimeoutS`）。否则 sidecar 刚算完「已完成页 +
  部分结果」就被客户端掐断 ⇒ 部分结果全丢（spec 的「已完成页照常返回」落空）。

### 对决结果（2026-11-30，栅格化 A5 语料）—— 裁决 **待签核（pending sign-off）**

语料：12 篇清洁栅格文档（合同 1-10 + 制度 1-2，150DPI，文字层已抹除；golden 页号/锚点从 A5
**逐字继承**）+ 4 篇诊断（水印 / 72DPI / 水印+72DPI / 200DPI 探针，只测质量、不进检索分母）。
三个臂均走生产逐页路由（`parsePdfRouted`）+ B3/B2 → 12 文档入库 → A5 五指标。

**三个臂**（第三臂是终审 F5 增补的现役基线）：

| 臂 | 解析器 | 角色 |
|---|---|---|
| `docling` | sidecar `/parse` | 候选引擎 A |
| `paddle` | sidecar `/parse` | 候选引擎 B |
| `legacy_pytesseract` | **现状路径**（`PARSE_ENGINE_URL` 空 ⇒ 整档 pytesseract） | **现役基线（incumbent）** |

| 维度 | Docling | PaddleOCR | 现役基线（legacy_pytesseract） |
|---|---|---|---|
| hit@3 / hit@5 | 0.950 / 0.950 | 0.950 / 0.950 | 0.950 / 0.950 |
| MRR | 0.9571 | 0.9563 | 0.9571 |
| pageHitRate | 1.000 | 1.000 | 1.000 |
| negativeRejectRate | 0.750 | 0.750 | 0.750 |
| CER（对原文字层金标） | 0.0411 | **0.0265** | 0.0528 |
| 表格结构（cellRecall / header / score） | 0.9375 / 1.0 / 0.969 | **1.0 / 1.0 / 1.0** | 0 / 0 / **0**（现状路径无 `table_data`） |
| 页均耗时（本机 amd64 仿真） | 2.84s | 32.7s（**不可比**） | 无逐页计时（整档 OCR） |
| 墙钟单页（`wallMsPerPage`） | 2.80s | 33.83s | **0.73s** |
| 失败页 | 0 | 0 | 0 |

（归档：`backend/scripts/eval/results/duel-20261130T060534Z.json`，三臂同跑，
`verdict.baselineBasis = incumbent_same_corpus`。）

诊断 CER（水印 / 72DPI / 水印+72DPI / 200DPI）：

| 探针 | Docling | PaddleOCR | 现役基线 |
|---|---|---|---|
| 水印 | 0.1009 | **0.0807** | 0.1046 |
| 72DPI | 0.0551 | **0.0331** | 0.0993 |
| 水印+72DPI | 0.3646 | **0.3490** | 0.6094 |
| 200DPI | 0.0385 | **0.0257** | 0.0385 |

（Paddle 四类噪声均最优；现役基线在「水印+72DPI」复合噪声下劣化到 0.609。）

**裁决（规则事先写死）**：hit@3 差 0.000 ≤ 2pp ⇒ 打平进 CER；Paddle CER 低 1.46pp > 0.5pp
⇒ **Paddle 胜**（`decidedBy=cer`）。**路由建议 `PARSE_ENGINE_NAME=paddle`**
（`PARSE_ENGINE_URL` 仍默认空 = 部署即灰度）。

**现役基线臂的读数（关键）**：hit@3 三臂**完全打平（0.950）** —— 也就是说在**同一份
栅格语料**上，现役整档 pytesseract 的检索命中与两个引擎**一样好**；差距全在
**质量维度**（CER 0.0528 vs 0.0265）与**结构维度**（表格 score 0 vs 1.0：现役路径
根本不产 `table_data`）。反过来说，现役路径的**墙钟成本最低**（0.73s/页 vs Docling
2.80s/页 vs Paddle 33.83s/页，本机 amd64 仿真口径）。⇒ 「都不用」规则**未触发**
（两引擎 hit@3 均未低于现役基线 0.950），但**质量与结构上的差距是真实的**。

**Paddle 耗时说明**：本机 Apple Silicon 经 linux/amd64 仿真且镜像关闭 oneDNN，32.7s/页是宿主开销，
**不参与裁决**（`timingComparable=false`）；原生 amd64 需复测（`run_engine_duel.py
--paddle-timing-comparable`）。Docling 约 2.8s/页、质量差距小（hit@3 持平、CER 差 1.46pp），
运维若更看重延迟可在原生复测后人工权衡；败者代码保留在镜像（回滚用）。

复跑：`build_corpus.py --rasterize` → `run_engine_duel.py`（三臂 × 栅格语料 + 五维表 +
平局规则 + `retrieval_eval_run.engine`）；A5 回归 `run_eval.py --run`（本批重跑 hit@3=0.982，无退步）。
对决胜者已编码进默认开关：`config.parseEngineName` 默认 `paddle`（标注「**对决胜者，待签核**」）。
`PARSE_ENGINE_URL` 仍默认空 = 部署即灰度；且路由只在**异步 Worker 管线**生效
（`DOCUMENT_ASYNC_ENABLED=true` 才生效，见上面的「生效范围」小节）。

#### ⚠️「都不用」规则的口径（终审 F5 修正）

spec 的规则写的是「两引擎均低于**现有基线** ⇒ 都不用」。原先的实现拿
`thresholds["hitAt3"] = 0.933` 当那个「现有基线」—— 但 0.933 是 **A5 原文字层
语料**的基线（0.9821 × 0.95 边际阈值），而对决跑的是**栅格语料**（更难，按构造）。
**跨语料比大小不成立**（栅格语料上两引擎 hit@3 = 0.950，数值上低于 A5 基线 0.9821，
字面读规则会得出「都不用」——但那个比较是无效的）。

**修正**：对决脚本加了**第三臂（现役基线臂）**——用**现状路径**
（`PARSE_ENGINE_URL` 空 ⇒ 整档 pytesseract）在**同一份栅格语料**、同一 golden、
同一入库链路上跑一遍。于是规则变成**同语料可比**：

> **两引擎均低于同语料现役基线（incumbent）⇒ 都不用**

归档里的 `verdict.baselineBasis` 标明用的哪种口径：`incumbent_same_corpus`（同语料，
**正确口径**）或 `a5_floor`（跨语料门槛，**弱口径**，只在没跑现役臂时出现）。

#### 现役基线臂（`legacy_pytesseract`）

- **解析器**：与生产上 `PARSE_ENGINE_URL` 为空时**完全同一条路**
  （`parsePdfRouted` → `parse_document` → pypdf/pdfplumber 失败 → pdftoppm +
  pytesseract `chi_sim+eng` 整档 OCR）。栅格文档无文字层 ⇒ 必然落到 OCR。
- **逐页证据是事后合成的**：现状路径按整档返回块、不产逐页 `sourceMethod`（它没有
  sidecar 的逐页预算层）。本模块按页聚合：有文字 ⇒ `tesseract_fallback`；无文字 ⇒
  `failed`（真实质量信号，不静默抹平）。
- **它只作基线，不参与平局裁决**（`timingComparable=false`，且不是候选）。
- **耗时口径**：整档 OCR，没有逐页计时 ⇒ 归档里 `msPerPage=0`、真实单页成本看
  `wallMsPerPage`（终端五维表的「wall ms/page」行）。
- **实测环境**：本机（Apple Silicon）无 tesseract ⇒ 实测在 `qa-system-backend` 镜像
  容器内跑（该镜像自带 tesseract 5.5.0 + chi_sim），sidecar 另起 amd64 仿真容器，
  两者同在 `qa-system_default` 网络（sidecar 地址 `http://parse-engine:8100`）。

#### 裁决状态：**待签核（pending sign-off）——不是已定论

`config.parseEngineName` 默认 `paddle` 标注为「**对决胜者，待签核**」。下列五项
条件**全部**满足前，不得据此把生产路由切到新引擎：

1. **重建 sidecar 镜像**以包含 Task 2 修复轮 F1-F6（页数前置截断 / 超时后楔死引擎 /
   错误分类 / 构建守卫等），重建后复跑 `docker/parse_engine/test_parse_engine.py`
   契约测试（当前镜像早于该修复轮）。
2. **原生 amd64 复测 Paddle 耗时**（`run_engine_duel.py --paddle-timing-comparable`）：
   本机 32.7s/页是 Apple Silicon 仿真宿主开销，不可作生产延迟依据。
3. **真实扫描件验证**（不止合成栅格）：倾斜 / 印章 / 手写 / 拍照阴影等真实噪声下
   CER 与表格分数可能显著变化。
4. **明确签核 0.933-margin vs 0.982-baseline 的口径解读**：本次裁决用**同语料现役
   基线**口径（`baselineBasis=incumbent_same_corpus`）；与旧的跨语料门槛口径
   （`a5_floor`）结论可能不同，须由业务方明确认领采用哪一种。
5. **小语料 + 小 CER 边距的稳健性**：语料仅 12 篇 / 20 个正例，CER 差 1.46pp
   （0.0411 vs 0.0265）处于小边距区，扩样后胜负可能翻转。

**发版前置（评审裁决五项条件之二，必须执行）**：
1. 仿真宿主上启动 sidecar 必须 `PARSE_PAGE_TIMEOUT_S=180`（否则 Paddle 页被 20s 预算标 failed，
   对决脚本会 fail-fast 拒绝计入）；原生 amd64 用 `run_engine_duel.py --paddle-timing-comparable` 复测耗时。

#### 离线镜像与部署（sidecar）

- **镜像名**：`qa-parse-engine:latest`（compose 里显式 `image:`，离线包按镜像名收编）。
- **构建**：`docker build --platform linux/amd64 -f docker/Dockerfile.parse-engine
  -t qa-parse-engine:latest docker/`（模型权重在 build 期下好，20-40 分钟，**勿进 CI**）。
- **离线交付**：`docker save qa-parse-engine:latest | gzip > qa-parse-engine.tar.gz`
  → 目标机 `docker load < qa-parse-engine.tar.gz`（平台固定 linux/amd64）。
- **启动**：`docker compose --profile parse-engine up -d --no-build parse-engine`
  （**不映射宿主端口**；worker 经 `PARSE_ENGINE_URL=http://parse-engine:8100` 访问）。
- **CentOS7 生产**：worker 容器必须 `seccomp=unconfined`（compose 里已对齐，见
  `Harness/changes/2026-11-23-copilot-prod-fixes/runbook.md` §9.2 的三件套）——
  torch/paddle 都是线程密集型，不放开会 `pthread_create failed`。
- **不挂 env_file**（有意偏离）：sidecar 不连数据库、不调 LLM，预算键在 compose 里
  显式注入；挂 env_file 只会把 `SECRET_KEY` / `OPENAI_API_KEY` 塞进一个**无鉴权**的
  服务里，暴露面反而更大。

## Excel 作业指导书基础设施（批 2b-iii-a，本分支）

- **四契约表（迁移 0182/0183 + 0184 extracted_text）**：`graphic_evidence`（本批由提取器
  直接填充，`confirmation_status` 恒 `AUTO`）/ `graphic_relation` / `process_step` /
  `inspection_item`（后三表建表，2b-iii-b 填充）；全部 RESTRICT FK 挂 version/parse_run，
  删除序遵守批 2a 红线（新表先于 version 删除）。
- **绘图提取**：`app/services/drawing_extractor.py`（纯标准库 zipfile + ElementTree）解析
  DrawingML（`twoCell/oneCell/absoluteAnchor`、`sp/pic/grpSp/cxnSp/graphicFrame`、形状文字、
  `r:embed` → media）；页号语义 = **工作表序号**（1-based，非打印页）。隐藏表
  （`state=hidden|veryHidden`）默认跳过并 warning（V0.2 §2）。
- **落表/媒体**：`app/services/graphic_persistence.py`——媒体按 SHA-256 命名写 MinIO
  `media/{sha}.ext`（同一媒体多处放置只存一份字节、evidence 分别多行）；MinIO 失败不毁解析
  （证据保留 + `media_key=None` + warning）。Worker `_executePipeline` 只加调用点（保持
  `document_worker.py` 行数）。
- **sidecar 扩展**：`POST /ocr-image`（paddle 位图 OCR，超时是预算结果不是 500）、
  `POST /convert-xls`（LibreOffice headless 无宏/无外链，BIFF8 → XLSX；`source_type=
  converted_xls`）。`Dockerfile.parse-engine` 加入 `libreoffice-calc`（镜像增大属预期）。
- **预算（extractor 侧）**：对象 200/文件、总 100MB、单媒体 20MB；截断/跳过/停止均 warning。
  ⚠️ 对象预算只统计**媒体承载对象**（有图片字节的形状/连线是廉价行，不计数）——终审修正后
  装配包装转换件 205 媒体对象零截断（此前「全部绘图对象计数」会让真实样本被 200 截断，已修）。
- **五样本逐样本验收**（`backend/scripts/eval/sample_report.py`，真实 PG + MinIO + sidecar）：
  编号 `SAMPLE-EVAL-001..008`（不经 HTTP 直连；重复内容的两份额外样本复用既有 catalog）。
  结构与 V0.2 §1 对照：P145 2 表 ×64 合并区/19 图+40 形状、FX11 64/8+17/6 媒体、E245
  69/14+22 **逐项精确匹配**；冲压 = 可见 3 表 558 合并区 + 31 图 + 1 形状（V0.2 的
  4 表/740/33+7 含隐藏表，隐藏表按 §2 跳过）；装配包装 = 9 表（7 可见）转换件 200 对象
  （全量可见 205 / V0.2 含隐藏表 239）。媒体完整性：全部 `media_key` 读回 MinIO 校验
  SHA-256，0 缺失 / 0 不符。A5 `--run` 不回退（hit@3=0.988）。

## Excel 作业指导书模板关联与复核（批 2b-iii-b，本分支）

V0.2 §4「模板关联」的数据化实现：**版式是配置不是代码**，关联失败不阻塞管线，人工复核兜底。

- **前置两修**：① Worker BIFF8 接线——.xls 先经 sidecar `/convert-xls` 转换，转换件走全部既有
  提取路径（`source_type=converted_xls`），原件 .xls 另存 MinIO `media/orig/`；`.xls 生产可用`
  阻塞门解除。② `build_offline_images.py` 按 `--profile parse-engine` 收编 sidecar 镜像。
  ⚠️ 本机 `qa-parse-engine:latest` 可能早于 2b-iii-a（缺 `/convert-xls`、`/ocr-image`）——
  验收须用含新端点的构建（当时用 `:2biii`），部署前确认镜像来源。
- **模板配置 `workbook_template`（0185）**：`template_key`（stamping/injection/assembly_packaging）
  + `locate_phrases`（定位词组）+ `column_map`（列名→契约字段，容量/频次拆分）+ `step_band_rule`
  （步骤编号列+合并范围→父工步行带）+ `figure_pattern`（图号正则，默认 `图\d+`）。种子随迁移
  insert-if-absent。新车间版式 = INSERT 一行配置，不发版；表头漂移 = 改配置。
- **问题代码 `workbook_issue`（0186 起六码）**：`MISSING_FIELD`/`IMAGE_MISMATCH`/`PARAM_CONFLICT`/
  `POSSIBLE_MISSING_PAGE`/`DUPLICATE_PAGE`/`UNKNOWN_TEMPLATE`；逐条可 RESOLVED。UNKNOWN/AMBIGUOUS
  模板识别失败同时落 **run 级 issue（`block_id=NULL`）**，管线不因低置信失败。
- **Worker 自动关联**：`parseProfile=WORK_INSTRUCTION` 的 xlsx/xls，在网格/绘图落表后自动跑
  `runWorkbookAssociation`（读 `intent.response_ref.parseProfile`）；AUTO/无 profile 不跑。
  编排在 `workbook_persistence.py`，worker 只加调用点。低置信/异常 ⇒ 关系仍落 CANDIDATE + issue。
- **关联纯函数层**：`workbook_association.py`（公开 API）+ `_specs.py`（配置/打分/网格解析）+
  `_extract.py`（行带/图号/冲突启发式）。识别 = 定位词组命中率，阈值 0.6（含边界）；并列
  ⇒ AMBIGUOUS；全低 ⇒ UNKNOWN。图号来自步骤文字 ∪ 绘图形状文字；**E245 重复图5 = 多条关系共存，
  永不覆盖/按序强配**。
- **复核 API（双注册）**：`GET /documents/{id}/workbook/review`（密级 ACL）返回
  template/templateStatus/templateCandidates/issues/relations/evidence；
  `POST .../relations/{id}/decision`（CAS：`expectedRevision` = `updated_time` 微秒，不匹配 409；
  确认链同事务同步 evidence 状态，兄弟关系 CONFIRMED 时证据不被 REJECTED 覆盖）；
  `POST .../issues/{id}/resolve`；`POST .../reassign-template`（admin）。决策端点均为 admin。
  **CANDIDATE 关系不进入 2b-iii-c 的 Milvus 片段**（边界注释已钉在模块 docstring）。
- **前端最小复核页**：独立路由 `/documents/workbook-review/:catalogId`（brief 的 Files 覆盖设计稿
  「抽屉」措辞，视觉沿用批 1 左右对照风格）。左列 = 绘图证据位置/文字/匹配依据（无缩略图：后端
  暂无媒体下载路由）；右列 = 关系候选（每行带 `stepBlockId`，工步/检验项数据待后续暴露）。批量 =
  前端循环逐行 CAS，单行失败不阻断；终局行只读、不可批量选择；问题代码红/黄高亮；UNKNOWN 顶部
  横幅 + 模板重选。
- **五样本金标准验收**（`backend/scripts/eval/sample_association_report.py`，真实 PG + MinIO +
  sidecar；`upload-async ⇒ runOnce ⇒ DB 断言`，OCR/embedding/Milvus 边界显式 stub 且不影响关联路）：
  001 冲压 12 步（9 行带跨 OP20/30/40）+18 检验项+7 工序级图；002 P145 图1–图6 step_photo=12 +
  图5 称重频次 PARAM_CONFLICT；003 FX11 图6 可追溯；004 E245 图5 两行共存（evidence 141/150，同
  step_block 216）；005 装配包装 OP30=[45,46]/OP35=[47,48]、OP30 下 7 条检验项、OP30/OP35 均第 4 页
  ⇒ DUPLICATE_PAGE 且不合并、205/205 `converted_xls`。extra 006–008 仅记录、不参与判定。
  A5 回归：`hit@3=0.9877 / hit@5=1.0 / mrr=0.9839`，门槛全过，存档 `results/run-20261201T061314Z.json`。
- **已知缺口（挂账，2b-iii-c / 后续批次）**：模板选择不持久化 ⇒ reassign 后 GET 重识别仍显示 UNKNOWN
  （数据已正确重生成，横幅不一致）；换版接口不收 `parseProfile` ⇒ 改版文件不会自动关联（仅首传）；
  OCR/`convert-xls` 对全部 Excel 生效（不限 WORK_INSTRUCTION，顺序逐媒体有墙钟成本）；`auxiliary`
  变更履历与 `picture_note` 纯函数已算未落表；多 `table` 块同 sheet 时 `gridMeta` 按表名键会合并；
  worker 905 行（+12 调用点，超 893 基线，终审显式豁免）。

## 版本化向量底座（批 3a，本分支）

**目标**：为「检索切 v2 + 换版重索引」（批 3b）铺数据底座——把 Milvus 文档向量从「无版本、
auto_id、chunk↔block 断链」升级为版本化集合，**同时 v1 行为零变化**（v2 全程影子写，不进检索）。

### 隔离闸门 + SSOT（G7 先行）

- 集合名 SSOT：`app/infrastructure/milvus_collections.py`（`DOCUMENT_EMBEDDINGS_COLLECTION` /
  `DOCUMENT_EMBEDDINGS_V2_COLLECTION`）；全仓 `"document_embeddings"` 字面量仅 SSOT 一处
  （豁免：`reset_milvus_collections.py` 硬编码挂账 SSOT 收尾批）。
- 测试隔离闸门：document 系集合 drop 必须走 `milvus_db_isolation.dropDocumentCollectionsForTest`
  （G7）；测试直调裸 drop 被双层扫描守卫封死（`test_milvus_db_isolation.py`，闸门真生效实证：
  patch `milvusDbName=""` 走真闸门分支可红）。

### 切分器版本化（chunk_id 稳定口径 + block_ids 真链）

- `chunk_splitter.splitIntoVersionedChunks`：v1 边界逻辑提取为共享 `_accumulateSegments`
  （段落聚合/超长拆分/页边界语义逐字等价——v1 等价性 30/30 逐字节实证），产出 `VersionedChunk`
  （frozen dataclass，`block_ids` 为 tuple）。
- **chunk_id = `v{versionId}r{runNo}s{seq:04d}`**（序号从 1 起；v1 的 `chunk-0` 口径不动）：
  同版本同 run 内唯一，换解析版本后序号不复用 ⇒ 历史引用不串号。
- **block_ids**：chunk 正文来源的 DB 块 id 列表（保序；跨块聚合多块、单块超长拆多片各片共享
  父块 id）——补上切分产物与落库 document_block 之间的证据链断链（G2 达成）。
  `block_id=""` 是无 DB 块哨兵（同步/手动路径），契约化照常聚合透传。

### index_run 表（0188 + 0189）

- `document_index_run`（0188）：`version_id` / `parse_run_id`（RESTRICT FK）+ `run_no`（UNIQUE
  `uq_document_index_run_no(version_id, run_no)`）+ `model_id` / `chunk_profile`（指纹）+
  `expected_count` / `written_count` + `state`（CHECK：PENDING→WRITING→WRITTEN/FAILED，两阶段
  commit）+ `error_code`。删除级联序：index_run 在 block/parse_run/version **之前**删（RESTRICT；
  version 直删走子查询避独立序列坑）。
- 0189：`version_id` / `parse_run_id` 放宽可空——手动向量化/同步上传路径无 version/parse_run 行
  可挂，派单哨兵 0 撞 RESTRICT FK NOT NULL。**哨兵双形态**：DB 行 `NULL`（`version_id IS NULL`
  即哨兵 run；UNIQUE 对 NULL 天然放行），Milvus 记录侧 `0`（INT64 无 FK）。

### v2 集合 + V2 函数（`document_embeddings_v2`）

- 15 字段，主键 `vector_id` **显式提供**（`auto_id=False`，`vector_id = i{runNo}s{seq:04d}`）；
  ⚠️ 顺序即契约（位置列表 insert，漏一位全错）。A5 字段红线：`document_id` + `page_number` 就位
  （3b 检索切换依赖）。哨兵口径：空值 `""` / `-1`（与 v1 一致）。
- V2 函数：`insertDocumentChunksV2`（显式主键幂等 upsert：按 vector_id 先删后写）/ `queryDocumentChunksV2`
  / `deleteDocumentChunksV2ByRun`（表达式强制带 `index_run_id ==` 过滤——集合跨 run 共享）。
  已知挂账：`deleteDocumentChunksV2ByRun` 目前仅测试/重建用，**deleteDocument 不清 v2 影子记录**
  （Task 8 冒烟实测：删文档后 42 条影子悬挂；3a v2 不承担检索无功能影响，3b sweep 统一接线）。

### 三条写入路径（编排全进 `document_index_service.py`，worker 只加调用点，882 行）

| 路径 | 入口 | v1 | v2 |
|---|---|---|---|
| Worker INDEX（换版重索引） | `runIndexForVersion` | 删旧写新照旧（租约复检+契约红线，切分/embedding 留 worker 原位） | **读 DB blocks**（按 parse_run）走版本化切分 ⇒ block_ids 真链；对齐守卫（数量/逐片文本 zip strict）防 DB 块先修订后切分的错位 ⇒ v2 FAILED |
| 同步上传 / 手动向量化（**批 3b Task 8 起真链**） | `document_sync_index_service.runSyncChainForCatalog` | 调用方自己按既有契约写（同步路径「只插不删」、手动路径「查→删→写」）——位置与调用序逐字不动 | **真链**：落版本行 + parse_run + document_block（落块口径与 Worker 同一份实现 `document_parse_persistence.persistParseRun`）⇒ 读 DB blocks 版本化切分 ⇒ 真 version_id/parse_run_id/block_ids ⇒ 发布链 VERIFIED ⇒ catalog 指针 ⇒ **v2 态可检索**；真链失败只 warning + 降级（不阻塞 v1） |
| 存量回填 | `runBackfillV2`（CLI `python -m scripts.backfill_document_embeddings_v2`，`--dry-run` / `--catalog-id`） | 无 | 从 DB blocks 重嵌入（复用 `_splitVersionedChunks/_openIndexRun/_shadowWriteV2` 零复制）；无 blocks 记待补（reason 三码）；`_hasWrittenRun` 幂等跳过；`ai_context_enabled=False` 不回填（省额度）；前置段失败不降级（回填无 v1 热路径） |

**影子写语义**：v2 写失败不阻塞 v1（index_run FAILED + warning，worker 任务仍 SUCCEEDED）；
对账前 refreshCollection release+load（flush 后立即 query 撞 Bounded 5s 快照窗口）。

### 批 3a 冒烟实证（2026-12-02，Task 8）

上传真实 xlsx（upload-async，AUTO）⇒ worker 领取 ⇒ `document_index_run` id=1 WRITTEN
42/42；v1 集合 42 条（chunk_id 仍 `chunk-0` 旧口径）；v2 集合 42 条（chunk_id `v27r1s0001`
新口径、block_ids=`b_1_0001` 真块 id）；`POST /documents/search` v1 检索可用；删除文档 204 ⇒
catalog/index_run 级联清、v1 Milvus 清（v2 残留 42 条即上述挂账）。回填：dry-run
`scanned=74 skippedWritten=1 wouldBackfill=11 pending=62`；对 catalog 272 实回填 run 2
WRITTEN 15/15（v2 `v19r1s0001`/`b_1_0001`）；对 284 实跑 skippedWritten=1（幂等）。

### 已知挂账（3b / 后续）

- **document_index_service.py 843 行超 800**：回填段自成一节 ⇒ 3b 第一项迁
  `document_backfill_service.py`（SSOT 已落）。
- **哨兵 run_no 取号无锁**：并发同步上传跨文档撞 UNIQUE 自愈，但存在竞态窗口。
- **NULL 哨兵行残留**：同步路径删除后 index_run NULL 哨兵行级联谓词覆盖不到；哨兵 v2 记录
  删后不可重建——3b 统一。
- **悬挂 PENDING/WRITING sweep**：崩溃窗口悬挂（3b sweep，措辞含 PENDING/WRITING 两形态）。
- **parseConfigHash 指纹漂移**：只写不读无测试钉值，后续改指 `_accumulateSegments`。
- **milvus_client.py 1022 行**（887 基线 + v2 增量）：3b 先拆再进；pymilvus 3.0.1 ORM 全线
  deprecation（独立债）。
- `_hasWrittenRun` 不排哨兵 run（内联索引过的版本被永久跳过回填，3b 裁决）；单 run 上万 chunk
  时 `vector_id in expr` 可能触限（届时按 index_run_id 删）；waitForLoad 建议 True；token 计量
  未落计量表（全仓欠账统一补）。

## 发布与检索切换（批 3b，本分支）

**目标**：v2 从影子转为可发布、可检索、可回退——批次经发布链对账晋升 VERIFIED 并切
catalog 批次指针；检索开关 `DOCUMENT_VECTOR_COLLECTION=v1|v2`（默认 v1 = 部署日行为
逐字节不变）；A5 对基线零退步是切换验收口径。

### 发布链（`document_index_publish_service.py`，366 行）

- `verifyAndPublishIndexRun(session_factory, *, indexRunId, catalogId)`：对账
  （`queryDocumentChunksV2` 按 run 计数 == expected_count + 抽样可读；3 次退避 ×2.5s 兜
  Milvus Bounded 快照窗口）→ 同事务 VERIFIED + **指针 CAS** → 保留 `RETAINED_VERIFIED_RUNS=2`
  清理（窗口外最旧 RETIRED + 逐 run `deleteDocumentChunksV2ByRun`；指针所在批次豁免）。
  **全守卫绝不抛**——发布链异常不回灌 v1 热路径；对账不齐保持 WRITTEN + error_code
  可重入重发布；哨兵 run（parse_run_id NULL）发布防御 FAILED。
- **指针 CAS 守卫（关键裁决）**：`_PUBLISH_POINTER_SQL` 双谓词——版本守卫对齐
  **`MAX(document_version.id)`** 子查询（首发放行/换版 B 放行/旧版本 run 晚到拦/REINDEX
  放行；批 1 的 `published_version_id` 等值形态在 INDEX 段首发时恒假 ⇒ 首个批次永远发不出去，
  换版时指针永久搁浅在旧批次）+ 前进守卫 `published_index_run_id IS NULL OR <= :run_id`
  （指针只随 run id 单调前进，`<=` 使重发布幂等）。Worker INDEX 段 `v2Status==WRITTEN`
  后调用；调用点红线不破。

### 检索开关 + v2 检索路径（`rag_service.searchDocuments` 一处分叉）

- 开关：config `documentVectorCollection`（默认 `v1`；validator 越界 fail-fast）。
  v1 代码体逐字未动（可执行体逐字节一致机械验证）；v2 态新语义：
  - `searchDocumentChunksV2`：HNSW 参数/密级 expr 与 v1 同源平移（`_securityExpr` 共用）；
    全 14 标量字段直出；rag 层输出比 v1 多 `index_run_id` 溯源字段（纯增量）。
  - **批次过滤 fail-closed（宁空勿错）**：命中行 `index_run_id` 必须 == 该文档
    `catalog.published_index_run_id`（批量回查非 N+1）——指针 NULL / 无 catalog 行 /
    过期批次 / 无 session 一律丢弃；保留数 < topK 半数且有丢弃 ⇒ `批次过滤丢弃过多`
    warning（cutover 监控位）。候选 WRITTEN 批次不承担检索（对账未过）。
  - 运维口径：**开关直切前必须「全量回填 + 发布链跑过一遍」**（覆盖率看指针列）；
    一键回退 = 改回 v1。
- milvus_client 1025→727：document v1+v2 检索段迁 `milvus_document_search.py`（453 行），
  契约名留 milvus_client 命名空间（re-export 保 monkeypatch 面）；`refreshDocumentCollection`
  留守原文件（测试模块级 global 解析依赖）。

### REINDEX_INDEX + 回退

- **迁移 0191**：`document_processing_job.kind`（FULL/INDEX_ONLY，server_default 回填；
  CHECK 与 ORM 逐字对称）。既有 `REINDEX` 保持完整管线语义（批 2a 审计链断言依赖，
  零断言改动红线）；INDEX-only = 新 kind **`REINDEX_INDEX`**（HTTP Literal 扩三值；
  读最新 READY parse_run 的 DB blocks → 切分 → embedding → INDEX → 发布链全链一致；
  不新建 parse_run）。**产品签核挂账**：UI 是否采纳 `REINDEX_INDEX`（或授权改批 2a
  断言把 `REINDEX` 改为只跑 INDEX）；附发现：REINDEX_INDEX 恒取当前活动版本，
  换版后对旧版本触发不可达。
- **回退**：`POST /api/v1/documents/{id}/index-runs/rollback`（admin，双注册）。
  缺省目标 = 指针外最近 VERIFIED 批次；显式目标须 VERIFIED（RETIRED ⇒ 409——v2 数据
  已按 run 删除，复活只会得到空批次；WRITTEN/FAILED 同拒）；指针 CAS
  `IS NOT DISTINCT FROM :expected`（与前进守卫方向相反，只认当前指针值）；不删新批次。
  ⚠️ 回退后状态**粘性**：再前进需 run id 更大的新批次（`<=` 守卫对更小 run id 恒假）。

### 台账收尾（T6，3a 挂账逐项）

- 回填幂等谓词加 `parse_run_id IS NOT NULL`——哨兵 WRITTEN run 不作幂等凭据，
  版本照常走真链重嵌入（哨兵 run 发布链防御性拒绝、对检索永远不可达）；
  reason 码 `skipped_sentinel_run` = 哨兵行被跳过（非「跳过回填」）。
- `deleteDocument` 清 v2 影子：Milvus 侧按 `document_id` 反查全部 index_run（含哨兵
  DB 无行形态）逐 run 删；失败 warning + 审计标记不阻塞 DB 删除。
- sweep：`sweepStaleIndexRuns` 落 publish_service，`_openIndexRun` 三路径共经——悬挂
  PENDING/WRITING 行标 FAILED + `INDEX_RUN_STALE_SUCCEDDED`（**拼写按 brief 逐字，
  消费方勿"修正"**）；哨兵 run 不清扫（NULL 版本跨文档共享序列）。
- `.dockerignore` 实修仓库根加 `backups/`（47G build context 之首恶）+ 构建雷五步
  手法入 `operations-runbook.md`（buildx 镜像源黑洞 + 本地 registry 承接）。

### 同步路径真链化（T8，同步上传 / 手动向量化）

**根因（协调员独立核实）**：批 3a 的同步路径走 `runIndexInline`——内存解析直切、
**不落** `document_block`、**不建** `document_parse_run` ⇒ v2 侧只产**哨兵 run**
（parse_run_id=NULL、version_id=NULL、block_ids=""）⇒ 发布链对哨兵 run **防御拒绝**
（`ERROR_CODE_PUBLISH_SENTINEL_REJECTED`）⇒ `catalog.published_index_run_id` 永远
NULL ⇒ 检索 v2 态按指针 fail-closed ⇒ **同步上传的文档在 v2 态永远检索不到**
（A5 语料 55 篇 DOC-EVAL-* 正是经 `ingestDocument` 入库 ⇒ v2 态必然全空）。

**裁决（用户）**：同步路径也落**真链**，不绕开发布链守卫。

- 新模块 `document_sync_index_service.py`（383 行）：
  `ensureSyncVersion`（版本行；复用**最新**一行 ⇒ 复用那一刻 version_id 恒等于
  `MAX(document_version.id)` ⇒ 指针 CAS 的版本守卫**放行**；
  无版本行则建 version_no=1 的 PUBLISHED 行并立设 `catalog.published_version_id`）→
  `persistSyncParseRun`（落 parse_run + 块）→ `runSyncIndexChain`
  （复用 `openShadowRunGuarded` / `shadowWriteV2Guarded` / `verifyAndPublishIndexRun`
  **零复制**）⇒ VERIFIED + 指针。
  ⚠️ **放行 ≠ 归属精确**：换版窗口内复用的是那个 PENDING 版本行（它就是
  MAX(id)）⇒ 批次**版本归属变粗**（内容真正不符者由 sha256 脱钩守卫拦下）；
  CAS 真正恒假的是「**复用（并落批次）之后又新增了版本行**」⇒ 批次仍 VERIFIED
  但 `published=False`（**指针不前进，失败安全**）。运维监控位：cutover 期看
  「VERIFIED 但 published=False 的批次计数」。
- **sha256 脱钩守卫（失败安全）**：复用分支里若该版本行 `sha256` 与当前目录
  内容的哈希**都存在且不一致** ⇒ **不落 parse_run / 不写 v2 / 不发布**，只
  warning + 跳过（宁可不发布，也不发布与版本元数据不符的批次——否则版本行
  描述 FILE_A、块却是 FILE_B，Worker 按活动版本 source_key 读源会让后续
  REINDEX 读回 FILE_A 而指针仍放行 FILE_B ⇒ **v2 已发布内容静默回退**）。
  ⚠️ **不就地改写复用行的 source_key/sha256**——那会反向污染异步换版的
  PENDING 版本（把新版本行的 source_key 改成旧文件），比现状更糟。
- 落块口径**同一份实现**：Worker 的 `_persistParseRun` 提取为共享件
  `document_parse_persistence.persistParseRun`（Worker 侧保留同名薄封装，
  既有测试导入面不变）——「照抄第二份」迟早漂移。
- **v1 契约红线不动**：同步路径仍「只插不删」、手动路径仍「查→删→写」，记录
  字段集合与旧口径 `chunk-{seq}` 逐字不变；**写入位置不变**（catalog 之前）。
- 哨兵内联路径 `runIndexInline` **已移除**（连带 `_openInlineShadowRunGuarded` /
  `_splitInlineVersionedChunks` / `_inlineShadowWriteV2Guarded` /
  `SENTINEL_VERSION_ID`）；发布链的哨兵防御**保留**（存量哨兵 run 仍被拒）。
  `chunk_splitter` 的 `block_id=""` 哨兵口径**仅存量兼容，不再新产**。
- **时序偏离（相对 Worker）**：Worker 是「落 parse_run → v1 写 → v2 写」，同步
  路径是「v1 写 → catalog → 版本/parse_run → v2 写」——因 `document_catalog` 行
  在 v1 写**之后**才建（先建目录再写向量会让 Milvus 失败留下半成品，且内容哈希
  唯一索引会让重传撞 409 ⇒ 用户无法重试）。
- 失败面：真链任一段失败 ⇒ warning + 降级，**不阻塞 v1**（影子可重建）。

### A5 语料口径（T8 真链化后：**仅全新播种成立**，存量目录仍是混合态）

**实测事实（审查员亲测，本地 qa_metadata）**：**45 篇** `DOC-EVAL-*` 目录、
**0 版本行**、**0 `published_index_run_id`**；golden 共 **55 篇**（另 10 篇
从未播种）⇒ `run_eval.py --seed-corpus` 对那 45 篇**幂等跳过**
（`run_eval.py:523` 按编号跳过已存在目录）⇒ **v2 态是「10 篇可见 + 45 篇
不可见」的混合态**（45 篇无版本行无指针 ⇒ fail-closed 丢弃）。

**量化（复审员算）**：85 个评测用例中，**66 例只命中那 45 篇**（v2 态不可见）、
**15 例只命中可见的 10 篇** ⇒ **v2 态命中率上限 0.185**（门槛 0.933）⇒ 若不
先 purge/reseed 直接跑，**v2 态 A5 将远低于门槛**（不是「部分退步」而是
**大面积不达标**，极易被误判为回归）——这正是 Task 7 必须先 purge→reseed 的
原因。

**Task 7 的操作单（批量/脚本化路径，保持不变）**：

```
python -m scripts.eval.run_eval --purge-corpus   # 清掉 45 篇旧目录（含 v1/v2 向量）
python -m scripts.eval.run_eval --seed-corpus    # 重播 ⇒ 走 ingestDocument ⇒ 自动真链
python -m scripts.eval.run_eval --run            # 评测（v2 态开关下）
```

- **补链路径不止一条**：purge+reseed 是**批量/脚本化**路径；**手动向量化
  （`vectorizeDocument`）在源对象齐备时也能补出真链 + 指针**（复审员探针
  实测：把目录清成「0 版本行/0 指针」形态后手动向量化 ⇒ VERSION ROWS:
  PUBLISHED sha256==content_hash / INDEX RUNS: VERIFIED parse_run_id=2 /
  POINTER: 2；且 45 篇 MinIO 源对象 **45/45 stat 成功**）——但批量场景（45 篇）
  建议走 purge→reseed（脚本化、可重复、不依赖逐篇 ACL 放行）。
- **回填脚本救不了**：`_resolveCandidate` 要求 `published_version_id` +
  READY parse_run，二者皆无；且回填只写 WRITTEN **不发布** ⇒ 指针不前进 ⇒
  v2 态仍不可见。
- **监控位建议**：cutover 期监控「**VERIFIED 但 `published=False`** 的批次
  计数」——并发换版窗口内指针不前进是**失败安全**，但运维要看得见。

### 批 3b 冒烟实证（2026-12-03，Task 7）

镜像重建（runbook「构建雷」五步手法 BUILD_EXIT=0，.dockerignore 已含 `backups/`）+
backend/document-worker recreate；镜像 grep
`verifyAndPublishIndexRun`/`searchDocumentChunksV2`/`rollbackToVerifiedRun`/`openShadowRunGuarded`/
`shadowWriteV2Guarded`/`persistParseRun`/`document_sync_index_service` + 迁移 0190/0191 **全命中**。
上传真实 xlsx（临时账号 smoke_b3b_t7，AUTO，验后删）⇒ job SUCCEEDED，**index_run WRITTEN→VERIFIED
（run 8，expected=written=1），catalog.published_index_run_id=8**（发布链在 Worker 主路径真跑）；
开关切 v2（容器 env 临时注入 + recreate）⇒ `POST /documents/search` 命中该文档，
**chunk_id=v29r1s0001 + index_run_id=8**（v2 检索真生效）；v2 态只返 1 条 = 其余文档指针 NULL
被 fail-closed 丢弃（宁空勿错）；切回 v1 ⇒ 命中恢复 `chunk-0` 旧口径、无溯源字段。
删除文档 204 ⇒ DB 级联清 + v1 清零 + v2 影子清零（T6 删除清影子真栈实证；⚠️ 需**延迟复查**，
见「已知挂账」的 segment 可见性窗口）。

### A5 切换验证（v2 态，Task 7）

**操作纪律（必按此顺序）**：`--purge-corpus` → `--seed-corpus` → `--run`。
实测：purge 清 45 篇（`{"purged": 45, "minioSourceRetained": true}`，MinIO 源对象按红线保留）⇒
seed 重播 **55 篇全齐**（golden 全 55 篇、corpus 文件无缺失）⇒ 真链补齐实测
**55 版本行 / 55 个 index_run state=VERIFIED / 55 个非空 published_index_run_id**
⇒ v2 态语料可见率从「不 purge/reseed 的 0.185 上限」拉回 **100%**。

**两次 v2 态真跑（`DOCUMENT_VECTOR_COLLECTION=v2`）逐项对照基线
`run-20261201T061314Z.json`**：

| 指标 | 基线 | v2 第 1 次 | v2 第 2 次 | 判定 |
|---|---|---|---|---|
| hit@3 | 0.9876543209876543 | 0.9876543209876543 | 0.9876543209876543 | ✅ 相等 |
| hit@5 | 1.0 | 1.0 | 1.0 | ✅ 相等 |
| mrr | 0.9839506172839506 | 0.9839506172839506 | 0.9839506172839506 | ✅ 相等 |
| pageHitRate | 1.0 | 1.0 | 1.0 | ✅ 相等 |
| negativeRejectRate | 1.0 | 1.0 | 1.0 | ✅ 相等 |

两次均 `passed=true`、corpus=55、cases=85、sampleCount=81。
归档：`results/run-20261203T161109Z.json`（第 1 次）、`results/run-20261203T161116Z.json`（第 2 次）。
⇒ **A5 对基线零退步（逐项相等），切换验收通过。**

**v1 态对照（切换前行为基线）三项低于基线 —— 归因为环境污染，非批 3b 回归**：

| 指标 | 基线 | v1 对照 | 说明 |
|---|---|---|---|
| hit@3 / pageHitRate | 0.987654 / 1.0 | 0.987654 / 1.0 | 一致 |
| hit@5 | 1.0 | 0.987654 | 1 例被挤出 top-5 |
| mrr | 0.983951 | 0.974486 / 0.976680 | 微降 |
| negativeRejectRate | 1.0 | 0.75 | 1 例负样本 top score 越过 0.5 阈值 |

**四重实证**（详见 `.superpowers/sdd/2026-12-03-batch3b-publish-and-retrieval-cutover/task-7-report.md` §5）：

1. **base commit 代码（`697417d5`，批 3b 起点）在同一集合状态下跑出逐字节相同的 v1 数字**
   （hit3=0.987654 / hit5=0.987654 / mrr=0.976680 / page=1.0 / negrej=0.75）⇒ 批 3b 代码对 v1 零影响；
2. **v1 路径代码逐字等价**：rag_service v1 分支体仅差尾部空行；`searchDocumentChunks` 的
   密级 expr 抽成共享 `_securityExpr`（语义逐字同）；v1 切分器重构后随机 400 组输入 **400/400 完全相同**；
3. **语料口径下 v1 精确复现基线**：把检索限定到 55 篇语料（`document_id in [...]`）后，
   同 HEAD 代码同 embedding 重算 ⇒ 五项**逐项等于基线**；
4. **基线是在干净集合下测的**：基线归档在本地 `qa_metadata.retrieval_eval_run` 表**无对应行**
   （该表本机历史行 negrej 恒 0.75）；而共享 v1 集合里混着 **21 篇非语料文档 / 1297 行**
   （`SAMPLE-EVAL-*`、`DOC-784B23A7F7A5` 等历史文档）抢占 top-10 —— 负样本 n-003 的 top1 被
   `DOC-784B23A7F7A5`（采购与供应商控制程序.pdf，0.5147）占据。提高 HNSW `ef`（64→256→1024）
   结果不变 ⇒ 非近似误差，是集合内容差异。**v2 态天然免疫**（指针 fail-closed 丢弃指针 NULL 的非语料文档）。

**⚠️ 基线的环境前提（跨环境对差必读）**：`run-20261201T061314Z.json` 是在
**集合内仅含 55 篇语料**时取的。共享 dev 环境的 v1 集合混有 21 篇非语料文档
⇒ **共享集合口径的 run 与基线不可直接比较**（v1 态对照必然低于基线）。
⇒ **语料口径开关 `run_eval --corpus-only`**（批 3b Task 7 修复轮 1）：把检索范围
**在 Milvus 侧**限定在 golden 语料集合内（`document_id in [...]`）——
**不是命中后过滤**（命中后过滤时非语料文档已占满 top-K，语料文档被挤出窗口 ⇒
指标依旧漂移）。开启后 **v1 与 v2 都精确复现基线五项**（实测 hit3=0.9877 /
hit5=1.0 / mrr=0.9839 / page=1.0 / negrej=1.0）。

- 口径只改**检索范围**，不改指标定义、不改 `thresholds.json`、不改退出码语义
  （0 通过 / 1 门槛未过 / 2 语料缺失 / 3 基础设施失败 / 4 生产拒绝）；
- 每次归档新增 **`corpusOnly`** 标记 ⇒ **跨环境对差先比这一项**（口径不同的两次
  run 不可直接比较）；
- 终审修复轮补齐 provenance：归档再加 **`gitDirty`**（`git status --porcelain`
  非空即 true）与 **`vectorCollection`**（`DOCUMENT_VECTOR_COLLECTION` 现值）
  ⇒ **跨环境对差先比 gitDirty / vectorCollection / corpusOnly 三项**。
  缘起：230907Z/230918Z 两档是脏树跑的（gitSha 不含 corpusOnly 功能代码）；
  干净树重跑（`run-20261204T011829Z` v1 / `run-20261204T011846Z` v2）五项逐项
  相等基线、gitDirty=false；
- 默认**关闭**（保持既有门槛语义与退出码语义不变）⇒ 生产检索路径逐字不变
  （`document_ids` 缺省 ⇒ expr 与现状一致）；
- 实现：`milvus_document_search._documentIdsExpr`（白名单校验防 expr 注入）+
  `_combineExprs`（与密级 expr 正交合并）+ `rag_service.searchDocuments(document_ids=)`
  透传 + `run_eval --corpus-only` 开关。**只用于评估侧**，生产检索不传。

### 已知挂账（后续批次）

- worker 764 行（Task 8 拆分 `document_vectorize_service`/`document_index_service`
  后，原「894 行顶格」挂账已消解）；document_index_service 652 行，800 封顶。
- 回退后状态粘性（见上）；REINDEX_INDEX 换版后对旧版本不可达（per-version 触发面待需求）。
- sweep 与 `_completeIndexRun` 低概率终态互盖（error_code 可能残留）；v2 反查 16384
  单文档上限（均安全侧）。
- **回填 ≠ 发布（运维时序）**：存量目录覆盖率 = 「回填 → 显式重发布（或等下次 INDEX）→
  指针前进」全链完成后的指针覆盖数；只回填不发布时 v2 检索仍为空。
- **挂账（T8，同步路径版本归属略粗 + sha256 脱钩）**：
  - **触发条件**：目录已存在版本行（异步上传 / 换版 / 之前的同步上传）⇒ 同步路径
    复用**最新**一行版本（含异步换版在飞的 PENDING 版本）⇒ 批次的版本归属可能
    与「版本行描述的原件」不是同一份内容（版本元数据略粗）。
  - **失败安全**：复用行的 `sha256` 与当前目录内容哈希**都存在且不一致** ⇒
    整链跳过（不落 parse_run / 不写 v2 / 不发布，只 warning）。否则会出现
    「版本行描述 FILE_A、块却是 FILE_B ⇒ Worker 按活动版本 source_key 读源 ⇒
    后续 REINDEX 读回 FILE_A 而指针仍放行 FILE_B ⇒ **v2 已发布内容静默回退**」。
    ⚠️ 不就地改写复用行的 source_key/sha256（会反向污染换版的 PENDING 版本）。
  - **人工处置**：看到该 warning ⇒ 用**异步换版**（`POST /documents/{id}/versions`
    + Worker 管线）重跑该文档，别用手动向量化硬顶；手动向量化在换版在飞/失败时
    会持续跳过（v1 照常，v2 不可见）。
  - **并发换版窗口**：目录存在更新的版本行时，指针 CAS 的 `MAX(version.id)` 守卫
    恒假 ⇒ 批次 VERIFIED 但 `published=False`（指针不前进，失败安全）⇒ 靠
    「VERIFIED 但 published=False」计数监控位发现。
- **挂账（Task 7，A5 基线的环境前提未入档）**：基线存档 `run-20261201T061314Z.json` 的
  五项指标是「**集合内仅含 55 篇语料**」口径下的数；共享 dev 环境里 v1 集合混有
  21 篇非语料文档 / 1297 行 ⇒ **共享集合口径的 run 与基线不可逐字比较**（v1 对照
  hit@5=0.987654 / negrej=0.75，语料口径则精确复现基线）。`run_eval.py` 当前**无
  「语料口径」过滤开关**，基线环境前提也未写进存档元数据 ⇒ 后续批建议补开关或补元数据，
  否则跨环境的 A5 对差会持续出现「代码没变但数字变了」的误判（本批已四重归因排除代码因素）。
- **挂账（Task 7，v2 影子删除的 segment 可见性窗口）**：`deleteDocumentChunksV2ByRun`
  （按 `index_run_id` 删）对「已写入但 segment 未 sealed」的行，在随后的**批量 insert**
  之后可能重现（受控复现：删后 0 行 → 批量 insert 50 行 → 原行重现）。同批的
  `_deleteV2ShadowChunks`（按 document_id 反查 run）实测**可靠**（insert→删→等
  5/15/30s 恒 0 行）⇒ 建议 v2 影子清理优先走 document_id 口径，或删除前 flush + 复查。
  ⚠️ 同款语义下 v1 侧 `deleteDocumentChunks`（按 document_id 删）也会漏删「未 sealed」
  行 ⇒ purge→reseed 后 19 篇语料出现同 `(document_id, chunk_id)` 重复行（已去重 23 行，
  只删重复保留全部唯一行）。**运维纪律**：删除后**延迟复查**，不靠「删完即查」下结论。
- 挂账 Low 台账见变更记录 `Harness/changes/2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md` §9。

## 交付 3 尾项：历史引用锁定版本 + 位置（2026-12-04，本分支）

批 3a/3b 把**向量侧**的版本维度做完（v2 集合含 `version_id` / `parse_run_id` /
`block_ids`），本批补**引用侧**：① 引用契约带出版本 + 定位（`citation_anchor.py`
哨兵归一单点，检索层与引用层共用）② **打开原文按当时版本取源件**
（`GET /api/v1/documents/{key}/source?versionId=<int>`，加性可选；不传 = 现状
行为取当前版）③ 前端卡片显示位置 + 可点回 ④ 历史会话回放还原引用。

**按当时版本取源件的三条红线**（审查变异实测确认）：ACL 不降级（密级闸先于版本
解析 ⇒ L3 文档 + **不存在的** versionId 也是 403，不泄露版本存在性）；跨文档
versionId 拒绝（版本解析 WHERE 带 `id` + `catalog_id` 归属硬约束，「不存在」与
「属于他人」同码同文案）；加性（不传参数走原路径一行未改）。

**完成态（2026-12-05 批次收口，分支 `feat/citation-version-anchor`，5 任务全 done + 各自独立审查通过）**：

- ① **引用契约**：`citation_anchor.py`（113 行）哨兵归一单点（检索层与引用层共用）；
  v1 输出契约零变化（双守卫钉死）；自主裁决——v2 分支只归一新增三字段、页码/章节/段号
  哨兵在**引用层**归一（批 3b 透传守卫优先，变异实证）。
- ② **按当时版本取源件**：三红线变异实证守住 + 假 MinIO 掩盖的真 MinIO
  `XMinioInvalidObjectName` 差异已补双护栏；`sync://` 伪键 503→404 错语义顺带修。
- ③ **历史回放**：`loadFullMessages` select 加 citations（回放 == 实时 SSE 逐字相等
  强断言）；`loadHistory` 喂 LLM 上下文保持丢弃。
- ④ **前端卡片**：位置副标题（逐段降级）+ `v{versionId}` 徽标（v1 不渲染）+
  `fetchDocumentSource` blob 方案直调 `/source?versionId=`（`/preview` 零触碰）。
- **容器冒烟真栈实证**（2026-12-05，v2 态临时注入）：upload-async → version 85
  PUBLISHED / index_run 64 VERIFIED 40/40 → v2 检索带 `version_id=85` /
  `block_ids` 真块 id → **QA `qa_citations` 事件含 `versionId:85` /
  `pageNumber:null`（-1 哨兵在引用层归一）/ blockIds** → 历史回放 citations 与实时
  逐字段一致（user 行恒 null）→ `/source?versionId=85` 字节 sha256 == 上传原件；
  跨文档 versionId（84⇒342）真栈 404 同文案；删除后 v1/v2 Milvus 双清零。
- **A5 不退步**：`--run --corpus-only` 五项**逐项等于**基线
  `run-20261201T061314Z`（0.987654 / 1.0 / 0.983951 / 1.0 / 1.0，passed）。

### ⚠️ 限制一：同步链文档的版本行为是「粗粒度记录」

同步链文档的版本行为粗粒度记录（复用**该 catalog 作用域内** `MAX(id)` 的版本行，
从不为本次摄入的代际建行），历史版本定位**仅对 Worker 路径（按代际建行）成立**；
同步链文档的历史版定位需另批让同步链按代际建行并各写 `source_key`。

- **根因**：`document_sync_index_service.ensureSyncVersion`（`:97-180`，复用块
  `:132-159`）在同步链（同步上传 / 手动向量化）上**从不为「本次摄入的文件代际」建
  版本行**——它复用该 **catalog 作用域**内 `MAX(document_version.id)` 的那一行 ⇒ 被复用
  行的 `source_key` 反映的是「**那一行当初被创建时**」的对象，而非本次摄入的代际
  （只有同步链写过版本行 ⇒ 指向**最早**一代；catalog 另有 Worker 路径写的版本行 ⇒
  `MAX(id)` 取**最新**那一行 ⇒ 指向**最新**一代）⇒ 两种情形下**本次摄入的代际都没有
  自己的版本行** ⇒ `/source?versionId=` 对这类文档只能定位到「**被复用的那一行**」的
  对象（字节能取到，但不保证是「引用当时那一版」）。
- **与批 3b 挂账同源**：上面「同步路径版本归属略粗」的挂账是同一根因的上游表现
  （那边是批次归属，这边是历史版本定位精度）——两处应一起改。
- **Worker 路径不受此限**：异步换版 / `upload-async` / `POST /documents/{id}/versions`
  **按代际建行**（每次换版插一行 PENDING，`source_key` 指向该代原件）⇒ 历史版本
  定位成立。
- **修法（另批）**：让同步链按代际建行并各写 `source_key`；会牵动「版本行 sha256
  与内容哈希脱钩守卫」「发布链 CAS」「`published_version_id` 指针」三处既有语义
  ⇒ 不在本批（尾项补齐）红线内。

### ✅ 限制二（已解除）：`/preview` 的 302 **保留** query 参数

⚠️ **V34 校正（2026-12-20 D10）**：本节旧文写「PDF/图片原件直出时 query 不透传 ⇒ 给
`/preview?versionId=` 加参会静默返回当前版」——**该限制已解除**：
`documents.py:325-330` 的 `RedirectResponse`（PDF / 图片原件直出）在构造 target 时
显式拼上 `?versionId={versionId}`，且有集成测试钉住
（`test_preview_pdf_redirect_preserves_version_id`，
`backend/app/tests/integration/test_document_source_api.py:358-386`；
交接件 `Harness/changes/2026-12-17-v14-c01/v34-d10-sync.md`）。

前端「PDF/图片直调 `/source?versionId=`」的做法**仍然有效且更稳**（少一跳、避免
query 语义再漂移），但**它引用的理由已过时**——改 302 行为前必须同步确认前端分流规则
（`isHighlightableDocument`），否则会重新引入「静默返回当前版」。

**尾项批次挂账（本批收口后）**：

- **同步链按代际建行**（限制一；与批 3b「同步路径版本归属略粗」同根因，两处一起改，另批）。
- **版本徽标显示 `v{versionId}`（版本行主键）**——业务版本号需后端锚点加字段（本批不改契约）。
- **v2 下 LLM prompt 每 chunk +~76 字符**（新增锚点字段进 `format_chunks_json`；控量需白名单裁字段，另批）。
- `documents.py` 1113 行 / `schemas.py` 30 条基线 lint 债（既有债，非本批引入）。

## 交付 4 批 4a：图谱试点（供应商—合同—条款，2026-12-05）

**闭环**：合同发布链完成 → Worker 自动触达 LLM 按块抽取条款 → 候选落表（五态）→ 人工复核
（admin + 四眼）→ **仅 ACCEPTED 入图** → `Contract-[HAS_CLAUSE]->Clause`，Clause 节点属性
直接含 `versionId/pageNumber/blockIds/clauseType/amount/date/counterparty` ⇒ 追溯终点在图内，
不靠跨库 join。

### 删除语义修复（既有缺陷，T1）

- 删文档补清 `document_entity_relation`（按**业务编号** `document_id`，**不是** catalog 自增 PK；
  两者是不同序列，拿错会误删他人关联行——有专门键位碰撞测试）。
- 补清 Neo4j 业务图孤儿：`Contract`（key=document_id，DETACH DELETE 连带 SIGNED 边）+ 批 4a 起
  增清 `Clause`（按节点属性 `documentId`）。
- 失败语义与 Milvus 同款：Neo4j 不可用 ⇒ warning + 审计 `_graphDeleteFailed`，不阻塞 DB 删除。
- ⚠️ 测试环境隔离：`DOCUMENT_GRAPH_CLEANUP_ENABLED` 默认开（生产）；根 conftest 置 false
  （unit/services 无 Neo4j 隔离夹具，会打本机 7687）；integration per-test 置 1（URI 已钉测试实例）。
  开关**调用时读 env**（`getSettings` 是 lru_cache，conftest 覆盖读不到）。

### 本体种子（T2）

`backend/scripts/seed_contract_ontology.py`：Contract / Clause 两类 + Clause 8 属性
（clause_no/clause_type/title/content/amount/effective_date/counterparty/page_number）。
走 `OntologyService.createClass/createProperty`（audit + id_mapping）⇒ `syncMissingGraph` 补图；
按 `class_name` / `(class_id, property_name)` 幂等；`sync_embedding=False`（避免逐条向量同步抢 flush 令牌）。
两各类均不设 `source_table`（事实来自文档抽取，不进 NL2SQL 渲染）。

### 候选域（T3，迁移 0192）

`contract_clause_candidate`：五态 `CANDIDATE/NEEDS_EVIDENCE/ACCEPTED/REJECTED/MERGED`；
`evidence_refs` 非空 CHECK（0166 口径）；`confidence` [0,1]；`block_ids` JSONB 数组；
`extracted_by`（四眼对照）+ `reviewed_by/reviewed_time`；幂等表达式唯一索引
`(version_id, COALESCE(clause_no,''), content_hash)`——普通 UNIQUE 会把 NULL 当互不相等。
FK 挂 catalog/version（RESTRICT）⇒ `deleteDocument` 删除序含候选（先候选后版本）。

### LLM 抽取（T4）

- 触发：`_executePipeline` 在 `verifyAndPublishIndexRun` 之后调 `runContractClauseExtractionGuarded`；
  **失败只 warning，不阻塞管线**；仅 `document_type == "CONTRACT"` 且指针非空且该版本无候选才调 LLM。
- prompt 纯函数模块 `contract_clause_prompt.py`（块文本 `wrapUntrusted(DOCUMENT_CONTEXT)`）；
  后端校验锚点：`blockIds` 非空 ⊆ 输入块集合；有页码块要求 pageNumber 命中；**全无页码块（DOCX/XLSX）**
  ⇒ 接受锚点、`pageNumber=NULL`、强制 `NEEDS_EVIDENCE`（缺页不是幻觉）。
- 低置信/缺置信 ⇒ NEEDS_EVIDENCE（阈值 0.6）；幻觉锚点整条丢弃（rejected）。
- **Token 记账红线**：`TokenUsageService.recordUsage(purpose="contract_clause_extract")` 在解析响应
  **之前**提交（钱先记账）；`session_id=contract-extract:{catalogId}`。

### 复核 API + 入图（T5）

- `GET /api/v1/contract-clauses`（admin，`{rows,total}`，limit/offset）；`POST /{id}/review`
  `{decision: ACCEPT|REJECT, note?}`（admin）。
- 状态机：仅 CANDIDATE/NEEDS_EVIDENCE 可决策；ACCEPTED 再 ACCEPT 幂等；终态不可逆（409）。
- 四眼：`reviewed_by != extracted_by`；`extracted_by` 为 NULL ⇒ 一律拒绝复核。
- ACCEPT 顺序：**先写图 → 再 commit DB**；图写失败 ⇒ DB 不变；commit 失败 ⇒ best-effort 补偿
  删除**本次新建**的 Clause（预存在节点不删——幂等重确认不得误删既有证据）。
- Clause key=`{document_id}:v{version_id}:{clause_no or candidate.id}`（含版本：多版本=多节点）；边属性 `{evidenceHash, versionId}`。

### 引用桥接（T6）

GRAPH 路新增条款证据：`listClauseNodes`（白名单 label，LIMIT 夹 1..1000）→ `matchTerms` 打分 →
**ACL + `ai_context_enabled` 双闸 fail-closed**（catalog 行缺失/密级未知/超范围/AI 上下文关闭 ⇒ 丢弃）→
`kind="CLAUSE"`、`source=LIVE`、`sourceRef(object="Clause", recordKey=节点 key, documentId, page)`。
Neo4j/DB 异常 ⇒ warning 跳过，路由不失败；总条目不超 topK。

### 前端（T7）

`/contract-clauses` 复核页：列表（条款号/标题/类型/页码/置信/状态）+ 状态过滤 + 分页模板
（`useTablePagination({serverTotal})`）+ 确认/拒绝（仅 admin）；原文按钮用
`fetchDocumentSource(evidenceRefs[0].documentId, "inline", versionId)` 直调 `/source?versionId=`
（**不用 `/preview`**——PDF/图片的原件直出走后端 302 分支；前端直调 `/source?versionId=` 更稳）。
菜单挂 `section.foundation`，i18n 双语。

### 批 4a 冒烟实证（2026-12-05）

真实栈（重建 backend/worker/frontend 镜像 + 迁移 0192）+ 2 页中文采购合同 PDF（供应商/金额/8 条条款）：
- 上传 → job SUCCEEDED、index_run VERIFIED（version 86 / parse_run 71）→ **17 条候选**（deepseek-flash，
  页码/块链/证据齐全）；
- ACCEPT 条款 2.3 ⇒ Neo4j `Clause{key=HT-...:v86:2.3}`（版本化 key）属性 versionId=86/pageNumber=1/blockIds/counterparty，
  `Contract-[HAS_CLAUSE]->Clause` 边在；邻接 API 返回该 Clause 节点；
- REJECT ⇒ REJECTED 且不入图；终态再决策 409；四眼与匿名 401/403 由集成测试覆盖；
- 删文档 ⇒ catalog 行、候选行、关联行 0；Neo4j Clause/Contract/出边 0。
- 终审修复后复跑（第二份合同 HT-...-002）：四眼真实生效——上传者自审 **422**、另一 admin 复核 ACCEPT
  成功；Clause key 版本化为 `HT-2026-1205-002:v87:2.3`；删除后 PG/Neo4j 零残留。
- A5（v2 + `--corpus-only`）：0.9877 / 1.0 / 0.9839 / 1.0 / 1.0 —— **逐项等于基线**，零退步。

### 已知挂账（批 4b / 后续）

- PPT 图片提取 / OCR 通用化 / PDF 扫描页图片对象（批 4b）。
- 音视频（排除）。
- 跨版本条款合并/共指（事实节点文档私有）。
- `listClauseNodes` 无 ORDER BY（试点小集；规模上来需按域收窄/分页）。
- 邻接/遍历 API 节点 DTO 未暴露图节点属性（图内属性已在 Neo4j；如需 API 直达另批加性扩展）。
- 零候选重索引会再次调用 LLM（试点已知成本；未做负缓存）。
- 并发同 `clauseGraphKey` 的发布/补偿竞态（既有类问题，SELECT FOR UPDATE 只锁同一候选行）。

## 交付 4 批 4b：多模态（PPT 图片 / OCR 通用化 / 扫描页图片对象，2026-12-05）

**闭环**：图片对象（PPTX 图片 / PDF image·chart 版面块 / 独立 png·jpeg）→ 去重/尺寸过滤/预算 →
sidecar `/ocr-image` → 文本块 `document_block(block_type='image')` → 既有切块/向量/发布链 ⇒
QA 引用带页号与 blockIds；引用卡片可显示「含图」并打开原图。

### 统一管线（T3/T4）

- 三个提取器只产 `ImageObject`（frozen）：`extractPptxImages`、sidecar `images`、独立图片整图。
- `image_evidence_service`：同 sha256 只 OCR 一次（失败也缓存，不重复计费）；短边 <64px ⇒
  `SKIPPED(too_small)`；每文档 ≤50 张（`MAX_OCR_IMAGES_PER_DOC`）；sidecar 连接级失败 ⇒ 熔断剩余
  `engine_unavailable`；单图失败 ⇒ `FAILED(ocr_failed)` 继续；存储失败 ⇒ `media_key=NULL` + warning。
- 文本块 `[OCR] …`，locator 带 `imageSourceKind/imageOrdinal/imageSha256` + page/bbox。
- 失败不阻塞管线：图片链路/落表任何异常只 warning（有文字的文档照常入库）。

### 数据模型（迁移 0193）

`document_image_object`（version/parse_run RESTRICT；page/ordinal/source_kind/bbox/media_*/
ocr_text/ocr_status/ocr_skip_reason；`UNIQUE(parse_run_id,page_number,object_ordinal)`）；
`document_block.block_type` CHECK 扩值 `'image'`。删除文档清 DB 行，**MinIO `media/` 对象保留**
（内容寻址共享）。

### sidecar 契约（T2）

`/parse` 响应新增可选 `images:[{page,bbox,label,image_b64}]`：paddle 把 image/chart 版面块按 bbox
裁剪为 PNG（每页 ≤30、单图 ≤2MB）；docling 本批返回空数组；旧后端忽略该字段。`pageParseFn` 可返回
`(blocks, images)`，common 兼容裸 list（既有 fake 测试不变）。

### 纯图 PDF（T5 冒烟修复）

无文字层且 sidecar 只返回图片对象的 PDF：`parsePdfRouted` 不再因「零文本块」抛错，返回空 blocks +
images 交给图片管线；回退路径（sidecar 不可达/无图片）仍抛。

### 只读端点 + 前端（T6）

`GET /documents/{key}/images?versionId=&blockIds=`（ACL 同 `/source`；跨文档 versionId 404；
空 blockIds ⇒ []）；`GET /documents/{key}/images/{id}/file`（Bearer，归属校验，503 存储不可用）。
前端 `fetchImageBlob` 归一为 base-relative（`httpClient.baseURL=/api/v1` 下不能传绝对路径），
引用卡片命中图片块显示「含图」+ 打开原图。

### 批 4b 冒烟实证（2026-12-05，真栈）

重建 backend/frontend/parse-engine 镜像 + 迁移 0193：
- 含图 PPTX（图片 + 备注）⇒ `source_kind=pptx`、OCR `DONE`、图片块 + `[备注]` 文本块；检索
  「PPE ZONE」命中图片 OCR 文本（page=1）；
- 独立 PNG（同步上传）⇒ `source_kind=image_doc`、OCR `DONE`、块 `b_1_0001`、v2 已发布（指针 68），
  检索第 1 命中即该图；
- 无文字层扫描 PDF ⇒ sidecar OCR 产文本块（`SCANNED INSPECTION REPORT` / `Result PASS`）；
- 图表页 PDF ⇒ `source_kind=pdf_page` 图片对象落表（图内无字 ⇒ ocr_text 空、无块，按设计）；
- 图片端点：列表返回 `{images:[…]}`、`/file` 200 `image/png` 4091B（PIL 640×360）；
- 删除 5 份冒烟文档 ⇒ docimage 行/catalog 0；MinIO 媒体对象仍在（实测 `stat_object` 通过）。
- **A5（v2 + `--corpus-only`）**：0.9877 / 1.0 / 0.9839 / 1.0 / 1.0 —— 逐项等于基线。

### 已知挂账（后续）

- sidecar 冷启动：容器启动后首个 `/ocr-image` 可能超过 `PARSE_PAGE_TIMEOUT_S`（amd64 模拟下实测
  20s 不够）⇒ 该图 `SKIPPED(engine_unavailable)`；建议 sidecar 增加 OCR 预热或部署文档提示。
- 扫描页是否产图片对象取决于布局模型标签（纯文字扫描页会被识别为 text 并直接 OCR，不产 image 对象）。
- `image/*` 只做前缀校验（未白名单化）；引用卡片逐条请求图片（未批量）。
- 同步路径 PDF 不走 sidecar（既有架构）⇒ 扫描页图片对象仅 Worker 路径产生。
- 手动向量化路径未接图片管线（重建索引不会重跑图片对象）。

## 生效时间闸门（交付 3 缺项，2026-12-05）

**语义**：`document_version.effective_at` 为空或 ≤ 今天（UTC）⇒ 索引完成即发布（现状不变）；
未来生效版本 ⇒ 解析与 v2 索引照常完成并 VERIFIED，但**不替换在服务版本**。

「三不切」：① **不写 v1**（v1 集合按 document_id 删旧写新、无版本维度，提前写会立刻替换旧版）；
② 不切 `published_index_run_id`；③ 不切 `published_version_id`/不刷 catalog 投影。版本保持 PENDING，
job 仍 SUCCEEDED。到期后由 Worker 空闲轮（60s 节流）的 `promoteDueVersions` 登记一个
`INDEX_ONLY` 任务，既有 INDEX_ONLY 链路补写 v1 + v2 + 发布 + 切版本——**唯一写路径，不新造发布事务**。

**候选条件**（全部满足才促进）：PENDING + `effective_at` 非空且 ≤ 今天 + 是该 catalog **最新版本**
+ 有 READY parse_run + 无活动任务 + **该 catalog 最新一条任务不是 FAILED**。最后一条是防重试风暴：
任务 3 次失败进入 FAILED 后停止自动促进，需人工 RETRY（RETRY 变 QUEUED 后活动条件继续挡住，成功后恢复）。

**实现**：`app/services/document_version_publish_gate.py`（`isVersionPublishDue` /
`gatedVersionPublish` / `runGatedIndexAndPublish`，到期判定只算一次）；`runIndexForVersion(writeV1=)`、
`verifyAndPublishIndexRun(deferPointer=)` 默认参数保持既有行为；`GET /documents/{id}/processing`
加性返回 `publishState`（`PUBLISHED` / `AWAITING_EFFECTIVE`）与 `effectiveAt`。

**回退保护**：`_resolveRollbackTarget` 缺省与显式两条路径都排除 **PENDING 版本**的延后批次（显式指定 ⇒ 409），
否则「指针外最新 VERIFIED」会选中未生效批次 ⇒ 提前曝光且 `published_version_id`/索引指针不一致。
**抽取时序**：全量管线只在 `publishDue` 时跑条款抽取；到期由 INDEX_ONLY 发布后补跑（延后期间 0 次 LLM 调用）。

**边界**：同步上传（legacy `ensureSyncVersion`）不 gate（A5/脚本依赖即时发布）；effective 为日期粒度（UTC 日界，
北京时间 08:00 到期）；
到期不重新对账（复用既有发布链）；首次发布即未来生效 ⇒ 指针保持 NULL（v2 fail-closed），到期后才可见。

**已知边界**：`document_worker.py` 800 行（上限边缘）；促进每轮最多 50 个候选；延后版本仍 stamp
`vectorized_at`（列表 UI 暂不展示待生效，`publishState` 目前 API 可观测）。

**冒烟实证（2026-12-05）**：上传 v1（ALPHA）→ 发布；换版 v2（BRAVO，effective +7d）⇒ job SUCCEEDED、
版本 PENDING、指针仍指 v1、`processing=AWAITING_EFFECTIVE`、BRAVO 检索不到；改 `effective_at` 为今天
⇒ ≤60s 自动登记 `INDEX_ONLY` job → SUCCEEDED → v2 PUBLISHED、v1 SUPERSEDED、BRAVO 检索第 1 命中、
ALPHA 不再命中；A5（v2 + corpus-only）逐项等于基线。

## 多证据 / 撤回语义（批 5a，2026-12-06）

**模型**：`:Contract {key: document_id}` -[`EVIDENCED_BY` {documentId, versionId, pageNumber,
blockIds, evidenceHash, 文档维度属性}]-> `:Fact {key: factKey, name, factType, clauseType,
amount, date, counterparty, evidenceCount}`。

- **事实节点跨文档共享**：同一业务事实只有一个 Fact 节点，多份文档各挂一条证据边。
- **事实键** `{contractScope}#{clauseNo}`：合同编号规范化（小写、去空白/`_`、`/`→`-`、保留连字符）
  → 无编号直接 `doc-{document_id}`（文档私有，语义安全）。**不**按 counterparty 跨文档共享
  （同供应商多份独立合同会误并）；无 clauseNo 用候选 id 作 `o{id}`（同文档不同条款不同键）。
- **证据边按 (documentId, versionId) 唯一**：同文档多版本各留证据；旧版候选晚确认不会回写新版锚点。
- **证据边携带文档维度属性**（title/clauseType/amount/date/counterparty）⇒ GRAPH 路引用内容与锚点同源，
  跨密级不会把高密级文档的标题/金额带到低密级引用里；逐字段缺失不回落地隐藏文档（仅整条边全缺
  内容属性的真 legacy 边才回落事实节点）。
- **撤回**：删文档 ⇒ 先 `deleteEvidenceByDocument`（删该文档全部版本证据边、逐边 −1，归零删 Fact）
  **再** `deleteContractNodes`（顺序红线：DETACH 先删边会让计数永不回减）。撤回幂等。
- **发布补偿**：commit/中途失败只删本次新增的那条证据边（按 documentId+versionId 探测/删除），
  预存在的边绝不删；事实属性 `ON CREATE SET`（后续发布不改写既有事实）。事实本次新建也须实时复查
  `evidenceCount`，无证据才删（防 stale 快照误删并发兄弟证据）。
- **listFacts 口径**：只返回 `evidenceCount > 0` 的事实（零证据幽灵事实不进检索），`ORDER BY key` 确定。
- **GRAPH 路检索**：读 `listFacts`（事实 + 证据列表）；ACL **逐证据**判定（catalog 缺失/密级越界/
  `ai_context_enabled` 非 True ⇒ 丢弃该证据），事实无任何可访问证据 ⇒ 不产出（fail-closed，无「取第一条」回落）；
  引用 `sourceRef.object="Fact"`、record_key=事实键、document_id/page 取选中的可访问证据。
- **明确不做**：事实自动仲裁/合并（冲突只 warning）、合同级共享事实、事实版本、双向检索、图谱批次表
  （`graphBatchId` 未写）。

**冒烟实证（2026-12-06）**：两份同合同号（HT-2026-1205-001）合同 PDF → 各自抽取并复核 2.3 条款 ⇒
图里 **1 个 Fact + 2 条证据边（count=2，A/B 两文档）**；删 A ⇒ count=1 仅剩 B、事实保留；删 B ⇒ 事实删除。

## 解析产物清单 / coverage（批 5b，2026-12-07）

**目标**（V0.1 §4/§5）：解析产物（结构化 JSON 快照 + 产物清单）落 MinIO，`document_parse_run`
记录 `artifact_key/artifact_hash/coverage` ⇒ 每次解析运行有**可校验、可下载、可对账**的产物，
复核只改块行、**不重写快照**（快照取不可变 `original_text` ⇒ 哈希稳定）。

**模型**：`documents/{catalogId}/{versionId}/{parseRunId}/{manifest.json, parse.json}`（**文档私有**的
派生数据 ⇒ 删文档必须回收）。`manifest.json` 是清单（条目 + 各自哈希 + coverage + parser/source 元信息）；
`parse.json` 是标准化快照（块级 `blockId/type/order/sectionPath/clauseNumber/text/originalText/
sourceMethod/locator/tableData`）。

**不变量**：
- **哈希即承诺**：读端点返回**被校验过的那份原始字节** ⇒ 下载后按 `artifact_hash` 复算必然成立；
  读取前先查 content-length ⇒ 超大对象**不进内存**（>64MB ⇒ 409）。
- **块行仍是权威**：产物是快照；检索/引用读 PG 块行；产物写失败**降级**（三列 NULL、run 仍 READY、
  warning），不影响解析与检索。
- **源哈希回验**：Worker 解析前用**已读字节**的 SHA-256 比对版本行 sha256 ⇒ 不符即中止
  （原件可能被替换）⇒ 不落 run、不写产物；同步链沿用既有「脱钩即跳过」语义。
- **删除回收**：删文档 ⇒ 先撤证据/图/向量，再按 run 前缀回收产物对象（失败只 warning +
  审计 `_artifactsDeleteFailed`，不阻塞 DB 删除）。
- **重建逐字节一致**：CLI `rebuild` 复用落盘层同源的 `buildStandardizedBlocks` + `generatedAt` 取
  `run.created_time` ⇒ 产物哈希不漂移。

**读取面**：`GET /documents/{catalogId}/versions/{versionId}/runs` 每行带 `artifactKey/artifactHash/
artifactStatus(PRESENT|MISSING)/coverage`；`GET .../artifacts[/{name}]` 返回清单或登记条目
（`?runId=` 可读历史 run；未登记名/`..` ⇒ 400；篡改 ⇒ 409；跨 catalog ⇒ 404）。

**CLI**（`python -m scripts.parse_artifact_admin rebuild|verify|prune --catalog-id <id>`）：
rebuild 重建产物（哈希稳定 + 回填三列）、verify 校验清单/条目哈希（不符 ⇒ 非零退出）、prune 只删
**FAILED** run 的产物（READY/PENDING 保留）。

**冒烟实证（2026-12-07）**：上传合同 ⇒ run 三列齐备（`artifact_key=documents/363/114/98/manifest.json`、
hash 64 位、coverage 为 object）；`GET .../runs` ⇒ PRESENT + coverage；`GET .../artifacts/manifest.json`
⇒ 200 且**下载字节的 sha256 == artifact_hash**（哈希即承诺）；`parse.json` 含块级 `originalText`；
CLI verify ⇒ 通过（exit 0）；删文档 ⇒ MinIO `documents/363/` 由 2 个对象变 0、DB run/catalog 归零。
A5（v2 + corpus-only）逐项等于基线。

## 页内高亮 / REGRAPH（批 5d，2026-12-07）

**页内高亮（按格式分档）**：Office（docx/xlsx/xls/pptx）与 TEXT/MD 渲染 HTML 时给块/行加
`id="blk-{n}"`；锚点端点 `GET /documents/{key}/preview/anchor?versionId=&blockIds=`（ACL 同 `/source`，
未知 id 忽略）返回 `{blockId, anchorId, page, sectionName, paragraphNo, textExcerpt}`；
引用卡片点击分流：锚点端点非空 ⇒ 打开 `/preview?versionId=…#blk-…`（可带 hash 的 URL，非 blob）；
空/失败 ⇒ 静默降级走 blob 原件（`silentErrors` 不弹 toast）。**PDF/图片/HTML 仍是 302 开原件
或空锚点**（服务端无 PDF 渲染器，HTML 消毒嵌入 iframe 无 blk id）——不做区域高亮。

**REGRAPH**：`POST /api/v1/documents/{catalogId}/graph/rebuild`（admin）从**当前发布版本**的
**ACCEPTED 条款候选**重放图谱写入（Contract 锚点 + Fact + EVIDENCED_BY 证据边），**复用批 5a
入图函数**（`publishFactToGraph`）⇒ 幂等（MERGE 命中、计数不增）；Neo4j 预检不可达 ⇒ 503；
逐条失败 ⇒ skipped + warning 返回 200。无迁移。验收口径：不同条款号 ⇒ 各自 1 个 Fact
（2 ACCEPTED 条款 = 2 Fact + 2 边）；同条款跨文档共享才是 1 Fact + N 边。

**批 5a 遗留清理（T6）**：`listClauseNodes` / `deleteClauseNodesByDocumentId` / `deleteClauseNodes` /
`HAS_CLAUSE` 白名单项全删（**Clause label 保留**以不破 GRF-001）；`test_agent_tool_layer_contract` 的
DOCUMENT_ENTITY_LABELS 补 Clause（测试侧既有红修复，正确归类 DWD）。

**冒烟实证（2026-12-07）**：端到端集成 3 用例（docx 真解析 → 锚点端点/预览 HTML；REGRAPH 幂等恢复；
删文档撤回）+ T1 60 绿 + T2 51 绿 + T3 7 绿 + T6 93 绿。

## V1.4 · B01 真实语义召回与版本恢复（2026-12-19）

归档 `Harness/changes/2026-12-17-v14-b01/`（六件套 + `release-fixture.json` /
`topk.csv` / `recall.json` / `collection-contract.json` / `collection-cleanup.csv` /
`handoff-manifest.json` / `recovery.md`）。

### 真实模型语义召回（V1.3「外部待验」项已解除）

V1.3（#225）在**真实 Milvus v2 集合**上证了发布 / 恢复的机械口径，但向量是**确定性
合成向量** ⇒ 语义召回质量未证。V1.4 B01 把向量换成**真实模型**：

| 项 | 实测值 |
|---|---|
| 模型身份 | `omlx` / `bge-m3-mlx-8bit` / 1024 维（`embedding_provider` 激活行；本机 ollama `:11434` **不可用**） |
| 归一化 | 真实向量 **L2 范数 ≈ 1** ⇒ 集合的 **L2** 度量与模型自洽（归一化后 L2 序 ≡ 余弦序） |
| 集合身份 | 逻辑库 `qa_v14b01`（**非 `default`**）+ `document_embeddings_v2`；索引 **HNSW / L2 / M=16 / efConstruction=200** |
| 语义召回 | 固定同义提问 ⇒ 请求 topK=10 / 实际命中 7；**召回分母 = 真值片段数（2）**；**Recall@5 = 1.0**；**漏召 0**；真值排第 1、2 名，用词相近的硬干扰排第 3 名 |

⚠️ 召回率结论**限自撰脱敏语料**（7 行）⇒ 不外推到业务语料。

### 三条易踩的隐性约束（本轮实跑踩到并固化）

1. **批次身份必须等于激活 provider 的 model_name**：`document_index_run.embedding_model`
   写 env 默认名（而非实际 provider 模型名）⇒ 检索侧身份闸（`_filterHitsByEmbeddingIdentity`）
   **fail-closed 丢批次** ⇒ 集合里行是有的、交付面却零命中（典型「存储可见 ≠ 交付有效」）。
2. **换版版本必须在上一版发布之后登记**：指针 CAS 的版本守卫取 `MAX(document_version.id)`
   ⇒ 先登记 v2.0 再发 v1.0，v1.0 批次会被**版本守卫**拦下（`published=False`），
   而不是被对账拦下 ⇒ 换版顺序与生产一致。
3. **flush 超时 ≠ 写失败**：必须**先读回核验**（查 → 补 flush → 再查），
   **禁止**假定失败直接重复写入 —— 重插在 flush 边界竞态下会产生同一 `vector_id` 的两行
   ⇒ 「多出片段」检测会让该批次永远对不上账。

### HNSW 调用清点（6 处，全部走统一函数）

`hnswSearchParams`（`ef=max(64, limit)`，`metric_type=L2`）是唯一的 HNSW 参数构造点；
新增静态守卫（AST）禁止绕过：

| # | 位置 | 集合 |
|---|---|---|
| 1 | `milvus_client.py::searchQueryEmbedding` | `query_embeddings` |
| 2 | `milvus_client.py::searchWikiPageChunks` | `wiki_page_embeddings` |
| 3 | `milvus_search.py::_searchCollection` | 本体知识集合 |
| 4 | `milvus_registry_v2.py::_searchV2Collection` | 语义发布注册表 |
| 5 | `milvus_document_search.py::searchDocumentChunks` | `document_embeddings`（v1 现役） |
| 6 | `milvus_document_search.py::searchDocumentChunksV2` | `document_embeddings_v2`（v2 底座） |

### 交接给 A01 / B02 / C01 / B03 的版本清单

`Harness/changes/2026-12-17-v14-b01/handoff-manifest.json`（契约 `v14-b01-version-manifest-v1`）：
版本状态口径 + 索引身份口径（chunk_id `v{version_id}r{run_no}s{seq:04d}` / vector_id
`i{index_run_id}s{seq:04d}`）+ 本轮实际版本对 + 5 步复跑配方。

## 明确不做 / 后续

Milvus 工步/缺陷/检验片段与问答闭环（2b-iii-c）、发布确认与业务生效日期校验、LLM 辅助版式/字段
识别、OFD/印章/邮件（盲区 ★）、完整复核工作台（批量队列/多文档/权限分级）、BIFF8 原生绘图提取器、
大表行段切块、CANDIDATE 自动过期、MinerU 第三候选、B4 样板去重（批 3 后）、复核门控主链
（2b/3 演进）、v1 集合下线与双读迁移收尾（批 3c/后续——v1/v2 双写维持至 v2 观察期结束，v1 删除
不在本批）。批 4a 已交付 C1 合同条款抽取试点；批 4b 已交付多模态（PPT 图片/OCR 通用化/扫描页图片）；
视觉 LLM 图片描述、以图搜图、图片内表格结构化、音视频仍不做。

## 关联

- 批次设计：`docs/superpowers/specs/2026-11-2*-{document-pipeline-batch0,document-version-batch1,document-parse-batch2a,pdf-engine-batch2b}-design.md`；
  格式/作业指导书：`docs/superpowers/specs/2026-11-30-format-adapters-batch2bii-design.md`、
  `2026-11-30-excel-workinstruction-batch2biii-design.md`、
  `2026-12-01-workinstruction-association-batch2biiib-design.md`、
  版本化向量底座：`docs/superpowers/specs/2026-12-02-batch3a-versioned-vector-foundation-design.md`
- 盲区分析：`docs/analysis/QA-System_文档上传解析_设计稿之外盲区分析_2026-11-28.md`
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md`
- V0.2 作业指导书方案：`docs/1125/QA-System_Excel作业指导书统一解析方案_V0.2.md`
- A5 基准用法：`backend/scripts/eval/run_eval.py --help`
