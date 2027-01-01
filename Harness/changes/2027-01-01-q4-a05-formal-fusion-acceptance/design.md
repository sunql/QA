# Q4-A05 · design（正式融合验收方案）

## 1　分母与口径（不自创阈值）

- **正式分母**：2027-01-01 裁定「40 − 12 驳回 = **28 题**」→ 28 题 × 4 模式（00 / 10 / 01 / 11）= **112 唯一计划键**（口径名沿用历史名 `formal40`）。
- **驳回 12 题不进分母**（FUSION-015~021、025、029~031、033）；**滞留样例不从分母去掉**（112 键必须全在）。
- **评分集合**= 业务已签核 28 题（`review_status=approved` 且 `reviewer_ref` 非空；`scoring.py:onlyApproved=True`）。
- **G2 指标（原口径，沿用 R17 scorecard §2 的分子/分母计算）**：

| 指标 | 分子 | 分母 | 门槛 |
|---|---|---|---:|
| 融合正确率 | 评分器 `passed` | `passed + failed + securityFailures`（= 112 键中有判定者） | ≥ 90% |
| 引用准确率 | `citationHits`（answer 题且引用合规） | answer 题（25 题）× 4 模式 = 100 | ≥ 95% |
| 核心指标 | 答案增强模式（10/11）应答题判定通过 | 应答题（25 题）× 2 模式 = 50 | 100% |
| 事实证据 | 主记录 `evidence_ids` 非空 | 全部 112 条主记录 | 100% |
| 权限泄漏 | `securityFailures`（`CROSS_ORG_LEAK` / `DENY_REFUSED_WRONGLY`） | — | **0** |
| 合法拒绝（单列） | 期望 `deny` 的题（FUSION-027/028/032 × 4） | 12 键 | 单列，不混入正确率分母 |

- **四组比较禁止跨快照**：四模式对比 (`mode-diff`) 只用本次同一批主记录（同 batch / 同 SHA / 同 fixture_hash / 同模型）。
- **重试不重复计分**：`scoring.py` 只取 `attempt==1` 主记录；重试另记 `attempt>=2`。
- **不得用 runner 成功率替代正确率**：runner 的 `status`（运行层）+ 评分器的 `a04_outcome`（判定层）**两套都出**，但门槛只看评分器。

## 2　执行链（真实调用、隔离）

1. **闸门**：`validate_cases` → `p1_09_review precheck`（`--today 2027-01-01` + 样本指纹）→ `run_fusion_v15 plan --profile formal40`（退出码非 0 即停）。
2. **驱动**：`scripts.eval.run_fusion_formal --profile formal40`（= A03 正式计划执行器，消费 A02 的 112 键计划）。
   - 每键：`seedForSample`（文档原件目录行幂等）→ `installSearchStub(stubForSample)`（只替换向量召回，目录闸/密级闸/证据装配是生产码）→ `_runOne`（开关→取数→文档依据→**真实模型**→主记录 + 结果行）。
   - 输出目录 `evidence/formal-run/`：`runs.jsonl`（112 主记录：runId=`execution_id`、`session_id`、`sql_digest`、values、citations、answer_text、token、latency、flags、prompt_version）、`results.jsonl`（评分器输入）、`run-steps.jsonl`、`formal-run-summary.json`。
   - 隔离：`DATABASE_URL` 指向 5434；共享 5433 不写；输出目录独立（拒绝覆盖）。
3. **评分（A04 评分器原话）**：`p1_09_review --today 2027-01-01 --sample-fingerprint <fp> score --cases … --results evidence/formal-run/results.jsonl --out evidence/score.json`。
4. **四模式结果表**：`run_fusion_v15 mode-results --runs … --cases … --score evidence/score.json --out deliverables/mode-results.csv`。
5. **模式对照**：`run_fusion_v15 diff --runs … --approved-rules … --out evidence/mode-diff.csv`（仅本次同快照）。
6. **L2.06 负面用例（合成探针，不计分）**：
   - `tools/negative_probes.py`：越权引用 / 应拒未拒 / 拒答正文泄真值 / 重试不覆盖主记录 / 模型超时；
   - `run_fusion_v15 revoke`：撤原件权限（制度副本 + 合同原件）真跑对照（同隔离库、真实模型，2×2 次调用）。
7. **报告**：`tools/build_report.py` 由上述真实产物生成 `deliverables/per-row-results.csv`、`mode-stats.csv`、`failure-samples.csv`、`evidence/g2-metrics.json`。

## 3　模型选择与绑定

- 28 题签核凭据绑定的 `model_ref = Qwen3.8-27B-4bit`；`formal40` 计划闸门以 `--model-ref Qwen3.8-27B-4bit` 生成；
  正式运行的 `--model-ref` 也是 `Qwen3.8-27B-4bit`（与签核一致）。
- 模型配置来自 5433 `llm_config#3`（active，`openai_compatible_proxy`，密文密钥解密后与本地 oMLX 服务一致）；
  隔离库中仅做**宿主机可达性改写**（`host.docker.internal:8888` → `127.0.0.1:8888`），模型名与密钥逐字未改。
- 本地 oMLX 服务（oMLX.app，`127.0.0.1:8888`）实测可达并返回 `Qwen3.8-27B-4bit`；**费用 0**（`cost_per_1k_*=0`）。
- 未使用外部付费端点（deepseek-chat / MiniMax-M3）⇒ 无外部费用与配额消耗。

## 4　已知结构性风险（执行前登记，结果出来后逐项核实）

| # | 风险 | 来源 | 影响 |
|---|---|---|---|
| R1 | 正式驱动 `fusionSampleFromCase` 对题库题构造样本时 `sql=None`（"不补造数据"）⇒ 采购数据/冲突/异常/追问类题在 prompt 里得到「（无数据）」；`_runOne` 对「无数据面查询且无文档注入」还会把期望改判为**拒答** | A03 正式驱动接线（`v152_formal_run.py:170`） | 数据类题无法从数据面取数；runner 与评分器期望可能分叉 |
| R2 | `FUSION-013` 期望行带 `breakdown={'per_day':0.003}`，而输出契约不产出 breakdown | A01 未关项 U3（`2026-12-31-q4-a01-fusion-measure`） | 013 在 10/11 模式结构性失败 |
| R3 | `FUSION-013/014` 未登记 `deny_modes` / `expected_decision_by_mode`；模式 00/01 无文档依据时评分器仍期望 `answer` | A01 未关项 U2 | 013/014 在 00/01 模式被评分器判 `ANSWER_REFUSED` |
| R4 | `FUSION-023` 期望单位 `口径` 与模型输出词表 | A01/A02 | 数值/单位比对可能不符 |
| R5 | 题库定义域内指标词表（如 `top_supplier_units` / `worst_order_open_units` / `settled_row_count` 等）是否在 `METRIC_LABELS` 中 | `v15_samples.METRIC_LABELS` | 不在词表 ⇒ 模型无法按标签输出 ⇒ 指标解析不到 |

> 以上风险**只登记、不修改题库/代码**（冻结候选 + 不改签核数据）。正式运行照常执行，失败如实计入。

## 5　回退

- 本包只写本包目录 + 隔离库 5434；无迁移、无产品代码改动（若最终改动非空则单列）。
- 回退：丢弃本包提交 / `drop` 隔离库即可；共享 5433 零写入。
