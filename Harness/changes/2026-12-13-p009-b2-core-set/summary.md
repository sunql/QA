# P0-09 B2（= P0-06 T04）六个 P0 套件进核心集合 — 汇总

## 问题

1. `.github/ci-core-test-set.json` 的 34 个核心 integration 套件**不含**任何 P0 阶段
   验收套件（实测 `[c for c in core if 'test_p0' in c] == []`）⇒ absolute 模式下
   这 6 个套件红了也不阻断合并。
2. `policy.enforcedBy` 写着「**净新增失败不再是判据**」—— 与 `ci_judge.py`
   （`diff.added` 仍判 `_REASON_NEW_FAILURES`）**相反**。两道闸门是**串联**的，
   不是替代关系 ⇒ 描述会误导后来者把 failure-set-diff 关掉。
3. `.github/ci-core-test-set.json` 只在 CODEOWNERS 里有复核人，**不在**
   `ci_surface.py` 的「CI 相关面」清单里 ⇒ 改核心集合定义**不触发**退出码 6
   的人工仲裁（缩小核心集合就能让闸门变绿）。

## 变更

| 文件 | 内容 |
|---|---|
| `.github/ci-core-test-set.json` | `coreIntegrationTests` 34 → **41**：+6 个 P0 套件 +`test_p0_09_t03_public_example.py`；`enforcedBy` / `rationale` 恢复「net-new 始终生效」；`updated` 2026-12-13 |
| `backend/app/utils/ci_surface.py` | CI 相关面增加 `^\.github/ci-core-test-set\.json$` |
| `backend/app/tests/unit/test_ci_surface.py` | 新增 1 条：核心集合定义改动必须被标记 |

## 证据

**逐套件收集数（`pytest --collect-only`）**

| 套件 | 用例 | 分片（find+sort 下标 mod 4，443 文件） |
|---|---:|---:|
| `test_p0_01_acceptance.py` | 15 | 0 |
| `test_p0_01_cross_entry_matrix.py` | 9 | 1 |
| `test_p0_01_execution_wiring.py` | 12 | 2 |
| `test_p0_07_acceptance.py` | 11 | 3 |
| `test_p0_08_acceptance.py` | 17 | 0 |
| `test_p0_08_c05.py` | 7 | 1 |
| `test_p0_09_t03_public_example.py` | 19 | 2 |
| **合计** | **90** | 分片均摊 111/111/111/110 |

**「一项失败确实阻断」的证明**

- 单测 `test_ci_check_core_test_set_absolute.py::test_real_absolute_verdict_is_red_when_core_fails`
  —— coreIntegrationTests 内文件出现失败 ⇒ absolute 判定红（5 passed）。
- 解析校验：`41` 条全部文件存在（脚本第 3 条判据：核心套件文件缺失即退出码 1）。
- 闸门自身回归：`test_ci_surface`(42)、`test_ci_check_core_test_set_absolute`(5)、
  `test_ci_merge_gate_workflow`(18)、`test_ci_flakes`(39)、`test_ci_codeowners`(9)、
  `test_ci_gh`(46) 全绿。

## 边界与后续

- **absolute 判据本身未改**（仍是「核心集合内任何失败即红」），只扩大集合。
- 本 PR 改 `ci_surface.py` + 核心集合定义 ⇒ merge-gate 会判**退出码 6（CI 相关面
  变化，需 CODEOWNER 仲裁）** —— 这是设计意图，不是回归。
- 新增 integration 文件会按 `find|sort` 下标 mod 4 **轮转后续文件的分片**（既有
  已知行为）；本轮新增的 `test_p0_09_t03_public_example.py` 落在 index 330。
- **闸门读的是 main 的定义，不是 PR 的**：merge-gate workflow checkout
  `default_branch`（`.github/workflows/merge-gate.yml:76`）⇒ 本轮核心集合检查
  在 run `49098431083` 上报告「声明 **34** 个文件 / 结果 OK」，即 **41 套件要到
  合并后才被闸门强制**。这是设计（防 PR 改判据），不是漏配。
- 三轮同版完整回归（T07）仍需在最终候选 SHA 上执行。
