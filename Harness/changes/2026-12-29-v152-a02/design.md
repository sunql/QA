# A02 · 设计（design）

## 1. 问题陈述（为什么需要本包）

R17 的候选预跑只有 **8 题 × 4 组 = 32** 次（6 采购数据运行样本 + 2 合同事实题，且**仅 2 题**来自正式 40 题）；G2 正式门槛是 **40 道业务批准题 × 4 组 = 160** 条唯一主记录。

既有正式驱动 `scripts.eval.run_fusion_v15 generate`：

- `--sample-set` 只接受 `v15` / `contract` / `all`，三者合计 **8 题** ⇒ **结构上产不出 160 条主记录**；
- 历史诊断脚本 `Harness/changes/2026-12-27-v152-int-03/artifacts/replay.sh` 有 4 项缺陷（未传 `--approved-rules`、`|| echo` 吞退出码、`rm -rf` 默认目录、默认旧测试库）⇒ **不得复用为正式驱动**。

因此 A02 在**执行前**补一道**计划闸门**：先由题库推导并校验 40×4 = 160 个唯一计划键，把「结构非法」与「业务未签认」分开阻断；执行接线归 A03，正式验收归 A04。

## 2. 方案选型

| 方案 | 做法 | 结论 |
|---|---|---|
| A. 直接在 `generate` 内加 40 题逻辑 | 改运行链 + 样本装载 | ❌ 越线（运行链属 A03）；且 8 题诊断/40 题正式/探索口径会混在 `generate` 里 |
| B. 独立 `plan` 子命令做**计划闸门**（选） | 只读题库与登记表，推导 160 键并与既有 `plans.jsonl` 逐键比对；输出计划键/行/阻断/统计 | ✅ 不改运行链、不调模型、不代签；三种口径分别出目录 |
| C. 仅文档声明「需 40 题」 | 无代码 | ❌ 无阻断能力，风险仍在 |

**选择方案 B。**

## 3. 模块分工（小文件、单一职责）

| 模块 | 路径 | 职责 |
|---|---|---|
| 类型与口径 | `backend/scripts/eval/fusion/v152_formal_plan_types.py` | `PROFILES`、阻断码/严重级、`FormalPlan`/`PlanBlocker` |
| 逐项校验 | `backend/scripts/eval/fusion/v152_formal_plan_checks.py` | 结构类 + 业务类 12 项校验 |
| 编排与装载 | `backend/scripts/eval/fusion/v152_formal_plan.py` | `buildFormalPlan`、`loadPlanRows`、`diagnosticCases` |
| 命令实现 | `backend/scripts/eval/fusion/v152_formal_plan_cmd.py` | 产物写出、报告、退出码 |
| CLI 接线 | `backend/scripts/eval/run_fusion_v15.py` | 注册 `plan` 子命令（复用顶层 `--cases/--today/--sample-fingerprint`） |
| 单测 | `backend/app/tests/unit/test_v152_a02_formal_plan.py` | 43 个节点（纯离线） |
| 名册/状态生成器 | `Harness/changes/2026-12-29-v152-a02/tools/build_roster_map.py` | 只读 R17 台账，生成三张状态 CSV |

## 4. 三类口径（分别出目录、分别出统计，禁止互相覆盖）

| 口径 | 题数 | 计划键 | 正式 | 要求业务签认 | 说明 |
|---|---:|---:|---|---|---|
| `diagnostic8` | 8 | 32 | 否 | 否 | R17 预跑同集（6 采购数据 + 2 合同事实）；非正式 |
| `formal40` | 40 | **160** | **是** | **是** | G2 正式口径 |
| `explore` | 40 | 160 | 否 | 否 | 新参数探索（统一语义开关等）；须 `--experiment-note` |

## 5. 校验闸门（执行前）

### 5.1 结构类（`refuse` ⇒ 退出码 2；技术侧可修）

| 校验 | 阻断码 |
|---|---|
| 题号唯一 / 题数 = 口径期望 | `DUPLICATE_CASE_ID`、`CASE_COUNT_MISMATCH` |
| 计划键唯一 / 键数 = 题数×4（160） | `DUPLICATE_PLAN_KEY`、`KEY_COUNT_MISMATCH` |
| `plans.jsonl` 与推导键逐键一致（无缺键/陈旧键/坏行） | `PLAN_FIXTURE_MISMATCH` |
| 身份完整（`role=` + `org=`） | `MISSING_IDENTITY`、`INVALID_IDENTITY` |
| 快照存在 | `MISSING_SNAPSHOT` |
| answer 题证据引用非空 | `MISSING_ANCHOR_REF` |
| 获准规则登记路径缺失/不可读（正式口径） | `APPROVED_RULES_PATH_MISSING` |
| 版本声明（候选版本 / 模型版本） | `VERSION_UNDECLARED`、`MODEL_REF_UNDECLARED` |
| 统一语义开关取值合法且正式/诊断冻结为 0 | `UNIFIED_SWITCH_INVALID`、`UNIFIED_SWITCH_NOT_FROZEN` |
| explore 须写实验说明 | `EXPERIMENT_NOTE_MISSING` |
| 输出目录不得覆盖既有证据 / 不得跨口径共目录 | `RUN_DIR_NOT_EMPTY`、`PROFILE_DIR_MISMATCH` |

### 5.2 业务类（`block` ⇒ 退出码 3；业务侧待办，**不代签**）

| 校验 | 阻断码 |
|---|---|
| 正式口径 40 题全部 `approved` + `reviewer_ref` | `APPROVAL_INCOMPLETE` |
| 争议未裁定 / 关联争议 / 经提及 | `DISPUTE_OPEN`、`DISPUTE_LINKED`、`DISPUTE_MENTIONED` |
| 真值待确认 / 占位 / 需重确认 | `TRUTH_PENDING`、`TRUTH_PLACEHOLDER`、`TRUTH_RECONFIRM` |
| 锚点不可核 / 引用无登记来源 | `ANCHOR_NOT_VERIFIABLE`、`SOURCE_UNTRACEABLE` |
| 跨组织范围存疑 | `CROSS_ORG_SCOPE` |
| 获准规则表为空（R13 形状但 `rules: []`） | `APPROVED_RULES_EMPTY` |

**退出码**：`0` 闸门全开；`2` 输入结构非法（refuse）；`3` 业务未签认（block）。

## 6. 四组开关与统一语义开关

四组 `00/10/01/11`（第一位=答案增强 `CHAT_DOC_CONTEXT`，第二位=SQL 增强 `CHAT_DOC_CONTEXT_SQL`），**统一语义开关 `CHAT_DOC_CONTEXT_UNIFIED` 冻结为 `0`**：

| 模式 | CHAT_DOC_CONTEXT | CHAT_DOC_CONTEXT_SQL | CHAT_DOC_CONTEXT_UNIFIED |
|---|---|---|---|
| 00 | 0 | 0 | 0 |
| 10 | 1 | 0 | 0 |
| 01 | 0 | 1 | 0 |
| 11 | 1 | 1 | 0 |

- 正式/诊断口径 `--unified 1` ⇒ `UNIFIED_SWITCH_NOT_FROZEN`（退出码 2）；
- 新参数实验只能在 `explore` 口径打开 `--unified 1` 并写 `--experiment-note`，**单列输出目录与统计**，不得作为正式成绩。

## 7. 产物（每个口径自己的目录）

| 文件 | 内容 | 何时写 |
|---|---|---|
| `plan-keys.jsonl` | 唯一计划键 `{题号}#{模式}` | 计划本体成立时（160 行） |
| `plan-rows.jsonl` | 计划行（身份/快照/期望/签核状态） | 计划本体成立时（160 行） |
| `plan-blockers.csv` | 全部阻断（code/severity/scope/detail/required_to_close） | **总是**写 |
| `plan-summary.json` | 口径/题数/键数/阻断分布/开关映射 | **总是**写 |

输出目录闸门在**任何写入之前**调用：拒绝覆盖时目录**零改动**（既有证据保持原貌）。

## 8. 不改动 / 边界

- **只读**题库、名册、计划、金标、R13 登记表；不回写 `review_status` / `reviewer_ref`；
- **不代签**任何题 / 争议、**不裁定**口径、**不换题**、不静默移出分母；
- 不调用模型、不连 DB、不生产写入、不改 R17 / int-03 / R13 历史证据；
- 正式 40×4 的**执行接线**（把 160 键交给运行器逐条跑）交 A03；正式验收交 A04。
