# C01 · P0-03 PDF 表格恢复与混排验证 —— 基线（baseline）

> 2026-12-16 · 分支 `feat/v13-c01-p0-03`（基点 `origin/main` @ `3271b723`）
> 工作区 `.worktrees/v13-c01` · 专用测试库 `qa_metadata_test_v13c01`（5433，head `0216`）
> `TEST_NEO4J_URI=bolt://localhost:7688` · `MILVUS_DB_NAME=qa_v13c01`
> 真实引擎：`qa-parse-engine`（Paddle sidecar，`qa-system_default` 网络）

## 1. 复用到的既有实现（不重复发明）

| 组件 | 路径 | 复用方式 |
|---|---|---|
| 区域路由（批 2） | `backend/app/services/pdf_region_router.py` | **直接复用**（`detectPageRegions` / `isDuplicateOfNativeText` / `mapEngineBboxToPage` / `normalizeTextForCompare`） |
| 区域裁剪（批 2） | `backend/app/services/pdf_region_crop.py` | **直接复用**（`bakePageRotations` 旋转烘焙 + `buildRegionCropPdf`） |
| 区域编排（批 2） | `backend/app/services/document_region_service.py` | **复用**并**扩展**（新增 `retryFailedRegions`） |
| 页级路由 | `backend/app/services/document_parser_routing.py` | **扩展**（接入表格恢复 + 区域重试 + 页状态） |
| 表格双表征 | `backend/app/services/document_table_blocks.py` | **不动**（本包产出的 `table_data` 形状兼容：仍有 `header` / `rows`） |
| CER 口径 | `backend/scripts/eval/duel_metrics.py` | **直接复用**（`normalizeForCer` / `editDistance` / `characterErrorRate`） |
| 页眉页脚打标 | `backend/app/services/document_boilerplate.py` | **不动**（C01 的页眉可追踪性由它保证） |

## 2. 起点现状（批 2 归档的实测结论）

批 2（`Harness/changes/2026-12-15-p0-03-batch2/verification.md` §2.1）：

| 组 | 页数 | 真值字符 | 加权准确率 (1−CER) | 对 95% 门槛 |
|---|---:|---:|---:|---|
| text 纯文字 | 12 | 768 | 1.0000 | ✅ |
| scan 纯扫描 | 12 | 366 | 0.9727 | ✅ |
| mixed 图文混排 | 12 | 705 | **0.8695** | ❌ |
| table 跨页表格 | 12 | 288 | **0.3750** | ❌ |
| drawing 图纸批注 | 6 | 180 | **0.4333** | ❌ |
| 合计 | 54 | — | 0.8336 | — |

**但这组数字不能代表真实业务准确率**（本轮查实，§3）⇒ 它只是**回归基线**。

## 3. 起点缺陷（本轮查实，含证据）

### 3.1 合成语料**没有**触发被测能力

同口径能力覆盖量测（pdfplumber 逐页 `find_tables()` / `images`）：

| 组 | 旧合成集：表 / 有内容表 / 图片 | 判定 |
|---|---|---|
| table | **0 / 0 / 0** | 表格组**不是表**（`drawString` 纯文本行，无网格线）⇒ **T05 从未被测过** |
| drawing | 6 / **6** / **0** | 图纸组**没有图** ⇒ 「批注单独裁剪 / 正文与注释并存」从未被测过；且图形被误检出 6 张「有内容的表」 |

⇒ 「表格 37.5% / 图纸 43.3%」衡量的是**构造噪声**，不是引擎能力。

### 3.2 真值与渲染内容不一致

批 2 的表格组真值写「附件 1 …」，页面实际渲染「样本 P003-table-01 附件 1 …」
⇒ CER 分子里含**构造时漏掉的常量前缀**。

### 3.3 批注图不可读

批 2 的批注用 Pillow **默认位图字体**（11px）画在 700×160 的图上再缩到 250×57pt
⇒ 有效笔画高度 ≈ 1.5px ⇒ **任何** OCR 引擎都读不出来 ⇒ 「混排 86.95%」的上限
被语料本身锁死。

### 3.4 旧链路把图形当表

批 2 图纸组的矢量矩形 + 图内文字被 pdfplumber 检出为**有内容的表** ⇒ 旧链路
（`_parsePdfWithPdfplumber` 的 `extract_tables`）会把**图形渲染成 markdown 表格**
混进正文。

## 4. 与评估点的差异（V1.3 C01 要补的）

| 编号 | 批 2 状态 | 本轮补什么 |
|---|---|---|
| T01 取样标注 | 部分满足（合成件） | 语料**重建**（真表 + 光栅批注）+ 真值 v2（单元格 / 坐标）；**业务集仍缺**（外部待验） |
| T02 基线重放 | 部分满足 | 同口径新旧策略对照（`page-diff.csv`） |
| T03 区域路由 | 完成 | 复用，不改 |
| T04 合并去重 | 完成 | 复用，不改 |
| **T05 恢复表格** | **未完成** | **本轮实现**（行列边界 / 跨行跨列 / 跨页续表 / 旋转页 / 图形误检） |
| T06 异常处理 | 部分满足 | 四态页状态 + 单页按区域重试 + 发布判据 |
| T07 质量验收 | 不通过 | 分组 + **结构线**（不以文字分数替代结构检查） |
| T08 集成交接 | 部分满足 | 新旧差异 + 脱敏定位截图 + 交接文件 |

## 5. 环境事实（实测）

- 引擎 sidecar `qa-parse-engine` healthy；容器内以 `http://qa-parse-engine:8100` 访问
  （宿主**不可达**该端口 ⇒ 实跑必须在 `qa-system_default` 网络内的容器里跑）；
- `qa_metadata_test_v13c01` 已存在，alembic head `0216`；
- Neo4j 测试实例 `qa-neo4j-test`（7688）；**未触碰** 7687 的生产实例；
- Milvus 逻辑库 `qa_v13c01`（本包**不写** Milvus，仅登记隔离名）。
