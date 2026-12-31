# Q4-A01 · 融合量纲、拆分与证据复测 · design

- 任务号：**Q4-A01**（第四批 V1.3 · A 线）｜日期 2026-12-31
- 基线见 `baseline.md`；本文件只写**口径定义**与**改动的设计理由**。

## 1　三分类口径（本包的核心定义）

任务书要求「32 键逐行比对，**分离量纲与事实错误**」。本包采用**表面差异 + 根因**两层口径：

| 分类 | 判据（可复算） | 含义 |
|---|---|---|
| **量纲** | 期望与实测的**单位族相同（率值）但刻度不同**，或单位族不同（不可换算） | 同一件事的**表达/刻度**不同；**不代表数值判错** |
| **事实错误** | 单位口径一致（可比且同族）而**数值不等** | 数值/结论本身错了 |
| **无问题** | 决策、数值、单位、粒度全一致（拒答题 = 正确拒答且未泄真） | — |

**第二层（根因）**，同样写进比对表：

| 根因 | 判据 | 谁能解 |
|---|---|---|
| 表达刻度冲突 | 归一后**相等**（语义相同） | 评分器量纲归一化（本包已修） |
| 真值侧冲突 | 归一后**不等**，且期望与**原件定位串**冲突 | 裁定 `B1/A01-013-014` + A04/法务（本包**不代签**） |
| 事实错误（模型侧） | 单位口径一致而数值不等 | 模型 / 提示词 |

> ⚠️ 「量纲」是**表面分类**，「真值侧冲突」是**根因**。
> `FUSION-013#10/#11` 表面是量纲（`比例` vs `%`），根因在**期望侧**（见 `baseline.md` §3.3）。
> 本包**不**把它记成模型的事实错误 —— 因为模型输出与合同原文**逐字一致**。

## 2　量纲归一化机制（新增 `backend/scripts/eval/fusion/unit_convention.py`）

### 2.1 维度模型

| 概念 | 含义 |
|---|---|
| **维度** `dimension` | `ratio`（比例）/ `percent`（百分数）/ 其余为**不透明词头**（`行`/`件`/`万元` …） |
| **维度族** `family` | 比例与百分数**同族**（`rate`）⇒ 可换算；其余单位各自成族 ⇒ 不可换算 |
| **单位词头** `token` | 单位字段的**头部**（`%` / `比例` / `行`） |
| **注释尾巴** `note` | 单位字段里夹带的散文（如 `%（每逾期一日按合同总金额计付` 中的 `每逾期一日…`）—— **是注释，不是单位本体** |

### 2.2 换算规则（与 Q4-D01 交接件 §3 一一对应）

| 规则 | 实现 | 合成单测 |
|---|---|---|
| 比例 0.003 ⇒ 展示 0.3% | `toPercent` / `displayValue` | `test_ratio_003_displays_as_0_3_percent` |
| 比例 0.3 ⇒ 展示 30% | 同上 | `test_ratio_03_displays_as_30_percent` |
| **已带百分号不得再乘 100** | `toPercent(30,'%') == 30` | `test_percent_value_is_not_multiplied_by_100_again` |
| **同值异义按题号区分存储单位** | 期望行可选 `storage_unit` 显式声明**数值本身的存储刻度**；缺省 = 该行 `unit` | `test_storage_unit_scoped_by_case_makes_same_number_comparable` |
| **拆分维度** | `splitUnit` 把词头与散文尾巴分开 | `test_split_unit_extracts_percent_token_from_prose_tail` |

### 2.3 为什么「存储单位」必须**由期望行声明**、不能由数值猜

`0.3` 这个数在两个题号下语义不同：

- `FUSION-013`：合同写 **0.3%** ⇒ 比例刻度 **0.003**；
- `FUSION-014`：合同写 **30%** ⇒ 比例刻度 **0.3**。

⇒ 若由数值猜（「小于 1 就是比例」），013 会被读成 30%（**差 100 倍**）。
⇒ 本包只提供**机制**（`storage_unit` 字段），**不写死 0.003** —— 真值由裁定落定后再填。

## 3　三处判定点的一致化设计

旧实现有**三个**判定点，各自独立 ⇒ 同一份结果可得到**互相矛盾**的结论：

| 判定点 | 职责 | 旧口径 | 新口径 |
|---|---|---|---|
| `v15_runner_judge.valueProblems` | 运行器写主记录 `status` / `outcome` | 只比数值 | 率值先归一再比；容差仍按期望口径 |
| `scoring._valuesMatch` | 评分器写 `VALUE_MISMATCH` 判定 | `unit` 字面等值 + 裸数值 | 归一后比数值 + **按维度族**比单位 |
| `v152_mode_results._rowFor` | 四模式结果行的 `status` / `value_match` / `root_cause` | `status` 取执行状态；`value_match` 在 PASS 时直接写 `yes` | `status` 以**评分器判定**为准；`value_match` **真比较**；`root_cause` 按归一后倍数判 `value_dimension` |

### 3.1 假绿（false green）的定义与修法

**定义**：行 `status='PASS'` 而同行的 `a04_verdict='fail'`（或 `root_cause='none'` 却有失败原因码）
⇒ 汇总 `byStatus` **漏计失败**，且失败原因被抹掉。

**修法**：结果行的 `status` 以**评分器判定**为权威（`pass` ⇒ PASS；`fail`/`security_failure` ⇒ FAIL）；
无评分报告时回落到执行状态。

### 3.2 「归因」的口径

`_valueCauses` 改用**归一后**的倍数：

| 归一后倍数 | 归因 | 含义 |
|---|---|---|
| 100 或 0.01 | `value_dimension` | **量纲**（刻度差 100 倍） |
| 维度族不同 | `unit_dimension`（新增标签） | 单位维度不可换算（如 `行` vs `件`） |
| 其余 | `model_quality` | 模型侧数值/结论错 |

> ⚠️ 新增标签 `unit_dimension` 会被下游 `byRootCause` 统计看到 ⇒ **需 A02/A05 知晓**（见 `summary.md` §5）。

## 4　「不改金标」与「不改判定契约」的边界

| 本包**做了** | 本包**没做**（留给裁定） |
|---|---|
| 提供 `storage_unit` 机制 + 合成单测 | 改 `FUSION-013` 的 `value`（0.3 ⇒ 0.003） |
| 归一化比较（语义相同即一致） | 放宽任何一行的 `tolerance` |
| 让 4 处口径同源 | 决定题库统一存「比例」还是「百分数」 |
| 把 015～020 的事实登记为待验 | 给 015～020 补页码 / 换题 / 臆造条款 |

## 5　可复核性设计

| 产物 | 复算方式 |
|---|---|
| 32 键比对表 | `tools/build_key_table.py`（只读 artifacts ⇒ 可重跑复现） |
| 修复后判定 | `tools/rescore_diagnostic8.py`（**重跑评分器，不重跑模型**） |
| 合成单测 | `backend/app/tests/unit/test_q4_a01_unit_convention.py`（17 项，纯离线） |


---

## 6　评审修复的设计（Q4-A01 评审 3 HIGH + 3 MEDIUM）

### 6.1 状态合成：只降不升（评审 HIGH-1 / HIGH-2）

```
| 执行状态 | 评分器判定 | status            | root_cause                |
|----------|------------|-------------------|---------------------------|
| BLOCKED / TIMEOUT | 任意 | **执行状态**（不被覆盖） | dependency_unavailable |
| 任意     | fail / security_failure | FAIL      | 按问题码归因             |
| 任意     | missing    | NOT_EVALUATED     | not_evaluated             |
| PASS     | pass       | PASS              | none                      |
| FAIL     | pass       | **FAIL**（不洗成 PASS） | runner_judge_divergence |
| （无评分报告） | —— | 执行状态      | 按执行状态                |
```

配套新增三列，**执行事实与判定事实分列可查**：
`exec_status`（执行状态原样）、`a04_status`（评分器判定：`PASS`/`FAIL`/`NOT_EVALUATED`/空）、
`retry_attempts`（重试旁证的 attempt 号，**不当主记录**）。

⚠️ 「无评分报告」（`a04_status` 空）与「评分器说 missing」（`a04_status=NOT_EVALUATED`）
**必须可区分** ⇒ 前者回落执行状态，后者显式第三态。

### 6.2 单位注释尾巴参与比较（评审 HIGH-3）

单位字段 = **单位词头** + **注释尾巴**（口径/分母说明）。

| 情形 | 判定 |
|---|---|
| 两侧**都有**尾巴 | **必须逐字相等**；不等 ⇒ 判不符 + 归因 `unit_dimension` |
| 只有一侧有尾巴 | 不判失败，但**必须写进详情**（`单位口径注释仅一侧存在`）⇒ 不得静默丢弃 |
| 词头（维度族）不同 | 判不符（比例 ≡ 百分数同族；`行` vs `件` 不同族） |

### 6.3 唯一事实源（评审 MEDIUM-1）

`scripts/eval/fusion/value_compare.py:compareExpectedRows` 是**唯一**的期望 × 实测对照实现，
覆盖：数值（量纲归一 + 期望口径容差）、单位（族 + 尾巴）、粒度、breakdown、多出指标、类型混用。

```
评分器 scoring._valuesMatch ─┐
运行器 v15_runner_judge.valueProblems ─┼─→ value_compare.compareExpectedRows
结果表 v152_mode_results._valueMatchFlag ─┘
```

⇒ 三处不再各写一份 ⇒ 「评分器判不符、结果表写 yes」不可能再发生。

### 6.4 归因的浮点容差（评审 MEDIUM-2）

`ratio ∈ {100.0, 0.01}`（浮点**精确相等**）⇒ `0.13/0.13 = 0.009999…` 会掉出集合
⇒ 错归因到模型。改 `math.isclose(ratio, 100.0|0.01, rel_tol=1e-9)`。
