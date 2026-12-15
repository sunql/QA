# ONT-02 组件清单（交接用）

> 2026-12-15 · 交 ONT-03（版本与差异定位）、ONT-04/05（对象与字段上下文）、P1-04（审批承载）。
> 本清单是「旧入口 → 新参数 → 写入方式 → 版本隔离状态 → 原测试节点」的对照表。

## 1. 新增入口（工作台）

| 组件 / 端点 | 位置 | 作用 |
|---|---|---|
| `ObjectWorkbenchPage` | `frontend/src/pages/object-workbench/ObjectWorkbenchPage.tsx` | 对象详情页（页头 + 五段导航 + 同域对象导航 + 字段侧栏） |
| `ObjectFieldSidebar` | `frontend/src/pages/object-workbench/ObjectFieldSidebar.tsx` | 字段侧栏（搜索、键盘可达） |
| `ObjectFieldDrawer` | `frontend/src/pages/object-workbench/ObjectFieldDrawer.tsx` | 字段抽屉（只读展示 + 受控编辑） |
| `ObjectModelingWizard` | `frontend/src/pages/object-workbench/ObjectModelingWizard.tsx` | 六步建模向导（查重→域→绑定→字段来源→校验→转送审） |
| `useObjectWorkbench` | `frontend/src/pages/object-workbench/useObjectWorkbench.ts` | 取数 + 请求序号（迟到响应不覆写当前对象） |
| `GET /api/v1/object-workbench/{code}` | `backend/app/api/v1/object_workbench.py` | 对象上下文（主类/关联类/字段/关系/能力位） |
| `PUT /api/v1/object-workbench/{code}/fields/{propertyId}` | 同上 | 字段元数据写入（admin + 乐观并发） |
| `GET /api/v1/object-workbench/modeling-check` | 同上 | 建模重名检查（返回重复项 + 建议 code） |

## 2. 五个本体页签：新参数与写入方式

| 页签 | 新增可选参数 | 不传时 | 写入方式 | 版本隔离状态 |
|---|---|---|---|---|
| `ClassTab` | `scopeClassIds?: number[]` | **全局模式（原语义逐字不变）** | 类本体增删改**不在工作台开放** ⇒ 仍走 `/ontology` 原入口 | 无草稿层（见 U3）⇒ 共享类只读 |
| `PropertyTab` | `scopeClassIds?` | 同上 | 字段**元数据**（业务名/说明/单位/值域/源列/类型）走工作台新入口（admin + 乐观并发）；**键标志/外键引用不开放** | 共享字段写入 ⇒ 409 `SHARED_FIELD_BLOCKED` |
| `MetricTab` | `scopeClassIds?` | 同上 | 指标本体增删改**不在工作台开放** | 只读复用 |
| `JoinTab` | `scopeClassIds?` | 同上 | Join 本体增删改**不在工作台开放** | 只读复用 |
| `SemanticRelationTab` | `scopeClassIds?` | 同上 | 语义关系本体增删改**不在工作台开放** | 只读复用；**未验证关系不产生 SQL**（只读 `ontology_join`） |

- 范围切换规则：`scopeKey` 变化即**重置筛选与分页**（不串用上一对象的缓存）。
- 旧页与工作台读**同一个字段标识**（同一 `ontology_property.id` / `property_name`）⇒ 指标/值域口径一致。

## 3. 关键契约（下游必须知道）

| 契约 | 含义 | 证据 |
|---|---|---|
| 空主类 ⇒ 禁查实例/禁发布 | 未绑定本体类的对象**不得**产生实例查询或发布 | `test_c07_unbound_object_cannot_query_or_publish` |
| 未验证关系不产生 SQL | 语义关系**必须**有可执行 Join 才可编译 | `test_c07_semantic_relation_without_join_produces_no_sql` |
| 冲突保留输入 | 409 回传服务端当前值 + revision，前端保留用户输入并可「载入服务端当前值」 | `test_c05_second_writer_gets_conflict_and_keeps_input` |
| 授权 fail-closed | 资产键授权缺失 ⇒ `canQueryInstances=false` | `TestObjectQueryAccess` |
| 组件可拆 | 工作台组件只被 `BusinessObjectPage` 详情分支引用；**关闭详情路由后**五个页签与目录页仍可独立运行 | `frontend/src/pages/__tests__/ont_01.test.tsx` 回归 |

## 4. 未完成 / 阻塞（下游依赖）

| 编号 | 事项 | 责任方 |
|---|---|---|
| U1 | 语义关系的**基数/分区**显式展示（本体模型无该列） | ONT-03 / 本体模型变更 |
| U2 | 目录级**对象可见性**按授权收窄（P0-01 `deriveObjectScope` 未接线） | ONT-01 / P0-01 |
| U3 | 草稿/生效版**双层存储**（本体表无草稿层 ⇒ 共享类禁写） | 本体侧独立立项 |
| U4 | 建模转送审的**审批承载**（`ENABLE_WORKFLOW` 默认关、无本体审批面） | ONT-03 / P1-04 |
| U5 | 指标多源作用域的**前端**可见性（`ontology_metric_source` 无前端读面；服务端口径已正确） | P1-04 |
