# 缺口 #8 · CI selective vs R20 四组矩阵 —— 裁决（无冲突）

> 裁决日期：2026-12-30
> 裁决人：用户（孙启琳）
> 触发：D01-R 复核 §4.3「冲突 2」
> 结论：**无冲突。四组设计不变。**

## 1　冲突是什么（D01-R 提出）

- PR #403 把 CI 的 `integration` / `unit` 分片设了 `QA_TEST_PG_RESET=selective`（`ci.yml`）。
- R20 四组矩阵定义里 **A/C 组要求 `QA_TEST_PG_RESET=full`**：
  A(full, batch-off) / B(selective, batch-off) / C(full, batch-on) / D(selective, batch-on)，
  且 `WIKI_VECTOR_SYNC_ENABLED` 恒 true。
- 质疑：CI 把 selective 设为默认 ⇒ 「基线对照口径」是否随之变化？

## 2　核查（代码事实）

`scripts/ci/int08_group_runner.py`：

| 位置 | 事实 |
|---|---|
| `ISOLATION_ENV_VARS`（:40-55） | **含 `QA_TEST_PG_RESET`** ⇒ 子进程环境会**剥离**调度器父进程的 ambient 值 |
| `_prepareSubprocessEnv`（:196-214） | 先剥离 `ISOLATION_ENV_VARS`，再 `mergedEnv.update(group env)` |
| `:149` | `effective["QA_TEST_PG_RESET"] = resolved.pgResetMode` ⇒ 按**组 env** 显式设定 |

⇒ R20 四组的 `QA_TEST_PG_RESET` 由 `group-fingerprints.csv` 的组定义显式注入，
**不受 CI 的 ambient `selective` 影响**。

## 3　裁决

**缺口 #8 裁为「无冲突」**：

1. **四组设计不变** —— A/C 组仍 `full`，B/D 组仍 `selective`；
   `WIKI_VECTOR_SYNC_ENABLED` 恒 true 不变（本轮未改）。
2. CI 的 `QA_TEST_PG_RESET=selective` 只作用于 **CI 的 integration / unit 分片**，
   与 R20 四组的执行口径**互不影响**（runner 剥离 ambient 后按组 env 显式设值）。
3. 四组对照实验的**正式结果仍待验**（`group-matrix.csv` 全部 pending；见 R20 summary C04 待验）。
   ⇒ 本裁决只解除「CI 与四组冲突」这一**名义**问题，**不代表四组结果已产出。**

## 4　依据

- 代码：`scripts/ci/int08_group_runner.py:40-55, 149, 196-214`
- 组定义：`Harness/changes/2026-12-27-v152-r20/group-fingerprints.csv:2-9`
- D01-R 复核 §4.3「冲突 2」
- PR #403 的 `ci.yml` diff（integration + unit 分片设 `QA_TEST_PG_RESET: selective`）
