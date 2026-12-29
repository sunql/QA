# A02 · 回退与移交（rollback）

> 本包**只新增计划闸门模块 + 单测 + CLI 子命令 + Harness 证据**；未改题库/名册/计划/金标、未迁移、未碰生产、未动 R17 / int-03 / R13 既有证据。
> **回退执行器改动不改原 R17 证据**：代码与 `Harness/changes/2026-12-29-v152-a02/` 归档相互独立。

## 1. 回退项一览

| # | 回退项 | 文件 | 影响面 | 回退方式 |
|---|---|---|---|---|
| R-1 | 新增计划闸门模块（4 文件） | `backend/scripts/eval/fusion/v152_formal_plan.py`、`_checks.py`、`_cmd.py`、`_types.py` | 仅被 `run_fusion_v15 plan` 与单测引用 | 删除 4 个文件 |
| R-2 | CLI 接线 | `backend/scripts/eval/run_fusion_v15.py` | 新增 `plan` 子命令（既有 `roster/approved-roster/mode-results/samples/generate/revoke/degrade/diff/score` 行为未改） | `git checkout d3d6731a -- backend/scripts/eval/run_fusion_v15.py`（须与 R-1 同退，否则 `plan` 导入失败） |
| R-3 | 新增单测 | `backend/app/tests/unit/test_v152_a02_formal_plan.py` | 仅测试（43 节点） | 删除文件 |
| R-4 | 归档目录 | `Harness/changes/2026-12-29-v152-a02/**` | 无运行时影响 | 保留（审计证据，**不回退**） |

**总回退（代码回到基线，归档保留）：**

```bash
cd <worktree>
git revert --no-edit <本次提交 SHA>
# 或：
git checkout d3d6731a -- backend/scripts/eval/run_fusion_v15.py
rm -f backend/scripts/eval/fusion/v152_formal_plan.py \
      backend/scripts/eval/fusion/v152_formal_plan_checks.py \
      backend/scripts/eval/fusion/v152_formal_plan_cmd.py \
      backend/scripts/eval/fusion/v152_formal_plan_types.py \
      backend/app/tests/unit/test_v152_a02_formal_plan.py
```

> 回退后仅失去 A02 计划闸门（`plan` 子命令）；`generate` / 既有评测链路与 R17 归档完全不受影响。

## 2. 未改动项（无需恢复）

| 项 | 当前 SHA-256 | 本包是否改动 |
|---|---|---|
| `backend/scripts/eval/fixtures/fusion/cases.jsonl` | `0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649` | ❌ 未改 |
| `backend/scripts/eval/fixtures/fusion/roster.jsonl` | `287282b80175bf5a96e21ea4916425c1573b27d13c49799030b5ed0ebb4ae593` | ❌ 未改 |
| `backend/scripts/eval/fixtures/fusion/plans.jsonl` | `f49d308d5f9e2c76b4b3b33c1f9ae67648faaebaeb5a5fc5278f25ac0ccdfce8` | ❌ 未改 |
| `backend/scripts/eval/golden.json` | `58ce7af5adb1809823e1e655045f898721282cb5d332e6ca738295792ce34867` | ❌ 未改 |
| `Harness/changes/2026-12-27-v152-r13/approved-rules.json` | `4ca3b5abbf94608e7cdb4277afab9b8f44d16f6dcb9898851c86017878ed1702` | ❌ 未改 |
| `Harness/changes/2026-12-27-v152-r17/**` | — | ❌ 未改（只读引用） |
| `Harness/changes/2026-12-27-v152-int-03/artifacts/replay.sh` | — | ❌ 未改（明确不作正式驱动） |

- **零迁移**（无 Alembic 版本改动）；**零前端改动**；**零生产/数据库写入**。
- 复用证据：R17 `artifacts/dry-run/formal40` 之外的既有归档保持原貌；本包干跑/反例产物均在 `Harness/changes/2026-12-29-v152-a02/artifacts/` 自有目录。

## 3. 移交（rollback 不影响交接）

- A03 接手 40×4 执行接线（`generate` 仍只产 8 题；按本包 160 键计划逐键执行；身份构造 R17-N2 待改）；
- B02 / C03 按 `handoff.md` 与 `o-issues-tracking.csv` 分派项闭环；
- 业务批准到位后由 A04 在新目录按本包 `plan` 闸门重跑正式 40×4；**不得覆盖本包或 R17 既有证据**。
