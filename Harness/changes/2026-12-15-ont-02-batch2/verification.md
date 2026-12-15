# ONT-02 对象工作台与建模交互 —— 验证记录（batch 2）

> 环境别名：`ont02-local` = 本机 worktree `.worktrees/b2-ont02`
> 身份：`X-User-Id: ont02-admin` + `X-User-Roles: admin`（stub 模式）；非 admin 用 `ont02-viewer` / `ont02-grantee`
> 交付 HEAD：`e21bb8c7`
> ⚠️ **本包只跑本包的定向用例**（派单说明 §2.3）；全量由 CI 闸门裁决。

## 1. 环境

| 项 | 值 |
|---|---|
| 分支 / 工作区 | `feat/ont-02-object-workbench` @ `.worktrees/b2-ont02/` |
| Python | `backend/.venv/bin/python`（3.12.14） |
| 测试库 | `qa_metadata_test_ont02`（5433），alembic head `0213` |
| `TEST_DATABASE_URL` | `postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_ont02` |
| `TEST_NEO4J_URI` | `bolt://localhost:7688`（测试实例；7687 = 生产端口，**未触碰**） |
| Node / vitest | worktree `frontend/`（`node_modules` 软链） |
| 覆盖核心 | `COVERAGE_CORE=sysmon`（Python 3.12 async/greenlet 行覆盖的推荐核心，见 §4 注） |

```bash
cd <worktree>/backend
export TEST_DATABASE_URL="$(sed -n 's/^DATABASE_URL=//p' .env | sed 's#/[^/]*$#/qa_metadata_test_ont02#')"
export TEST_NEO4J_URI='bolt://localhost:7688'
```

## 2. 后端验证

### 2.1 本包定向用例（单测 + 集成，真实 PostgreSQL + 完整 API 链路）

```bash
COVERAGE_CORE=sysmon .venv/bin/python -m pytest \
  app/tests/unit/test_object_workbench_service.py \
  app/tests/integration/test_ont_02_acceptance.py \
  -q -p no:randomly --timeout=60 \
  --cov=app.services.object_workbench_service \
  --cov=app.services.object_workbench_access \
  --cov=app.schemas.object_workbench \
  --cov=app.api.v1.object_workbench --cov-report=term
```

结果：**exit 0 · 40 passed · 0 failed · 0 skipped**（31.3s）

| 模块 | 语句 | 未覆盖 | 覆盖率 |
|---|---|---|---|
| `app/api/v1/object_workbench.py` | 19 | 0 | **100%** |
| `app/schemas/object_workbench.py` | 106 | 0 | **100%** |
| `app/services/object_workbench_access.py` | 81 | 12 | **85%** |
| `app/services/object_workbench_service.py` | 224 | 11 | **95%** |
| **合计** | **430** | **23** | **95%**（coverage 报 94.65% ≥ 80% 门禁） |

### 2.2 治理写入口守卫 + 既有回归

```bash
.venv/bin/python -m pytest \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_business_object_registry.py \
  app/tests/integration/test_ont_01_acceptance.py \
  -q -p no:randomly --timeout=60
```

结果：**exit 0 · 64 passed**（42.3s）

- 治理守卫已登记新写入口 `PUT /api/v1/object-workbench/{code}/fields/{propertyId}`（须 `requireAdmin`）
  与新读入口 `GET /api/v1/object-workbench/{code}`、`GET /api/v1/object-workbench/modeling-check`
  （**不得**带 `requireAdmin`）⇒ 生产装配与测试装配不漂移。
- 既有 `test_business_object_registry.py` / `test_ont_01_acceptance.py` 零回归。

### 2.3 验收矩阵 ↔ 测试节点对照

| 编号 | 测试节点（文件::用例） | 结果 |
|---|---|---|
| C01（A01）只显示目标类字段 | `test_ont_02_acceptance.py::TestObjectScope::test_c01_po_scope_contains_header_and_line_only`、`::test_c01_supplier_scope_is_isolated` | ✅ |
| C02（A01）迟到响应不覆盖当前对象 | 后端：`::TestObjectScope::test_c02_scope_does_not_leak_between_codes`；前端：`ont_02.test.tsx`「C02 迟到响应不覆写当前对象」 | ✅ |
| C03（A02）新旧入口同一字段标识 | `::TestFieldIdentity::test_c03_same_field_identity_across_entries`；前端：`ont_02.test.tsx`「C03 抽屉读到的字段标识/单位/值域与列表一致」 | ✅ |
| C04（A02）共享字段展示影响 + 禁写 | `::TestSharedFieldIsolation::test_c04_shared_field_reports_impact_and_is_not_editable`、`::test_c04_shared_field_write_is_blocked`；前端：`ont_02.test.tsx`「C04 共享字段展示受影响对象且禁写」 | ✅ |
| C05（A03）并发冲突保留输入 | `::TestOptimisticConcurrency::test_c05_second_writer_gets_conflict_and_keeps_input`、`::test_c05_non_admin_cannot_write_workbench`；前端：`ont_02.test.tsx`「C05 并发冲突保留后提交者输入并提示服务端当前值」 | ✅ |
| C06（A03）未保存切换可取消 + 焦点返回 | 前端：`ont_02.test.tsx`「C06 未保存切换可取消，内容保留；关闭后焦点返回触发元素」 | ✅（服务端无关） |
| C07（A04）空绑定禁查实例/发布；未验证关系不产生 SQL | `::TestUnboundAndUnverifiedRelation::test_c07_unbound_object_cannot_query_or_publish`、`::test_c07_semantic_relation_without_join_produces_no_sql`、`::test_c07_workbench_marks_relation_without_join` | ✅ |
| C08（A04）旧五页签功能与原权限不变 | `::TestLegacyRegression::test_c08_legacy_read_endpoints_still_work`（参数化 5 条）、`::test_c08_non_admin_keeps_legacy_property_write_permission`、`::test_c08_tombstone_restore_still_available` | ✅ |
| E02 / E09（联合验收） | **未执行** | ⚠️ 依赖 ONT-03 / P1-04 / P1-05 与生产发布窗口，本包不产出该证据（见 tasks.md U4） |

### 2.4 对象级授权（B1 降级口径的实测）

| 用例 | 结果 |
|---|---|
| `TestObjectQueryAccess::test_granted_asset_allows_query_instances`（结构化资产键授权） | ✅ `canQueryInstances=true` |
| `TestObjectQueryAccess::test_ungranted_user_cannot_query_instances`（无授权 ⇒ fail-closed） | ✅ `canQueryInstances=false`，原因含「无该表的有效授权」 |
| `TestObjectQueryAccess::test_legacy_table_grant_allows_query_instances`（旧裸名表授权口径） | ✅ `canQueryInstances=true` |

## 3. 前端验证

### 3.1 本包定向用例

```bash
cd <worktree>/frontend
npx vitest run src/pages/__tests__/ont_02.test.tsx \
  src/pages/__tests__/ont_02_wizard.test.tsx \
  src/tests/objectWorkbenchApi.test.ts \
  src/tests/objectScope.test.ts
```

结果：**exit 0 · 33 passed**（ont_02 17 + ont_02_wizard 5 + api 6 + scope 5）

| 文件 | 用例数 | 覆盖场景 |
|---|---|---|
| `src/pages/__tests__/ont_02.test.tsx` | 17 | C01 / C02 / C03 / C04 / C05 / C06、键盘可达、空值占位、能力位禁用、加载失败、同域导航、侧栏搜索 |
| `src/pages/__tests__/ont_02_wizard.test.tsx` | 5 | 查重重名提醒可复用、查重失败、校验问题清单、校验通过后转送审落库、字段来源与类型编辑 |
| `src/tests/objectWorkbenchApi.test.ts` | 6 | 路径与编码、payload、409 ⇒ 类型化冲突、非 409 原样抛出、查重参数 |
| `src/tests/objectScope.test.ts` | 5 | 全局哨兵、范围键与顺序无关、`isInScope` 语义 |

### 3.2 定向覆盖率（仅本包新增文件）

```bash
npx vitest run src/pages/__tests__/ont_02.test.tsx src/pages/__tests__/ont_02_wizard.test.tsx \
  src/tests/objectWorkbenchApi.test.ts src/tests/objectScope.test.ts \
  --coverage --coverage.include="src/pages/object-workbench/**" \
  --coverage.include="src/api/objectWorkbench.ts" --coverage.include="src/types/objectWorkbench.ts" \
  --coverage.include="src/components/ontology/objectScope.ts" --coverage.reporter=text
```

| 文件 | 语句 | 分支 | 函数 | 行 |
|---|---|---|---|---|
| `api/objectWorkbench.ts` | 100% | 92.3% | 100% | 100% |
| `components/ontology/objectScope.ts` | 100% | 100% | 100% | 100% |
| `pages/object-workbench/*`（5 个） | 95.12% | 81.18% | 87.87% | 95.12% |
| **合计** | **95.34%** | **82.26%** | **89.33%** | **95.34%** |

⇒ 四项阈值（80%）**全部达标**（vitest 覆盖率门禁未报 ERROR）。

### 3.3 类型检查与既有前端回归

```bash
npx tsc --noEmit          # exit 0，无输出
npx vitest run src/tests/BusinessObjectPage.test.tsx src/pages/__tests__/ont_01.test.tsx \
  src/tests/ClassTabAdminSync.test.tsx src/tests/JoinTab.test.tsx src/tests/MetricTab.test.tsx \
  src/tests/OntologyPage.test.tsx src/tests/OntologyPageExpired.test.tsx src/tests/PropertyTab.test.tsx \
  src/tests/App.test.tsx
```

结果：**exit 0 · 13 files / 156 tests passed**（含本包 4 个新文件 ⇒ 合计 33 条新用例在内）

### 3.4 UI 覆盖自查（任务书 §5「UI 覆盖加载、空态、失败、失权、键盘操作、中英文与窄屏」）

| 维度 | 证据 |
|---|---|
| 加载 | `useObjectWorkbench.loading` ⇒ 空态文案；用例「加载失败时给出可重试的错误提示」 |
| 空态 | 字段侧栏无匹配 ⇒ `Empty`；工作台无数据 ⇒ `Empty` |
| 失败 | 加载失败 Alert + 重试；保存失败 toast；查重失败 toast |
| 失权 | 非 admin 写 ⇒ 403（后端）；共享字段 ⇒ 只读 Alert + 受控跳转 |
| 键盘 | 侧栏条目为原生 `button`（Enter/Space）；抽屉关闭后焦点回到触发元素；`aria-label` / `aria-current` / `role="complementary"` / `role="navigation"` |
| 中英文 | `objectWorkbench.*` 键在 `zh-CN.ts` 与 `en-US.ts` **同步**补齐（无硬编码中文） |
| 窄屏 | 布局用 flex + `flexWrap`；侧栏固定宽度（`flex: 0 0 280px`）；窄屏未做专门断点 ⇒ 记为遗留（§5 U6） |

## 4. 未执行 / 受限项与原因

| 项 | 原因 | 复跑方法 |
|---|---|---|
| Milvus 相关写路径（删类同步清向量） | 与同机 4 个包共享 `qa_test` Milvus；删除路径会触发 `collection.load()` 长时间等待（实测挂起）⇒ **本包不触碰 Milvus 写路径**；墓碑恢复用例改为**直接置位墓碑**再调恢复接口（避开删除路径） | 需共享状态时：`flock /tmp/qa-b2-shared.lock -c "<命令>"` |
| E02 / E09 联合验收 | 依赖 ONT-03、P1-04/05 与发布窗口 | 相应包合入后按同一提交、角色、数据与版本组合归档 |
| 全量后端套件 / 全量前端套件 | 派单说明 §2.3：只跑本包定向用例，全量由 CI 闸门裁决 | CI |
| 真实业务库（Oracle/PG 业务表）执行对照 | 本包不产生业务 SQL；工作台是元数据面 | 与 P1-02 联合验收时补 |

> **覆盖读数注**：SQLAlchemy async 的 greenlet 切换会让**默认** coverage tracer 丢行
> （同条件下既有 `business_object_service` 仅 22%）。Python 3.12 需 `COVERAGE_CORE=sysmon`
> 才能拿到可信读数。本包四个新模块在 sysmon 下为 95%。

## 5. 遗留风险

1. **共享类禁写**（design.md B2）—— 在本体表有草稿层之前，共享字段只能回原入口维护；
   这是**能力受限**而非功能缺失，用户可在原入口完成同一动作。
2. **目录级对象可见性未收窄**（B1）—— 工作台读按登录放行；能力位（查实例/发布）已按资产授权收窄。
3. **指标多源作用域**前端页签按 `targetClassId` 过滤（B4）—— 工作台的权威指标列表来自服务端。
4. **窄屏布局**未做专门断点（U6）。
