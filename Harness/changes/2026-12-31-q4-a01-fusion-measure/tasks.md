# Q4-A01 · 融合量纲、拆分与证据复测 · tasks

- 任务号：**Q4-A01**（第四批 V1.3 · A 线）｜日期 2026-12-31｜分支 `feat/q4-a01-fusion-measure`

## 1　任务台账

| # | 任务 | 状态 | 产物 / 证据 |
|---|---|---|---|
| T1 | 读并核对已落盘 artifacts（32 键逐行读数） | ✅ 完成 | `artifacts/run-diagnostic8/*`、`artifacts/plan-*.jsonl` |
| T2 | 读 Q4-D01 交接件与仓内三处既有事实（提示词契约 / 语料原文 / 题库自述） | ✅ 完成 | `baseline.md` §2、§3 |
| T3 | 产出 **32 键逐行比对表**（期望/实测/差值/**分类**/判定依据） | ✅ 完成 | `artifacts/key-comparison.md` + `.json`（由 `tools/build_key_table.py` 生成） |
| T4 | 判定**是否存在真代码缺陷** | ✅ 完成 | 3 处（量纲误判 / 判定不同源 / 假绿），见 §2 |
| T5 | 若有缺陷 ⇒ TDD 修（RED → GREEN → 重构） | ✅ 完成 | `69987834`；单测 17 项；新模块覆盖率 95% |
| T6 | 复核：修复前后判定对照（重跑评分器，不重跑模型） | ✅ 完成 | `artifacts/rescore-after-fix/` |
| T7 | 未关问题清单（交 A02 联合校验 / A05 正式评分） | ✅ 完成 | `verification.md` §5 |
| T8 | 六件套归档 | ✅ 完成 | 本目录 6 个 md |
| T9 | 真实 PostgreSQL + 完整 API 链路验证 | ⚠️ **不适用**（见 §3） | 本包改动是**评测编排层**纯函数，无 API/DB 面 |
| T10 | 正式 40×4 运行 / 改金标 / 签批 | ❌ **不做**（越权 / 待裁定） | 见 `baseline.md` §5 |
| T11 | **评审修复**：3 HIGH + 3 MEDIUM | ✅ 完成 | 见 `verification.md` §5 |
| T12 | 评审要求的 **5 项测试** + 反例测试 | ✅ 完成 | 单测 17 → **33** |
| T13 | **受控 A/B**（同一 cases、只切代码） | ✅ 完成 | `artifacts/ab/diff-{8,46}cases.md` |
| T14 | `scoring.py` 回到 800 行内 | ✅ 完成 | 803 → **722** 行 |

## 2　T4 的结论：**确有 3 处真代码缺陷**（均已修）

| 编号 | 缺陷 | 位置 | 证据 | 修法 |
|---|---|---|---|---|
| **D1** | **量纲误判**：单位字面等值 + 裸数值比较 ⇒ 语义相同的「30 %」被判 `VALUE_MISMATCH` | `backend/scripts/eval/fusion/scoring.py:_valuesMatch`（修复前 312-350） | `artifacts/run-diagnostic8/score.json` 的 4 条 `VALUE_MISMATCH` | 新增 `unit_convention.py`，按维度族归一后比较 |
| **D1'** | 同源缺陷（运行器侧）：`valueProblems` 不看单位 ⇒ 与评分器**不同源** | `backend/scripts/eval/fusion/v15_runner_judge.py:valueProblems` | `artifacts/run-diagnostic8/mode-results.csv`：`FUSION-014#10` 执行状态 FAIL 而语义相同 | 同一套归一化口径 |
| **D2** | **假绿**：结果行 `status` 取执行状态；`value_match` 在 `status=='PASS'` 时直接写 `yes` ⇒ 判定 fail 的行记 PASS、`root_cause=none` | `backend/scripts/eval/fusion/v152_mode_results.py:_rowFor`（修复前 251-262） | `artifacts/run-diagnostic8/mode-results.csv` 第 27/29 行：`status=PASS` 且 `a04_verdict=fail` | `status` 以评分器判定为准；`value_match` 真比较；归因按归一后倍数 |

> ⚠️ **没有**改动产品代码（`backend/app/**`）、**没有**改 CI 基线、**没有**改金标。

## 3　T9 为何「不适用」（据 `Harness/rules/测试规范.md`）

测试规范要求「后端测试必须用真实 PostgreSQL + 完整 API 链路」。本包的三处缺陷都在
**评测编排层**（`backend/scripts/eval/fusion/**`），其被测单元是**纯函数**
（单位字符串 → 维度、比率 → 归一值、结果行 → 判定行），**没有 API 路由、没有 SQL、
没有数据库对象** ⇒ 真实 PG 与 API 链路对该单元**无意义**（无处可接）。

- 本包**未新增**任何需要 DB 的测试，也**未把**既有集成测试改成 mock；
- 合成单测是 **D01 交接件 §3 明确要求**的交付物（「转换与拒绝的**合成单测**」）；
- 数据库侧的可复核性由**已落盘 artifacts** 保证（真实运行产物，非夹具）。

## 4　执行顺序（TDD 痕迹）

| 序 | 动作 | 结果 |
|---|---|---|
| 1 | 写 `backend/app/tests/unit/test_q4_a01_unit_convention.py`（17 项） | **RED**：`ModuleNotFoundError: scripts.eval.fusion.unit_convention` |
| 2 | 写 `scripts/eval/fusion/unit_convention.py` | — |
| 3 | 改 `scoring.py` / `v15_runner_judge.py` / `v152_mode_results.py` | — |
| 4 | 重跑单测 | **GREEN**：17 passed；新模块覆盖率 **95%**（阈值 80%） |
| 5 | 跑受影响既有单测（7 + 5 = 12 个文件） | **235 + 74 passed / 0 failed**（无回归；首次并行跑出 14 个 setup ERROR 属**同机并行假红**，单独重跑全绿） |
| 6 | 写复核工具 `tools/{rescore_diagnostic8,build_key_table}.py` | — |
| 7 | 提交代码（`69987834`）→ 再写归档 | 遵守「先提交代码再写归档」 |
| 8 | **评审**：独立评审判决「修完可合并」，另提 3 HIGH + 3 MEDIUM | 已收 |
| 9 | 修 HIGH-1（status 只降不升）/ HIGH-2（missing 第三态 + attempt 过滤）/ HIGH-3（单位尾巴参与比较） | ✅ 全修，护栏测试落地 |
| 10 | 修 MEDIUM-1（唯一事实源 `value_compare.py`）/ MEDIUM-2（`math.isclose`）/ MEDIUM-4（受控 A/B） | ✅ 全修 |
| 11 | 补 5 项评审测试 + 反例测试；`scoring.py` 803 → 722 行 | ✅ 单测 33 passed；342 passed（含既有） |
| 12 | 提交代码 → 再更新归档 | 遵守「先提交代码再写归档」 |

## 5　未做 / 不能做（与上游交接一致）

| 项 | 原因 |
|---|---|
| 改 `FUSION-013` 期望值（0.3 ⇒ 0.003） | 等裁定 `B1/A01-013-014`（A04/QA 评测负责人 + 法务确认 Q9） |
| 给 015～020 补页码 / 换题 | 等授权原件与真值（`B1/A01-015-020`） |
| 40×4 正式执行 | 等 `B2/A04-40` / `B2/A04-11` / `B2/A04-12` / `B6/D03-RULES` |
| 替业务签核 | **不代签**（硬规则） |
