# 公共 evidence-index 约定（D01 · 各线共用）

《QA Harness 下一批收口 V1.0》D01 §2.4 产物。所有线的新增证据统一按本约定登记，
**实际环境证据与代码历史证据分开**，并**按原 R18 预置台账挂接**（覆盖表，不改原台账）。

## 1. 证据 ID 与分类

| 前缀 | 类别 | 说明 |
|---|---|---|
| `D01-E-###` | `env_actual` / `deliverable` | D01 隔离环境实测证据（探针/角色/清单）与派生交付清单 |
| `D01-T-###` | `tool` | 可复跑工具脚本 |
| `D01-R-###` | `report` | 六件套与运行手册 |
| `D01-H-###` | `code_history` | 历史代码/台账只读引用（R13/R17/R18/R19/R20），保留原貌不覆盖 |

- `evidenceClass=env_actual`：**本次真实环境运行**产出（真实 HTTP/真实 PG/真实连接），
  `stage=isolated_actual`，必须有 `candidateSha`（隔离环境源码 SHA）、`command`、`runId`、`result`、`sha256`。
- `evidenceClass=code_history`：**代码/历史台账**引用，`stage=historical_reference`，
  `candidateSha` 写历史基线 SHA（非当前候选）或 `-`；不得把历史证据当本候选实测。
- `tool` / `report` / `deliverable`：本包工具、报告与派生清单（`stage=package_artifact`）。

## 2. 必填字段（`deliverables/evidence-index.csv`）

| 字段 | 含义 |
|---|---|
| `evidenceId` | 唯一 ID（见上） |
| `evidenceClass` | `env_actual` / `code_history` / `tool` / `report` / `deliverable` |
| `stage` | `isolated_actual` / `historical_reference` / `package_artifact` |
| `path` | 相对仓库根的路径（`Harness/changes/...`） |
| `sha256` | 文件内容 SHA-256（证据防篡改；截图/日志/JSON/CSV 同样计算） |
| `candidateSha` | 环境证据=隔离环境源码 SHA；历史引用=历史基线 SHA 或 `-` |
| `environment` | 环境指纹（隔离端点/库/端口；历史写 `historical_reference (read-only)`） |
| `role` | 执行/被验证角色（别名，不写账号口令） |
| `command` | 可复跑命令（口令一律经环境变量，不写明文） |
| `executedAtUtc` | 执行时间（UTC ISO8601）或历史归档日期 |
| `runId` | 本次运行标识（如 `d01-env-probe-20261229`）；历史引用 `-` |
| `chainId` | 关联 R18 chainId（分号分隔，可为空） |
| `result` | `PASS`/`FAIL`/`BLOCKED`/`NOT_RUN` 或实测摘要（如 `PASS 8/8`） |
| `relatedLedger` | 关联原台账（R18 L1/L2/L3 文件 + 行号或 hooks 表） |
| `note` | 备注/缺口 |

## 3. 状态纪律

- `PASS`：真实执行满足原断言；`FAIL`：已执行但不符合；`BLOCKED`：环境/授权/真值等缺失；
  `NOT_RUN`：未运行。**仅 PASS 算通过**；SKIP/取消/空集/unknown 不算 PASS。
- 证据不含明文口令、token、连接串、未脱敏原文；口令只经环境变量注入。
- 原始历史证据只读：只新增本次子目录产物，不修改 R18/R17 原文件。
- 业务审批缺失 → 状态写 `BLOCKED` 并写明责任人与待办（见 `approval-checklist.csv`）。

## 4. 按原 R18 预置台账挂接（`deliverables/r18-ledger-hooks.csv`）

- 原台账：`Harness/changes/2026-12-27-v152-r18/{L1.csv,L2.csv,L3.csv}`（23/17/14=54 行，
  10 个 chainId，`result` 全为 `待验`，**原样保留**）。
- 挂接表为**覆盖表（overlay）**：逐行列出 `ledgerFile/ledgerRow/chainId/step/ledgerRole`，
  以及 D01 可提供的环境/角色前置证据 ID、身份映射与缺口、当前前置阻断项、`hookStatus`
  （`ENV_READY` 或 `BLOCKED_*` 列表）。它**不是**执行结果，不改变原台账 `result`。
- D01 产出的环境/角色证据可供各线在对应行执行时引用；正式执行仍须取得对应审批/样本/模型/应用授权。

## 5. 各线沿用方式（最小操作）

1. 在新包 `Harness/changes/<包名>/` 下新增证据文件（日志/JSON/CSV/截图）。
2. 复制本约定字段表，追加到**本包**的 evidence-index（或沿用同一列结构）；禁止改写 `D01-*` 行。
3. `env_actual` 与 `code_history` 必须分列不同行/不同 `evidenceClass`；不得混用不同 SHA 的成绩。
4. 挂接 R18 时引用 `evidenceId` 列，不改原 `L1/L2/L3.csv` 结构；执行结果由 D03/D04/D05/D06 回填。
5. 生成/校验工具：`tools/build_evidence_index.py`（计算 sha256、生成索引与 hooks 覆盖表）。
