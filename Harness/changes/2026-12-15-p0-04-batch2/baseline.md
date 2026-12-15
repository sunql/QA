# P0-04 批次 2 — 基线（baseline）

## 实际起点

| 项 | 值 |
|---|---|
| 仓库 | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system` |
| 工作区 | `.worktrees/b2-p004/` |
| 分支 | `feat/p0-04-excel-parsing` |
| 冻结基点 | `6bbbcb82`（= V1.2 批次 1 全部合入后的 main：#197–#207） |
| 本批提交 | `1d2cf699`（见 `tasks.md`） |
| 任务书 | `docs/1211/QA_Harness_PhaseB_P009_V1.1/P0-04_Excel_解析与换版_Harness_V1.1.md` |
| 归档目录 | `Harness/changes/2026-12-15-p0-04-batch2/` |

**与任务书评估点的差异**：任务书 §1 给的主线评估点是 `009a6c1d`（PR #190 补充核查点 `5940180d`）。
本批实际起点是 **`6bbbcb82`**（批次 2 派单说明 §1 规定的冻结基点），与评估点**不同**。
⇒ 评估点上的既有实现**未被本批直接核对**，只核对了冻结基点上的现状（见下）。

## 现状路径与调用关系（冻结基点 `6bbbcb82` 上核对）

Excel/XLS 解析链（只读定位，命令见 `verification.md` §1）：

```
document_parser.py
  ├─ :148  from app.services.office_adapters import _parseXlsx   （XLSX 主路径）
  └─ :152  from app.services.office_adapters import _parseXls    （XLS 旧格式路径）

office_adapters.py（改动前）
  ├─ _parseXlsx(content)                :464  openpyxl(data_only=True) 主路径
  │    └─ _blocksFromOpenpyxlWorkbook(wb) :404  逐 sheet 取值 → _trimmedGrid → _sheetBlocks
  └─ _parseXlsxRawFallback(content)     :613  openpyxl 抛异常时的 OOXML 直读兜底
  └─ _parseXls(content)                 :523  xlrd 2.x

_sheetBlocks(...) :302  → TextBlock(table) + TextBlock(table_row)
  table_data 字段（改动前）：sheetName / headers / rows / mergedRegions /
                            truncated / rowsExpanded
```

## 本批实测到的三个缺陷（改动前的真实行为）

1. **公式原式在解析阶段被丢弃**。`_parseXlsx` 走 `openpyxl(data_only=True)`
   ⇒ 只拿得到**缓存的计算结果**，`<f>` 原式在解析时就没了。
   ⇒ 「公式是 `=SUM(A1:A2)`」与「该公式的缓存结果是 `0`」在产物里**同样是字符串 `"0"`**
   —— 两者的区别**不可判定**。
2. **公式格与空单元格不可区分**。openpyxl 写出的工作簿里公式格**没有缓存值**
   （`<v></v>`），`data_only=True` 读回来是 `None`
   ⇒ 与「真的空单元格」**完全无法区分**（T04 判据「区分空值和零」失守）。
3. **旧格式完全无公式口径**。`_parseXls`（xlrd 2.x）读不到 BIFF8 的公式原式，
   改动前**没有任何字段**说明这件事 ⇒ 下游无法区分「这张表没有公式」与
   「这个格式读不到公式」（T04/T05 要求显式标注）。

## 复现（改动前）

见 `verification.md` §2：改动前的 `_parseXlsx` 对「公式格带缓存 0」与
「公式格缓存缺失」两条样本产出的 `table_data.rows` 中该格取值**同为 `"0"` / 空**
⇒ 三态不可判定。

## 与 P0-02 前置的关系

P0-02（批次 1 已合入 `main`）交付的是**知识版本与索引一致性**（发布指针 / 批次过滤），
管的是「哪一版内容可见」；本包管的是「**解析出的单元格语义**保不保真」。
两者**不重叠**：P0-02 不改解析层，本包不改发布链。

⚠️ 联调前置（P0-02）在本包**只到接口层**：本包零迁移、零表结构改动，
故不存在「等 P0-02 就绪才能写代码」的阻塞；但「换版后旧引用不漂移」
（C05/C06）需要 P0-02 的发布指针链**真实跑通**，本包未做（见 `tasks.md` 阻塞项）。
