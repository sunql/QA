# R12 · 基线差异证明（T06 / C06）

## 1. 结论

**当前 HEAD（`fe2fe77e`）与仓库 `baseline.csv` 独立重算后 0 差异；本批无变化，不再空重算。**

- 基线文件：`Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`
- 基线行数（数据）：**1435** = `job` 9 + `core-suite` 51 + `core-node` 667 + `unit-file` 708
- 当前 HEAD 树实测：unit 测试文件 708（与基线逐行一致）；integration 测试文件 **564**（141/141/141/141）；核心集成套件 51；pytest `--collect-only` 核心节点 667（独立重算，见 §5）
- 既有核心节点 **0 轮转**；未删除失败用例、未降低阈值、未改保护规则、未改 `ci-core-test-set.json`（最后一次改动 `323e3ad3`，早于本批）

## 2. 第 12–15 次重算链（台账复核）

| 次序 | 提交 | 版本（main） | baseline.csv 行数 | unit 文件 | 核心节点 | 核心套件 / 作业 | integration 文件 | 变化原因 |
|---|---|---|---:|---:|---:|---|---|---|
| 第 11 次 | `85d85138` | V1.5/V1.5.1 全 18 包 | 1376 → **1428** | 699 → 708 | 624 → 660 | 51 / 9 | 544 → 550 | +7 个 `test_v15_*` integration 文件 + 1 unit 文件；+36 核心节点 |
| 第 12 次 | `fac5c55f` | `ecfdb9a9` | **1428 → 1428（0 行变更）** | 708 | 660 | 51 / 9 | 550 → **553** | V1.5.2 第 1 批 7 包（#310–#316）：+3 integration 文件（`test_v152_int02_semantic_draft.py`、`test_v152_int02_projection.py`、`test_v15_int_07_permission_matrix.py`）；均排在 51 核心套件之后 ⇒ 不移动核心节点 |
| 第 13 次 | `e3729816` | `a5ec2506` | **1428 → 1435（+7 行）** | 708 | **660 → 667** | 51 / 9 | 553 → **563** | V1.5.2 第 2 批 9 包（#320–#328）：+10 integration 文件；+7 核心节点全部来自核心套件 `test_governance_write_route_auth.py` 的参数化路由守卫（新路由：`POST /api/v1/business-rules/from-candidate/{candidateId}`、`POST /api/v1/ontology-modeling/candidates/void`、`GET /api/v1/ops-metrics/export`、`GET /api/v1/business-rules/approved`、`GET /api/v1/business-rules/{code}/review`、`GET /api/v1/ontology-modeling/candidates/{candidateId}/events`、`GET /api/v1/ops-feedback/cases/{caseId}/trace`）；既有节点 0 轮转 |
| 第 14 次 | `950fb31e` | `92b540ca` | **1435 → 1435（0 行变更）** | 708 | 667 | 51 / 9 | 563 → **564** | V1.5.2 第 3 批 3 包（#329–#331）：A4 新增 1 integration 文件 `test_v152_app_01_l1_joint.py`（排在核心套件之后）；B4 仅扩既有文件（integration +5 / frontend +6）、A5 改既有测试文件 ⇒ 不改 baseline.csv、0 轮转 |
| 第 15 次 | `fe2fe77e` | `ddb40635` | **1435 → 1435（0 行变更）** | 708 | 667 | 51 / 9 | 564 → **564** | C5 ONT-10（#332）：无新增 integration 文件（仅扩既有 `test_v152_int02_projection.py` +4 用例）⇒ 0 轮转；重算确认 0 变化 |

> 第 12/14/15 次重算提交**只改台账 README、未改 `baseline.csv`** —— 因为差异恰为 0 行；本单不制造新的空重算提交。

## 3. 本批各包新增测试清单（按路径 / 节点分类）

| 批次 | 包 / PR | 新增 `integration/test_*.py` | 新增 `unit/test_*.py` | 前端 / 既有文件变化 | 对 baseline 的影响 |
|---|---|---|---|---|---|
| 第 1 批 | C1 #314 | `test_v152_int02_semantic_draft.py`、`test_v152_int02_projection.py` | 无 | 既有文件扩展 | +2 integration 文件（排序在核心套件之后） |
| 第 1 批 | D1 #315 | `test_v15_int_07_permission_matrix.py` | 无 | — | +1 integration 文件 |
| 第 1 批 | A1 #310 / B1 #312 / A2 #311 / D4 #316 | 无 | 无（改既有） | 既有文件扩展 | 0 |
| 第 2 批 | B2 #321 | `test_v152_rule_01_ai_review.py` | 无 | 既有文件扩展 | +1 integration；核心节点 +1（`test_governance_write_route_auth.py` 路由守卫） |
| 第 2 批 | C2 #323 | `test_v152_ont_07_canvas.py`、`test_v152_ont_07_validity.py` | 无 | 既有文件扩展 | +2 integration |
| 第 2 批 | C3 #324 | `test_v152_ont_09_import_apply.py`、`test_v152_r4_batch_recovery.py` | 无 | 既有文件扩展 | +2 integration |
| 第 2 批 | C4 #325 | `test_v152_ont08_modeling.py`、`test_v152_ont08_recovery.py` | 无 | 既有文件扩展 | +2 integration；核心节点 +1（候选 void 路由） |
| 第 2 批 | D2 #326 | `test_v152_int_05_three_ends.py`、`test_v152_int_05_revocation.py` | 无 | 既有文件扩展 | +2 integration |
| 第 2 批 | A6 #328 | `test_v152_app02_entry.py` | 无 | 既有文件扩展 | +1 integration；核心节点 +1（`/me/ai-applications`） |
| 第 2 批 | A3 #320 / B3 #322 / D3 #327 | 无 | 无（改既有） | 既有文件扩展 | 0 |
| 第 2 批 | 其他核心节点 | — | — | 参数化路由守卫扩 7 条（见 §2 第 13 次） | 核心节点合计 +7（全部计入 `test_governance_write_route_auth.py`） |
| 第 3 批 | A4 #329 | `test_v152_app_01_l1_joint.py` | 无 | 既有文件扩展 | +1 integration |
| 第 3 批 | A5 #330 / B4 #331 | 无 | 无（改既有） | 既有 integration +5 / frontend +6 | 0 |
| C5 增补 | C5 #332（ONT-10） | 无（扩既有 `test_v152_int02_projection.py` +4 用例） | 无 | 前端新增/扩展多个测试文件（`knowledgeDraftsApi` / `draftLinks` / `DraftManagementTab` / `DraftProjectionsPanel` / `ontologyDraftsI18n` 等） | 0：前端无节点级基线（whole-job core），既有 integration 文件扩展不新增基线行 |

**总新增 `integration/test_*.py` = 14 个**（第 12 次 +3、第 13 次 +10、第 14 次 +1，第 15 次 +0）。另有 6 个辅助文件（`_v152_*_support.py`，非 `test_*.py`，不参与分片清单与基线行）。
另外，期间插入的非 V1.5.2 修复 / UI 中文化提交（#305–#309、#317–#319）未新增 backend `test_*.py`（仅改既有测试与前端测试）⇒ 不改变 `baseline.csv`。
**前端覆盖与后端分片的分界**：frontend 只有 1 个 whole-job 基线行（`Frontend / typecheck + coverage`），前端新增/扩展测试不改变 `baseline.csv` 行数；只有 `integration/` 新增/删除/重命名 `test_*.py` 才会因「排序后下标 mod 4」移动核心节点归属。

## 4. 当前树静态核对（未跑 pytest 前即可复核）

| 检查 | 结果 |
|---|---|
| baseline `unit-file` 行 708 vs `backend/app/tests/unit/**/test_*.py` 实际 708 | 一致 |
| baseline `core-suite` 51 vs `.github/ci-core-test-set.json` 51 项 | 一致 |
| baseline `core-node` 667 涉及的全部 suite ∈ `coreIntegrationTests`；51 个核心套件均有节点行 | 无越界 / 无空套件 |
| `integration/test_*.py` 实际 564，按排序下标 mod 4 = 141/141/141/141 | 与台账一致 |
| 新增 `test_v152_*` / `test_v15_*` 文件均排在 51 个核心套件（最大 `test_user_clearance.py`）之后 | 不移动既有核心节点（0 轮转） |
| 第 13 次 `+7` 节点 diff | `git show e3729816 -- baseline.csv`：仅 7 行新增，0 行修改 |

## 5. 独立重算证明（本次实际执行）

命令（工作流同款，生成到临时文件后与仓库 `baseline.csv` 对比）：

```bash
cd backend
# 51 个 coreIntegrationTests 的 pytest --collect-only（锁包装、隔离库）
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest --collect-only -q -p no:randomly \
  $(python3 -c "import json; print(' '.join(json.load(open('../.github/ci-core-test-set.json'))['coreIntegrationTests']))") \
  > /tmp/r12_core_collect.txt
cd ..
backend/.venv/bin/python Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py \
  . /tmp/r12_baseline.csv /tmp/r12_core_collect.txt
diff -u Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv /tmp/r12_baseline.csv
```

> 实际结果（2026-12-27，HEAD `fe2fe77e`）：`COLLECT_EXIT=0`（667 tests collected in 4.89s）；`GEN_EXIT=0`（unit 708 / integration 564=141×4 / core suites 51 / core nodes 667 / rows 1435）；`DIFF_EXIT=0`（`diff -u` 输出 0 字节）。完整输出见 `evidence/baseline-gen.txt` 与 `verification.md` §6.2。
