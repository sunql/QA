# 变更：2026-12-28-nav-frontend-timeout —— 前端 CI job 超时上限 20 → 40 分钟

- **日期**：2026-12-28
- **Phase**：NAV 专项整改 · CI 基础设施
- **状态**：draft（待 PR 合并）
- **迁移版本**：无

## 1. 需求 / 根因

前端全量套件（NAV 整改期间 **385 文件 / 4021 用例**）在 GitHub `ubuntu-latest`（4 vCPU）
上约 **16 分钟**（main 成功 run `52210026298` frontend job 15m59s）；并发/负载波动时
到 19–20 分钟 ⇒ 多次撞 frontend job 的 `timeout-minutes: 20`：

| 现象 | 证据 |
|---|---|
| #348 `Frontend / typecheck + coverage` **20m08s 被取消**（测试实际已跑完 364 passed） | job `161348890319` |
| #353（NAV-R04）frontend **20m02s 被取消** | job `161620894436` |
| #354（NAV-R01 纯文档）frontend **19m55s 失败**（exit 1） | job `161621037784` |

与各 PR 的代码无关 ⇒ 属 `ci.yml` 的 job 上限过紧（后端 unit/integration 曾有
40→90 的同类调整先例）。

## 2. 改动

- `.github/workflows/ci.yml`：`frontend.timeout-minutes` **20 → 40**（+ 注释说明）。
- `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`：`job,Frontend / typecheck + coverage` 行
  `timeout_min` **20 → 40**（由 `gen_baseline.py` 从 ci.yml 读取；已用 gen_baseline 复核输出逐字节一致）。
- **未改**：任何测试、覆盖率阈值、分片、conftest、vitest 配置、依赖版本；不跳过任何检查。

## 3. 验收

- `gen_baseline.py` 输出与 `baseline.csv` **IDENTICAL**（仅该行 timeout_min 随 ci.yml 变化）。
- 无测试断言写死 frontend timeout（grep `timeout-minutes` 在 `backend/app/tests` 只涉及
  unit 90 / integration 120）。
- 本 PR 触及 CI 表面（`ci.yml` + `baseline.csv`）⇒ merge-gate 会 exit 6，需书面裁决。
