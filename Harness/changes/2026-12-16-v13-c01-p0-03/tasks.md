# C01 · P0-03 PDF 表格恢复与混排验证 —— 任务台账（tasks）

> 分支 `feat/v13-c01-p0-03`（基点 `origin/main` @ `3271b723`）· 提交 `d63dfc18` + `35731574`（代码）
> 专用测试库 `qa_metadata_test_v13c01` · 真实引擎 `qa-parse-engine`（Paddle）

## 1. 逐项执行清单（任务书第 3 节）

| 编号 | 任务书要求 | 状态 | 改动文件 | 证据 |
|---|---|---|---|---|
| **C01.01** | T01 取原 30 份 54 页合成集作基线；另建经授权的脱敏业务集，按五组列每页文字、表格单元格、图片批注与坐标真值，保留失败页 | **部分满足（合成部分完成；业务集外部待验）** | `backend/scripts/eval/pdf_region_samples.py`（新）、`pdf_region_truth.py`（新）、`pdf_region_corpus.py`（重构） | 30 份/54 页重建（真表 + 光栅批注）；真值 v2（表格单元格 + 区域坐标）；manifest 增 `cell_count`/`region_count`/`corpus_kind`。**业务集无授权来源 ⇒ 待 D01/A01 提供授权夹具**（`baseline.md` §3 记录旧语料的三处失真） |
| **C01.02** | T05 优先恢复行列边界、跨行跨列和页眉，按列对齐及相邻页表头判断续表；重复表头不入数据，列不兼容拆表，跨页保留每个来源页框 | **完成** | `backend/app/services/pdf_table_recovery.py`（新）、`document_parser_routing.py` | `test_pdf_table_recovery.py`（12 例）+ `test_c05_*`（3 例）；`page-diff.csv` 的 `new_tables` 列 |
| **C01.03** | T02–04 补旋转与缩放逆变换，同位置同文字去重，不同位置同值不能丢；图纸批注单独裁剪，原生正文与扫描注释并存，坐标还原到原页 | **完成（复用批 2 的旋转/去重；本轮补图纸组光栅批注与坐标还原）** | `pdf_table_recovery.py`（旋转逆变换 + 作者空间坐标）、`pdf_region_samples.py`（图纸组补光栅批注） | `test_pdf_table_recovery.py::test_rotated_page_*`；混排组两处同值均在产物中（`parsed.json` 的 mixed 页文本含两行 `金额 …`） |
| **C01.04** | T06 枚举空白、部分、失败、完成等实际页状态；单页失败按版本和区域重试，成功块不重复，未通过候选不得发布 | **完成（发布指针接线 = 外部待验 B01）** | `backend/app/services/pdf_page_status.py`（新）、`document_region_service.py`（`retryFailedRegions`）、`document_parser_routing.py`（`status` 字段） | `test_pdf_page_status.py`（8 例）、`test_pdf_region_retry.py`（3 例）、`test_c06_*`（3 例）；逐页 `status` 落在 `parsed.json.statuses` |
| **C01.05** | T07 固定归一化和分母，按组汇总 1−总编辑距离/参考字符总数，空白页单独审；另测合并单元格、行列和跨页准确性，不以文字分数替代结构检查 | **完成** | `backend/scripts/eval/pdf_region_group_metrics.py`（新）、`pdf_region_metrics.py`（复用） | `quality-report.md`（分组文字线 + 结构线）、`cells.jsonl`（逐格） |
| **C01.06** | T08 输出新旧差异、真实引擎配置和脱敏定位截图；联 B01 切回原版，撤权后预览拒绝且不输出截图 | **部分满足（差异 + 配置 + 截图完成；B01 换版与撤权预览 = 外部待验）** | `backend/scripts/eval/run_pdf_region_eval.py`（新旧对照）、`pdf_region_screenshots.py`（新） | `page-diff.csv`、`screenshots.csv` + PNG；**B01 换版**：B01 未交付版本状态 ⇒ 待验；**撤权预览（C07）**：属 D05/D07 权限面 ⇒ 本包不越界 |

## 2. 验收矩阵逐项（任务书第 4 节）

| 编号 | 输入与验收要求 | 状态 | 依据 |
|---|---|---|---|
| P0-03.C01 | 纯文本含页眉 ⇒ 正文不重复且可追踪页眉 | **复验通过** | text 组加权准确率 1.0000；页眉由既有 `document_boilerplate` 打标（不删除、只标记） |
| P0-03.C02 | 文字页嵌扫描批注 ⇒ 两个区域均有内容与位置 | **复验通过** | mixed 组：原生正文 + 区域 OCR 文本均在产物中，且带归一化框 |
| P0-03.C03 | 旋转页与双栏 ⇒ 原页定位正确，顺序符合人工标注 | **复验通过（旋转）** | 旋转样本的表结构与框与未旋转样本**逐项一致**（`test_rotated_page_*`）；**双栏未覆盖**（合成语料无双栏样本）⇒ 部分 |
| P0-03.C04 | 原生文字与 OCR 重叠 ⇒ 同一区域仅一个有效块 | **复验通过（复用批 2 判据）** | `isDuplicateOfNativeText`（坐标重叠 + 文本相似 + 关键值一致）未改动；`test_document_region_service.py` 全绿 |
| P0-03.C05 | 跨页表头重复、不同表相邻 ⇒ 续表正确、独立表不合并 | **本轮完成** | `test_c05_cross_page_table_is_stitched`；产物里跨页表 `sourcePages=[1,2]`、独立表单独成表 |
| P0-03.C06 | 空白、损坏、超时 ⇒ 状态可区分，禁止静默跳过 | **本轮完成** | 四态 `status`；缺证据页记 `failed`；`test_c06_*` |
| P0-03.C07 | 受限原件预览及引用 ⇒ 当前无权用户不能取得原文或截图 | **外部待验（D05/D07）** | 权限面属 D 线；本包**只**产出**合成件**截图（脱敏纪律） |
| P0-03.X01 | 原生文字旁为图片扭矩值 ⇒ 同页两种来源都可定位，12.5 及单位不丢 | **复验通过** | drawing 组产物含 `TORQUE 12.5 TON`（单位与数值都在） |
| P0-03.X02 | 两处相同金额与一处重复文字层 ⇒ 保留两个实际位置，重叠部分去重 | **部分通过** | mixed 组两处同值都在产物里 ✓；**「重叠文字层」需真实扫描件**（合成件无法造出「同一区域既有原生文字又有 OCR 层且坐标完全重叠」）⇒ 判据层已由 `isDuplicateOfNativeText` 覆盖 |
| P0-03.X03 | 单页超时后补跑 ⇒ 其余页标识稳定，未就绪候选不可见 | **部分通过** | 重试机制（按页+区域）已实现并测（`test_pdf_region_retry.py`）；**「超时后补跑」的端到端**需真实引擎超时注入 ⇒ 未实测 |
| P0-03.V13-01 | 清晰扫描 ≥95%，页状态覆盖 100%，静默丢页 0 | **本轮取证**（见 `verification.md` §3） | scan 组 1.0000；状态覆盖 100%；静默丢页 0 |
| P0-03.V13-02 | 混排、表格、图纸逐组目标 ≥95%，合成与真实分别列；未达不得宣称达标 | **本轮取证**（见 `verification.md` §3） | 合成件与真实业务**分开列**（本轮只有合成件 ⇒ 真实列为空并标注原因） |
| P0-03.V13-03 | 相邻异表不得误拼，跨页同表不漏行，逐格真值可回查 | **本轮取证**（见 `verification.md` §3） | `cells.jsonl` 逐格；跨页行数 3+2=5 无漏；异表独立 |

## 3. 复用 / 修改 / 未做（明确边界）

**复用（未改）**：`pdf_region_router.py`、`pdf_region_crop.py`、`document_parser.py`、
`document_table_blocks.py`、`document_boilerplate.py`、`duel_metrics.py`（CER 口径）。

**修改**：`document_parser_routing.py`（表格恢复 + 区域重试 + 页状态）、
`document_region_service.py`（+`retryFailedRegions`）、`config.py`（+1 开关）、
`scripts/eval/*`（语料 / 真值 / 评估）。

**明确未做（不越界）**：
- `app/workers/document_worker.py`（公共适配调用点）—— 未改；
- 发布指针 / 版本切换（B01 独占）—— 未改；
- 撤权预览（C07，D05/D07）—— 未做；
- 双栏排版样本（合成语料未覆盖）—— 未做。

## 4. 遗留问题（登记，不掩盖）

| 编号 | 问题 | 影响 | 处置 |
|---|---|---|---|
| L1 | **真实/脱敏业务语料缺失** | 本轮全部准确率都是**合成件**口径 ⇒ **不能当业务准确率** | 待 D01/A01 提供授权脱敏件 + 人工标注真值；`manifest.csv` 的 `corpus_kind` 列已预留 `business` |
| L2 | **双栏排版未覆盖**（C03 的另一半） | 双栏的阅读顺序未取证 | 需在业务语料里覆盖；合成件造双栏不真实 |
| L3 | **「超时后补跑」端到端未实测**（X03） | 重试机制已单测，但未在真实引擎上注入超时 | 需一次真实超时注入演练（B01/B03 环境配合） |
| L4 | **重叠文字层未在真实件上取证**（X02 的一半） | 判据层已覆盖 | 需真实扫描件 |
| L5 | **发布判据未接线** | 「未通过候选不得发布」目前只是**判据 + 状态字段** | B01 接线（见 `rollback.md` §4） |
