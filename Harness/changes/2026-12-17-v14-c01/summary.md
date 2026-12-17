# C01 · PDF 真实语料与超时恢复 —— 总结

> 2026-12-18 · 分支 `feat/v14-c01`（基点 `origin/main` @ `712dc73a`）
> 代码提交：`a2b25250` + `84502886`（+ 归档提交）
> 专用测试库 `qa_metadata_test_v14c01`（5433，head `0218`）· 真实引擎 `qa-parse-engine`（Paddle 3.7.0）

## 1. 一句话

V1.3（#227）的合成集 99.97% 只作历史记录；本轮**首日交付 A05 原文真值**
（32 份：synthetic 30 + real_copy 2，字段对齐 A03 locator 契约）、在**两份真实
副本（仓库既有提交 `17a67abd` 的产品宣传册 4 页 + 系统手册 16 页）上实跑定位
三类候选版回归并最小修复**（整页吞没 / 卡片版面错序 / 跨页误拼）、给重试路径
**注入页级超时**（单区域超时不拖垮其余区域与整档预算）。

## 2. 改了什么（文件 + 符号）

| 文件 | 改动 |
|---|---|
| `backend/app/services/document_region_service.py` | `retryFailedRegions`：每个失败区域**单独**一次引擎调用、预算 = 页级 `pageTimeoutS`（不再沿用整档 `docTimeoutS`）；单区域无产出 ⇒ **显式 error**（失败可见）；后续区域继续（逐区域降级，不熔断） |
| `backend/app/services/pdf_table_recovery.py` | `MIN_TABLE_COLUMNS` 1→2（1 列装饰框不认为表）；`mergeCrossPageTables` 加**相邻页**约束；+`pageTablesHaveHeader`（页级守卫谓词） |
| `backend/app/services/document_parser_routing.py` | `_appendRecoveredTables`：页内任一网格无表头 ⇒ 整页保守回退文字层（不产表块） |
| `backend/scripts/eval/a05_page_region_truth.py`（新） | A05 原文真值交付物构建（页码/区域/文本 + sha256，locator 契约对齐） |
| 测试 | +`test_v14_c01_a05_truth.py`（5 例）/ +`test_v14_c01_timeout.py`（4 例）/ +`test_v14_c01_table_guards.py`（6 例） |

## 3. 超时恢复的实际行为（C01-C04 结论）

**机制**（单测锁定，`test_v14_c01_timeout.py` 4 例）：
- 重试粒度 = (页号, 区域框)；已成功区域**绝不重发** ⇒ 成功块不重复、已成功页不重写；
- 每个失败区域独立调用，预算 = `pageTimeoutS`（默认 20s ⇒ 客户端读超时 2×pageTimeoutS）
  ⇒ 单区域超时最多占用自己的页级预算，**不拖垮其余区域的重试**，也不耗整档预算；
- 重试仍失败 ⇒ `error` 显式保留 ⇒ 页状态照常 `partial`（**失败页可见**，不静默）；
- 重试块 bbox 经 `mapEngineBboxToPage` 逆变换回**原页归一化坐标**（**原始坐标不丢**，可复核）。

**真实引擎超时演练**（混合样本 `P003-mixed-01`，client 侧注入 `pageTimeoutS=1`，
完整输出 `parsed-artifacts/timeout-drill.log`）：
- 正常 OCR：2/2 区域成功（块带原页归一化 bbox）；
- 超时注入：每个失败区域**单独一次调用**、单页读超时 2×pageTimeoutS ⇒ 两次调用
  各 ~2s 处 ReadTimeout，**每个区域显式 error**（blocks=0，页状态 partial 可见），
  总耗时 4.0s（按区域数线性有界）⇒ 单区域超时不拖垮其余区域；
- 成功区域不重写：previous 保留 1 个成功区域 ⇒ 只重发失败区域（1 次调用），
  成功块原样保留。
- **结论：已成功页不重写 / 失败页可见 / 原始坐标不丢 三点全部实测成立。**

## 4. 交接物与接收方

| 交付物 | 路径 | 接收方 |
|---|---|---|
| **A05 原文真值** | `a05-truth/a05_page_region_truth.json` | **A05**（消费方式见 §5） |
| 同批新旧对照 | `parsed-artifacts/synthetic-page-diff.csv`（54 行/变化 12，全在 table 组）+ `real-copy-page-diff.csv`（20 行/修复后宣传册逐页 same）+ 两套 manifest | B01（隔离发布两版文件） |
| 逐格核对 | `cells.jsonl` | A03（结构核对）、D07 |
| 分组质量报告 | `quality-report-synthetic.md` | A05（质量边界） |
| 未支持版式清单 | `unsupported-layouts.md`（U1–U6） | A03 / B01 / D07 |
| V34 实际行为 + 源码定位 + 回归 | `v34-d10-sync.md` | **D10** |
| 真实副本 | 仓库既有 `宣传册-QA-System商业介绍.pdf` / `系统简介.pdf`（提交 `17a67abd`，sha256 见真值文件） | B01 / A05 |

## 5. A05 怎么消费原文真值

1. 读 `a05-truth/a05_page_region_truth.json`，按 `sampleId` 取 `pages[]`；
2. **页码**：`pages[].pageNo`（1-based）—— 引用定位的 `page` 以此为准，**不虚构**；
3. **区域**：`pages[].regions[].pdfRegion`（`[x0,y0,x1,y1]`，归一化 0..1，左上原点）
   + `coordSystem="normalized-0-1-top-left"` —— 与 A03 locator 契约
   （`document_evidence_service.COORD_SYSTEM_PDF_NORMALIZED`）同口径，直接拼：
   `{"kind":"pdf","page":pageNo,"pdfRegion":[...],"coordSystem":"normalized-0-1-top-left"}`；
4. **真值可信度分级**（`truthBasis` / `truthStatus`）：
   - `synthetic`（truthBasis=construction）：文字 + 表格单元格 + 区域文本全部
     `asserted`（构造即真值）⇒ 可作回归判据；
   - `real_copy`（truthBasis=text_layer）：页文本 = 作者内嵌文字层（非 OCR 输出）；
     区域只给**几何框**（`truthStatus=needs_human_annotation`，文本置空）⇒
     只用于页码/位置核对，区域文本判读不可用；
   - `business`：**本批缺失**（无授权样本）—— 业务准确率口径不得引用本文件冒充；
5. 与解析产物对照：`parsed-artifacts/real-copy-parsed-candidate.json`（候选版）
   + `real-copy-parsed-before-fix.json`（修复前）+ `real-copy-parsed-baseline.json`
   （旧策略）⇒ A05 按 `statuses` 核对每页状态。

## 6. 能否交接 / 能否验收 / 是否可启用（逐项）

| 项 | 判定 | 依据 |
|---|---|---|
| C01.01 真值交付 | **可交接**（synthetic + real_copy 32 份；business = BLOCKED 待授权样本） | a05-truth/ + tasks.md §3 |
| C01.02 定位 + 最小修复 | **可交接、可验收**（三类定位 + 修复 + 真实副本复跑验证） | design.md §4 / verification.md §2.4–2.5 |
| C01.03 页级超时 | **可交接、可验收**（单测 + 真实引擎演练） | verification.md §2.6 / §3 |
| C01.04 两版送 B01 + 版式清单 | **本包侧可交接**；B01 发布与 A03 引用联验 = 外部待验 | unsupported-layouts.md / tasks.md §3 |
| 整包启用（候选版路由） | **可启用**（本地 146 绿 + 真实副本机制验证；发布切换由 B01/发布负责人授权，本包不代签） | verification.md §2.3 |

## 7. 遗留与下一动作

- L1（沿 V1.3）：授权脱敏业务件缺失 ⇒ business 组真值/准确率待 D01/A01；
- L2：手册 p10/p11 同表头相邻异表结构不可判（U2，rowPages 不串页，登记不修）；
- L3：B01 隔离发布 + A03 引用/导出/旧版本回查联验（接收方 B01/A03）；
- L4：多栏几何重排器不做（U3，按页登记错序件）。
