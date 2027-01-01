# Q4 第四批缺陷修复 · verification

> 环境：worktree `backend/.venv`；`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_q4fix`（alembic 0235）；
> `TEST_NEO4J_URI=bolt://localhost:7688`（integration conftest 隔离守卫要求）。共享 5433 只读零写入。

## 1　TDD 红阶段（修复前）

| 测试 | 结果 |
|---|---|
| `app/tests/unit/test_q4_defect_fixes_a05.py` | **15 failed / 3 passed**（数据题无 SQL、缺标签、题级 deny 未覆盖、未声明制度注入、`_textLeak` 误伤「甲」、013/009 breakdown、013/014/040 缺 deny_modes、`_constructEvalUser` 未导入——逐项对应缺陷） |
| `app/tests/unit/test_q4_defect_fixes_d05.py` | 收集期 **ImportError: ALLOWED_OBJECT_TYPES**（修复前不存在该枚举校验） |
| 集成断言（D05 objectType 草稿/预检 422、D06-01 旧快照 403、D06-02 撤授权后 403） | 修复前行为由缺陷档案实测复现（`l2_04_publish_draft.json` 发布 422；`row_20/21/22` 200 泄漏） |

## 2　绿阶段（修复后）

命令（均在 `backend/` 下）：

```bash
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_q4fix' \
TEST_NEO4J_URI='bolt://localhost:7688' .venv/bin/python -m pytest <files> -q
```

| 套件 | 结果 |
|---|---|
| **新增缺陷测试**：`unit/test_q4_defect_fixes_a05.py`、`unit/test_q4_defect_fixes_d05.py`、`integration/test_q4_defect_fixes_a05_sql.py`、`integration/test_q4_defect_fixes_d05_api.py`、`integration/test_q4_defect_fixes_d06_api.py` | **28 passed**（21.44s） |
| `integration/test_v15_chat_02_analysis.py`（含新增 D06-02 用例 + 既有 15 用例） | **16 passed**（25.15s） |
| `integration/test_v15_int02_draft.py` + `test_v152_ont08_modeling.py` + `test_v15_ont08_modeling.py` + `test_v152_ont08_recovery.py` | **51 passed**（65.42s） |
| `integration/test_v152_int02_semantic_draft.py` | **7 passed**（11.56s） |
| 单测回归批次：`test_v10_a03_fusion_runner_fix.py`、`test_q4_a01_unit_convention.py`、`test_p1_09_review_gate.py`、`test_p1_09_cases.py`、`test_v152_a02_formal_plan.py`、`test_v15_int03_generation.py`、`test_v15_int03_roster.py`、`test_v15_ont08_modeling.py`、`test_v15_int02_draft.py` | 首轮 307 passed / 3 failed（均为 `test_p1_09_review_gate.py` 未按 `deny_modes`/新题库更新夹具）→ 更新 `_okResult` 使用 `expectedDecisionFor`、breakdown 用例显式注入期望后：`test_p1_09_review_gate.py` **50 passed**（26.16s），其余 8 文件 260 passed 未受影响（合计 310 passed） |
| `integration/test_v14_p108_runtime.py` + `test_v15_int_04_apps.py` + `test_v152_app_01_l1_joint.py` | 见下方「回归（应用运行面）」 |

## 3　A05 评分变化（旧运行结果重评分）

- 用修复后的评分器（`fusion-scorer-v1.5.1`）+ 修复后的 `cases.jsonl`，对 2027-01-01
  `evidence/formal-run/results.jsonl`（112 键）重评分：`evidence/formal-rescore.json`
  - 修复前（存档 `score.json`）：通过 **2** / 失败 52 / 安全失败 58
  - 修复后重评：通过 **16** / 失败 44 / 安全失败 52（`accuracy 1/7 = 14.29%`，gate 仍 false）
  - 新增通过 14 键：013×4、014×00/01、040×00/01、027×00/01、028×00/01、032×00/01
  - 剩余 96 键（22 道数据题 × 4 + 027/028/032 × 10/11 等）**必须按新候选重跑**才能体现
    SQL 注入与「不注入未声明制度副本」修复的效果（旧结果本身是旧驱动产生的）。
- **未重跑 112 键正式矩阵**（任务书允许；G2 需按新候选重锁后重跑）。
- 小规模证明 SQL 已注入：`evidence/sql-probe.json` + 集成
  `test_q4_defect_fixes_a05_sql.py`（真实 PG 5434 + 夹具 + 只读守卫）：
  FUSION-001 = 6 行 / 逾期 2 行 60 件；FUSION-003 = 7 行 / 3 行 140 件；
  FUSION-012 = 2 行 / 1 行 30 件；013/027/040 无数据查询。

## 4　D06 / D05 验证要点

- **D-Q4D06-01**（`test_q4_defect_fixes_d06_api.py`）：真实 PG + 完整 API —— A+B 查询
  140 前置 200 → 删除 `user_organizations(B)` → `GET runs/{runId}` **403
  `RUN_SNAPSHOT_OUT_OF_SCOPE`**（响应无 `140`/`B:PO01:10`）、`POST resume` 403、
  新查询仍 200/60。
- **D-Q4D06-02**（`test_v15_chat_02_analysis.py`）：删 `ai_application_grant` 后
  `drilldown(runId)` / `favorites/{id}/open` / `exports/{id}/download` /
  `exports/{id}/copy` 全 **403 `APPLICATION_NOT_AUTHORIZED`**（撤授权前 200/201 前置）。
- **D05 ONT-08**（`test_q4_defect_fixes_d05_api.py`）：`objectType=ENTITY/DIM` 草稿建立
  **422 `INVALID_PAYLOAD`** 且零草稿行；预检 `ok=false` + `INVALID_PAYLOAD`；
  `objectType=Transaction` 201；候选解析将 `ENTITY` 标 INVALID。

## 5　静态检查

- `git diff --check`：通过（无空白/冲突标记）。
- `ruff check` 本次新增/改动文件：通过；仅剩**既有**告警——`app/api/v1/chat_analysis.py`
  （全文件既有 `B008` Depends 调用，非本次引入）与
  `app/services/ontology_modeling/modeling_prompt.py`（既有 `UP035` 第 37 行、
  `B007` 第 223 行，非本次引入）。
- 未改：前端/i18n、迁移（无新增 migration）、共享 5433、签核/争议数据文件其它字段。

## 6　回归（应用运行面）

| 套件 | 结果 |
|---|---|
| `integration/test_v14_p108_runtime.py` + `test_v15_int_04_apps.py` + `test_v152_app_01_l1_joint.py` | **37 passed**（70.49s） |
