# Q4-A05 · 40题四组正式融合验收 · baseline（冻结快照）

- **任务**：Q4-A05（第四批 Harness V1.3 · A 线 · W4 · 授权实测）
- **日期**：2027-01-01 ｜ **分支**：`feat/q4-a05-formal-fusion-acceptance` ｜ **HEAD**：`d9c8473b`（= main，含 D05 合并）
- **K 候选**：`e3255fdb880e106651b32f470e050e16d93bdef5`（`git merge-base --is-ancestor e3255fdb HEAD` = **真**）
- **环境**：隔离库 `localhost:5434 / qa_metadata_test_q4a05`（alembic **0235**，187 张 public 表）；
  **共享 5433 `qa_metadata` 全程只读、零写入**。
- **纪律**：不改题库/争议/真值签核数据、不改冻结 K 候选代码、不代签、不 push/开 PR/合并/改 main。

## 1　冻结的候选 / 配置 / 数据 / 角色 / 模型 / 规则 / 文档

完整机器可读证据：`evidence/baseline-freeze.json`（工具 `tools/freeze_baseline.py`）。

| 维度 | 冻结值 | 证据 |
|---|---|---|
| 候选代码 SHA | K = `e3255fdb880e106651b32f470e050e16d93bdef5`；本包工作树 HEAD = `d9c8473ba36c19a1abd9c1a4ee1cec230540d88e`（含 D05 合并，K 是其祖先） | `git rev-parse HEAD`、`git merge-base --is-ancestor` |
| 镜像摘要（K） | 后端 `qa-system-backend:k-e3255fdb` = `sha256:55ef8d76…b5c10`；前端 `qa-system-frontend:k-e3255fdb` = `sha256:a8080daa…8e91`（本次未重建镜像，直接引用 K 冻结值 + `docker image inspect` 实查一致） | `evidence/baseline-freeze.json#candidate` |
| 依赖锁 | `backend/uv.lock` = `800dac33…a8c42`；`frontend/package-lock.json` = `3b46d309…ef25` | 实时 `shasum -a 256` |
| 题库/计划/名册 | `cases.jsonl` = `cf856936…3229`；`plans.jsonl` = `147945fb…5f44`；`roster.jsonl` = `6c136628…034a` | `evidence/baseline-freeze.json#files` |
| 获准规则包 | `Harness/changes/2026-12-27-v152-r13/approved-rules.json` = `e63fe19f…79d5`，`rules[]` 1 条：`PROCUREMENT_LINE_JUDGEMENT` v1（生效 `2027-01-01..2028-01-01`，`approvedBy=sunql`，`publishedBy=platuser`） | 文件 SHA-256 + `evidence/baseline-freeze.json#shared5433.business_rule_set`（5433 只读：status=PUBLISHED，digest `d51192c9…d2ef`） |
| 评分器 | `backend/scripts/eval/fusion/scoring.py` = `82a4dcf6…1f5d`，`SCORER_VERSION=fusion-scorer-v1.5.0` | 文件 SHA-256 + `evidence/score.json` |
| 数据快照 | `PROC-2026-12-14`（as_of 2026-12-14）；采购夹具文件 SHA-256 = **`e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410`**（= 签核绑定指纹 `signed_fixture_sha256`） | `procurementFixtureSha256()` |
| 角色 | 5433 `roles` 7 个：`admin, data_semantics, legal_contract, procurement_business, security_permission, session_product, user`；users 23 | 5433 只读 SELECT |
| 模型 | 正式模型 **`Qwen3.8-27B-4bit`**（= 28 题签核 `model_ref`）；隔离库 `llm_config` 由 5433 只读克隆（7 行 / active 4：`deepseek-chat`、`Qwen3.8-27B-4bit`、`MiniMax-M3`、`Qwen4-35B-A3B-4bit`）。**宿主机可达性改写**：仅把本地 oMLX 端点 `http://host.docker.internal:8888/v1` → `http://127.0.0.1:8888/v1`（宿主机不解析 `host.docker.internal`；模型名/密钥密文逐字未改）；`system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS` 同步克隆（4 个模型）。 | `evidence/clone-llm-config.json` |
| 文档版本 | 评测夹具文档 `POLICY-PROC-001`（制度副本）与 `DOC-EVAL-001`（合同原件 `contract_001.pdf` 第 1 页，锚点 `#p1`）由运行器按样本幂等播种（`seedPolicyDocument` / `seedContractDocument`）；5433 只读侧 `document_catalog` 75 行、`document_entity_relation` 5 行、`semantic_release` 9 行 | `evidence/baseline-freeze.json` |
| 签核与争议 | 40 题：**approved 28 / rejected 12**（D-11+D-17 书面驳回）；approved 28 全部带 `reviewer_ref=sunql 孙启琳`、`reviewer_signed_at=2027-01-01`、`review_valid_until=2027-07-01`、`model_ref=Qwen3.8-27B-4bit`、`signed_fixture_sha256=e004c819…dfa410`；12 项争议已裁定（Q1～Q12）；真值 `RECONFIRM`/`PENDING` 清零 | `logs/precheck.log`、`evidence/precheck-gaps.csv` |
| 正式分母 | **28 题 × 4 模式 = 112 唯一计划键**（2027-01-01 裁定：40 − 12 = 28；口径名沿用 `formal40`） | `artifacts/plan-formal40/plan-summary.json` |

## 2　执行前闸门（全部通过后才进入正式计分）

| 闸门 | 命令 | 退出码 | 实测 |
|---|---|---:|---|
| `validate_cases` | `.venv/bin/python -m scripts.eval.validate_cases --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40 --plans scripts/eval/fixtures/fusion/plans.jsonl --roster scripts/eval/fixtures/fusion/roster.jsonl` | **0** | 40 题 / 结构有效 40；approved 28 / rejected 12；结论：通过（`logs/validate_cases.log`） |
| `p1_09_review precheck` | `.venv/bin/python -m scripts.eval.p1_09_review --today 2027-01-01 --sample-fingerprint e004c819…dfa410 precheck --out …/evidence/precheck-gaps.csv` | **0** | 业务已批准 28（候选 0 / 驳回 12）；缺件 301 条全部落在驳回 12 题与 260 名册候选；**已批准 28 题零缺件**；结构缺陷 0（`logs/precheck.log`） |
| `run_fusion_v15 plan --profile formal40` | 见 `logs/plan-formal40.log` | **0** | 题数 28（期望 28）；计划键 112（期望 112）；**refuse 0 / block 0**；结论：计划成立且闸门全开（`artifacts/plan-formal40/`） |

## 3　隔离库准备（写入只发生在 5434）

- `qa_metadata_test_q4a05`：alembic 0235 空白库（187 表）。
- `tools/clone_llm_config.py`：从 5433 **只读 SELECT** 克隆 `llm_config`（7 行，逐列、id 保留）与 `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`；输出 `evidence/clone-llm-config.json`（只含 id/模型名/端点/密文长度，**不含任何明文密钥**）。
- 运行期播种（由正式驱动幂等完成）：`document_catalog` 两行（`POLICY-PROC-001` / `DOC-EVAL-001`）、`v14a05_proc.proc_order_line`（D1–D7 夹具，按样本重播）。
- 共享 5433：所有查询均为 SELECT（`freeze_baseline.py` 的取证查询 + 克隆源查询），**零写入**。

## 4　需求与上游交接

- 上游：D05（`Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/deliverables/handoff-a05-d06-d08.md`）交实际生效规则 `PROCUREMENT_LINE_JUDGEMENT v1`（digest `d51192c9…`）+ `approved-rules.json`；
  A02（`2026-12-31-q4-a02-semantic-rule-doc-check`）交三层联合校验；A01（`2026-12-31-q4-a01-fusion-measure`）交量纲归一化与 `formal28` 分母裁定（`2027-01-01-q4-a05-formal28-denominator`）。
- 签核/争议/真值：`2027-01-01-q4-signing-and-rulings`、`2027-01-01-q4-question-bank-rulings`、`2027-01-01-q4-rule01-first-approval`。
