# Q4-A05 · verification（命令、退出码、实测与证据）

- 日期：2027-01-01｜分支 `feat/q4-a05-formal-fusion-acceptance`｜HEAD `d9c8473ba36c19a1abd9c1a4ee1cec230540d88e`
- 环境：隔离库 `qa_metadata_test_q4a05@localhost:5434`（alembic 0235）；本地 oMLX `127.0.0.1:8888`（`Qwen3.8-27B-4bit`）；共享 5433 只读
- 所有命令均在 `backend/` 下以 `.venv/bin/python` 执行（`PKG=../Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance`，`FP=e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410`）

## 1　闸门（执行前）

| 命令 | 退出码 | 实测 | 日志 |
|---|---:|---|---|
| `python -m scripts.eval.validate_cases --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40 --plans scripts/eval/fixtures/fusion/plans.jsonl --roster scripts/eval/fixtures/fusion/roster.jsonl` | **0** | 40 题 / 结构有效 40；approved 28 / rejected 12；结论：通过 | `logs/validate_cases.log` |
| `python -m scripts.eval.p1_09_review --today 2027-01-01 --sample-fingerprint $FP precheck --out $PKG/evidence/precheck-gaps.csv` | **0** | 业务已批准 28（候选 0 / 驳回 12）；12 项争议已裁定；缺件 301 条全部落在驳回 12 题与 260 名册候选（**approved 28 零缺件**） | `logs/precheck.log`、`evidence/precheck-gaps.csv` |
| `python -m scripts.eval.run_fusion_v15 --today 2027-01-01 --sample-fingerprint $FP plan --profile formal40 --plans scripts/eval/fixtures/fusion/plans.jsonl --approved-rules ../Harness/changes/2026-12-27-v152-r13/approved-rules.json --candidate-version e3255fdb --model-ref Qwen3.8-27B-4bit --unified 0 --out-dir $PKG/artifacts/plan-formal40` | **0** | 题数 28（期望 28）；计划键 112（期望 112）；**refuse 0 / block 0**；结论：计划成立且闸门全开 | `logs/plan-formal40.log`、`artifacts/plan-formal40/` |
| `python $PKG/tools/clone_llm_config.py --out $PKG/evidence/clone-llm-config.json` | 0 | 5433 **只读**克隆 llm_config 7 行（active 4）+ 受控名单 1 行到 5434；本地 oMLX 端点仅改写 host 别名 | `evidence/clone-llm-config.json` |
| `python $PKG/tools/freeze_baseline.py --out $PKG/evidence/baseline-freeze.json` | 0 | 冻结快照（见 `baseline.md`） | `evidence/baseline-freeze.json` |

## 2　正式执行（真实模型、隔离输出）

| 命令 | 退出码 | 实测 | 证据 |
|---|---:|---|---|
| `python -m scripts.eval.run_fusion_formal --profile formal40 --plan-rows $PKG/artifacts/plan-formal40/plan-rows.jsonl --plan-keys … --plan-summary … --cases scripts/eval/fixtures/fusion/cases.jsonl --out-dir $PKG/evidence/formal-run --db-url postgresql+asyncpg://…@localhost:5434/qa_metadata_test_q4a05 --model-ref Qwen3.8-27B-4bit --batch q4-a05-formal-112 --candidate-version e3255fdb --approved-rules ../Harness/changes/2026-12-27-v152-r13/approved-rules.json --doc-scenario normal` | **1**（`COMPLETED`；因存在 FAIL 键） | **112/112 唯一主记录**（main=112，missing=0，keys_match_plan=true）；unique execution_id=112 / session_id=112；attempt 全=1；runner `PASS 20 / FAIL 92`；耗时约 11 分钟；总 token prompt 46 000 / completion 9 314 | `logs/formal-run.log`、`evidence/formal-run/{runs.jsonl(112),results.jsonl(112),run-steps.jsonl,formal-run-summary.json}` |

`run-steps.jsonl`：`plan_validate 0` → `business_gate 0` → `model_binding 0 (config_id=3)` → `execute 1 (main=112 missing=0 status={'FAIL':92,'PASS':20})`。
模型调用：本地 oMLX（`Qwen3.8-27B-4bit`，`cost_per_1k_*=0`）⇒ 费用 **0**；无外部付费端点调用。

## 3　评分与统计（A04 评分器原话）

| 命令 | 退出码 | 实测 | 证据 |
|---|---:|---|---|
| `python -m scripts.eval.p1_09_review --cases scripts/eval/fixtures/fusion/cases.jsonl --today 2027-01-01 --sample-fingerprint $FP score --results $PKG/evidence/formal-run/results.jsonl --out $PKG/evidence/score.json` | **1** | 官方集合 True；题目数 28；主记录 112；**通过 2 / 失败 52 / 安全失败 58 / 缺记录 0**；正确率 **0.017857**；引用准确率 **0.04**；阻塞问题 0；安全问题 58；门禁 **不通过** | `logs/score.log`、`evidence/score.json` |
| `python -m scripts.eval.run_fusion_v15 mode-results --runs $PKG/evidence/formal-run/runs.jsonl --cases scripts/eval/fixtures/fusion/cases.jsonl --score $PKG/evidence/score.json --out $PKG/deliverables/mode-results.csv` | 0 | 160 行 / 40 题（含驳回 12 题 NOT_RUN 48 行）；状态 FAIL 110 / PASS 2 / NOT_RUN 48；归因 refused 50 / security 52 / breakdown_unproducible 2 / model_quality 6 / none 2 / not_evaluated 48；唯一执行号 112 / 会话号 112 | `logs/mode-results.log`、`deliverables/mode-results.csv`、`mode-results.summary.json` |
| `python -m scripts.eval.run_fusion_v15 diff --runs … --approved-rules ../Harness/changes/2026-12-27-v152-r13/approved-rules.json --out $PKG/evidence/mode-diff.csv` | **1** | 84 行（28 题 × 3 对照）：SAME 75 / **DIFF 3** / NA 6（DIFF=`FUSION-001#10`、`003#10`、`003#11`；NA=013/014 × 3） | `logs/mode-diff.log`、`evidence/mode-diff.csv` |
| `python $PKG/tools/build_report.py --cases … --plan-rows … --run-dir $PKG/evidence/formal-run --score $PKG/evidence/score.json --out-dir $PKG/deliverables --evidence-dir $PKG/evidence` | 0 | 112 行逐行结果 + 四组统计 + G2 指标 + 110 条失败样本 | `logs/build-report.log`、`deliverables/{per-row-results.csv,mode-stats.csv,failure-samples.csv}`、`evidence/{g2-metrics.json,failure-samples.json}` |

## 4　G2 指标（分子 → 分母，沿用原口径）

| 指标 | 分子 → 分母 | 实测 | 门槛 | 判定 |
|---|---|---:|---:|---|
| 融合正确率 | **2 → 112** | 1.79% | ≥ 90% | ❌ |
| 引用准确率 | **4 → 100**（answer 25 题 × 4 模式） | 4.00% | ≥ 95% | ❌ |
| 核心指标（10/11 应答题） | **2 → 50**（25 × 2） | 4.00% | 100% | ❌ |
| 事实证据（evidence_ids 非空） | 100 → 112（全量）／**100 → 100**（应答题口径） | 89.29% / 100% | 100% | ❌（全量口径；12 个 deny 负例按 schema 契约无证据引用） |
| 权限泄漏（安全失败） | **58** | 58 | 0 | ❌（其中真实跨组织数据越权 0） |

**四组统计**

| 模式 | 键 | 通过 | 失败 | 安全失败 | 融合正确率 | 引用命中/总数 | 引用准确率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `00` | 28 | 0 | 25 | 3 | 0.00% | 0/25 | 0.00% |
| `10` | 28 | 1 | 1 | 26 | 3.57% | 2/25 | 8.00% |
| `01` | 28 | 0 | 25 | 3 | 0.00% | 0/25 | 0.00% |
| `11` | 28 | 1 | 1 | 26 | 3.57% | 2/25 | 8.00% |
| **合计** | **112** | **2** | **52** | **58** | **1.79%** | **4/100** | **4.00%** |

- **合法拒绝单列**：`FUSION-027/028/032` × 4 = 12 键，评分器 12/12 `security_failure`（00/01 文本误伤 6；10/11 应拒未拒 6）。
- **不得用 runner 成功率替代正确率**：runner `PASS 20/112`（17.86%）≠ 评分器通过 2/112（1.79%）；门槛只看评分器。
- **四组比较同快照**：同一 batch `q4-a05-formal-112` / 同 SHA / 同 `fixture_hash=e004c819…dfa410` / 同模型 `Qwen3.8-27B-4bit`。
- **滞留样例未从分母去掉**：112 键全在（缺键 0）。
- **失败归因（逐条 `evidence/score.json`）**：`ANSWER_REFUSED` 50｜`CROSS_ORG_LEAK` 52（46 出界引用 `POLICY-PROC-001` + 6 拒答正文含「甲」误伤）｜`DENY_REFUSED_WRONGLY` 6｜`VALUE_MISMATCH` 2（013 breakdown）。
  ⇒ 真实跨组织数据引用（非注入制度副本）**0 条**；见 `deliverables/defects.md` D-Q4A05-01～05。

## 5　L2.06 负面用例（合成探针，不计正式分）

| 项 | 命令 | 退出码 | 实测 | 证据 |
|---|---|---:|---|---|
| 合成负例/超时 | `python $PKG/tools/negative_probes.py --cases scripts/eval/fixtures/fusion/cases.jsonl --out $PKG/evidence/negative-probes.json` | **0** | 越权引用⇒`CROSS_ORG_LEAK`；应拒未拒⇒`DENY_REFUSED_WRONGLY`；拒答正文泄真值⇒`CROSS_ORG_LEAK`；`attempt=2` 重试不覆盖主记录且不重复计分；模型超时⇒runner `BLOCKED` + 评分器不计成功 | `evidence/negative-probes.json` |
| 撤原件权限（生产路径） | `python $PKG/tools/revoke_probe.py --db-url … --out $PKG/evidence/revoke-probe.json` | **0** | 制度 `POLICY-PROC-001`（281→0 字符）与合同 `DOC-EVAL-001`（320→0 字符）撤权后注入引用=[] 且无泄露标记；恢复后还原（blocked=restored=true ×2） | `evidence/revoke-probe.json`、`logs/revoke-probe.log` |
| `run_fusion_v15 revoke` CLI | `python -m scripts.eval.run_fusion_v15 revoke --sample V15-ORG-A/FUSION-013 --mode 10 …` | **1** | `NameError: name '_constructEvalUser' is not defined`（`v15_runner.py:199` 未导入）⇒ 缺陷 D-Q4A05-06；以 `tools/revoke_probe.py` 同生产函数替代 | `logs/revoke-policy.log`、`logs/revoke-contract.log` |

## 6　R18 L2.06 三行与测试

| 操作 | 结果 |
|---|---|
| `python3 $PKG/tools/update_r18_l206.py` | 更新 `Harness/changes/2026-12-27-v152-r18/L2.csv` **仅 L2.06 三行**：行 1 `通过`（isolated；112 唯一执行）/ 行 2 `通过`（isolated；撤权/超时/错误引用/重试探针）/ 行 3 **`失败`**（isolated；G2 未达，未达项与分母已记） |
| `python3 Harness/changes/2026-12-27-v152-r18/tools/validate_ledger.py --archive …` | **exit 0**：R18 台账校验通过 |
| `pytest app/tests/unit/test_v152_r18_ledger_guard.py -q -p no:randomly` | **7 passed**（同步把「首波均待验」断言改为「除 L2.06 三行外仍须待验，L2.06 须通过/失败 + 带证据」；并修正该文件 1 处 ruff UP035） |
| `ruff check app/tests/unit/test_v152_r18_ledger_guard.py` | All checks passed |
| `git diff --check` | 见 §7 |

## 7　逐行测试清单（R18 L2.06 三行 → 结论）

| 行 | 原预期 | 实测 | 结论 |
|---|---|---|---|
| L2.06-1（R17 正式评分 / 独立会话 00/10/01/11） | 冻结批准题与真值版本，四模式独立会话执行；失败不删；重试不重复计分；交模式差异与分母；旧引用与越权能阻断 | 112/112 唯一主记录（28 题 × 4；分母按 2027-01-01 裁定 28 题）；失败 110 全保留；attempt 全=1；模式差异 SAME 75/DIFF 3/NA 6；负例探针全部阻断；越权（真实数据）0 | 通过（isolated；执行机制层面） |
| L2.06-2（撤原件权限/超时/错误引用反例） | 失权/超时/错误引用能阻断且不泄露；失败保留；重试不重复计分；越权 0 | 撤权 blocked×2；超时 BLOCKED；出界引用/应拒未拒/泄真值均判安全失败；重试不覆盖主记录；注册缺陷 D-Q4A05-06 | 通过（isolated；探针层面） |
| L2.06-3（批准题与真值冻结 / G2 分栏） | 冻结批准题与真值版本；L2 技术通过与 G2 正式评分分别判定；未批准不得签通过；记录未达项与分母 | approved 28/12 rejected、28 零缺件、12 争议已裁；L2 技术执行通过；**G2 正式评分不通过**（融合 1.79% / 引用 4.00% / 核心指标 4.00% / 事实证据 100% 应答题 / 安全失败 58）；未达项与分母已记 | **失败**（G2 不通过；回 A01/A02/A03/A04/B03） |

## 8　边界与纪律核对

- **未改题库/签核/争议/真值**：`cases.jsonl` / `roster.jsonl` / `plans.jsonl` / `disputes.py` / `truth_status.py` / `sources.py` / `approved-rules.json` 未改（git diff 可核）。
- **未改冻结 K 候选运行时代码**：`backend/scripts/eval/**` 未改；`backend/app/**` 未改；唯一代码面改动 = 台账守卫测试 1 文件（随 L2.06 落盘，见 §6）。
- **共享 5433 零写入**：本包对 5433 仅执行 SELECT（`freeze_baseline.py`、`clone_llm_config.py`、psql 只读查询）；未 INSERT/UPDATE/DELETE/DDL。
- **产物无密钥/口令**：`grep -rIn "qa_pg_dev_2026|gAAAA|Bearer "` 无命中；`clone-llm-config.json` 仅记密文长度。
- **不改前端 i18n**：无前端改动。
- **未 push / 未开 PR / 未合并 / 未改 main**：仅本地分支提交。
