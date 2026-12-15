# ONT-02 对象工作台与建模交互 —— 基线（batch 2）

> 归档目录：`Harness/changes/2026-12-15-ont-02-batch2/`
> 任务书（只读，需求唯一来源）：`docs/1211/1214/QA_ONT_Harness_V1.1/ONT-02_对象工作台与建模交互_Harness_V1.1.md`
> 派单说明（只读）：`docs/1211/1214/QA_Batch2_5_Harness_V1.2/00_批次2_派单说明_V1.2.md`

## 1. 工作区与分支

| 项 | 值 |
|---|---|
| 冻结基点 | `6bbbcb82`（= V1.2 批次 1 全部合入后的 main：#197–#207） |
| 分支 | `feat/ont-02-object-workbench` |
| 工作区 | `.worktrees/b2-ont02/`（worktree 隔离，5 包并行） |
| 交付 HEAD | `e21bb8c7`（见 §4 提交列表） |
| 迁移 | **无**（未新增/修改任何表、列、索引） |
| 远端动作 | **无**（未 push / 未合并 / 未发版 / 未回填生产 / 未改远端规则） |
| 判据文件 | `.github/ci-core-test-set.json` **未改** |

```bash
git status --short --branch   # 交付时工作区干净（见 §5）
git rev-parse HEAD            # e21bb8c732d50a101456b5b27bad09a87e99a839
git log -1 -- frontend/src/pages/OntologyPage.tsx
```

## 2. 基线核查：既有实现位置与复用依据

| 关注点 | 既有实现 | 复用方式 |
|---|---|---|
| 对象目录 | `backend/app/api/v1/business_object.py` + `backend/app/services/business_object_service.py`（ONT-01 已交付） | **直接复用**：`GET /business-objects/{code}` 的 `BusinessObjectRead` 作为工作台页头 |
| 对象详情占位页 | `frontend/src/pages/BusinessObjectPage.tsx`（ONT-01 交接明写「当前为占位详情页，待 ONT-02 的详情组件替换」） | **替换**：详情路由改渲染 `ObjectWorkbenchPage`；旧目录入口不变 |
| 五个本体页签 | `frontend/src/components/ontology/{ClassTab,PropertyTab,MetricTab,JoinTab,SemanticRelationTab}.tsx` | **复用**：加可选 `scopeClassIds`，全局模式语义不变 |
| 本体写路径 | `backend/app/services/ontology_service.py`（`updateProperty`：审计 + Neo4j + 向量同步） | **复用唯一写路径**：工作台字段写入走 `OntologyService.updateProperty`，不在组件内二次发同步请求 |
| 图标签守卫 | `BusinessObjectService._assertGraphLabelMatches` | **未绕开**：工作台不直接写 `business_object` 的绑定字段 |
| 对象级授权契约 | `backend/app/services/data_permission_object_scope.py`（P0-01 `p0-01-scope-v1`，目录过滤**尚未接线**，见 P0-01 summary「未解除阻塞 3」） | **复用**：`deriveObjectScope` 的口径（未绑类 ⇒ 不可查询；附属域不授权）落到工作台能力位 |
| 资产授权判定 | `data_permission_asset_service.resolveEffectiveAssets`（结构化资产键）+ `data_permission_service.resolveEffective`（旧裸名口径） | **复用**（两套并集），并复用召回层同口径的 `filterClassesByAssetKeys` |
| 可执行 Join 真源 | `backend/app/services/kpi_sql_compiler.py`（只读 `ontology_join`；**不读** `ontology_relation`） | **契约测试**固化：语义关系不产生可执行 Join |

## 3. 基线差异（冻结基点 → 交付 HEAD）

```
30 files changed, 5517 insertions(+), 33 deletions(-)
```

- 新增后端：`app/schemas/object_workbench.py`、`app/services/object_workbench_service.py`、
  `app/services/object_workbench_access.py`、`app/api/v1/object_workbench.py`。
- 修改后端：`app/main.py`（挂路由）、`app/tests/_testapp.py`（测试 app 挂路由）、
  `app/tests/integration/test_governance_write_route_auth.py`（**治理写入口登记**）。
- 新增前端：`src/types/objectWorkbench.ts`、`src/api/objectWorkbench.ts`、
  `src/pages/object-workbench/*`（5 个文件）、`src/components/ontology/objectScope.ts`。
- 修改前端：五个页签（加 `scopeClassIds`）、`src/pages/BusinessObjectPage.tsx`（详情路由）、
  `src/i18n/{zh-CN,en-US}.ts`（新增 `objectWorkbench.*` 键）、`src/pages/__tests__/ont_01.test.tsx`
  （详情页断言随占位页 → 工作台更新，见 §4 备注）。

## 4. 提交列表

| SHA | 说明 |
|---|---|
| `6aba1723` | `feat(ont02): 对象工作台后端 —— 上下文装配 + 字段乐观并发写入` |
| `e21bb8c7` | `feat(ont02): 对象工作台前端 —— 详情布局 / 字段侧栏 / 建模向导 / 冲突保留` |

> 备注：ONT-01 的 `src/pages/__tests__/ont_01.test.tsx` 里「详情链接」用例断言的是**占位详情页**
> 的文案（`主域：PROCUREMENT`）。ONT-02 按 ONT-01 交接说明替换该占位页 ⇒ 该用例改为断言
> 工作台页头（`PROCUREMENT` 标签），并 mock `api/objectWorkbench`。**旧目录功能断言未删改**。

## 5. 失败复现（交付前的失败证据）

| 编号 | 失败现象 | 根因 | 修复 |
|---|---|---|---|
| R1 | `UniqueViolationError uq_ontology_class_name_version` | 测试夹具类名与种子数据重名 | 夹具类名/对象码统一加 `ONT02` 前缀 |
| R2 | 头表类字段被判为「共享」导致可写用例全红 | 作用域按绑定一跳展开 ⇒ 订单头类同时落在 PO 与 PO_LINE 作用域 | 判定口径**保留**（语义正确），补一个无绑定的独占对象承载「可写/并发」用例 |
| R3 | 非 admin 写旧属性接口 403（原以为是 200） | 既有 `PUT /ontology/properties/{id}` 本来就是 `requireAdmin` | **修正用例**（口径以代码为准）；工作台写入口同为 admin ⇒ 权限与旧入口一致 |
| R4 | 集成测试下行覆盖率读数异常低（68%） | SQLAlchemy async 的 greenlet 切换使默认 coverage tracer 丢行 | 改用 `COVERAGE_CORE=sysmon`（Python 3.12 推荐）⇒ 读数 95%；**非本包代码缺陷**（既有 `business_object_service` 同条件下仅 22%） |
| R5 | 旧数据源授权读取命中进程内 TTL 缓存 | `DataPermissionService` 缓存键为 `(userId, datasourceId)`，测试直插授权行不 bump 策略版本 | 工作台能力位改用 `resolveEffective(authoritative=True)` 绕过缓存（能力位要「当前有效」） |
| R6 | 前端按钮查找不到（`保存`/`取消`/`重试`/`发布`） | antd 对双汉字按钮自动插入空格（`保 存`） | 用 role + 正则匹配（仓内同款约定，见 `AgentRuntimePage.test.tsx`） |
| R7 | 建模向导「查重结果」与「校验结果」一闪而过 | 步骤推进时立即跳走，用户看不到结果 | 重排流程：查重有重名 ⇒ 停在第 1 步；进入「校验」步骤时计算并展示问题清单 |

## 6. 环境

| 项 | 值 |
|---|---|
| 后端解释器 | `backend/.venv/bin/python -m pytest`（**不用** `uv run`） |
| 测试库 | `qa_metadata_test_ont02`（5433），已迁到 `0213 (head)` |
| `TEST_DATABASE_URL` | 由 `backend/.env` 的 `DATABASE_URL` 换库名派生 |
| Neo4j（测试实例） | `TEST_NEO4J_URI=bolt://localhost:7688`（7687 = 生产端口，禁用） |
| 前端 | `cd frontend && npx vitest run <file>`；类型检查 `npx tsc --noEmit` |
| 共享状态 | 未触碰 Milvus / Neo4j 写路径（见 verification.md §4 的 Milvus 说明） |
