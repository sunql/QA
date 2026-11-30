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
| A5 | 检索评估基准：合成语料 40 篇 + golden 60 用例 + 五项指标门槛 + `run_eval.py` + 只读页 | ✅ 已合 main（首跑基线 hit@3=0.982） |
| 批 2b-i | PDF 引擎对决（Docling vs PaddleOCR sidecar）+ 逐页路由 + B3 打标 + B2 表格双表征 | 🔵 设计定稿（本文「引擎」节） |
| 批 2b-ii | Word 表格 / Excel locator / PPT 适配器 | ⬜ 待 2b-i |
| 批 3 | Milvus v2（版本化集合）+ index_run + 回退 + 双读迁移 | ⬜ |

## 数据模型（迁移 0175-0178）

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

## 引擎（批 2b-i 设计，待实施）

- **形态**：独立 sidecar 容器 `qa-parse-engine`（Docling + PaddleOCR 两候选并存，HTTP `/parse`）；
  backend/worker 逐页路由——文字层页直抽、无文字页调引擎、sidecar 不可达降级 pytesseract。
- **预算**：单页 OCR 20s / 文档总 600s / 页数 400 / DPI 150 可配。
- **路由开关**：`PARSE_ENGINE_URL`（默认空 = 现状行为）+ `PARSE_ENGINE_NAME`（对决胜者）。
- **对决判定**（事先写死）：五维（hit@3/MRR/页命中率 + CER + 表格还原 + 耗时）；
  平局规则 hit@3 → CER → 耗时；败者代码保留在镜像（回滚用）。
- **B3**：页眉页脚 `is_boilerplate` 打标（跨页重复率 >60% + 页首尾 10% 区域 + <80 字符），切分排除。
- **B2**：表格双表征——`table_data` JSONB（展示/证据）+ 行级化 `table_row` 块（向量检索）。

## 明确不做 / 后续

Word/Excel/PPT（2b-ii）、MinerU 第三候选、OFD/印章/邮件（盲区 ★）、B4 样板去重（批 3 后）、
C1 合同要素抽取（批 4 前置）、复核门控主链（2b/3 演进）、Milvus v2（批 3）。

## 关联

- 批次设计：`docs/superpowers/specs/2026-11-2*-{document-pipeline-batch0,document-version-batch1,document-parse-batch2a,pdf-engine-batch2b}-design.md`
- 盲区分析：`docs/analysis/QA-System_文档上传解析_设计稿之外盲区分析_2026-11-28.md`
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md`
- A5 基准用法：`backend/scripts/eval/run_eval.py --help`
