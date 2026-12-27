# R18 · 验证记录（T01–T08 / C01–C09 / L1–L3 预览）

- **候选**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（`origin/main`，第 15 次基线重算）
- **分支 / worktree**：`feat/v152-r18` / `.worktrees/v152-r18`；未 rebase / 未 merge / 未 checkout main
- **迁移**：head `0233` 单头（实测 `alembic heads`）；无新增/修改
- **隔离测试库**：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r18`（asyncpg 查询确认存在）；**未触碰 5433 `qa_metadata`**
- **Neo4j 测试**：`bolt://localhost:7688`；Milvus 逻辑库按 conftest `MILVUS_TEST_DB_NAME` 隔离
- **工具链**：backend `.venv` Python 3.12.16 / pytest 9.1.1；frontend Node v26.7.0 / npm 11.19.0
- **纪律**：同机 pytest 一律经 `python3 ~/.qa-tools/qa_pytest_lock.py` 串行互斥；未 push / 未开 PR / 未合并 / 未触发远端 CI / 未触碰生产。

## 0. 环境与基线核对（T01）

| 命令 | 实际结果 | 退出码 |
|---|---|---:|
| `git rev-parse HEAD` | `fe2fe77e0ed325085945ef8c921f41dd30149e36` | 0 |
| `git rev-parse origin/main` | 同 HEAD（一致） | 0 |
| `git status --short`（起始） | clean（仅本单新增文件） | 0 |
| `git diff --stat origin/main...HEAD` | 空（无代码差异） | 0 |
| `gh pr list --state open` | #336 R12 / #335 R13 / #334 R15 / #333 R19（均 OPEN） | 0 |
| `cd backend && .venv/bin/python -m alembic heads` | `0233 (head)` | 0 |
| asyncpg 查询 `pg_database` | 仅 `qa_metadata_test_v152_r18` 匹配（5434） | 0 |

环境明细：`evidence/baseline-env.txt`。

## 1. 任务书 §5 起始回归（逐段执行）

### 1.1 筛选命中核对（无遗漏）

```bash
git grep -nE 'L2-handoff|quality-links|v152_app_01_l1_joint|J07|J08' -- backend frontend .github Harness
# 命中：历史归档说明/文档引用（非测试入口），无需追加跑测；见本文件 §5 索引
cd backend && git ls-files app/tests | grep -E '/test_.*(v152_app_01_l1_joint|v15_int03_fusion|v15_gov_01_quality_linkage|v152_int02_projection).*py$'
# 命中 4 个文件（与任务书筛选式一致）：
#   app/tests/integration/test_v152_app_01_l1_joint.py
#   app/tests/integration/test_v15_int03_fusion.py
#   app/tests/integration/test_v15_gov_01_quality_linkage.py
#   app/tests/integration/test_v152_int02_projection.py
cd frontend && git ls-files src | grep -E '/(v152_app02_entry|DraftManagementTab|GovernanceQualityPanel)[.]test[.]tsx?$'
# 命中 3 个文件：
#   src/pages/__tests__/v152_app02_entry.test.tsx
#   src/tests/DraftManagementTab.test.tsx
#   src/tests/GovernanceQualityPanel.test.tsx
```

> 说明：任务书示例用 `mapfile`/`uv run`；本机为 zsh + worktree 约定（`.venv/bin/python` + 互斥锁 + 显式导出隔离库）。筛选命中集合与任务书正则完全一致，无遗漏套件。

### 1.2 后端起始回归（真实 PG + 完整 API 链路，锁包装）

命令：

```bash
cd backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r18' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_v152_app_01_l1_joint.py \
  app/tests/integration/test_v15_int03_fusion.py \
  app/tests/integration/test_v15_gov_01_quality_linkage.py \
  app/tests/integration/test_v152_int02_projection.py \
  -vv -p no:randomly
```

结果：**53 passed, 1 skipped, 0 failed**，**退出码 0**（78.12s）。日志：`evidence/backend-start.log`。

| 文件 | 通过 | 跳过 | 说明 |
|---|---:|---:|---|
| `test_v152_app_01_l1_joint.py` | 7 | 0 | L1 联调专项（规则发布/应用/身份矩阵/统一路径） |
| `test_v15_int03_fusion.py` | 18 | 1 | 融合评测/合同文档；跳过 `TestRealModelFusion::test_realModelProducesCitationWithinAllowedAnchors`（未配置 `V15_INT03_MODEL_NAME`/`V15_INT03_MODEL_ENDPOINT`，真实模型档待凭据） |
| `test_v15_gov_01_quality_linkage.py` | 19 | 0 | 质量七类/回链/复检/超时未知/撤权 |
| `test_v152_int02_projection.py` | 9 | 0 | 草稿/投影/恢复/审批占用/读模型 |
| **合计** | **53** | **1** | 54 个筛选节点，无失败 |

> 跳过项按纪律单列、不记为通过；真实模型档由环境方提供凭据后补跑（`blockers.md B-06`）。

### 1.3 前端起始回归与构建

命令：

```bash
cd frontend
npm run test -- src/pages/__tests__/v152_app02_entry.test.tsx src/tests/DraftManagementTab.test.tsx src/tests/GovernanceQualityPanel.test.tsx
npm run build
```

| 套件 | 文件 / 用例 | 退出码 | 结果 |
|---|---:|---:|---|
| 定向测试 | 3 文件 / **50 passed**（`v152_app02_entry` 21、`DraftManagementTab` 18、`GovernanceQualityPanel` 11） | **0** | 通过（5.71s）；日志：`evidence/frontend-tests.log` |
| 构建 | `tsc -b && vite build` | **0** | 成功（4.51s；仅 chunk >500kB 提示）；日志：`evidence/frontend-build.log` |

> `frontend-tests.log` 含 jsdom `Not implemented: window.getComputedStyle` 控制台告警（既有测试环境噪声，非测试失败；摘要 `Test Files 3 passed (3)` / `Tests 50 passed (50)`、无 `Errors` 行、退出码 0）。

### 1.4 台账校验器与守卫测试

```bash
python3 Harness/changes/2026-12-27-v152-r18/tools/validate_ledger.py \
  --archive Harness/changes/2026-12-27-v152-r18
cd backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='***@localhost:5434/qa_metadata_test_v152_r18' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_v152_r18_ledger_guard.py -q -p no:randomly
```

| 项 | 结果 | 退出码 | 证据 |
|---|---|---:|---|
| `validate_ledger.py`（表头/枚举/18 步/chainId 闭合/待验禁预填/文档齐备） | **校验通过（5 CSV 表头/枚举/18 步/chainId 闭合/文档齐备）** | **0** | `evidence/validator.txt` |
| `test_v152_r18_ledger_guard.py`（7 例） | **7 passed** | **0** | `evidence/ledger-unit-tests.log` |

> 首轮测试曾因测试夹具 `tmpPath` 名称（pytest 固定 `tmp_path`）与样例真值空格差异出现 1 failed + 4 errors（未改生产代码/台账）；已修正测试并复跑，结果以上表为准。

### 1.5 首波台账规模

| 文件 | 行数 | 状态分布 |
|---|---:|---|
| `L1.csv` | 23 | 全部 `待验`（L1.01=1 / L1.02=2 / L1.03=2 / L1.04=4 / L1.05=9 / L1.06=5） |
| `L2.csv` | 17 | 全部 `待验`（L2.01=2 / L2.02=5 / L2.03=3 / L2.04=2 / L2.05=2 / L2.06=3） |
| `L3.csv` | 14 | 全部 `待验`（L3.01=2 / L3.02=3 / L3.03=2 / L3.04=2 / L3.05=2 / L3.06=3） |
| `chain-index.csv` | 10 | 8 条业务链 + 2 条样本链 |
| `evidence-index.csv` | 31 | 20 包归档 + 4 交接件 + 2 在跑 + 1 缺失 + 样本/手册/R18 证据 |

## 2. T02 环境与样本准备核对

| 检查项 | 现状 | 状态 |
|---|---|---|
| 部署 SHA / 镜像 | 无 R18 隔离部署；共享容器（`qa-backend` digest `sha256:d1aedb38…`、`qa-frontend` digest `sha256:e8e0cc57…`、worker `qa-backend:offline` 同 digest）非授权，未使用 | 待验 |
| 模型 | `127.0.0.1:8888` 监听但无授权凭据（401）；正式端点未提供 | 待验 |
| 独立组织 A/B | 未提供真实组织/账号；隔离夹具别名仅 `p108-proc(org A)` / `p108-proc-ab(A,B)` / `p108-prod(PLANT)` 等 | 待验 |
| 管理员两名 | 未提供；隔离夹具 `p108-admin` + 测试用第二管理员 | 待验 |
| 普通与撤权用户 | 未提供真实账号；隔离用例覆盖 `p108-proc`/`p108-none`/撤权夹具 | 待验 |
| 治理员及审计账号 | 未提供；当前仓库 RBAC 无独立治理员角色（J07 待决） | 待验 |
| 回滚权限/快照/恢复窗口 | 未授权/未提供；`恢复对账.md` 为待验模板 | 待验 |
| 样本定义（采购 D1–D7） | 已在 `chain-index.csv` `R18-CH-SAMPLE-PROC-D1D7` 固化（固定日 2026-12-14，件）；夹具 `_v14_p108_support.py` / `_v14_ont04_support.py` | 定义已备；真实恢复待验 |
| 样本定义（生产 110/150） | 已在 `R18-CH-SAMPLE-PROD-73` 固化（73.33%，零总计划无数据，跨期排除）；生产负责人口径待核定 | 定义已备；正式口径待签 |
| 样本可恢复性 | 隔离测试夹具可重建；真实部署快照恢复未验证（禁止在生产造数） | 待验 |

## 3. R18.C01–C09 逐条证据

| 编号 | 结论 | 证据 / 说明 |
|---|---|---|
| R18.C01 | 通过 | `baseline.md`、`evidence/baseline-env.txt`、本文件 §0/§1.1 |
| R18.C02 | 待验（台账部分完成） | `L1-L3.csv`、`chain-index.csv`、`design.md`、`tools/validate_ledger.py`；真实登录/样本恢复未执行（`evidence-index.csv` 列出环境与夹具先验） |
| R18.C03 | 待验 | `L2.csv`（17 行）、`blockers.md B-04/B-05/B-06`、R13/R15 交接件索引 |
| R18.C04 | 待验 | `L1.csv`（23 行，两应用×三端 6 行 + 延迟/零分母/降级 + 撤权 5 行）、`blockers.md B-01/B-02/B-03` |
| R18.C05 | 待验 | `L3.csv`（14 行）、`blockers.md B-03/B-04/B-14` |
| R18.C06 | 通过（首波台账级） | `design.md §7` 影响矩阵、`tasks.md §3/§4`、校验器步骤/chainId 校验结果 |
| R18.C07 | 通过（结论提交：不建议冻结/不自动发布） | `G1-G5.md`（G1–G5 四态统计、R12 交接件、四问判定） |
| R18.C08 | 待验 | `rollback.md`、`恢复对账.md`（未执行演练；无授权窗口） |
| R18.C09 | 通过 | 归档文件清单见 `summary.md §3`；`evidence-index.csv` 下游可定位；未实测项见 `blockers.md` |

## 4. 未实测 / 待验清单（不当作通过）

全部 18 步（L1.01–L1.06、L2.01–L2.06、L3.01–L3.06）均为 `待验`，根因与责任/复跑条件见 `blockers.md`（B-01–B-19）。主要单列：

1. 真实隔离部署/真实身份/真实浏览器（C02–C05）；
2. 业务签认 0/40、12 项争议、正式规则批准（G2/L1.01/L2.04/L2.06）；
3. 真实模型凭据、真实 MCP 环境、外部告警凭据（L1.05/L2.01/L3.03）；
4. 恢复窗口/快照/回滚权限（C08/T08）；
5. R12 最终三轮与必需 check 转绿、R19 两库/语义识别率、R20 12 份四组记录（G1/G3）；
6. 300/500 题名册、J04/J07/J08 裁定、R14/R16/R17 收口（G1–G5）。

## 5. 证据索引（下游定位）

| 类别 | 路径 | 说明 |
|---|---|---|
| 台账 5 份 | `L1.csv`、`L2.csv`、`L3.csv`、`chain-index.csv`、`evidence-index.csv` | 机器可读；校验器/守卫测试约束 |
| 归档文档 | `baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`、`blockers.md`、`G1-G5.md`、`恢复对账.md` | 六件套 + 附件 |
| 校验脚本/测试 | `tools/validate_ledger.py`、`backend/app/tests/unit/test_v152_r18_ledger_guard.py` | 最小实现 + 7 例测试 |
| 本次实测日志 | `evidence/backend-start.log`、`evidence/frontend-tests.log`、`evidence/frontend-build.log`、`evidence/validator.txt`、`evidence/ledger-unit-tests.log`、`evidence/baseline-env.txt` | 脱敏；不含令牌/连接串/个人信息 |
| 20 包归档 | `Harness/changes/2026-12-27-v152-*/` | 详见 `evidence-index.csv` E-01…E-20 |
| 同批交接件 | `../v152-r12/`、`../v152-r13/`、`../v152-r15/`、`../v152-r19/`（`Harness/changes/2026-12-27-v152-r{12,13,15,19}/`） | 只读参考；PR 均 OPEN；E-30…E-33 |
| 在跑/缺失 | `../v152-r14/`、`../v152-r16/`（未收口）、R17（缺失） | E-34–E-36，不复制其结论 |

## 6. 测试节点变化（交 B5）

- **新增 unit 测试文件 1 个**：`backend/app/tests/unit/test_v152_r18_ledger_guard.py`（7 节点）；
- **未新增/未修改 `integration/` 测试文件**（分片 0 轮转）；未改既有测试断言；
- `baseline.csv` 未改；`unit-file` 基线预计 708 → **709**、unit 节点 +7；由 **B5** 判定是否/如何重算；
- 归档校验器 `tools/validate_ledger.py` 为归档内脚本，不进 CI 测试集合。
