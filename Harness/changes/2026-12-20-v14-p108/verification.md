# P1-08 验证（verification）

> 所有测试均在独立 worktree（`feat/v14-p1-08`，基线 `58b3d15c`）与**专用可销毁 PostgreSQL**
> 上串行执行；未碰生产/共享库，未部署，未推送。

## 1. 环境与依赖

| 项 | 值 |
|---|---|
| 代码 | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-p108`（分支 `feat/v14-p1-08`） |
| 基线 HEAD | `58b3d15c` |
| PostgreSQL | `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:...@localhost:5434/qa_metadata_test_v14p108`（真实 PG，非 5433） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（本包查询不触图库） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14p108`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口**；本包不依赖 Milvus/向量检索） |
| Python | `3.12.14`（`backend/.venv`） |
| Node | `v26.7.0`；前端依赖按 `package-lock.json` 用 `npm ci` 安装 |
| 串行 | 所有 pytest 经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...` |
| 迁移 | `alembic heads` → `0222 (head)`（`down_revision="0221"`，单 head） |

## 2. 命令与结果

### 2.1 T01 RED（实现前失败测试，2026-12-20）

临时写 `app/tests/integration/test_v14_p108_red.py`（缺版本仍发布 / 跨应用读取），
实现前运行：**`2 failed in 14.67s`**（未实现路由 404 ≠ 期望），随后并入正式 C01/C08 测试并删除临时文件。

### 2.2 起始回归 + P1-08 后端（任务书 §5 套件 + 本包全部）

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14p108" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14p108" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_agent_runtime_service.py \
  app/tests/unit/test_agent_orchestration_runner.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/unit/test_semantic_release_service.py \
  app/tests/unit/test_kpi_sql_compiler.py \
  app/tests/unit/test_v14_p108_manifest.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v14_p108_procurement_migration.py
```

结果：**退出码 0，186 passed in 111.72s**（0 failed / 0 skipped）。

服务拆分（`ai_application_service.py` < 800 行 → 拆出 state/transition mixin）后复跑本包 4 个测试文件 + 特征开关：

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_p108_manifest.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v14_p108_procurement_migration.py \
  app/tests/unit/test_feature_flags_two_state.py
```

结果：**退出码 0，49 passed in 50.99s**（0 failed / 0 skipped）。

### 2.3 守卫与 Schema（真实 PG）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_orm_check_constraints.py \
  app/tests/unit/test_orm_schema_ssot.py \
  app/tests/unit/test_v14_d09_route_dedup.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_app_wiring.py
```

结果：**退出码 0，30 passed in 18.09s**（真实 app 路由去重/鉴权守卫、ORM CHECK 逐字对齐、索引声明、schema SSOT 全绿）。

### 2.4 迁移与漂移

```bash
DATABASE_URL="$TEST_DATABASE_URL" .venv/bin/alembic heads         # 0222 (head)
DATABASE_URL="$TEST_DATABASE_URL" .venv/bin/alembic downgrade 0221  # rc=0
DATABASE_URL="$TEST_DATABASE_URL" .venv/bin/alembic upgrade head    # rc=0
.venv/bin/python scripts/check_schema_drift.py --database-url "$TEST_DATABASE_URL"
```

- 迁移：`0222 → 0221` downgrade **成功**；`0221 → 0222` upgrade **成功**；唯一 head=0222。
- schema drift（默认模式）：**rc=0**，仅 1 条既有历史告警
  `procurement_object_reconciliation_journal`（ORM 未建模表，非本包引入；`--strict` 下该既有告警同样失败 `rc=1`；
  P1-08 的 9 张新表无表/列/索引漂移）。
- `git diff --check`：干净（无 CRLF/尾随空白）。
- `ruff check` 全部新增/修改 Python 文件：`All checks passed!`。

### 2.5 前端

```bash
cd frontend
npm ci --no-audit --no-fund
npx vitest run src/pages/__tests__/p1_08.test.tsx src/i18n/i18n.test.ts
npm run build
```

- Vitest：**37 passed**（P1-08 页面 12 例 + i18n 守卫 25 例）。
- `npm run build`（`tsc -b && vite build`）：**rc=0**（仅既有 chunk 体积告警）。
- Playwright e2e（`e2e/p1_08.spec.ts`）：**3 passed**。
  - ⚠️ 本机 `localhost:5173` 被 docker 容器占用（旧构建），无法被默认 `webServer` 复用；
    本次用临时本地配置（Vite `--port 5174 --strictPort`，未入库）跑通：3 passed；
    CI/空白环境 5173 空闲时直接 `npm run test:e2e -- e2e/p1_08.spec.ts`。
  - 产物（脱敏截图 + mock 网络响应）：`deliverables/p1-08-ai-applications.png`、
    `deliverables/p1-08-ai-applications-narrow.png`、`deliverables/p1-08-e2e-evidence.json`
    （**e2e 为浏览器层 mock，不代表真实后端执行**；真实后端证据为上述集成测试）。

### 2.6 替身与测试真实性

- 后端 integration：**真实 PostgreSQL**（Alembic `upgrade head` 建表 + 每测试 TRUNCATE）+ **完整 HTTP 链路**
  （`AsyncClient` + `ASGITransport`）+ 真实表行（`ai_application*` / `semantic_release` / `business_object` /
  `kpi_catalog` / `llm_config` / `agent_tool_config` / `ai_knowledge_snapshot` / `ai_application_dataset_row`）；
  无 sqlite、无 service 直调、无 mock 数据层。
- 外部依赖：未调用真实 LLM / L2 检索 / Neo4j / Milvus；Milvus 指死端口；Neo4j 仅隔离 env。
- 前端：Vitest mock `api/aiApplications` 模块；e2e 在浏览器层拦截 `/api/v1/**`（自包含 mock）并已标注。
- 覆盖率：按执行体纪律不本地跑全量 `--cov`（CI 分片负责 80% 门禁）；本包新增单元/集成/前端用例覆盖
  清单校验、状态机、权限、隔离、迁移与页面交互分支。

## 3. 专项交付与证据路径

目录：`Harness/changes/2026-12-20-v14-p108/`

- 六件套：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`
- 可重放清单：`deliverables/procurement-readonly.manifest.json`、`deliverables/production-plan-attainment.manifest.json`
- 差异：`deliverables/version-diff.procurement.v1-v2.json`
- 摘要：`deliverables/manifest-digests.json`
- 评分-版本关联：`deliverables/evaluation-version-map.csv`（`approvedCount=0`，未代签 G3）
- 灰度命中：`deliverables/gray-hit-records.csv`（隔离测试注明环境；正式环境 `unknown`）
- 恢复命令/对账：`deliverables/recovery-commands.md`、`deliverables/rollback-reconciliation.csv`
- 只读工具矩阵：`deliverables/tool-guard-matrix.csv`
- 交接：`deliverables/p1-10-handoff.md|json`、`deliverables/ont06-handoff.md|csv`
- 签署状态：`deliverables/signing-status.md`（采购/生产负责人确认 **待确认**；G1/G2/G3 未签）
- 复跑清单：`deliverables/replay-commands.md`；生成器：`tools/build_manifests.py`

## 4. 验收矩阵绑定

见 `tasks.md` §2（C01–C12 每项绑定真实 test node，全部隔离通过）。

## 5. 真实阻塞（未用占位值放行、未代签）

1. **G1/G2 未签署**；**P1-09 正式批准题 = 0**（G3 正式评分未执行，模拟/隔离结果不计入 G3）；
2. 采购负责人对 D1–D7 真值/条款定位/授权边界的确认 **待确认**；生产负责人对 73.33%/零计划口径 **待确认**；
3. 真实双应用/生产环境、真实 LLM 问答链路、真实外部委托客户端（P1-10）未接入；
4. 生产部署/流量放行未执行（`ENABLE_AI_APPLICATIONS` 默认关）。

---

## 补记（2026-12-20 · 前端覆盖率门禁修复）

CI 的 `Frontend / typecheck + coverage` 因 **functions 79.77% < 80%** 阈值红（测试本身 3156 全过）：

- **根因**：`src/pages/__tests__/p1_08.test.tsx` 用 `vi.mock("../../api/aiApplications", ...)` **整体 mock 掉了 API 模块** ⇒ `src/api/aiApplications.ts` 的 **22 个函数 0 覆盖**；`AiApplicationDetailPanel.tsx` 另有 16 个函数未覆盖 ⇒ 全局 functions 由 main 基线 **80.48%** 降到 79.77%（分母 3396，covered 2709）。
- **修复（仅测试，无产品代码改动）**：
  - 新增 `frontend/src/api/__tests__/aiApplications.test.ts`（24 例）⇒ 直接 import 真实 API 模块、只 mock `httpClient`，覆盖 4 个辅助函数（错误码两种形态 / timeout / 404）+ 18 个 REST 包装（method、`encodeURIComponent` 转义 URL、payload 透传、`res.data` 返回）⇒ `aiApplications.ts` **22/22 = 100%**；
  - 新增 `frontend/src/components/aiApplications/__tests__/AiApplicationDetailPanel.test.tsx`（19 例）⇒ 覆盖 16 个未覆盖函数（各操作 onClick / 错误文案各分支 / 弹窗 onCancel / 灰度角色与组织输入 / diff 起止 Select onChange / 弹窗内重新对比 / 空态与缺字段渲染）⇒ **48/48 = 100%**；
  - `p1_08.test.tsx` 补 1 例（页面刷新按钮）⇒ `AiApplicationsPage.tsx` **4/4 = 100%**；**未削弱或删除任何既有断言**。
- **复测**：`npx vitest run --coverage` 全量 ⇒ **All files 87.14 / 83.09 / 80.91 / 87.14**（functions 2748/3396 = **80.91%** ≥ 80）；325 files / **3200 passed** exit 0；定向 37 passed；`npm run build` exit 0；`npx tsc -b` exit 0；`git diff --check` 无输出。
- **未降阈值**：`frontend/vitest.config.ts` 的 thresholds 与 `coverage.exclude` **未改动**。
