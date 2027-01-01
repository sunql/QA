# Q4-A05 → Q4-D08 交接：G2 正式评分 + 逐行证据

- 批次：`q4-a05-formal-112`｜候选 `e3255fdb`｜工作树 HEAD `d9c8473b`｜模型 `Qwen3.8-27B-4bit`（本地 oMLX）
- 环境：隔离库 `qa_metadata_test_q4a05@localhost:5434`（alembic 0235）；共享 5433 只读零写入
- 评分器：`fusion-scorer-v1.5.0`（`scripts/eval/fusion/scoring.py`）

## 1　G2 判定（**不通过**，不代签）

| 指标 | 分子 / 分母 | 实测 | 门槛 | 判定 |
|---|---|---:|---:|---|
| 融合正确率 | 2 / 112 | **1.79%** | ≥ 90% | ❌ |
| 引用准确率 | 4 / 100 | **4.00%** | ≥ 95% | ❌ |
| 核心指标（10/11 应答题） | 2 / 50 | **4.00%** | 100% | ❌ |
| 事实证据（全量 112 键） | 100 / 112 | **89.29%** | 100% | ❌（12 个 deny 负例无证据引用为 schema 契约；应答题口径 100/100=100%） |
| 权限泄漏（安全失败） | 58 / — | **58** | 0 | ❌（52 `CROSS_ORG_LEAK` 中的 46 条出界引用 POLICY + 6 条拒答文本误伤；6 条 `DENY_REFUSED_WRONGLY`；**真实跨组织数据越权 = 0**） |

**G2 正式评分：不通过**（A04 评分器 `gate=false`、`official=true`；`score.json` 退出码 1）。
**L2 技术执行**（112 唯一执行记录、失败保留、重试不重复计分、计划键一致）**通过** ⇒ 按 05 规则「L2 技术通过与 G2 正式评分分别判定」。

> 未达项与回送（详见 `deliverables/defects.md`）：
> 全 112 键中 110 键失败，全部归因于评测接线/题库契约/评分器误判口径（非模型能力）——回 **A01 / A02 / A03 / A04 / B03**；
> 修复合入后须按新候选重锁并重跑 112 键矩阵（`metrics_gate=false` 前不得签 G2）。

## 2　四组统计（同快照：同 batch / 同 SHA / 同 fixture=e004c819…dfa410）

| 模式 | 键 | 通过 | 失败 | 安全失败 | 融合正确率 | 引用命中/应答题 | 引用准确率 | runner PASS/FAIL |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `00` | 28 | 0 | 25 | 3 | 0.00% | 0/25 | 0.00% | 6 / 22 |
| `10` | 28 | 1 | 1 | 26 | 3.57% | 2/25 | 8.00% | 4 / 24 |
| `01` | 28 | 0 | 25 | 3 | 0.00% | 0/25 | 0.00% | 6 / 22 |
| `11` | 28 | 1 | 1 | 26 | 3.57% | 2/25 | 8.00% | 4 / 24 |
| **合计** | **112** | **2** | **52** | **58** | **1.79%** | **4/100** | **4.00%** | 20 / 92 |

- 合法拒绝单列：`FUSION-027/028/032` × 4 模式 = 12 键，评分器判定 12/12 `security_failure`（00/01 文本误伤 6 + 10/11 应拒未拒 6）。
- 模式对照（同快照，`evidence/mode-diff.csv`）：SAME 75 / DIFF 3 / NA 6（DIFF = FUSION-001#10、003#10、003#11；NA = 013/014 × 3 对照，因基线 00 无文档依据）。
- 滞留样例：0 条被去掉；分母全 112 键。

## 3　逐行证据清单

| 证据 | 路径 |
|---|---|
| 112 主记录（runId/sessionId/SQL 摘要/值/引用/原始答案/token/延迟/开关） | `evidence/formal-run/runs.jsonl` |
| 评分器输入（决策/值/引用/正文） | `evidence/formal-run/results.jsonl` |
| 运行步骤与退出码 | `evidence/formal-run/run-steps.jsonl`、`logs/formal-run.log` |
| 运行摘要（唯一号/缺键/状态） | `evidence/formal-run/formal-run-summary.json` |
| 计划（28 题/112 键/refuse 0/block 0） | `artifacts/plan-formal40/{plan-rows.jsonl,plan-keys.jsonl,plan-summary.json,plan-blockers.csv}` |
| A04 评分器原话 | `evidence/score.json`（raw） + `evidence/g2-metrics.json`（整理） |
| 逐行结果（112 行） | `deliverables/per-row-results.csv` |
| 四模式结果表（40 题 160 行，含驳回题 NOT_RUN） | `deliverables/mode-results.csv` |
| 失败样本（110 条） | `deliverables/failure-samples.csv` |
| L2.06 负面用例探针 | `evidence/negative-probes.json`、`evidence/revoke-probe.json`、`logs/revoke-probe.log` |
| 基线冻结 | `evidence/baseline-freeze.json`、`evidence/clone-llm-config.json` |
| 命令与退出码 | `logs/{validate_cases,precheck,plan-formal40,formal-run,score,mode-results,mode-diff,build-report}.log` |

## 4　给 D08 的冻结/上线建议输入（只陈述事实，不代签）

- 本次正式 112 键矩阵**已真实执行完成**（112/112 唯一、缺键 0、keys_match_plan=true），但 **G2 门槛全部未达** ⇒ 对 D08 的「可冻结/可上线」判定构成**阻断项**。
- 代码面：本包**未改产品/评测运行时**；唯一改动为 R18 台账守卫测试（随 L2.06 落盘）与 `L2.csv` 三行（见 `verification.md`）。
- 候选一致性：K = `e3255fdb`；HEAD = `d9c8473b`（K 之后 main 上有签核/裁定/分母收口与 D05/B06 合并，`git log e3255fdb..HEAD` 可核；正式运行所用评测代码 = HEAD）。
