# ONT-02 对象工作台与建模交互 —— 任务台账（batch 2）

> 对应任务书：`docs/1211/1214/QA_ONT_Harness_V1.1/ONT-02_对象工作台与建模交互_Harness_V1.1.md` §3
> 状态口径：**完成** / **部分满足** / **阻塞** / **不适用**（不适用须解释）

## T01　定位现有写路径

| 项 | 内容 |
|---|---|
| 改动文件 | `backend/app/services/object_workbench_service.py`（写入口收口）、`backend/app/api/v1/object_workbench.py` |
| 复用项 | `OntologyService.updateProperty`（唯一写路径：审计 + Neo4j + 向量同步）；`BusinessObjectService._assertGraphLabelMatches`（未被绕开） |
| 关联 C/A/E | A02、C04、C05 |
| 状态 | **完成** |
| 结论 | 类/属性/指标/Join/语义关系五类写路径逐条登记于 `component-map.md`（§2「写入方式」列）。**字段元数据**（业务名/说明/单位/值域/源列/类型）走工作台新写入口（admin + 乐观并发）；**键标志/外键引用**（`is_primary_key` / `is_foreign_key` / `ref_class_id`）**不开放**在工作台（改动会破坏 Join 目录与 NL2SQL 口径）⇒ 仍走原入口 `/ontology`；**类/指标/Join/语义关系本体**的增删改**不在工作台开放**（沿用原五个页签，工作台只做对象范围收敛的只读复用 + 受控跳转） |

## T02　确定上下文

| 项 | 内容 |
|---|---|
| 改动文件 | `backend/app/services/object_workbench_service.py`（`_computeScopes` / `_computeOwners`） |
| 复用项 | `ontology_join` / `ontology_relation` / `ontology_property.ref_class_id` 三类绑定关系 |
| 关联 C/A/E | A01、C01、C02 |
| 状态 | **完成** |
| 结论 | code ↔ 主类 ↔ 关联类映射已冻结（design.md §1.1）。夹具覆盖：**订单头行**（ONT02PO 绑 order 类、ONT02PO_LINE 绑 line 类，各绑各的头表类；line 类另经 Join 落在 ONT02PO 的作用域内 ⇒ 被判为**共享类**）、**空主类**（ONT02NCR，未绑类 ⇒ 禁查实例/禁发布）。共享类按绑定判定，不按同名推断。⚠️ 更正：本条原写作「一个主类多对象」，**与事实不符** —— 夹具里每个业务对象各有各的头表类（`uq_business_object_header_class` 唯一约束：一个本体类只能被一个业务对象当头表类）；「共享」指的是**同一个类作为关联类被多个对象引用**，不是「一个类挂多个对象」。 |

## T03　抽取组件

| 项 | 内容 |
|---|---|
| 改动文件 | `frontend/src/components/ontology/{ClassTab,PropertyTab,MetricTab,JoinTab,SemanticRelationTab}.tsx`、`frontend/src/components/ontology/objectScope.ts` |
| 复用项 | 五个原页签与其表单、筛选、分页、墓碑恢复能力 |
| 关联 C/A/E | A02、C03、C08 |
| 状态 | **完成** |
| 结论 | 五个页签新增可选 `scopeClassIds`：**不传 ⇒ 全局模式（原语义逐字不变）**；传了 ⇒ 按类 id 收敛。范围切换 ⇒ `scopeKey` 变化即重置筛选与分页（不串用上一对象的缓存）。旧页与工作台读**同一个字段标识**（同一 `ontology_property.id` / `property_name`）⇒ C03 断言标识/单位/值域一致 |

## T04　实现详情布局

| 项 | 内容 |
|---|---|
| 改动文件 | `frontend/src/pages/object-workbench/{ObjectWorkbenchPage,ObjectFieldSidebar,ObjectFieldDrawer,useObjectWorkbench}.tsx`、`frontend/src/pages/BusinessObjectPage.tsx` |
| 复用项 | 旧五页签（对象范围模式）、`listClasses`（页签需要完整 `OntologyClass`） |
| 关联 C/A/E | A01、A03、C01、C02、C06 |
| 状态 | **完成** |
| 结论 | 页头（名称/主域/责任/主类/版本）+ 左侧五段导航（对象定义/数据与知识/业务能力/权限治理/版本与运行）+ 同域对象导航 + 字段侧栏（搜索 + 键盘可达）。字段含**业务名 / 技术标识 / 单位 / 值域 / 来源 / 空值**。关系列表区分语义关系与可执行 Join。**迟到响应不覆写当前对象**（请求序号丢弃旧响应）；**键盘开关侧栏 + 关闭后焦点返回**；**未保存切换可取消**（内容保留） |

## T05　建模向导

| 项 | 内容 |
|---|---|
| 改动文件 | `frontend/src/pages/object-workbench/ObjectModelingWizard.tsx`、`backend/app/api/v1/object_workbench.py`（`/modeling-check`）、`backend/app/services/object_workbench_service.py`（`checkModelingDuplicates`） |
| 复用项 | `POST /business-objects`、`POST /ontology/classes`、`POST /ontology/properties`（**已有受控维护能力**，任务书 §2 明示） |
| 关联 C/A/E | A04、C07 |
| 状态 | **部分满足**（见下方说明） |
| 结论 | 六步：查重 → 确认域 → 绑定 → 补字段和来源 → 校验 → 转送审。**重名提醒可复用**（服务端 `/modeling-check` 返回重复项 + 建议 code，前端一键采用）。**未验证关系不能产生 SQL** ⇒ 契约测试固化（编译器只读 `ontology_join`）。**空绑定禁查实例和发布** ⇒ 服务端能力位置空。**语义关系与物理键、基数分区显示**：语义关系列表显示源类/目标类/类型/是否已有可执行 Join；物理键与基数分区**未单独建模**（本体模型无基数/分区列）⇒ 只能由 Join 的列配对与 `join_type` 体现，见 §未完成节点 U1 |

## T06　写入与冲突

| 项 | 内容 |
|---|---|
| 改动文件 | `backend/app/services/object_workbench_service.py`（`updateField`）、`backend/app/schemas/object_workbench.py`、`backend/app/api/v1/object_workbench.py`、`frontend/src/api/objectWorkbench.ts` |
| 复用项 | `OntologyService.updateProperty`（审计 + 同步）；`updated_time`（比较条件） |
| 关联 C/A/E | A02、A03、C04、C05 |
| 状态 | **完成** |
| 结论 | 服务端比对 revision（行锁 + 内容摘要）并校验权限（admin，与旧入口同口径）。**冲突保留输入**：409 回传服务端当前值与当前 revision，前端保留用户输入并提供「载入服务端当前值」。**已发布共享字段先提示影响**：字段带 `impactObjectCodes`。**若写入会污染生效版则禁用新入口**：共享类写入 409 `SHARED_FIELD_BLOCKED`，前端只给受控跳转。**缺少隔离登记阻塞**：design.md §3 B2 已登记（本体表无草稿层） |

## T07　兼容回归

| 项 | 内容 |
|---|---|
| 改动文件 | `backend/app/tests/integration/test_ont_02_acceptance.py`（`TestLegacyRegression`）、`frontend/src/pages/__tests__/ont_01.test.tsx`（详情页断言随占位页更新） |
| 复用项 | 旧五页签 + 旧目录页 + 旧写接口 |
| 关联 C/A/E | A04、C08 |
| 状态 | **完成** |
| 结论 | 旧五页签读接口全通（`/ontology/{classes,properties,metrics,joins,relations}`）；**旧属性写入口权限不变**（非 admin 仍 403，admin 200）；墓碑类恢复能力保留（`POST /ontology/classes/{id}/restore` 204）。旧目录页 17 条既有用例全绿 |

## T08　下游交接

| 项 | 内容 |
|---|---|
| 改动文件 | `Harness/changes/2026-12-15-ont-02-batch2/component-map.md` |
| 关联 C/A/E | 全部 |
| 状态 | **完成** |
| 结论 | 组件清单（旧入口 / 新参数 / 写入方式 / 版本隔离状态 / 原测试节点）已产出，交 ONT-03（版本与差异定位）、ONT-04/05（对象与字段上下文）。**断开新详情后旧页无新组件强依赖**：工作台组件只被 `BusinessObjectPage` 详情分支引用；关闭详情路由后，五个页签与目录页仍可独立运行（页签的 `scopeClassIds` 可选 ⇒ 不传即全局模式） |

## 未完成节点（登记）

| 编号 | 节点 | 状态 | 原因 | 责任包 | 复跑方法 |
|---|---|---|---|---|---|
| U1 | 语义关系的**基数/分区**显式展示 | 未完成 | 本体模型无「基数/分区」列（`ontology_relation` 只有三元组 + 描述）⇒ 无法凭空展示 | ONT-03 / 本体模型变更立项 | 待列落地后补 `ontology_relation` 扩展列 + 工作台读模型字段 |
| U2 | 目录级**对象可见性**按授权收窄 | 阻塞（B1） | P0-01 `deriveObjectScope` 未接线（ONT-01 遗留） | ONT-01 / P0-01 | `backend/app/tests/unit/test_p0_01_object_scope_fixtures.py` + 本包 `TestObjectQueryAccess` |
| U3 | 草稿/生效版**双层存储** | 阻塞（B2） | 本体表无草稿层 ⇒ 共享类只能禁写 | 本体侧独立立项 | 待双层落地后放开共享类写入口并重跑 C04 |
| U4 | 建模转送审的**审批承载** | 阻塞（B3） | `ENABLE_WORKFLOW` 默认关；无本体审批面 | ONT-03 / P1-04 | 待审批面落地后把「转送审」改为写审批单 |
| U5 | 指标多源作用域的前端可见性 | 部分（B4） | `ontology_metric_source` 无前端读面 | P1-04 | 服务端口径已正确（工作台指标列表含多源）；页签过滤口径待补 |
