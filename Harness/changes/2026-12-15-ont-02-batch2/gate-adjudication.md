# PR #215 合并闸门裁决（exit 6 / CI_SURFACE_CHANGED）

**结论：人工裁决通过 ⇒ 由 admin 显式合并（solo 仓库的越权口）**，与 PR #205 的
exit 5 裁决同款处置。

## 1. 闸门结论（原文）

- 基线 run **49593848774**（head `98ca5b66`）：失败 **0** 条
- PR run **49703774464**（head `6075d1d2`）：失败 **0** 条
- **净新增 0 条 / 净丢失 0 条**；两次 run 的 job 可用性相同（9 个 job 全 success）
- 退出码 **6 = CI_SURFACE_CHANGED**：PR 改动了「CI 相关面」文件 ⇒ 失败集合原则上不可比
- 触发文件（闸门工具 `app/utils/ci_surface.py::_CI_SURFACE_PATTERNS` 命中）：
  - `backend/alembic/versions/0215_business_object_kpi.py`（迁移本体入清单）
  - `backend/scripts/seed_menu_config.py`（seed 脚本）
  - `backend/scripts/seed_permission_grant.py`（seed 脚本）

⚠️ **本 PR 两次 run 都是 0 失败**：不存在「失败集合差异」需要解释 —— 闸门是**预防性**
假拦（清单设计明确「偏好假拦而不是 fail-open」），需要人确认这三处改动**没有**
「让失败用例不产生 FAILED 行」的能力。

## 2. 三处 CI 相关面改动逐条核查（结论：全部纯增量）

| 文件 | 改动 | 为何不能让失败用例「不产生 FAILED 行」 |
|---|---|---|
| `backend/alembic/versions/0215_business_object_kpi.py` | **新文件**：`op.create_table("business_object_kpi")` + `op.create_index(...)`；downgrade 只 drop 自己的索引与表 | **不改任何既有表/列/约束**（`git diff` 全文只有 create/drop 自有对象）⇒ 无法塑形既有测试库让红用例变绿 |
| `backend/scripts/seed_menu_config.py` | +1 行 ITEMS：`item.objectWorkbench`（`/object-workbench`） | seed 是 **insert-only**（`on_conflict_do_nothing`）且只**新增**一行 ⇒ 不改任何既有夹具 |
| `backend/scripts/seed_permission_grant.py` | +3 行 `_ORG_GRANTS`：给 `item.objectWorkbench` 补 3 个组织的授权 | 只**新增**授权行；不删改既有授权 ⇒ 不影响既有断言的主体口径 |

## 3. 分片归属与集合口径未变（闸门担心的第二件事）

- **未动** `conftest.py` / `ci_shard.py` / `.github/workflows/**` / `pytest.ini` /
  `pyproject.toml` / `alembic.ini` / `alembic/env.py`
  （`git diff --name-only main...HEAD` 逐条核对 ⇒ **无**）。
  ⇒ 分片归属规则（integration 按排序后下标 mod 4、unit 按 `ci_shard` 哈希）不变。
- **核心测试集合未变**：`.github/ci-core-test-set.json` 未改；闸门自检
  「核心集合检查（run 49703774464）：声明 51 个文件，结果 OK」。
- PR run 的 9 个 job 全 success（4 integration + 4 unit + frontend）。

## 4. 前端作业两次红的性质（都不是本 PR 引入的回归）

| 轮次 | 红点 | 定性 |
|---|---|---|
| run 49699048368 | `MetricTab.test.tsx` 表头断言 | **真回归**：表格开横向滚动后 rc-table 多渲染一行 `aria-hidden` measure row（重复列头文案）⇒ `getByText` multiple-elements。已修（`1ed3e9e3`，断言改 `getAllByText`） |
| run 49703774464（第 1 次） | `DiscoveryReviewPage.test.tsx` 「找不到 SUPPLIER」 | **既有 flaky**：该用例用 `waitFor` 默认 1s 等待候选列表渲染；CI 全量并发下超时。**同 commit 重跑即通过**（Frontend job 9m44s success） |

## 5. 处置

1. admin 以 **squash merge** 合并 PR #215（必需检查 `merge-gate / failure-set-diff`
   为红，属显式越权合并，理由即本文）。
2. 本裁决随 **docs-only PR** 入 main（与 PR #205/#206 同款：先合并代码 PR，
   再用文档 PR 补裁决记录，避免为记录再推一轮代码 CI）。
3. 本 PR 未新增/修改任何 CI 判据文件（`.github/ci-core-test-set.json` 未动）⇒
   **无需 CODEOWNER 复核**。

关联：[[qa-system-p006-test-baseline]]、[[qa-system-ci-failure-set-diff-noise]]、
[[qa-system-merge-gate-self-reference]]、[[qa-system-branch-protection-gate-plan]]
