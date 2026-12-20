# ONT-05 · 验证与取证记录

- **日期**：2026-12-20　|　**base**：`e8a82983`　|　**分支**：`feat/v14-ont-05`
- **环境**（全部隔离，未连生产）：
  - PG：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14ont05`
    （专用空库；`conftest` 跑 `alembic upgrade head`；**禁止 5433**）
  - Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`（**绝不可 7687**；本包未使用 Neo4j 图操作）
  - Milvus：`MILVUS_TEST_DB_NAME=qa_v14ont05`；`MILVUS_URI=http://127.0.0.1:19531`（死端口；本包不触向量库，不 drop `default`）
  - 串行：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`（同机另一条线 ONT-04 也在跑）
  - 版本：Python 3.12.14；pytest 9.1.1；Node v26.7.0；npm 11.19.0；FastAPI 0.141（仓库锁文件）
- **退出码**：除下文 Frontend E2E 未执行外，全部为 0。

## 1. 起始回归 + 本包套件（任务书 §5 口径，替换实际文件路径）

```bash
# 收集
pytest --collect-only -q \
  app/tests/unit/test_agent_orchestration_runner.py \
  app/tests/unit/test_agent_runtime_service.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/unit/test_v14_ont05_policy.py \
  app/tests/integration/test_v14_ont05_sandbox.py \
  app/tests/integration/test_v14_ont05_idempotency.py
# => 143 tests collected in 0.42s

# 实跑
... pytest -q -p no:randomly <同上 7 个文件>
# => 143 passed in 85.89s (0:01:25)  退出码 0
```

分项（本轮分别实跑）：

| 套件 | 结果 |
|---|---|
| 任务书起始回归 4 套件（agent runner / agent runtime / a02 execution context / ONT-02 acceptance） | **100 passed** in 52.27s |
| ONT-05 全部（unit 17 + sandbox 19 + idempotency 7） | **43 passed** in 36.54s |
| ORM CHECK / ORM SSOT / schema drift（unit 3 文件） | **31 passed** in 14.21s |
| 路由鉴权守卫 / 真实 app 装配 / 迁移单 head / D09 路由去重 / D10 工具白名单 | **78 passed** in 43.14s |
| 并发与故障注入脚本 `deliverables/run_concurrency_fault_injection.sh`（C07/C08/C10） | **4 passed** in 6.10s |
| `git diff --check` | exit 0（无空白错误） |

## 2. 失败 / 修复 / 回归 / 恢复留痕

| # | 阶段 | 失败节点/现象 | 根因 | 修复 | 回归结果 |
|---|---|---|---|---|---|
| F1 | T02 红灯 | `test_c01_...` 首次 404（路由未挂载） | autouse `_ont05Env` fixture 晚于 integration `client` fixture 执行 ⇒ 建 app 时开关仍关 | 测试模块内覆盖 `client` fixture：先 `monkeypatch.setenv("ENABLE_ONTOLOGY_ACTIONS","true")` + `getSettings.cache_clear()` 再 `pgApiClient()` | 19 passed（sandbox） |
| F2 | T03/T04 | 禁用/注册/绑定接口 500：`CurrentUser` 无 `username` | API 路由用了 `admin.username`（实际字段 `userId`） | 改 `admin.userId`（3 处） | 相关节点全部转绿 |
| F3 | C02 | 自批返回 `APPROVER_ROLE_REQUIRED` 而非 `SELF_APPROVAL` | 服务先查审批员角色、后查自批 | 调整判定顺序：先自批（具体原因）再审批员角色（审批与撤销两处） | 19 passed |
| F4 | 前端 | 重试按钮 `getByRole(name:"重试")` 找不到 | antd 两字按钮自动插空格（仓内已知坑） | 测试改用 `/重\s*试/` | 9 passed |
| — | 恢复 | C10 抢占后中断 + 禁用 + recover | —— | `BLOCKED/ACTION_DISABLED`，处理器 0；不确定状态 `FROZEN/STATE_UNVERIFIABLE` | PASS |

> 任务书要求「先建失败测试（RED）」：本轮以 F1–F3 实际失败节点留痕 + 全部通过节点为证据；未伪造未执行的红灯。

## 3. 迁移验证

- `alembic upgrade head`（对 `qa_metadata_test_v14ont05`）：`0220 -> 0221` 成功，退出码 0。
- `alembic heads` → `0221 (head)`；`alembic current` → `0221 (head)`（**单 head**）。
- ORM 与迁移一致性：`test_orm_check_constraints.py`（CHECK 名字与表达式逐字节规范化对比）、
  `test_orm_schema_ssot.py`（索引/唯一约束）、`test_schema_drift.py`、`test_check_schema_drift.py` 全绿。
- 旧数据兼容：0221 只新增 `ont05_*` 表，**零数据写入**、不改既有列；可逆（downgrade 逆序 drop）。

## 4. 前端（任务书 §5 建议命令，实际路径）

```bash
cd frontend
npm ci --offline --no-audit --no-fund                  # 488 packages（锁文件；离线缓存）
npm run test -- src/tests/ont05Actions.test.tsx        # 9 passed
npm run test -- src/i18n/i18n.test.ts src/tests/ont03Governance.test.tsx src/tests/ont05Actions.test.tsx
# => 3 files, 41 passed
npm run build                                          # tsc -b && vite build 成功（4511 modules）
```

- 覆盖：加载 / 空态 / 超时重试 / 禁用能力不可选 / 保存绑定（expectedRevision）/ 客户端拒绝脚本URL动态导入 /
  409 冲突 / 403 无权限 / 中英文 / 键盘焦点（按钮 focus）。
- **未执行**：`npm run test:e2e -- e2e/ont_05.spec.ts`（未新增 e2e spec；真实工作台页面联调受 T03 上游阻塞，见 tasks.md）。
- 留痕：无 Playwright 截图（未执行 E2E）；组件单测 + 构建产物已验。

## 5. 探针与零外发证据

- 探针报告：`deliverables/probe-report.md`
- 零外发证据：`deliverables/zero-outbound-evidence.md`
- 探针自检：`test_t01_探针本地替身可检测违规外发与业务增量` PASS
- 全部执行类用例（C01–C12）均以 `assertZeroRealDelta` 断言：真实业务表零增量 + 外发尝试 0 +
  处理器计数（0/1）+ 隔离模拟账本条数（0/1）。

## 6. 专项交付物

| 交付 | 路径 |
|---|---|
| T01 入口盘点 | `deliverables/entry-inventory.csv` |
| C6 请求与响应样例（实跑） | `deliverables/c6-request-response.md`、`deliverables/evidence-capture.json` |
| 提交绑定样例 | `deliverables/submit-binding-samples.md`、`deliverables/binding-samples.json` |
| 状态转换表 | `deliverables/state-transitions.md` |
| 并发与故障注入脚本 | `deliverables/run_concurrency_fault_injection.sh`、`deliverables/concurrency-fault-injection.md` |
| 授权及撤销记录 | `deliverables/authorization-revocation-records.csv` |
| 探针 / 零外发证据 | `deliverables/probe-report.md`、`deliverables/zero-outbound-evidence.md` |
| 向 ONT-06 采购拒绝证明 | `deliverables/procurement-refusal-proof.md` |
| 向 P1-08 禁用样例 | `deliverables/disabled-sample-for-p1-08.json` |

## 7. 未执行 / 阻塞清单（如实披露）

| 项 | 原因 | 复跑条件 |
|---|---|---|
| T03 语义版本 / 执行上下文真实联调 | P1-04、P1-06 未交付 | 上游交付后对齐版本标识、重跑 C05/C06 与前端 |
| T04–T05 与 ONT-04 授权实例联调 | ONT-04 未交付 | ONT-04 提供授权实例后替换沙箱 `ont05_grant` 适配层，重跑 C02–C05 |
| P1-08 应用清单对接 / 两读应用动作集合 | P1-08 未交付 | P1-08 应用清单落地后核查无沙箱动作 |
| 工作台 × Agent 真实双入口联验 | P1-06 / 前端联调 | 具备真实执行上下文后重跑 C07/C11 |
| 采购只读演示 / REST-MCP 对照 / G3 | 第七批 P1-10、ONT-06、G3 联合 | 由对应包执行；**本包未计入 G3** |
| 生产部署 / 生产计数 | 任务书禁止 | 生产计数 `unknown`（未采样） |
| Playwright E2E / 截图 | 未新增 spec，真实 UI 联调阻塞 | T03 上游就绪后补 `e2e/ont_05.spec.ts` |

---

## 补记（2026-12-20 · CI 回归红修复）

- `test_agent_tool_acl.py::test_credential_deny_list_covers_every_credential_column_table` 红：
  新表 `ont05_intent` 的 `claim_token` 命中凭据列探测正则 `_token$`。
- 修复：`agent_tool_metadata_boundary.CREDENTIAL_OWN_TABLES` 显式加入 `ONT05_INTENT`
  （隔离沙箱幂等账本，不得进入 Agent 可查白名单）；未削弱探测正则。
- 复跑：`app/tests/integration/test_agent_tool_acl.py` ⇒ **30 passed**（14.06s，exit 0）。

---

## 合并注记（2026-12-20 · 变基到含 #267 P1-10 / #263 ONT-04 的 main 后）

- 与 #263（ONT-04）冲突并**双方保留**：
  - `backend/app/config.py`：`ENABLE_OBJECT_KNOWLEDGE`（ONT-04）与 `ENABLE_ONTOLOGY_ACTIONS`（ONT-05）两块 Field 共存；
  - `backend/app/main.py` / `backend/app/tests/_testapp.py`：两个条件挂载块共存（同款依赖）；
  - `frontend/src/pages/object-workbench/objectWorkbenchSections.tsx`：`objectKnowledge` 与 `ontologyActions` 两个页签 + 两个探测函数共存；
  - `frontend/src/i18n/{zh-CN,en-US}.ts`：`objectKnowledge` 与 `ontologyActionsPanel` 文案块共存（`objectKnowledge` 短键补逗号）；
  - `backend/app/tests/unit/test_feature_flags_two_state.py`：ONT-04 与 ONT-05 两条 `_ROUTE_GATES` 共存。
- 变基后复跑：
  - 后端：`test_feature_flags_two_state.py` + `test_v14_ont05_policy.py` + `test_v14_ont05_sandbox.py` + `test_v14_ont05_idempotency.py` + `test_agent_tool_acl.py` + `test_route_auth_guard.py` + `test_app_wiring.py` ⇒ **101 passed**（76.98s，exit 0）；
  - 前端：`ont05Actions` + `ont04Knowledge` + `ont03Governance` + `i18n.test` ⇒ **57 passed**；`npx tsc -b` exit 0。
