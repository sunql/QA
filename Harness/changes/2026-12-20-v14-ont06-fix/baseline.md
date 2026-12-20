# ONT-06 缺口修复线 · 基线（baseline）

- **日期**：2026-12-20
- **分支**：`fix/v14-ont06-gaps`
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-gapfix`
- **基线 HEAD**：`58b3d15c`（`test(p0-06): 第五次重算 CI 基线（本批 10 个新增 integration 文件 + 10 unit 文件 + 3 核心节点，既有节点 0 轮转）`）
- **上游归档**：`Harness/changes/2026-12-20-v14-ont06/`（ONT-06 第七批：采购只读演示与运营验证）
- **缺口来源**：
  - `Harness/changes/2026-12-20-v14-ont06/gap-ticket.md`（T07/C11 术语缺口 —— 真实业务治理**阻塞，不在本线范围**）
  - `Harness/changes/2026-12-20-v14-ont06/verification.md` §9「缺口复现记录」
  - `Harness/changes/2026-12-20-v14-ont06/evidence/binding-gaps.json`（C03/C04 绑定口径）
  - `Harness/changes/2026-12-20-v14-ont06/evidence/cache-staleness.json`（C10 缓存新鲜度）
  - `Harness/changes/2026-12-20-v14-ont06/evidence/revocation-gap.json`（C07 撤权历史重验）
  - `Harness/changes/2026-12-20-v14-ont06/evidence/reconciliation.csv` / `fixture-truth.json`
- **迁移版本**：head `0221`（ONT-05）→ 本线**不新增迁移、零 DDL**（迁移 0221 不动）
- **环境（全部隔离）**：
  - PostgreSQL：`postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14gapfix`（专用库；禁止 5433）
  - Neo4j：`bolt://localhost:7688`（禁止 7687）
  - Milvus：`MILVUS_TEST_DB_NAME=qa_v14gapfix`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口**；本线未使用真实 Milvus）
  - pytest 串行：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`

## 1. 进入本线时的缺口状态（已在 main 复现）

| 缺口编号 | 现象（基线） | 上游证据 |
|---|---|---|
| **C07** | 撤销 B 后新查询按仅 A 重算 PASS，但 `GET /api/v1/procurement/copilot/conversations/{id}` 与 `GET /api/v1/agent-runs/{id}` 仍返回旧 `final_answer`（含 B 信息 / 旧 140） | `evidence/revocation-gap.json` |
| **C03/C04** | A 实测 3 行 80（真值 2 行 60；D7 已关闭未排除）；A+B 实测 4 行 70（真值 3 行 140；D1/D5 跨组织同号碰撞 + D7）；D4 无日期异常未单列 | `evidence/binding-gaps.json`、`evidence/reconciliation.csv` |
| **C10** | 同日补收 30 后同参查询仍命中旧缓存（30）；清缓存后才见 D1 交齐（0） | `evidence/cache-staleness.json` |

基线复跑（缺口复现用例）：`unit/test_v14_ont06_fixture_truth.py` +
`integration/test_v14_ont06_fixture_scope.py` + `test_v14_ont06_readonly.py` +
`test_v14_ont06_cache_revocation.py` = **14 passed**（exit 0，缺口行为断言）。

## 2. 本线范围

- 修复 C07（安全最高优先）、C03/C04 查询口径、C10 缓存新鲜度；
- 同步更新 ONT-06 缺口复现用例断言到真值并补足回归；
- **不做**：术语缺失/待审/发布（C11，真实阻塞 P1-09/G1/G2）、P1-08 页面/E2E、
  生产部署/流量、任何采购写操作（催交/发送/ERP 写回）、真实 Oracle 连接。
