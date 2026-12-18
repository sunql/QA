# C01 · PDF 真实语料与超时恢复 —— 任务台账（tasks）

> 分支 `feat/v14-c01`（基点 `origin/main` @ `712dc73a`）· 提交 `a2b25250` + `84502886`（代码）
> 工作区 `.worktrees/v14-c01` · 专用测试库 `qa_metadata_test_v14c01`（localhost:5433，alembic head `0218`）
> 真实引擎 `qa-parse-engine`（Paddle 3.7.0，共享栈，只调用不重配）
> 隔离：`TEST_NEO4J_URI=bolt://localhost:7688` · `MILVUS_DB_NAME=qa_v14c01`（本包不写 Milvus）

## 1. 执行清单（任务书 §3 逐项）

| 编号 | 任务书要求 | 状态 | 改动/产物 | 证据 |
|---|---|---|---|---|
| **C01.01** | 脱敏合同、双栏说明、扫描件、跨页表格、图纸批注分层，逐页标注真值及文件哈希；合成和真实分开统计 | **部分满足**：分层真值 + 哈希已交付（A05 原文真值，32 份：synthetic 30 + real_copy 2，sha256 逐份）；**授权脱敏业务件缺失 ⇒ business 组外部待验**（U5） | `backend/scripts/eval/a05_page_region_truth.py`（新）、`Harness/changes/2026-12-17-v14-c01/a05-truth/a05_page_region_truth.json` | 生成命令 + 退出码见 `verification.md` §2.1；扫描/跨页/图纸/混排分层由 V1.3 合成集承载（五组），真实副本覆盖**文字层 + 表格 + 卡片版面**两份 |
| **C01.02** | 按同一批样本比较旧版与候选，定位重叠文本重复、双栏错序和表头误拼，按失败页补最小修复 | **完成（定位 + 最小修复 + 复跑验证）** | `pdf_table_recovery.py`（MIN_TABLE_COLUMNS 2 + 相邻页合并约束）、`document_parser_routing.py`（页级表头守卫）、`test_v14_c01_table_guards.py`（6 例） | 真实副本实跑定位三类（design.md §4 表）；修复后宣传册 4 页 chars=基线、p2 顺序恢复；同批合成集新旧对照 = `page-diff.csv`（verification.md §2.4/§2.5） |
| **C01.03** | 现有重试路径注入页级超时，复跑失败区域并核对已成功页不重写、失败页可见、原始坐标不丢 | **完成（机制 + 超时演练）** | `document_region_service.retryFailedRegions`（逐区域调用、预算=pageTimeoutS、无产出⇒显式 error、不熔断后续区域）、`test_v14_c01_timeout.py`（4 例） | 单测锁三点（成功区域不重发/显式 error/原页坐标）；真实引擎超时演练见 verification.md §2.6 |
| **C01.04** | 把两版文件送 B01 隔离发布，核 A03 引用、导出与旧版本回查。交付未支持版式清单 | **本包侧完成；B01/A03 联验 = 外部待验** | 两版产物（parsed.json + parsed-baseline.json + page-diff.csv）、`unsupported-layouts.md`（U1–U6） | 交接清单见 summary.md §4；A03 引用/导出/旧版本回查需 B01 版本指针就位后联验 |

## 2. 验收矩阵（任务书 §4 逐项）

| 用例 | 条件与动作 | 状态 | 依据 |
|---|---|---|---|
| C01-C01 | 清晰扫描、混排、表格、图纸；真值与分母分别报告，目标各 ≥95%，无真实样本单列 | **合成件达成 / 业务件 BLOCKED（无授权样本）** | 合成五组逐组数字见 quality-report.md；真实列 = 两份产品材料副本（real_copy，机制口径）；business 列空 + 原因 |
| C01-C02 | 所有输入页：页状态覆盖 100%，静默丢页 0 | **达成（两份真实副本 20/20 页 + 合成 54/54 页）** | real2 parsed.json statuses 全 complete、无缺证据页；合成集 statuses 覆盖 100% |
| C01-C03 | 跨页同表和邻接异表：不漏行不误拼，逐格核对 | **合成件达成；真实件部分（U2 登记不修）** | 合成跨页表 3+2=5 行无漏、异表独立（既有 C05 用例 + 本轮复跑）；手册 p8/p9 真续表合并正确；p10/p11 同表头异表仍合并（结构不可判，rowPages 不串页） |
| C01-C04 | 部分 OCR 超时重跑：无重复块，坐标能复核 | **达成（机制 + 真实引擎演练）** | test_v14_c01_timeout.py 4 例 + 超时演练（verification.md §2.6）；重试块 bbox 落原页目标框内 |

**回归边界核对（任务书 §4）**：清晰扫描 ≥95%（合成 scan 组 1.0000）、页状态覆盖 100%、
静默丢页 0、相邻异表不误拼（同页/隔页已修；同表头相邻页异表 = U2 登记）、
跨页同表不漏行、逐格真值可回查（cells.jsonl）。

## 3. 未执行 / 外部待验项（不掩盖）

| 项 | 状态 | 原因 | 复跑命令 / 责任方 |
|---|---|---|---|
| business 组真值与准确率 | BLOCKED | 无授权脱敏业务样本 + 人工标注 | 责任方 D01/A01 提供样本后：`python -m scripts.eval.a05_page_region_truth --real <业务件> --out ...` + `run_pdf_region_eval` |
| B01 隔离发布 + 版本指针 | 外部待验 | B01 独占发布面 | B01 接收两版产物后按 rollback.md §2 联验 |
| A03 引用 / 导出 / 旧版本回查 | 外部待验 | 依赖 B01 版本指针 | A03 用 a05-truth 的 locator 契约对表核对 |
| D10 V34 实际行为同步 | 待交接 | 交接物齐备后同步 | summary.md §4 列名接收方 |
