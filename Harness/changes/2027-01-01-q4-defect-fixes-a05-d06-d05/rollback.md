# Q4 第四批缺陷修复 · rollback

## 1　代码回退（单提交）

本包为**单分支本地提交**（无迁移、无前端、无 i18n、无共享 5433 写入）：

```bash
# 在 worktree 内（不要动 main）
git revert --no-edit <本包提交 SHA>
```

按缺陷独立回退（文件级）：

| 缺陷 | 回退文件 |
|---|---|
| A05-01 | `backend/scripts/eval/fusion/v152_case_sql.py`（删）、`v152_formal_run.py`、`v15_samples.py`（METRIC_LABELS + isDenyMode）、`v15_runner_docs.py`（`_runOne` 隐式改判块） |
| A05-02/03 | `backend/scripts/eval/build_fusion_cases.py` + 重跑 `python -m scripts.eval.build_fusion_cases --out-dir scripts/eval/fixtures/fusion`，或直接 `git checkout <base> -- backend/scripts/eval/fixtures/fusion/cases.jsonl` |
| A05-04 | `backend/scripts/eval/fusion/v15_runner_docs.py`（`stubForSample/seedForSample/revokeSampleDocument/restoreSampleDocument` + `sampleDocumentKind`） |
| A05-05 | `backend/scripts/eval/fusion/scoring.py`（`_textLeak` / `_scoreDeny` / `SCORER_VERSION`） |
| A05-06 | `backend/scripts/eval/fusion/v15_runner.py`（import 一行） |
| D06-01 | `backend/app/services/ai_application_runtime.py`（`_runSnapshotOrganizations` / `_assertRunSnapshotOrgScope` 及 getRun/resumeRun 调用） |
| D06-02 | `backend/app/services/ai_application_resolution.py`（`assertApplicationAuthorized`）、`backend/app/services/chat_analysis_target.py`（`_loadAuthorizedRun` / `ensureRunApplicationAuthorized`）、`backend/app/api/v1/chat_analysis.py`（各入口调用点） |
| D05 | `backend/app/services/knowledge/draft_manifest.py`（`ALLOWED_OBJECT_TYPES` + validatePayload 枚举检查）、`backend/app/services/ontology_modeling/modeling_prompt.py`（OBJECT `objectType` 校验） |

回退测试面：新增 4 个测试文件可删；既有测试改动需一并回退（`test_p1_09_review_gate.py`
的 `_okResult`/breakdown 用例、`test_v10_a03_fusion_runner_fix.py` scorer 版本断言、
`test_v15_chat_02_analysis.py` 的 `_seedApplicationRun` 夹具与新增用例）。

## 2　数据 / 环境

- **无数据库迁移**（alembic 仍 0235）。
- 专用测试库 5434 `qa_metadata_test_q4fix`：可整体丢弃/重建；本次验证仅写该库
  （测试夹具与独立 SQL 探针写入 `v14a05_proc` 夹具 schema 与 `public.evidence`
  的测试数据行，随库丢弃即可）。
- **共享 5433 `qa_metadata`：零写入**，无需回退。

## 3　行为回退风险提示

- A05-05 改了评分器判定语义 ⇒ 回退后 `SCORER_VERSION` 回到 `fusion-scorer-v1.5.0`，
  旧批次的 6 条「甲」误判会重新出现。
- D06-02 的回退会重新打开「撤应用授权后分析面仍可读受限内容」的安全缺口；
  不建议单独回退该项（可在需回退时保留 `assertApplicationAuthorized` 调用）。
