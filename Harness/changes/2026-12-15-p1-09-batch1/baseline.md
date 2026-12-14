# P1-09 AI 评测中心（首批题库）— V1.2 批次基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Batch1_9_Harness_V1.2/08_P1-09_AI评测中心_首批题库_Harness_V1.2.md` |
| 计划审查基线 | `d4dfb459` |
| 开发起点 HEAD | `8a8ab85e`（origin/main，含 #197/#198） |
| 工作分支 | `feat/p1-09-eval-cases`（自 origin/main 拉出；未 push） |
| 工作区既有改动 | 仅未跟踪 `docs/1211/1214/`、`docs/参考1214.docx`；本包未触碰 |

环境：**纯离线** —— 本包不连 DB、不连 Milvus、不调用模型、不写业务数据。
测试为纯 unit（`app/tests/unit/test_p1_09_cases.py`）。

## 已有实现（复用，不重建评测后台）

| 能力 | 位置 |
|---|---|
| A5 检索评测执行器 | `backend/scripts/eval/run_eval.py`（`runEval` / `resolveCorpus` / 语料口径 `--corpus-only`） |
| 检索评测只读 API | `backend/app/api/v1/retrieval_eval.py`（列表 / 详情 / `compare`） |
| 指标与对比 | `backend/scripts/eval/metrics.py`（`METRIC_KEYS` / `computeMetrics` / `compareMetrics`） |
| A5 检索金标（旧格式，85 题） | `backend/scripts/eval/golden.json` |
| 语料与阈值 | `backend/scripts/eval/corpus/`、`thresholds.json` |

⇒ **只读接口不能证明已有完整业务评测**；本包只做**首批题库 + 离线校验器 + 四模式计划**。

## 本批实测基线（改动前）

- A5 检索金标 `golden.json`：`version=1`，85 题（含 4 条负例）、55 篇文档；
- A5 评测结果档：`backend/scripts/eval/results/`（12 份历史 run/duel 报告）；
- 本批**无既有代码可复用**（题库契约、校验器、四模式计划均为新增）。

## 本批交付范围与缺口

| 项 | 状态 |
|---|---|
| 40 题金标（cases.jsonl） | ✅ 结构有效 40/40；**全部 `review_status=candidate`**（未经业务确认 ⇒ 不计已批准） |
| 300 题名册（roster.jsonl） | ✅ 300 条唯一题号；首批 40 + 260 待补真值候选 |
| 四模式计划（plans.jsonl） | ✅ 160 行唯一（40 × 00/10/01/11），**全部 `status=planned`（未执行 ≠ 结果）** |
| 离线校验器 CLI | ✅ `scripts/eval/validate_cases.py`（只读；退出码 0/1/2；报告含行号 + 原因码） |
| 采购 D1～D7 夹具与聚合 | ✅ 模拟夹具；聚合与 X06 期望逐项一致（A 2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件） |
| **业务确认的批准题** | ⛔ **0 题**（需采购/业务确认，见 `summary.md` 待决） |
| 真实评分（G3/G5） | ⛔ 本批不签署（需各入口可复跑） |
