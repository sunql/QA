# R12 · 回退与移交（T08 / C08）

## 1. 本包差异清单

本包**没有**代码/脚本差异可撤销：

| 类别 | 是否改动 | 说明 |
|---|---:|---|
| `.github/workflows/ci.yml` / `merge-gate.yml` | 否 | 原样保留 |
| `.github/scripts/check_core_test_set.py` | 否 | 原样保留 |
| `.github/ci-core-test-set.json` / `.github/ci-known-flaky-tests.json` | 否 | 原样保留（白名单仍 `{"entries": []}`） |
| `backend/app/utils/ci_*.py` | 否 | 原样保留 |
| `backend/app/tests/**` | 否 | 未新增/修改测试文件或节点 |
| `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` | 否 | 未重算（0 差异，见 `baseline-diff.md`） |
| alembic 迁移 | 否 | 未新增/未修改（head 仍 `0233`） |
| 生产/发布 | 否 | 未部署、未 push、未开 PR、未触发远端运行 |
| 归档文档/证据 | **是（仅新增）** | `Harness/changes/2026-12-27-v152-r12/` |

## 2. 回退方式

- 如需撤销本包交付物：删除 `Harness/changes/2026-12-27-v152-r12/` 或 `git revert <本包归档提交>`；该操作只影响文档/证据，不改变任何门禁行为。
- 不需要（也不应）回退任何闸门脚本、保护规则、阈值或失败证据。

## 3. 保留原严格门禁与失败证据

- `main` 分支保护保持不变：必需 check `merge-gate / failure-set-diff`（app_id 15368）、`strict=false`、`enforce_admins=false`。
- `merge-gate.yml` 保持不变：`workflow_run` 触发、默认分支 checkout、并发 group=`merge-gate-${{ github.event.workflow_run.head_sha }}` + `cancel-in-progress=true`、不传 `--allow-ci-changes` / `--flake-whitelist`、fail-closed 写回。
- `check_core_test_set.py` 保持 `zeroRedMode=absolute`，核心集合 9 jobs / 51 core suites 未缩小。
- 失败证据原样保留（未删除、未改结论）：
  - #332 check `161113200082`（exit 5 `NEEDS_REVIEW`，净丢失 1）；
  - 950fb31e 主线直推 check `161108132605`（exit 1 `NEW_FAILURES`，timeout ERROR）；
  - ddb40635 合并提交 check `161114249973`（exit 3 `STALE_RUN` + 核心 exit 1 cancelled）；
  - fe2fe77e 当前候选 check `161141328639`（exit 1 `NEW_FAILURES`，`test_同摘要并发确认幂等不重复`）；
  - e3729816 历史 check `161007793446`（exit 6 `CI_SURFACE_CHANGED`）；
  - 未为任何失败新增白名单豁免（`.github/ci-known-flaky-tests.json` 仍为空）。

## 4. 交 D 冻结清单（未闭环项）

| # | 项 | 状态 | 责任人 | 复跑/关闭条件 |
|---|---|---|---|---|
| F1 | 当前候选 `fe2fe77e` 必需检查 failure（`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`，201/409） | **阻断签收** | C3 / ONT-09（#324）；B5 核门禁 | 修复进入新 SHA 或由责任人出具书面裁决（不得降阈值/删用例） |
| F2 | 同一最终候选 SHA 三轮完整 CI + 独立检查 | **待验** | B5 主责，D 核发布条件 | 获授权后在冻结 SHA 上跑 attempt 1/2/3；每轮 9 个 job 完整、必需 check 可核查 |
| F3 | 修复若新增 `integration/test_*.py` 文件 | 待定 | B5 | 新文件合并后按既有纪律一次重算 `baseline.csv` 并复核 0 轮转 / 差异证明 |
| F4 | 最终候选与 #332 的 L2/L1/L3 跨包联验 | 待验（不在 R12 范围） | D 总控 / R18 | 见总控 §3；R12 不代签 G1–G5 |

> 冻结候选定义：全部 20 包已合并（HEAD `fe2fe77e`）+ CI/独立门禁三轮可核查 + 必需检查通过或经责任人书面批准豁免（本单不代签）。当前**不满足**，故 R12 不签发冻结建议。
