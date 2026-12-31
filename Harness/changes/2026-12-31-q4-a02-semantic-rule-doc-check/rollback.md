# Q4-A02 · 语义、规则和文档证据联合校验 · rollback

- 任务：**Q4-A02**（第四批 V1.3 · A 线 · W1）｜日期 2026-12-31｜候选 `7d521874`

---

## 1　回退对象

| # | 对象 | 性质 | 回退方式 |
|---|---|---|---|
| R1 | `Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/**` | **本包新增的唯一目录**（六件套 + `artifacts/` + `evidence/` + `deliverables/` + `tools/`） | `git rm -r Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check`（或 `git revert <本包 commit>`） |
| R2 | 专用库 `qa_metadata_test_q4a02`（5434）里的**探针残留行** | API 探针写入的 `users` / `user_roles` / `user_sessions` / `business_rule_set` / `audit_outbox` 行 | 下一轮 `pgApiClient` 每次运行会 **TRUNCATE 全库**（`app/tests/_pg_support.py:_truncateAll`）⇒ **自动清干净**；若要立即清：`TRUNCATE business_rule_set, business_rule_trial_run, user_sessions, user_roles, users RESTART IDENTITY CASCADE`（**仅限本包专用库**） |
| R3 | 本包分支 `feat/q4-a02-semantic-rule-doc-check` | 一个提交 | `git branch -D feat/q4-a02-semantic-rule-doc-check`（未推 main ⇒ 无回滚风险） |

## 2　**没改所以不需要回退**（12 项）

| # | 对象 | 为什么不用回退 |
|---|---|---|
| N1 | `backend/scripts/eval/fusion/scoring.py` / `value_compare.py` / `unit_convention.py` | **未改**（A01 的改动在 `7d521874` 基点里，不属本包） |
| N2 | `backend/scripts/eval/fixtures/fusion/cases.jsonl`（题库） | **未改** |
| N3 | `backend/scripts/eval/golden.json`（金标） | **未改** |
| N4 | `backend/scripts/eval/fusion/contract_fixture.py` / `sources.py` / `truth_status.py` / `disputes.py` | **未改**（只读引用） |
| N5 | `backend/app/services/business_rule/**` | **未改**（I-13 的缺口只登记、只复现，不修） |
| N6 | `backend/app/api/v1/business_rules.py` / `app/schemas/business_rules.py` | **未改** |
| N7 | `backend/app/tests/**` | **未新增 / 未修改** ⇒ **CI 测试面零变化** ⇒ 无需回滚测试 |
| N8 | `.github/workflows/**`、`.github/ci-core-test-set.json`、CI 基线文件 | **未改** |
| N9 | 5433 生产元库 | **只 SELECT**（工具内置 `_readOnly` 守卫）⇒ **无数据变更可回滚** |
| N10 | Milvus / MinIO | **未写** |
| N11 | `docs/1230/**`（含 `02` 派单台账） | **未改**（共享台账由 D10 / 总控统一合入） |
| N12 | 上游 A01 / B03 / D01 / D03 的产物目录 | **未改**（只引用路径与结论） |

## 3　回退后残留检查（执行清单）

```bash
# 1. 仓库层：本包目录已消失
test ! -d Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check && echo "目录已清"

# 2. 代码层：产品代码与测试面零变更
git diff --stat 7d521874..HEAD -- backend/ frontend/ .github/     # 期望：无输出
git diff --check 7d521874..HEAD                                  # 期望：无输出

# 3. CI 面
git diff --name-only 7d521874..HEAD -- backend/app/tests/        # 期望：无输出

# 4. 生产库层：只读 ⇒ 无需回滚；复核守卫仍在
grep -n "_readOnly" Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/tools/q4a02_joint_check.py

# 5. 专用库层：残留行会被下一轮 pgApiClient 的 TRUNCATE 清掉
```

## 4　配置 / 开关回退

本包**没有**改任何环境变量、`.env`、`.github/`、检索开关或配置 ⇒ **无配置回退项**。

## 5　风险

| 风险 | 影响 | 处置 |
|---|---|---|
| 回退后上游 A05 / D05 引用本包路径 | 断链 | 回退前先通知 A05 / D05 消费方；本包结论已在 `summary.md` 留摘要 |
| 专用库残留探针行被别的包误当业务数据 | 误判 | 库名 `qa_metadata_test_q4a02` 是本包独占；下一轮 TRUNCATE 自动清；**严禁**把该库当生产库引用 |
| 有人把本包的「联合结论」当成**裁定**引用 | 越权签署 | 三份文档均已显式标注「**不代签** / 待裁定 / 待验」；`deliverables/` 交接件同样标注 |
