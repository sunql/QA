# ONT-02 口径决策记录（批次 2）

> 2026-12-16 拍板。决策人 = 仓库负责人。

## D-1　「共享类禁写」：**先保持现状**

### 口径

**类出现在 ≥2 个对象的作用域内 ⇒ 该类字段在工作台只读**，必须回 `/ontology` 原入口维护。
- 判定实现：`backend/app/services/object_workbench_service.py` 的 `owners` 集合
  （类 id → 作用域覆盖它的对象 code 集合）；`len(owners) > 1` ⇒ 禁写（409 `SHARED_FIELD_BLOCKED`）。
- 作用域 = 头表类 ∪ 一跳关联类（Join / 语义关系 / 外键引用）。

### 为什么（与「头表类唯一」是**两个维度**）

| 维度 | 规则 | 现状 |
|---|---|---|
| 归属唯一 | 一个本体类只能被**一个**业务对象当头表类 | DB 唯一索引 `uq_business_object_header_class` 守着 ✅ |
| 字段污染 | 一个类被**多处引用**时，改它的字段 = 替别人改生效版 | 工作台禁写 + 回原入口 ✅ |

⚠️ 注意：判据里的「共享」**不是**「一主类多对象」——夹具里每个对象各有各的头表类；
「共享」指同一个类作为**关联类**被多个对象引用。

### 已知代价（知情接受）

正常建模的「订单头 + 订单行」场景：订单行类同时是订单明细对象的头表类、又是订单对象的关联类
⇒ 该类字段在工作台**只读**，要去 `/ontology` 改。

### 后续优化触发条件（任一满足即重新评估）

1. 用户反馈「订单头行场景字段改不了」成为**高频**阻塞；
2. 本体侧引入**草稿层 / 生效版分层**（届时共享字段可在工作台安全编辑）；
3. 因「共享类只读」产生的工单量超过可接受阈值。

重新评估时的口径清单（供实施方直接执行）：
- 收窄候选：只有当该类被**另一个对象当作头表类**时才禁写（真违反「头表类唯一」才拦）；
- 前提：必须先有版本隔离（草稿层或等价的 revision 生效版），否则收窄会把「替别人改生效版」的风险放回来；
- 改动面：判定集中在 `object_workbench_service.py::_buildFields` 与 `updateField` 两处 + 前端只读态提示文案。

## D-2　T05（治理角色分离）的联动

T05 的 **OQ-1 / OQ-2 已拍板**（详见
`Harness/changes/2026-12-15-t05-governance-role-decision/decision-brief.md` §9）：
- OQ-1 = admin 的治理写面**也要有授权记录**（可事后追责）；
- OQ-2 = governance **不继承** `requireAdmin`（只管本体/对象治理面）。

**对 ONT-02 的影响（TODO，当前不改）**：ONT-02 的工作台写入口径当前是 **admin**。
等 T05 落地 governance 后，改为「admin 或 governance」，改动面 = 3 个文件
（`backend/app/api/v1/object_workbench.py` 两个写端点、`backend/app/api/v1/business_object.py` 写端点、
`backend/app/services/object_workbench_service.py` 权限判定），**不散落**。

## D-3　「唯一索引不改」

`uq_business_object_header_class`（迁移 0133「规则②」）**保持不变** —— 它守的正是
「一个本体类只能被一个业务对象当头表类」这条设计规则。
（曾有「放宽唯一索引」的建议，因误读 ONT-02 归档里「一个主类多对象」这句措辞而提出，现已撤回。）


## D-4　业务能力的指标口径 = **KPI 目录**（2026-12-16 拍板 · 实施）

### 事实

`kpi_catalog`（KPI 目录）才是业务指标的 SSOT（业务定义 / 分子分母 / 粒度 / 数据来源 /
责任部门 / 语义关键词…）；`ontology_metric` 只是**本体侧镜像**（同一批 KPI 在本体侧的
metric_name 副本，status=DRAFT）。工作台业务能力区原先读本体指标 ⇒ 详情字段少、口径不对。

### 落地

- **迁移 0215 改为** `business_object_kpi`（`bo_code` + `kpi_id` → `kpi_catalog.id`）；
  （0215 尚未上生产，故就地改名，未留 `business_object_metric` 残表）
- 后端：`listKpiOptions` / `attachKpis` / `detachKpi`；工作台读模型字段 `metrics` → **`kpis`**；
  API 路径 `/object-workbench/{code}/kpis[/attachable|/{kpiId}]`
- 前端：业务能力区列表与详情走 KPI 目录；「新增指标」改为**新建业务指标**（复用 KPI 目录创建端点与字段）
- KPI 目录页面文案同步：KPI 编码 → **业务指标编码**、KPI 名称 → **业务指标名称**、
  新建 KPI → **新建业务指标**（新建弹窗内同改）

### 已知取舍（登记）

- 本期业务能力区**只显示「显式关联」的业务指标**；「按本体作用域自动带出」那一套
  （`ontology_metric.target_class` / `metric_source` 推导）**尚未迁移**到 KPI 目录
  （KPI 目录与本体类无直接字段对应）⇒ 登记为后置项。
- 指标本体的**编辑 / 删除**仍回 `/ontology` 本体入口（工作台只做关联与查看）。
