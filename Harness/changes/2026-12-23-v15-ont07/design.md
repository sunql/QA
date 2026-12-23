# V1.5 ONT-07 · 设计与依赖

## 0. 一句话

**给本体加一块「画布」**：列表 / 卡片 / 层级树 / 画布四个视图指向**同一个对象**
（同一把 `objectKey`）⇒ 跨视图选中、定位、撤销连线都按这把键走；画布上的编辑
**只落 INT-02 草稿**（生效版发布前不变），写前校验与 ONT-09 模板预检**同码**。

## 1. 架构

```
                     ┌──────────────────────────────────────────┐
   前端              │ OntologyPage → 「多视图画布」页签         │
                     │   CanvasTab（列表/卡片/层级树/画布 + 详情）  │
                     └───────────────┬──────────────────────────┘
                                     │ 同一把 objectKey（前后端逐条对齐）
                     ┌───────────────▼──────────────────────────┐
   后端              │ api/v1/ontology_canvas.py（7 个端点）      │
                     │   读：canvas / list / cards / tree / 详情 │
                     │   写前：validate（**零写入**）             │
                     │   写：drafts（**requireAdmin**）           │
                     └───┬───────────────┬───────────────┬───────┘
                         │               │               │
        ┌────────────────▼───┐  ┌────────▼────────┐  ┌───▼─────────────────┐
        │ ontology_object_key │  │ ontology_canvas │  │ ontology_canvas_    │
        │ （统一对象标识）     │  │ _service        │  │ edit_service        │
        │  class: / object: / │  │ （画布读模型）   │  │ （写前校验 + 草稿） │
        │  property: / join: │  │  + detail_      │  │                     │
        │  relation: / …      │  │  service        │  │                     │
        └────────────────────┘  └───────┬────────┘  └──────┬──────────────┘
                                         │                  │
                     ┌───────────────────▼──────┐   ┌───────▼─────────────────┐
                     │ 复用既有口径              │   │ 复用 ONT-09 校验器      │
                     │ · 卡片视图分组 / 待维护   │   │ finalizeTemplate       │
                     │ · P0-01 目录范围          │   │ （继承环/缺引用/重复）  │
                     │ · 统一对象键              │   │ + INT-02 草稿入口       │
                     └──────────────────────────┘   │ openDraft             │
                                                     └───────────────────────┘
```

## 2. 三条不可让步的口径

1. **同一把对象键** ⇒ 跨视图定位不靠显示名。
   键形状 `"<kind>:<code>"`（`class:` / `object:` / `property:` / `join:` /
   `relation:` / `inheritance:` / `binding:`），**绝不使用显示名**
   ⇒ 同名不同编码可区分（C09 的前提）。
   前后端各一份实现（`backend/app/services/ontology_object_key.py` 与
   `frontend/src/utils/ontologyObjectKey.ts`）⇒ **逐条对齐**。
2. **写只落草稿** ⇒ 生效版在发布前**结构性**不变。
   画布编辑 **不写** `ontology_class` / `ontology_relation`；只调
   `draftChangeService.openDraft`（INT-02 单一写入口）。
3. **可见集合口径不复制** ⇒ 画布与既有视图**同一份**数据源。
   - 本体类节点 = 卡片视图同一集合（**本体类读开放**）；
   - 业务对象节点 = P0-01 目录范围（受限对象**连节点带边一起消失**）；
   - 分组键 = 卡片视图的 `groupByType` / `groupByOwner`（**同一处**算出）；
   - 待维护标记 = 卡片视图的 `missing_fields`（**同一份**）。

## 3. 端点契约

| 端点 | 方法 | 权限 | 说明 |
|---|---|---|---|
| `/api/v1/ontology/canvas` | GET | 登录 | 画布图（节点 / 边 / 分组 + 规模）；`dimension` / `query` / `onlyPending` / `includeObjects` |
| `/api/v1/ontology/canvas/list` | GET | 登录 | 列表视图（**同一把 objectKey**） |
| `/api/v1/ontology/canvas/cards` | GET | 登录 | 卡片视图（分组键与卡片视图同一处算出） |
| `/api/v1/ontology/canvas/tree` | GET | 登录 | 层级树视图（父子链） |
| `/api/v1/ontology/canvas/classes/{code}` | GET | 登录 | 节点详情（属性 / 物理映射 / 关联知识 + `baseDigest`） |
| `/api/v1/ontology/canvas/validate` | POST | 登录 | 写前校验 + 影响预览（**零写入**） |
| `/api/v1/ontology/canvas/drafts` | POST | **admin** | 编辑提交 → **INT-02 草稿**（生效版不变） |

⚠️ **写面还有第二道闸**：`ENABLE_KNOWLEDGE_DRAFT` 关闭时
`POST /drafts` ⇒ 409 `ONT07_DRAFT_DISABLED`（**产品默认关**）。
⇒ 「关掉画布编辑」= 关草稿层（回退路径，见 `rollback.md`）。

## 4. 编辑方向语义（**逐编辑种类**，前端 / 后端 / 测试三方一致）

| 编辑种类 | `sourceCode` | `targetCode` | 落草稿 |
|---|---|---|---|
| `SET_PARENT` | **被改父类关系的子类**（该生效行） | **新的父类** | ✅ `kind=CLASS`（`payload.parentClassName`） |
| `SET_PROPERTY_REF` | 属性所属类 | 新的被引用类 | ✅ `kind=PROPERTY`（`payload.refClassName`） |
| `CREATE_RELATION` | 语义关系**起点类** | **终点类** | ❌ **409 `ONT07_EDIT_NOT_DRAFTABLE`**（INT-02 草稿类型未覆盖关系 ⇒ **需主控裁决**，本包**不新造类型**） |

⚠️ 方向的**唯一权威**：`schemas/ontology_canvas.py::CanvasEditCreate` 的
docstring + `services/ontology_canvas_edit_service.py` 的实现 +
集成测试的编辑构造器，三者**必须一致** ⇒ 本包已对齐（此前 API 模块的
docstring 与实现**相反**，已修）。

## 5. 四类拦截（写前校验，与 ONT-09 同码）

| 码 | 触发 | 判定处 |
|---|---|---|
| `CYCLIC_INHERITANCE` | 改父类会成环（A→B→A） | ONT-09 `finalizeTemplate`（模板 `parentCode` 与**既有父类边拼接**后检测） |
| `MISSING_REFERENCE` | 新父类不存在 | ONT-09 `finalizeTemplate`（`parentCode` ∉ 已知类） |
| `DUPLICATE_CODE` | 同一 `(source, target, relationType)` 三元组已存在 | 本包 `_duplicateRelationIssues`（与 `uq_ontology_relation_triple` 同口径） |
| `STALE_REVISION` | 打开节点后目标行被改过 | 本包 `_staleIssues`（`effectiveDigest` 复算 ≠ 前端带回的 `baseDigest`） |

⚠️ **合法业务环不拦**：语义关系的环（A→B SUPPLIES + B→A SUPPLIES）**不是**
继承环 ⇒ 只查继承环 ⇒ 合法保留（`test_canvas_rejects_cycle_...` 的
`legal_business_cycle` 用例）。

⚠️ **四类负例必须互不遮蔽**：`finalizeTemplate` 在**同一张** `parentOf` 表上
检测环 ⇒ 两条「改父类」编辑若落在**同一个类**上，后一条会覆盖前一条 ⇒
环被冲掉、环检测**恒不成立**（假绿）。⇒ 测试用**四个不同的类**。

## 6. 影响预览（受影响边集合）

`OntologyCanvasEditService.affectedEdgeKeys` ⇒ 边的口径**唯一来源**是画布
读模型（`loadGraph`）⇒ 预览里的边与画布上真实存在的边**恒等**；
边键用**同一把** `ontology_object_key` ⇒ 前端可直接在画布上高亮。

## 7. 依赖方向（**单向，无环**）

```
api/v1/ontology_canvas
  ├── services/ontology_object_key            （无依赖）
  ├── services/ontology_canvas_service
  │     ├── services/ontology_class_grouping_service   （既有）
  │     ├── services/ontology_canvas_detail_service    （本包）
  │     └── services/business_object_scope              （既有，P0-01）
  └── services/ontology_canvas_edit_service
        ├── services/ontology_template_validation       （既有，ONT-09）
        └── services/ontology_canvas_service            （只读受影响边）
```

⚠️ `affectedEdgeKeys` 对画布服务的引用放在**方法内**（延迟导入）⇒ 模块级
**无环**（画布服务不依赖编辑服务）。

## 8. 前后端分工

| 关注点 | 后端 | 前端 |
|---|---|---|
| 对象集合 / 可见性 / 分组 / 待维护 | ✅ 唯一口径 | 只渲染 |
| 对象键 | ✅ `ontology_object_key` | ✅ `ontologyObjectKey`（逐条对齐） |
| 分组维度切换 / 搜索 / 仅看待维护 | ✅ 参数 | ✅ 控件 |
| 画布呈现（节点 / 边 / 高亮） | — | ✅ SVG（确定性网格布局） |
| 影响预览 | ✅ 校验 + 受影响边 | ✅ 回显问题码 + 高亮边 |
| 写入 | ✅ 只落 INT-02 草稿 | ✅ 提交草稿（admin 可见入口） |

## 9. 不在本包范围（**登记不改**）

- **语义关系连线落草稿**：需 INT-02 草稿类型扩展（**主控裁决**）⇒ 本包 409
  明确报出，不新造类型。
- **拖拽 / 局部展开 / 撤销重做 / 布局偏好存储**：见 `summary.md §5`。
- **本体生效表的直接写面**：不动（画布只落草稿）。
- **画布的图布局引擎**（自动布局 / 力导向）：本包用**确定性网格**（可复现、
  可复算），不做图算法。
