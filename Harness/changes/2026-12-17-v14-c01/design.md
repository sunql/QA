# C01 · PDF 真实语料与超时恢复 —— 设计（design）

> 2026-12-18 · 分支 `feat/v14-c01`（基点 `origin/main` @ `712dc73a`）
> 提交：`a2b25250`（C01.03 页级超时 + A05 真值脚本）+ `84502886`（C01.02 三类误检最小修复）

## 1. 与 V1.3 (#227) 的关系

V1.3 已交付：表格恢复先于区域 OCR 的收尾链、页状态四态（complete/partial/blank/failed）、
按（页, 区域）重试、真值模型 v2、分组质量口径、30 份合成样本集（99.97%，只作历史记录）。
V1.4 不重写这些；增量只有四件事：

| V1.4 项 | 内容 | 性质 |
|---|---|---|
| C01.01 | 首日交付 **A05 原文真值**（页码/区域/文本，对齐 A03 locator 契约）+ 真实副本机制验证 | 交付物 |
| C01.02 | 同批样本旧版 vs 候选比较，定位**重叠文本重复 / 双栏错序 / 表头误拼**，按失败页最小修复 | 代码（最小修复） |
| C01.03 | 现有重试路径**注入页级超时**；核对已成功页不重写、失败页可见、原始坐标不丢 | 代码 |
| C01.04 | 两版文件送 B01 隔离发布（外部协作）+ **未支持版式清单** | 交接物 |

## 2. A05 原文真值交付物（首日优先）

`scripts/eval/a05_page_region_truth.py` 产出单一 JSON，A05 直接消费：

```
locatorContract = {"kind": "pdf", "page": "1-based",
                   "pdfRegion": "[x0,y0,x1,y1] normalized 0..1, top-left origin",
                   "coordSystem": "normalized-0-1-top-left"}
samples[] = {sampleId, file, sha256, corpusKind, truthBasis, pageCount,
             pages[] = {pageNo, text, tables[], regions[] = {kind, text,
                        truthStatus, pdfRegion, coordSystem}, coordSystem,
                        truthStatus, blank}}
```

- **字段与 A03 locator 契约对齐**：`pdfRegion` + `coordSystem` 与
  `document_evidence_service.COORD_SYSTEM_PDF_NORMALIZED`（`normalized-0-1-top-left`）
  及 `document_parse_persistence` 落盘的 `locator["pdfRegion"]` 同口径；
  A05 拼 locator：`{"kind":"pdf","page":pageNo,"pdfRegion":[...],"coordSystem":"normalized-0-1-top-left"}`。
- **真值来源三级**（不虚构）：
  - `synthetic`（30 份 V1.3 样本集）：构造即真值，`truthStatus=asserted`；
  - `real_copy`（宣传册 4 页 + 系统手册 16 页，**仓库既有提交 `17a67abd`**）：
    页文本 = 作者内嵌文字层（复用生产探针 `extractTextLayerPerPage`，非 OCR 输出）；
    区域框 = 版面量测几何（`detectPageRegions`，非识别输出）；区域文本**置空**，
    `truthStatus=needs_human_annotation`；
  - `business`（授权脱敏业务件 + 人工标注）：**外部待验**（V1.4 仍无授权来源，
    如实登记，不合成替代）。

## 3. C01.03 重试路径页级超时

**改动前**：`retryFailedRegions` 把所有失败区域裁成**一份**多页 PDF 一次送引擎，
重试预算 = 整档 `docTimeoutS`（默认 600s）——单区域重试可挂住整档预算，
且一次引擎不可达 ⇒ 全部失败区域同时放弃。

**改动后**（`document_region_service.retryFailedRegions`）：
- 每个失败区域**单独**一次引擎调用，重试预算 = **页级** `pageTimeoutS`
  （`docTimeoutS=pageTimeoutS` ⇒ 客户端读超时 = 2×pageTimeoutS）；
- 单区域调用不可达 / 无产出 ⇒ 该区域**显式 error**（失败页可见），**后续区域继续**
  （逐区域降级，不熔断整批）；
- 返回形状不变（只含重试结果）⇒ 调用方 `document_parser_routing._appendRegionBlocks`
  与页状态标注链**零改动**（已成功页不重写由「只送 error 区域」保证）。

## 4. C01.02 三类误检的最小修复（真实副本实跑定位）

真实副本 20 页经完整路由链（真实 Paddle sidecar）实跑，定位三类候选版回归，
逐类最小修复（`84502886`）：

| 类 | 真实副本证据 | 根因 | 最小修复 |
|---|---|---|---|
| 整页吞没（≈重叠文本重复的前兆） | 宣传册 p1/p3/p4：整页文字进**单个表头格**（blocks=1） | `MIN_TABLE_COLUMNS=1` 把设计版面的整页装饰框判成 1 列大表 | `MIN_TABLE_COLUMNS` 1→2（1 列网格不认为表） |
| 卡片版面错序（双栏错序实例） | 宣传册 p2：表外文字（页面下方图示）排到 ①–⑥ 卡片**之前**，与视觉顺序相反 | 无表头 2×2 卡片网格被当表替换页块 ⇒ 「表外文字在前、卡片在后」 | `pageTablesHaveHeader` 页级守卫：任一网格无表头 ⇒ 整页保守回退文字层 |
| 跨页误拼（表头误拼） | 手册 p10/p11、p13/p14、p14/p15 跨页合并；同页/隔页同表头异表也会被拼 | 合并只看「列数 + 表头签名」，无页邻接约束 | 合并加**相邻页**约束（`candidate.sourcePages[0] == previous.sourcePages[-1] + 1`） |

**修复后复跑**（真实引擎，`/tmp/v14c01/run/real2`）：
- 宣传册 4 页 tables=0、chars 与旧版基线**逐页相等**（497/847/721/294）⇒ 内容零丢失、
  阅读顺序 = 内容流顺序（p1/p2 已抽样核对 y 坐标，与视觉顺序一致）；
- 手册真跨页续表保持合并（p8/p9、p13/p14、p14/p15），行级 `rowPages` 全部指向物理页。

## 5. 已知边界（不掩盖）

- **p10/p11 同表头相邻异表**（手册「典型问法示例」表 + 知识指令示例表）：
  列数相同 + 表头相同 + 页边界几何（表断在页尾、续在页首）**全部满足**，
  结构上不可与真续表区分 ⇒ 仍会合并。行级 `rowPages` 仍指向各自物理页 ⇒
  证据链不串页；逻辑表层级的误拼**登记不修**（见 unsupported-layouts.md U2）。
- 页边界几何（表断在页尾 ≥0.85h / 续在页首 ≤0.15h）**没有**纳入合并判据：
  V1.3 合成续表样本画在页首附近（top≈0.13 / bottom≈0.22），强加几何会
  击穿 C05「跨页同表不漏行」验收 —— 几何只做辅助证据，不做判据。
