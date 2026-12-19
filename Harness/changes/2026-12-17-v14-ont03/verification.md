# ONT-03 · 取证记录（命令 / 退出码 / 证据路径）

- **日期**：2026-12-19　|　**HEAD**：`12077da8`（+ 本包三个提交）
- **环境**：worktree `.worktrees/v14-ont03`（分支 `feat/v14-ont-03`）
- **测试库**：`qa_metadata_test_v14ont03` @ `localhost:5434`（**新建**，alembic head `0219`）
- **Neo4j**：`bolt://localhost:7688`（本包未写入图谱）
- **Milvus**：独立库 `qa_v14ont03`（本包**未**触碰）
- **pytest 串行锁**：`python3 /tmp/qa_pytest_lock.py …`（同机另有会话在跑 pytest）

## 0. 环境准备

```bash
cd .worktrees/v14-ont03/backend
uv sync --frozen --extra dev                    # 退出码 0
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14ont03"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export NEO4J_USER=neo4j NEO4J_PASSWORD=***
export MILVUS_TEST_DB_NAME="qa_v14ont03"
export ENABLE_SEMANTIC_RELEASE="true"

psql -h localhost -p 5434 -U qa_user -d postgres -c "CREATE DATABASE qa_metadata_test_v14ont03"
.venv/bin/python -m alembic upgrade head        # 退出码 0，末行 "0219 (head)"
.venv/bin/python -m alembic current              # 0219 (head)
```

## 1. 任务书 §5 起始回归（逐字执行）

```bash
cd backend
suites=(app/tests/unit/test_semantic_release_service.py
        app/tests/unit/test_semantic_compiler.py
        app/tests/integration/test_ont_02_acceptance.py)
for x in app/tests/{unit,integration}/test_v14_ont03*.py; do suites+=("$x"); done

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest --collect-only -q "${suites[@]}"
# → 110 tests collected in 0.31s（退出码 0）

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -vv -p no:randomly "${suites[@]}"
# → 110 passed in 53.27s（退出码 0）
```

## 2. 本包新增测试

| 套件 | 节点数 | 结果 | 退出码 |
|---|---|---|---|
| `app/tests/unit/test_v14_ont03_baseline.py` | 6 | 6 passed | 0 |
| `app/tests/unit/test_v14_ont03_impact.py` | 13 | 13 passed | 0 |
| `app/tests/integration/test_v14_ont03_governance.py` | 9 | 9 passed | 0 |
| `frontend/src/tests/ont03Governance.test.tsx` | 7 | 7 passed | 0 |

### 2.1 集成用例 → 验收编号对照

| 用例 | 验收编号 |
|---|---|
| `test_两个引用同一旧基线的候选只有一个切换有效` | C08 |
| `test_基线漂移时激活被拒且校验结论落库` | C06 |
| `test_基线一致时激活成功且基线行落表` | T05 正向 |
| `test_带阻断项的草稿可保存但不能激活且结论保留` | C04 |
| `test_影响面未知时服务端拒绝激活` | C02 / T04 |
| `test_回滚产生新的发布标识且历史行保持归档` | C07 / T06 |
| `test_治理开关关闭时无路由且原发布管理可用` | C05 / C12 |
| `test_治理开关打开时面板可用且非管理员拿不到责任人` | C05 / T02 |
| `test_待审候选不改正式查询_正式快照仍是V1` | C03 |

### 2.2 前端用例

| 用例 | 验收编号 |
|---|---|
| `迟到响应不得覆写当前对象（C10）` | C10 |
| `404 ⇒ notEnabled（工作台回落原页面）` | C05 / C12 |
| `显示待办 / 差异 / 影响面` | T02 / T03 / T04 |
| `开关关闭（404）⇒ 空态而不是报错` | C05 |
| `治理页签已注册，且探测失败 ⇒ 不显示` | C12 |
| `404 表示新入口未启用（不是错误）` | C05 |

## 3. 回归（受影响旧套件）

```bash
# 3.1 发布写路径 + 约束 + 路由授权 + 对象工作台 + 维护侧权限
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_semantic_release_service.py \
  app/tests/integration/test_semantic_release_api.py \
  app/tests/integration/test_semantic_release_constraints.py \
  app/tests/integration/test_semantic_release_route_auth.py \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/integration/test_v14_d02_maintenance_scope.py \
  -q -p no:randomly
# → 192 passed in 172.40s（退出码 0）

# 3.2 D09 路由去重守卫 + 发现域 + 提案发布 + 差异引擎 + 测试库 URL 守卫
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_v14_d09_route_dedup.py \
  app/tests/unit/test_ontology_discovery_api.py \
  app/tests/unit/test_discovery_proposal_service.py \
  app/tests/unit/test_semantic_release_publish_proposal.py \
  app/tests/unit/test_semantic_diff_service.py \
  app/tests/unit/test_test_db_url_guard.py \
  -q -p no:randomly
# → 130 passed in 61.11s（退出码 0）

# 3.3 ORM SSOT + CHECK 约束 + 迁移链单 head + 发布库约束
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_orm_schema_ssot.py \
  app/tests/unit/test_orm_check_constraints.py \
  app/tests/integration/test_check_schema_drift.py \
  app/tests/integration/test_semantic_release_constraints.py \
  -q -p no:randomly
# → 78 passed in 48.07s（退出码 0）
```

⚠️ **D09 守卫未被破坏**：本包**新增独立 router**（不改语义发布挂载段）
⇒ `test_v14_d09_route_dedup.py` 全绿（3.2 内）。

## 4. 前端

```bash
cd frontend
./node_modules/.bin/tsc -b                                   # 退出码 0
./node_modules/.bin/vite build                               # ✓ built in 4.44s
./node_modules/.bin/vitest run src/tests/ont03Governance.test.tsx
# → 7 passed（1 passed file）
./node_modules/.bin/vitest run src/tests/menuI18n.test.ts src/tests/objectWorkbenchApi.test.ts \
  src/tests/ObjectWorkbenchListPage.test.tsx
# → 3 files passed / 82 passed
```

## 5. 迁移与漂移

```bash
.venv/bin/python -m alembic check
```

⚠️ **退出码 0 但输出里有既存漂移**（`procurement_chase_line` / `procurement_chase_draft` /
`procurement_chase_decision` / `entity_mapping` FK / `feature_definition` FK /
`procurement_object_reconciliation_journal`）—— 这些**与本包无关**（**基线已存在**，
对应「drift 绿 ≠ `alembic check` 绿」的既有仓库状态）。
⚠️ 漂移清单里**没有** `semantic_release` / `base_release_id` ⇒ **本包迁移与 ORM 一致**。
单 head 由 `test_check_schema_drift.py::TestShippedChainHasSingleHead` 钉住（3.3 内通过）。

## 6. 未执行项（含原因与复跑命令）

| 项 | 原因 | 复跑条件 / 命令 |
|---|---|---|
| **T07 · E02 版本切换 / E09 入口回退 / E10 术语缺口修订**（与 ONT-04 联合） | **ONT-04 未交付**（同批第五批，尚未合入 main） | ONT-04 合入后：`cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest app/tests/integration/test_v14_ont04*.py app/tests/integration/test_v14_ont03_governance.py -q -p no:randomly` |
| **向 P1-09 提交受影响题号 / G3 联合回放（300 道已确认样本）** | G3 是**后续批次**；本包**不得**把模拟结果计入 G3；P1-09 题库需真实候选与业务确认 | G3 批次启动时：按 P1-09 题库契约提交受影响题号（题号 + 语义版本 + 权限上下文） |
| **C01「催交清单 / 采购助手」两项下游定位** | C3 影响数据（P1-05）未交付 ⇒ 仓内**无**「对象 → 清单 / 应用」的权威关联 | P1-05 交付后：把 `LISTS` / `APPLICATIONS` / `DOCUMENTS` 加入 `ontology_impact_service.REQUIRED_DIMENSIONS_DEFAULT`（**一行**），复跑本包集成套件 |
| **正式联调（采用已核验的 G1/G2 候选 + 第四批 P1-04 实际交付）** | G1/G2 未签署、P1-04 未交付 ⇒ **不得替代签署** | G1/G2/P1-04 签署并交付后，按 §7 的联调清单复跑 |
| **Playwright E2E（`e2e/ont_03.spec.ts`）** | 任务书 §5 的前端 E2E 建议名；本包 E2E 需要**真实后端 + 已部署环境**（生产不可用）⇒ 本轮只做 Vitest 组件 / 契约层 | 部署到测试环境后：`cd frontend && npm run test:e2e -- e2e/ont_03.spec.ts`（**文件本身未创建**，因为无运行环境可验证 ⇒ 不提交未验证的 E2E） |
| **全量 unit 套件** | 仓库已知：全量 unit 会 IO 挂起 ⇒ **不作门禁**（纪律） | 定向套件已覆盖本包全部新增面；CI 门禁由 B03 的分片执行承担 |

## 7. 待 G1/G2/P1-04 签署后的联调清单（**复跑条件**）

1. **采用已核验的 G1/G2 候选**：把候选快照灌入隔离库 ⇒ 复跑
   `app/tests/integration/test_v14_ont03_governance.py`（9 条）+ 起始回归（110 条）。
2. **P1-04 的实际查询版本**：确认「正式查询读 ACTIVE 快照」在真实候选下仍成立
   （本包已用隔离数据验证：待审候选不改正式查询）。
3. **G3 回归证据**：按 G3 批次统一回放，本包**不预支结论**。

## 8. 数字口径

- 「已核验维度」= 3（OBJECTS / METRICS / RELATIONS）；「尚未核验维度」= 3（LISTS / APPLICATIONS / DOCUMENTS）。
- 「已复现功能缺口」= 2（审批基线未落库 ⇒ 旧批准可覆盖新基线；影响面无服务端闸门）。
- 「登记但未实现」= 4（路径 A 审计零行；MERGED 死状态占分母；治理表字段级草稿；指标/KPI 口径差异覆盖）。
- 未知一律写 unknown，**不写 0**（例：清单 / 应用 / 文档维度的下游条目数 = unknown，不是 0）。
