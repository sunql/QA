# ONT-02 对象工作台与建模交互 —— 设计（batch 2）

> 归档目录：`Harness/changes/2026-12-15-ont-02-batch2/`
> 对应任务书：`docs/1211/1214/QA_ONT_Harness_V1.1/ONT-02_对象工作台与建模交互_Harness_V1.1.md`

## 1. 契约与边界（冻结）

### 1.1 作用域（scope）——「按绑定展示，不按同名推断」

```
作用域(对象) = 头表类 ∪ 明确绑定的关联类（一跳）
绑定来源 = ontology_join（source/target 任一方向）
         ∪ ontology_relation（source/target 任一方向）
         ∪ ontology_property.ref_class_id（外键引用）
```

- 关联类**一跳**：不沿图无限展开（避免把整张本体图拖进一个对象）。
- 共享类按**绑定**判定：落在该类作用域内的业务对象数 ≥ 2 ⇒ 共享类。
- 主附域只表归属，**不参与**作用域与授权（P0-01 `p0-01-scope-v1`）。

### 1.2 版本隔离（**开放编辑的前置闸门**）

| 事实 | 结论 |
|---|---|
| `ontology_class` / `ontology_property` 是**唯一真源**，无草稿/生效版分离 | 表里没有「草稿」这一层 ⇒ 编辑即改生效版 |
| `OntologyClass.version` 注释明写「版本管理（Phase 6，已移除）：updateClass 现为原地 UPDATE」 | `version` **不随更新递增** ⇒ 不能当 revision 用 |
| `TimestampMixin.updated_time` 带 `onupdate=_utcnow` | 行内容一变，`updated_time` 必变 ⇒ 可作比较条件 |
| P1-03 交付的「依赖快照」= chat 侧的**执行时权限指纹**（`policy_fingerprint` / `step dependency`） | 与「本体定义编辑的版本隔离」**不是同一件事** ⇒ 不能拿它当隔离证据 |

⇒ **本包的隔离方案**（不新建表、不抢迁移号）：

1. **字段 revision** = 内容摘要 `sha256(字段可变列 + updated_time)[:32]`（纯函数，可复算）。
2. **写入路径**：`SELECT ... FOR UPDATE`（行锁）⇒ 读当前行 → 比对 revision →
   不一致 ⇒ 409 `REVISION_CONFLICT`（回传服务端当前值与当前 revision）；
   一致 ⇒ 走 `OntologyService.updateProperty` 唯一写路径（审计 + 图/向量同步）。
   ⇒ 并发提交者**只有符合原版本者成功**，后提交者的输入被前端保留（C05）。
3. **共享类禁写**：影响对象数 ≥ 2 ⇒ 409 `SHARED_FIELD_BLOCKED`（回传受影响对象）
   ⇒ 工作台不提供写入口，前端只能「受控跳转」到原入口 `/ontology`（C04 / A02）。

> **为什么共享类禁写**：本体表没有草稿层 ⇒ 改一个被两个对象共享的类，
> 等于**替别人改了生效版**且对方无感知。任务书 T06 明写「若写入会污染生效版则禁用新入口」。

### 1.3 能力位（服务端判定，前端只负责隐藏/解释）

| 能力位 | 判定 | 拒绝原因 |
|---|---|---|
| `canEditFields` | 存在**独占类**（影响对象数 = 1）的字段，且调用方有维护权限 | 「字段所属类被其他对象共享，缺少版本隔离，只能在原入口维护」 |
| `canQueryInstances` | 已绑主类 **且** 主类有源表 **且** 调用方对该表有有效授权 | 未绑主类 / 未绑源表 / 身份不可核验 / 无该表的有效授权 |
| `canPublish` | 已绑主类 | 「对象未绑定主类：不可发布」 |

- 授权判定复用 `resolveEffectiveAssets`（结构化资产键）与 `resolveEffective`
  （旧裸名口径）**两套并集**；资产键匹配复用召回层同口径的 `filterClassesByAssetKeys`
  （其 docstring 明写「仅召回层收窄，**不是**安全边界」）⇒ 真实查询仍由执行层守卫兜底。
- **fail-closed**：身份不可核验（`dbUserId is None`）⇒ 拒绝。
- 维护权限按 **admin** 口径保守执行（目录级对象过滤尚未接线，见 §3 阻塞项）。

### 1.4 「未验证关系不产生 SQL」

`ontology_relation`（类级业务语义）**与** `ontology_join`（按列配对的运行时 JOIN 目录）
在本仓是两张表，**编译器只读 `ontology_join`**（`kpi_sql_compiler` 全文只 import
`OntologyJoin`）⇒ 语义关系本身永远不产生 SQL。本包用**契约测试**固化这条性质
（`test_c07_semantic_relation_without_join_produces_no_sql`：只有语义关系时
`loadAndCompileMetricSql` 必须 fail-closed；补上 Join 后才可编译）。

### 1.5 建模向导的「转送审」

本仓**没有可用的本体审批面**（P5 工作流 `ENABLE_WORKFLOW` 默认关；本体发现提案流
只覆盖「发现候选」，不含人工建模）。任务书 §2 明确「对接 ONT-03、P1-04/05 前
仅使用已有受控维护能力」⇒：

> 「转送审」= 复用**既有受控维护能力**落库
> （`POST /business-objects` + `POST /ontology/classes` + `POST /ontology/properties`），
> 并在向导末给出建模清单摘要 + 受控入口跳转；**审核与发布仍由原本体入口承担**。

⇒ **零新增表、零新增迁移、零新增审批面**。

## 2. 方案对比与取舍

### 2.1 对象上下文的读模型

| 方案 | 做法 | 取舍 |
|---|---|---|
| A（**采用**） | 服务端一次装配 `ObjectWorkbenchRead`（主类/关联类/字段/指标/Join/语义关系/能力位） | 前端不做二次拼装；作用域与授权**只有一处**判定 ⇒ 不会出现「前端过滤代替授权」 |
| B | 前端分别调 `listClasses` + `listAllProperties` + `listJoins` + `listRelations` + `listMetrics` 再自行拼装 | 前端要复刻作用域/共享判定 ⇒ 口径必然漂移，且授权无法在服务端收口 |
| C | 在 `GET /business-objects/{code}` 上直接扩字段 | 破坏既有 C1 契约（ONT-01 已交接的 `BusinessObjectRead`），且目录列表会 N+1 膨胀 |

### 2.2 并发控制

| 方案 | 做法 | 取舍 |
|---|---|---|
| A（**采用**） | 行锁 + 内容摘要（revision）比对 + 409 | 零迁移；摘要可复算；冲突可回传服务端当前值 |
| B | 新增 `revision` 列（整数/字符串）+ 迁移 `0214` | 需要抢迁移号（批次 2 并行 5 包，**禁止抢占**）；且 `updated_time` 已足够 |
| C | 用 `OntologyClass.version` | **不成立**：该列不随更新递增（见 §1.2） |

### 2.3 字段写入口的权限

| 方案 | 取舍 |
|---|---|
| A（**采用**） | 工作台写 = `requireAdmin`（与既有 `POST/PUT /ontology/properties` **同口径**） | 旧入口权限**零变化**（C08）；治理写入口守卫可登记 |
| B | 与类/属性写一样「只要求登录」 | 既有属性写实际是 admin ⇒ 会造成「新入口比旧入口宽」 |
| C | 引入第二套对象维护权限（角色/表） | 越界：本包无授权模型变更授权；且 P0-01 目录过滤尚未接线 |

### 2.4 建模向导的落地形态

| 方案 | 取舍 |
|---|---|
| A（**采用**） | 复用既有受控维护能力落库 + 末步给出清单摘要 | 零迁移、零审批面；符合任务书 §2 |
| B | 新建 `modeling_request` 表 + 审批流 | 需要迁移 `0214`（并行占号风险）+ 引入第二套审批面（与 P5 重复） |
| C | 向导只做「规划」，不落库 | 「不要停在方案或样例页面」——不可接受 |

## 3. 上游未就绪 / 阻塞登记

| 阻塞项 | 现象 | 本包降级处置 | 责任包 | 复跑方法 |
|---|---|---|---|---|
| **B1 目录级对象过滤未接线**（P0-01 summary「未解除阻塞 3」：`deriveObjectScope` 只被单测引用，目录 API 未接） | 工作台「可见性」无法按对象级授权收窄 | 工作台**读**按登录放行（同既有 `GET /business-objects/{code}`），但**能力位**（查实例/发布/编辑）按服务端资产授权判定；维护能力按 admin 口径保守执行 | ONT-01 / P0-01 接线 | `backend/app/tests/unit/test_p0_01_object_scope_fixtures.py` + 本包 `TestObjectQueryAccess` |
| **B2「草稿/生效版」隔离不存在** | 编辑共享类会污染生效版 | 共享类**禁写**（409）+ 前端受控跳转原入口；独占类可写且带乐观并发 | 本体侧独立立项（ONT-03/P1-04/05 之后） | `test_c04_shared_field_write_is_blocked` |
| **B3 本体审批面不存在**（`ENABLE_WORKFLOW` 默认关） | 「转送审」无审批承载 | 「转送审」= 复用既有受控维护能力 + 清单摘要 + 受控跳转 | ONT-03 / P1-04 | 本包 `ont_02_wizard.test.tsx` |
| **B4 指标多源作用域前端不可见**（`ontology_metric_source` 无前端读面） | 前端 `MetricTab` 只能按 `targetClassId` 过滤 | 工作台权威指标列表来自**服务端**（含多源）；页签过滤口径在 `component-map.md` 标注 | P1-04 | `test_c01_*` + 工作台读模型 |

## 4. 兼容策略

| 面 | 策略 |
|---|---|
| 旧目录页（`/business-objects`） | **零改动**（列表/卡片/新建/编辑/删除弹窗原样保留） |
| 旧详情路由（`/business-objects/:code`） | 占位页 → 对象工作台（ONT-01 交接明确授权） |
| 旧本体页签（`/ontology` 五个页签） | **全局模式语义不变**（`scopeClassIds` 不传 ⇒ 恒真）；`includeExpired` / 墓碑恢复 / 分页 / 筛选原样保留 |
| 旧本体写接口 | 权限与行为**零变化**（C08 有回归断言） |
| 后端路由 | **新增**前缀 `/api/v1/object-workbench`，不改既有路径与 DTO |

## 5. 迁移

**无需迁移**：本包不新增/修改任何表、列、索引、约束；alembic head 保持 `0213`
（`0213_business_object_header_class_nullable`）。并发控制用既有 `updated_time` 列 +
内容摘要实现（§1.2），**未抢占 `0214`**（批次 2 并行 5 包，按派单说明「禁止抢占编号」）。
