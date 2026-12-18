# A05 · P0-05 任务清单（V1.4 W1–4）

来源：`docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A05_四模式融合问答与G2_Harness_V1.4.md`

## 本轮范围（总控首日指令）

总控对 A05 首日指令：「A05 先跑 00 模式」「首日先运行 D1–D7 的 00 模式」「A05 先用固定样例，不等正式签核」。本轮执行到该边界：**四模式运行器 + 唯一主记录结构 + D1–D7 × 00 模式实跑**；正式评分不做（A04 批准 = 0，如实登记为外部待验，不代签）。

## 执行清单（任务书 §3）

| 项 | 状态 | 证据 |
|---|---|---|
| A05.01 核对批准题号与输入哈希 | 完成（核对：批准 = 0，夹具哈希 `e004c819…`） | `artifacts/a04-approved-manifest.json`、`artifacts/a04-approval-gap.csv`（exit 3） |
| A05.02 运行器补齐（manifest/模式/批次/输出/重放/续跑/拒生产） | 完成 | `backend/scripts/eval/run_fusion.py`（plan / smoke / diff 三子命令；`resolveDbUrl` 拒绝非回环 + 非 `qa_metadata_test*` + `APP_ENV=production`） |
| A05.03 独立执行旧版及 00/10/01/11 | **部分**：00 全跑（7/7 PASS）；10/01/11 仅「开关与数据路径」冒烟（7×4=28，语义效果未验证） | `artifacts/runs.jsonl`（35 条主记录）；未验证原因见 verification.md §6 |
| A05.04 模式间比较 + 冲突/无命中/超时/换版/撤权/续问 | **未执行**（依赖 LLM 与批准集） | 复跑命令见 replay.sh 与 summary.md |
| A05.05 唯一主记录 + attempt 单列 + 失败归因 | 完成（结构层；归因字段 `error`/`outcome` 已备，本轮无失败样本） | `backend/scripts/eval/fusion/main_record.py`；主记录键 = batch+question_id+mode |
| A05.06 逐题差异 / 分母 / 例外 / 复跑命令 / 入口回退 | 完成（本轮口径） | `artifacts/mode-diff.csv`、`artifacts/main-record-slots.csv`（160 槽位）、`g2-report.md` 三判定 |

## 验收矩阵（任务书 §4）

| 用例 | 状态 | 结论 |
|---|---|---|
| A05-C01 D1–D7 固定样例 | PASS（数据面） | A 组织逾期 2 行 60 件；D4 单列（anomaly_rows=1 且 is_overdue=false）；D5 在 A 组织谓词下 matched_rows=0（正文及证据均不可见的数据面证据） |
| A05-C02 10 对 00 / 01 对 00 | 部分 PASS（数据面） | 10 vs 00 数值全 SAME；01 vs 00 SQL 全 SAME（**语义效果未验证**：无 LLM、无生效批准规则，当前批准=0） |
| A05-C03 撤权 / 日期冲突 | 未执行 | 依赖 C01 原文真值与文档撤权链路 |
| A05-C04 重复/空分母/未生效/少题拦截 | PASS（结构层） | 评分器行为实测：`a04-score.json` 显示 EMPTY_DENOMINATOR 路径 + 门禁不通过（exit 3）；主记录重复键 `RecordConflictError` 有单测 |
| A05-C05 40 题 × 4 模式 160 条唯一实测 | **未执行**（批准=0，BLOCKED） | 160 槽位已建：`artifacts/main-record-slots.csv` |
| A05-C06 11 模式正确率 / 引用准确率 | 未执行（unknown，不写 0） | 依赖 C05 |
