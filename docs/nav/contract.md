# NAV-01 · 导航契约冻结（V1.0）

> 状态：**已冻结（可开发）** ｜ 冻结日期：2026-12-28 ｜ 基线：`origin/main` = `b63c7a93ec13d42e19a763e635ea518b5863f409`
> 适用范围：NAV-02（B 线递归导航服务）、NAV-03（A 线七中心外壳与路由）、NAV-04（B 线菜单管理与授权树）、NAV-05（C 线数据中心双视角）、NAV-06（C 线应用中心与采购工作区）、NAV-07（D 线迁移，仅映射/工具；目标库迁移另受独立结论②约束）、NAV-08（D 线联合验收）。
> 对应映射：同目录 [`menu-map.json`](./menu-map.json)；样本：同目录 [`fixtures/`](./fixtures/README.md)。

本文件冻结 NAV-01 §验收条件中的**代码契约**。契约文件与 fixtures 均可直接用于开发与单测；**目标库迁移结论见 `evidence/NAV-01.md` 结论②（缺当前目标库授权快照，不签通过）**。

---

## 1. 冻结决策摘要

| 编号 | 主题 | 冻结决定 |
|---|---|---|
| C-01 | 新用户导航读接口 | `GET /api/v1/menu-config/navigation`（沿用 `/api/v1/menu-config` router 前缀；鉴权 `getCurrentUser`；只读）。响应顶层：`{version, configVersion, centers, utilities, warnings}`。 |
| C-02 | 旧接口兼容 | `GET /api/v1/menu-config` 的**两层 DTO 与字段形状保持不变**；迁移前按现逻辑返回，迁移后用冻结的 `oldParent` 投影 + **同一份实时有效叶码**重建两级 `{version, sections:[...]}`，绝不把三层树塞进旧 DTO。 |
| C-03 | 新导航开关 | `ENABLE_NAV_CENTERS`（后端 `Settings.enableNavCenters`，默认 `false`）。关闭时新接口 404 `NAV_CENTERS_DISABLED`；前端收到 404 回退旧壳（旧接口），其他错误显式报错+重试。 |
| C-04 | 展示元数据落点 | 采用**版本化配置文件（随代码、无 alembic 迁移）**：`backend/app/nav/nav_config_v1.json`（NAV-02 创建）；含 `configVersion`、`perspectives`、`nav_placement`、`presentation_id`、`focus_target`。alembic head 维持 `0233`，CI surface 不变；本期 01/02/03/05/06 **不新增迁移**。若后续需管理端动态维护，归属 **NAV-07** 评审后的独立迁移，不得在 02 内部顺手加列。 |
| C-05 | 权限公式 | 有效叶码 = (admin/stub ? 全部叶 : direct ∪ role ∪ org) ∩ 自身+**全祖先** `visible=true` ∩ 功能开关开启 ∩ DB 中存在且 `path` 非空。**空集 ≠ 全部**；admin 同样受 `visible`/开关约束。 |
| C-06 | 路由匹配 | 路径边界 + 最长匹配；query 深链 `/data-quality?tab=generated/reports/...`、`/ontology?tab=...`、注册的 detail/redirect 路由与 `/preview` 走规则表；未知路径或未授权叶 → **不高亮**，不回落到首个菜单。 |
| C-07 | 异常处理 | 环/缺父/重复码/隐藏祖先/非中心根：环成员+后代、缺父孤儿、重复码全部**排除**（fail-closed），孤儿绝不提升；健康分支照常返回并附 `warnings`。响应 200 仍可带 `warnings`；非预期异常 500 → 前端错误态+重试。 |
| C-08 | 展示别名 | 同一 `code` 只有一个**物理主节点**（`canonical: true`）；多视角/上下文投影为 `canonical:false` 且 `aliasOf=<code>`，共享同一权限码；投影不计入权限叶数，不新增授权。 |
| C-09 | 物理节点 | 物理菜单仍只有 `menu_config` 一份；旧叶码、path、授权、收藏键（`code`）不变。`perspectives` 等展示元数据不落 DB 列。 |

---

## 2. 新导航开关 `ENABLE_NAV_CENTERS`

仓库当前**没有任何** `ENABLE_NAV_*` 或导航开关（`backend/app/config.py` 仅有 `ENABLE_AI_APPLICATIONS`、`ENABLE_AGENT_ORCHESTRATION`、`ENABLE_WORKFLOW`、`ENABLE_SEMANTIC_RELEASE` 等）；本契约冻结新增一个开关。

### 2.1 后端读取

- 在 `backend/app/config.py` 的 `Settings` 增加：
  ```python
  enableNavCenters: bool = Field(default=False, alias="ENABLE_NAV_CENTERS")
  ```
- 读取方式：请求期 `getSettings().enableNavCenters`（不要模块导入期缓存；便于部署时改 env 重启生效，与现有开关一致）。
- 路由行为：`GET /api/v1/menu-config/navigation` **始终注册**（由 `menu_config` router 承载），开关关闭时返回：
  - HTTP `404`
  - `{"detail": {"code": "NAV_CENTERS_DISABLED", "message": "新导航未启用"}}`
  - 与仓库既有开关关闭「对外 404」惯例一致。
- 开关不改变 `GET /api/v1/menu-config`（旧接口始终可用）。
- 开关与迁移关系：新服务只识别注册中心码 `center.*`；在 **NAV-07 迁移完成或新装 seed 建立中心/分组之前**，即使误开开关，旧 `section.*`/`ontologycon`/`serviceconfig` 等根会被视为未注册根（`OUTSIDE_CENTER` 告警并排除），响应为 `centers: []`，不会把旧分区误当中心。运维前置：**先 07 迁移，再开 `ENABLE_NAV_CENTERS`**。

### 2.2 前端读取与旧壳回退

前端没有现有全局 feature flag 通道，也不使用构建期 env。冻结读取方式：

1. 新壳导航加载器先请求 `GET /api/v1/menu-config/navigation`（带 `Authorization`）。
2. **200** ⇒ 使用新导航（centers/utilities）；渲染七中心外壳。
3. **404**（包括 `NAV_CENTERS_DISABLED` 与旧后端无此路由的普通 404）⇒ **回退旧壳**：调用现有 `GET /api/v1/menu-config` 两层接口，渲染旧导航；旧壳逻辑保持现状（含加载/空/错误态）。
4. **401** ⇒ 沿用现有登录失效处理。
5. **5xx / 网络错误** ⇒ 显式导航错误态 + 重试按钮（**不得**静默回退或展示静态假菜单）；重试重新请求新接口。
6. 切换用户必须清空旧用户导航/视角/展开状态；请求竞态用取消标志丢弃旧响应（与现有 `useMenuConfig` 语义一致）。

回退语义：关闭开关即回退旧壳；旧壳只依赖旧接口与旧父级投影（见 §6），不依赖已下线/已隐藏的旧分区行，因此迁移后仍可安全回退。

---

## 3. 展示元数据落点（决策：版本化配置文件）

### 3.1 决策

把 `perspectives / nav_placement / presentation_id / focus_target / config_version` 等**展示元数据**放在 **跟随代码的版本化配置文件**：`backend/app/nav/nav_config_v1.json`，由后端只读加载并由服务端构树；前端不重复维护第二份映射（前端只消费接口与 i18n 文案）。**不新增 alembic 迁移**。

理由：

1. 这些字段只影响**展示/投影**，不是授权真值；授权与可见性仍以 `menu_config` + `permission_grant` + 开关为 SSOT（`resolveVisibleMenuCodes` 原则不变）。
2. 版本化文件可随 PR 审查、可回滚（回退到上一版本配置或关开关），无需数据迁移与锁表；也避免 `menu_config` 单表混入与权限无关的展示列。
3. 现有 CI 的 alembic surface 守卫以迁移 head 为基准（当前 head `0233`）。不新增迁移 ⇒ **CI surface 不变**，不触发现有迁移/数据库门禁。
4. 未来若管理端需要动态维护视角/投影，可在 NAV-07 或独立需求中评审为 DB 列/投影表；届时迁移归属包为 **NAV-07（或后续新建包）**，并需同步更新 CI 基线；**NAV-02 不预埋未批准迁移**。

### 3.2 元数据文件内容与字段（NAV-02 实现）

文件根字段：`configVersion`（写入响应 `configVersion`）、`centers`、`groups`、`leaves`（按 `code` 索引）、`legacyParents`（旧父级投影，给旧接口兼容用）。每个 leaf 条目示例：

```json
{
  "item.ontology": {
    "presentations": [
      {"id": "item.ontology#technical", "perspective": "technical", "canonical": true,
       "groupCode": "group.data.tech.ontology", "labelKey": null, "focusTarget": {"path": "/ontology", "allowedQuery": {"tab": ["class","property","metric","join","semanticRelation","canvas","drafts"]}}},
      {"id": "item.ontology#business-semantics", "perspective": "business", "canonical": false,
       "groupCode": "group.data.business.semantics", "labelKey": "nav.item.ontology.businessSemantics", "focusTarget": {"path": "/ontology", "query": {"tab": "class"}}}
    ],
    "navPlacement": "global",
    "flag": null,
    "oldParent": "ontologycon",
    "sortOrder": 3001
  }
}
```

- `perspectives`：由 leaf 的 `presentations[].perspective` 推导；数据中心非 `null`，其余 `null`。**视角可用性**按「用户有效叶中该中心是否有该主视角（canonical presentation perspective）」计算；投影不单独解锁视角（保证仅技术用户不出现业务视角，反之亦然）。
- `nav_placement`：`global`（中心二级导航）/ `workspace`（仅应用工作区局部导航，不占全局一级轨）/ `utility`（仅 `utilities` 数组：品牌首页、用户菜单）。
- `presentation_id`：稳定投影键 `<code>#<perspective|placement>`；展示别名用显式 slug（如 `item.ontology#business-relation`）。前端收藏/权限始终用 `code`，高亮可用 `presentationId`。
- `focus_target`：`{path, query?, allowedQuery?}`，只定位现有页签；**不是第二套业务路由或权限**。
- `config_version`：`configVersion` 字符串（本版 `nav-config-v1`），写入响应，用于缓存/回滚一致性。
- leaf 的 `labelKey` 默认取 DB `menu_config.label_key`（用户可编辑优先）；仅投影别名/新节点用元数据 `labelKey`。`groupLabel` 仅展示别名，不作 DB 键。

---

## 4. 新用户导航读契约：`GET /api/v1/menu-config/navigation`

### 4.1 请求 / 响应

- 方法路径：`GET /api/v1/menu-config/navigation`
- 鉴权：`Depends(getCurrentUser)`（沿用现有认证/改密守卫/限流中间件）。
- 成功：`200 application/json`，`Cache-Control: no-store`。
- 顶层：

| 字段 | 类型 | 说明 |
|---|---|---|
| `version` | `"nav-v1"` | DTO 契约版本 |
| `configVersion` | `string` | 展示元数据版本（`nav-config-v1`） |
| `centers` | `Center[]` | 仅含当前用户有 ≥1 可见叶的中心；空授权为 `[]` |
| `utilities` | `Page[]` | `placement=utility` 的可见叶（品牌首页等）；无则 `[]` |
| `warnings` | `Warning[]` | 结构异常告警（排除项），正常为 `[]` |

- `Center`：`{code, kind:"center", labelKey, shortLabelKey, iconCode, sortOrder, perspectives: ("business"|"technical")[], defaultPerspective: "business"|"technical"|null, children: (Group|Page)[]}`。
- `Group`：`{code, kind:"group", labelKey, sortOrder, perspectives: ("business"|"technical")[], children: Page[]}`。
- `Page`（叶）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | `string` | 权限叶码（`item.*`），同一 code 可在投影中出现多次 |
| `kind` | `"page"` | 固定 |
| `labelKey` | `string` | 展示文案 key 或原文（来自 DB label_key / 投影别名） |
| `iconCode` | `string?` | 图标码 |
| `sortOrder` | `number` | 同级排序 |
| `path` | `string` | 原路由（非空） |
| `placement` | `"global"|"workspace"|"utility"` | 展示位置 |
| `flag` | `string|null` | 依赖功能开关（如 `ENABLE_AI_APPLICATIONS`） |
| `presentationId` | `string` | 本节点投影 ID |
| `canonical` | `boolean` | 是否物理主节点投影；同一 code 至多 1 个 `true` |
| `aliasOf` | `string|null` | 非主节点时为 `<canonical code>`，主节点为 `null` |
| `focusTarget` | `{path, query?, allowedQuery?}?` | 定位已存在页签/深链；缺省视为 `{path}` |
| `presentations` | `Presentation[]` | 本节点对应的展示投影（当前实现每节点长度 1，保留数组向后兼容） |

- `Presentation`：`{id, perspective: "business"|"technical"|null, canonical: boolean, labelKey: string, focusTarget?: object}`。
- `Warning`：`{code: string, reason: "CYCLE"|"CYCLE_DESCENDANT"|"MISSING_PARENT"|"DUPLICATE_CODE"|"OUTSIDE_CENTER"|"UNKNOWN_FLAG"}`。

### 4.2 构树算法（NAV-02 实现口径；禁止偏离）

1. 读取全部 `menu_config` 行（只读 SELECT）与版本化元数据；按 `(sort_order, id)` 稳定排序。
2. 异常检测（先于可见性/授权）：
   - 重复 `code`：所有重复行排除 + `DUPLICATE_CODE`，不择一。
   - `parent_id` 指向不存在的行：该行及其子树排除 + `MISSING_PARENT`；**不提升为根/中心**。
   - 环：DFS 检测；环上所有节点 + 其全部后代排除 + `CYCLE`（环节点）/`CYCLE_DESCENDANT`（后代）。
   - 根节点必须 `path=null` 且在注册中心集合 `center.*` 中；旧 `section.*`/自定义根 ⇒ 排除其子树 + `OUTSIDE_CENTER`。
3. 计算有效叶码（§5）；有效叶必须自身及**任意深度**祖先全部 `visible=true`，且其 `flag`（若元数据配置）对应开关已开启；未知 flag 但已授权 ⇒ 排除 + `UNKNOWN_FLAG`（fail-closed）。
4. 仅保留有效叶及其祖先路径；剔除空分组、空中心。
5. 数据中心按可用视角过滤分组/投影：仅输出当前用户可用视角的 presentations；非数据中心只输出 canonical 节点。投影节点仅在对应视角可用时输出（`canonical:false, aliasOf:<code>`）。
6. `placement=utility` 的可见叶放入 `utilities`，不出现在 `centers`；`placement=workspace` 的可见叶保留在所属中心分组树中（前端不渲染到二级侧栏，仅用于应用卡片与工作区局部导航/路由匹配）。
7. 每个叶子 `presentations` 输出自身投影；多投影节点同 `code` 不同 `presentationId`。
8. 服务端日志记录异常细节（code/reason/行号），响应只回 `warnings`，不泄露未授权/隐藏项信息。

### 4.3 示例（节选，完整见 fixtures）

```json
{
  "version": "nav-v1",
  "configVersion": "nav-config-v1",
  "centers": [
    {
      "code": "center.data", "kind": "center", "labelKey": "nav.center.data",
      "shortLabelKey": "nav.center.data.short", "iconCode": "cluster", "sortOrder": 40,
      "perspectives": ["business"], "defaultPerspective": "business",
      "children": [
        {
          "code": "group.data.business.architecture", "kind": "group",
          "labelKey": "nav.group.data.business.architecture", "sortOrder": 10,
          "perspectives": ["business"],
          "children": [
            {
              "code": "item.businessObjects", "kind": "page", "labelKey": "业务对象",
              "iconCode": "cluster", "sortOrder": 20, "path": "/business-objects",
              "placement": "global", "flag": null,
              "presentationId": "item.businessObjects#business",
              "canonical": true, "aliasOf": null,
              "presentations": [
                {"id": "item.businessObjects#business", "perspective": "business",
                 "canonical": true, "labelKey": "业务对象"}
              ]
            }
          ]
        }
      ]
    }
  ],
  "utilities": [
    {"code": "item.home", "kind": "page", "labelKey": "首页", "iconCode": "appstore",
     "sortOrder": 10, "path": "/home", "placement": "utility", "flag": null,
     "presentationId": "item.home#utility", "canonical": true, "aliasOf": null,
     "presentations": [{"id": "item.home#utility", "perspective": null,
       "canonical": true, "labelKey": "首页"}]}
  ],
  "warnings": []
}
```

---

## 5. 权限范围（冻结）

### 5.1 有效叶码集合

设：

- `LEAVES = { row.code | row ∈ menu_config, row.path IS NOT NULL }`（只认可 DB 真实存在的叶码；元数据里多出的 code 永远不产生授权）。
- `GRANTS(user) = direct(user) ∪ role(user) ∪ org(user)`（`PermissionService.computeEffective` 既有并集语义，不新增/不更改授权规则）。
- `VISIBLE(row)`：`row.visible = true` 且其**所有祖先**（任意深度，含中心/分组）`visible = true`。
- `FLAG(row)`：元数据该 leaf 若声明 `flag`，则对应开关必须为开启（`ENABLE_AI_APPLICATIONS` / `ENABLE_AGENT_ORCHESTRATION` 等）；未声明视为通过；未知 flag 视为不通过（fail-closed）。
- `AUTH(user)`：`admin` 角色或 stub 回退（`dbUserId is None`，仅 dev/test）⇒ `LEAVES`；否则 `GRANTS(user)`。

则 **有效叶码**：

```
E(user) = { code ∈ LEAVES | code ∈ AUTH(user)
                        ∧ VISIBLE(row_of(code))
                        ∧ FLAG(row_of(code)) }
```

### 5.2 规则

1. **空集 ≠ 全部**：`E(user) = ∅` ⇒ `centers: []`、`utilities: []`、无任何默认页；禁止回退静态菜单或返回全部菜单。
2. **admin 仍受 `visible`/开关约束**：admin 只跳过 grant 过滤，不跳过可见性与开关；admin 也不因 `E=∅` 得到全部菜单。
3. 隐藏项（自身或祖先隐藏）不得出现在 `centers/utilities`，不得作为默认页/卡片依据；直达 URL 仍由页面/API 鉴权，菜单隐藏不是安全边界。
4. 视角不是权限：业务/技术视角仅改变展示；写操作仍由业务 API 的 `requireAdmin` / 维护范围 / 数据权限守卫裁决（见 §12）。
5. 授权变更后导航按请求实时重建（旧接口同样实时）；切换用户清空缓存态。收藏以 `code` 为键，失权项按既有口径过滤（收藏过滤复用 `resolveVisibleMenuCodes` 同口径，含各祖先与开关）。
6. `workspace`/`utility` 叶仍属于「有效叶码」集合（历史授权与收藏语义保留），只是展示位置不同。

### 5.3 默认页与视角（对应 `menu-map.json` 的 `defaultPageRules` D1–D9）

- 默认落地：`item.home` 有效 ⇒ `/home`；否则 `item.chat` 有效 ⇒ `/chat`；否则按中心/分组/叶顺序选首个有效 `global` 叶；仅存在 `workspace`/`utility` 时按 D3/D9 兜底。
- 仅首页：`centers=[]`，`utilities=[item.home]`，落地 `/home`。
- 仅采购子功能：`center.app` 因有有效 workspace 叶可见；应用卡片基于「至少一个有效 workspace 子功能」显示，默认进入首个有权子功能（顺序 `copilot > agents > pending-delivery > chase > rfq > bindings > knowledge`，隐藏/无权跳过）；无 Copilot 权限不得被拦截。
- 仅技术视角：`center.data.perspectives=["technical"]`，`defaultPerspective="technical"`，无业务视角切换。
- 双视角：`perspectives=["business","technical"]`，`defaultPerspective="business"`（管理员同样先业务）；切换保留对象上下文或回落该视角首个有权叶。
- admin/stub：见 §5.1，仍受可见/开关约束。
- 仅 utility 且 `item.home` 无权：落首个有效 utility path；`changePassword` 按 seed 隐藏，仅在 DB 改为可见时进入 `utilities`。

---

## 6. 旧接口兼容契约：`GET /api/v1/menu-config`

- 路径、鉴权、响应 DTO 字段**不变**：`{version: string, sections: [{code, labelKey, iconCode, sortOrder, permissionCode, roles, path: null, children: [MenuItemRead...]}]}`；`children` 仍是**平面叶子项**，不得出现 group/三级节点。
- 版本值保持现有 `MenuConfigService.DEFAULT_VERSION` 语义（`"2026-09-01"`）；新契约使用独立 `version: "nav-v1"` 与 `configVersion`，不混用。
- **迁移前**：现逻辑（`menu_config` 两层查询 + `resolveVisibleMenuCodes` 过滤 + `visible` 过滤）保持不变；新接口开关默认关闭，前端旧壳照常工作。
- **迁移后**：旧父级分区可能已被隐藏/归档为墓碑或不再是产品轨。旧接口**必须**：
  1. 用 `nav_config_v1.json` 的 `legacyParents`（即 `menu-map.json` 的 `oldParent`）把有效叶分组为旧两级投影（synthetic section 元数据取旧 seed 冻结的 `code/labelKey/iconCode/sortOrder`）；
  2. 每个请求用**同一份** `E(user)` 实时重建（同一权限并集、同一全祖先可见性、同一开关过滤），不得读迁移快照权限；
  3. 只输出至少含 1 个有效叶的旧 section；无授权返回 `sections: []`（不返回空 section、不返回全部）；
  4. 叶子字段沿用 DB 当前值（`label_key/icon_code/sort_order/path/permission_code/roles`），不改写用户编辑；
  5. 三退役码（`item.supplier360/item.supplierRisk/item.reports`）若仍被有效授权且未被隐藏，由同一 `E(user)` 口径决定；`collapse` 后它们隐藏，故不会出现。
- **禁止**：把新三级结构直接塞进旧 DTO 导致叶子消失；删除旧 API；改变旧 DTO 必填字段或键名（CamelModel 驼峰保持）；旧接口过滤语义与收藏接口漂移（共用 `resolveVisibleMenuCodes` 同口径，包括开关）。
- 迁移/回退：回退 = 关 `ENABLE_NAV_CENTERS` 并验证旧投影仍返回原有效叶码集合；旧接口在两态都可用。

---

## 7. 路由匹配契约（A 线 NAV-03 实现，所有包共用）

### 7.1 算法

1. **归一化**：剥离 query/hash；去末尾 `/`，空路径归一为 `/`；大小写敏感（与现 `normalizePath` 一致）。
2. **重定向先行**：在匹配叶路径前解析已注册 redirect（最多 1 跳，循环/未知目标则不高亮）：
   - `/` → `/home`
   - `/data-quality/generate` → `/data-quality?tab=generate`
   - `/data-quality/reports` → `/data-quality?tab=reports`
3. **query 页签深链**（同一 pathname 多叶时）：
   - `/data-quality`：`tab=generate` → `item.dataQualityGenerate`；`tab=reports` → `item.dataQualityReport`；`rules` / `scores` / `governanceQuality` / 缺省/非法值 → `item.dataQuality`。
   - `/ontology`：所有合法 `tab`（`class|property|metric|join|semanticRelation|canvas|drafts`）归属 `item.ontology`；若当前为业务视角且 `tab=property` 且 `item.ontology` 不在有效导航而 `item.ontologyProperties#business-property` 在有效导航，则命中后者；否则按最长路径规则判定。`/ontology` 深链配 `draftKey` 不影响叶子归属。
4. **最长路径匹配**：在有效导航叶路径中做**路径边界**匹配（精确相等，或以 `target + "/"` 为前缀）；同 pathname 取最长；query 规则优先于普通最长匹配。
5. **已注册详情/内页映射**（不新增权限叶）：

| 路径 | 归属叶 code | 说明 |
|---|---|---|
| `/business-objects/:code` | `item.businessObjects` | 对象详情 |
| `/documents/workbook-review/:catalogId` | `item.documents` | 作业指导书复核内页 |
| `/data-quality/rules/batch-create` | `item.dataQuality` | 规则批量创建内页 |
| `/data-quality/reports/new` / `/compare` / `/:id` / `/share/:token` | `item.dataQualityReport` | 报告详情/新建/对比/分享（share 仍需页面授权） |
| `/preview` | `item.documents` | 文档预览内页；若 `item.documents` 不在有效导航则**不高亮** |
| `/research/history` / `/research/:id` / `/research/:id/report` | `item.researchSession` | `/research/compare` 是更长叶路径，优先命中 `item.researchCompare` |
| `/login` | 无（公开路由，不渲染导航） | — |

6. **未授权/隐藏/开关关闭**：若命中叶码不在 `E(user)` 或不在返回导航树中 ⇒ `activeLeafCode=null`、`activeCenter=null`、`activePresentationId=null`；**不得**回落到父叶、首个菜单或相邻路由（避免错误高亮）。
7. **未知路径**：无匹配 ⇒ 不高亮；应用兜底路由仍按现有 `* → /` 处理（登录态再落 §5.3 默认页）。
8. **视角与 presentation**：数据中心优先选当前视角下的 presentationId；无对应投影则用 canonical；面包屑由 activeCenter/activeGroup/activeLeaf 还原；`/preview`、详情页、未知路径不得把高亮错挂到别项。
9. 旧书签/收藏：收藏/旧链接只使用原 `path`；跳转后由上述规则重新解析 active；收藏失去权限按 §5.2 过滤。

### 7.2 路由矩阵核对（b63c7a93）

- 68 个有效 item code 的 path 全部在 `frontend/src/App.tsx` 中有路由：**66 条精确路由 + 2 条重定向路由**（`/data-quality/generate`、`/data-quality/reports`），缺失 0。
- 已从 `App.tsx` 删除（#343）：`/supplier-360`、`/supplier-risk`、`/reports`（对应 3 个退役码，不迁移）。
- 额外 App 路由 13 条：登录、详情/内页、重定向与兜底，映射见上表与 `menu-map.json.diffs.routeChanges`。
- 灰度：`item.aiApplications`（`/admin/ai-applications`，`ENABLE_AI_APPLICATIONS`）、`item.agentOrchestration` + `item.agentTasks`（`ENABLE_AGENT_ORCHESTRATION`）均已有 App 路由；开关关闭时导航与路由表现由各包现有开关约定处理，新导航必须在 `E(user)` 中按 flag 过滤入口。

---

## 8. 状态与异常响应契约

### 8.1 接口状态

| 状态 | 触发 | 响应 |
|---|---|---|
| 200 | 正常（含空授权/带 warnings） | `{version, configVersion, centers, utilities, warnings}` |
| 401 | 未认证/令牌失效 | 沿用现有认证结构化 `detail` |
| 404 | `ENABLE_NAV_CENTERS=false` | `{"detail": {"code":"NAV_CENTERS_DISABLED", "message":"新导航未启用"}}`；前端回退旧壳 |
| 500 | 非预期内部错误 | `{"detail": {"code":"NAV_INTERNAL_ERROR", ...}}`（服务端记录完整上下文，响应不含内部细节）；前端错误态+重试 |

### 8.2 异常树处理（逐条，均为 fail-closed）

| 异常 | 处理 | warning reason |
|---|---|---|
| 重复 code | 该 code 的**全部**行排除（不择一），其子树移除 | `DUPLICATE_CODE` |
| 缺父（parent_id 不存在） | 该行及子树排除；**绝不提升为根/中心** | `MISSING_PARENT` |
| 环（A→B→A 等） | 环上全部节点与后代排除；检测必须带 visited 防止死循环 | `CYCLE` / `CYCLE_DESCENDANT` |
| 隐藏祖先 | 自身或任意深度祖先 `visible=false` ⇒ 整棵子树排除（正常过滤，不产生 warning） | — |
| 非注册根/旧分区根 | 根 code 不在 `center.*` 注册表 ⇒ 子树排除（防旧库误开开关） | `OUTSIDE_CENTER` |
| 未知 flag | 元数据声明的 flag 无对应开关 ⇒ 叶排除 | `UNKNOWN_FLAG` |
| 孤儿/空分组/空中心 | 无有效叶的分组/中心剔除 | — |

健康分支必须照常返回（200 + warnings），不得因单个坏节点清空全部。前端对 warnings 可在开发诊断中记录，不向用户展示坏节点；`centers=[]` 且 `utilities=[]` 才是空态。

### 8.3 前端状态（NAV-03）

- **loading**：导航加载中显示骨架/加载态，不展示假菜单或上一用户残留；请求可取消。
- **empty**：`centers=[] && utilities=[]` 且无错误 ⇒ 明确「暂无授权菜单」空态，不伪造中心/菜单。
- **error**：`5xx`/网络错误/旧接口失败 ⇒ 错误面板 + 重试；重试调用同一 loader，显示 loading。
- **flag off（404）**：回退旧壳并加载旧接口；旧接口错误按旧壳错误态处理。
- **用户切换**：清空导航、视角、展开集合与收藏缓存后重新请求；禁止跨用户残留。
- **权限变更**：下一次请求按 `E(user)` 重建；失效视角被清理并回退到可用视角/首个有权叶。

---

## 9. Fixtures（合成样本，全部 `synthetic`）

位于 `docs/nav/fixtures/`：

| 文件 | 用途 |
|---|---|
| `navigation.business.json` | 仅业务视角最小响应（数据中心业务组 + utility 首页；`perspectives=["business"]`） |
| `navigation.technical.json` | 仅技术视角最小响应（数据中心技术组；`perspectives=["technical"]`；含 tab 深链 focusTarget） |
| `navigation.procurement.json` | 仅采购 workspace 子功能最小响应（`placement="workspace"`） |
| `navigation.empty.json` | 空授权响应（`centers=[]`, `utilities=[]`, `warnings=[]`） |
| `abnormal/cycle.json` | 环（分组互指）+ 后代排除、健康分支保留 |
| `abnormal/missing-parent.json` | 缺父孤儿排除，不提升 |
| `abnormal/hidden-ancestor.json` | 隐藏祖先子树排除、无告警 |
| `abnormal/duplicate-code.json` | 重复 code 全部排除 |

所有 fixtures 明确标注 `_synthetic: true`，不代表生产用户/授权快照；NAV-03/05/06 可先用其 mock 开发，**禁止用样本替代运行时接口**。异常样本 `expected` 为归一化断言摘要（`centerCodes / leafCodes / omittedLeafCodes / warnings`），输入为合成 `menu_config` 行。

---

## 10. 当前代码已知缺口（NAV-02 必须改，本包不改）

以下为 NAV-01 只读核对确认的现状，**已登记为 NAV-02 待改项**，本包未修改业务代码：

1. `MenuConfigService.leaf_codes`（`backend/app/services/menu_config_service.py`）：对 `path IS NULL` 的节点把 `parentById[id] = None`，**三级截断祖先链** ⇒ 新导航必须改为任意深度祖先追溯（与 §5.1 `VISIBLE` 一致），并检测环/孤儿/重复码。
2. `MenuConfigService.list_sections` 只遍历一层（`parent_id IS NULL` → 直接 children），且假定一级类 `path=None`；`list_menu_tree` 把 `parent_id` 不在节点表的孤儿**提升为根**。新导航服务不得复用这两处语义；旧接口投影按 §6 实现。
3. `leaf_codes` 未检测重复 code（仅 `list_sections` 有守卫）；新接口必须按 §8.2 处理重复。
4. `resolveVisibleMenuCodes` 当前未考虑功能开关（仅 `visible` + 授权）；新契约 `FLAG` 过滤需在 02 接入（旧接口投影同口径需协调，保证旧/新有效叶码一致）。
5. 旧接口/管理树目前为两层假设；管理端三层编辑/深度校验/环检测/删除守卫属 NAV-04。
6. `seed_agent_orchestration_menu.py` 文档注释仍写「83 行」（旧基线），实际当前 12+65+2=79 行（`seed_menu_config` 注释已更新）；非行为缺陷，NAV-07 可顺手校正文案。

---

## 11. 对象/指标/治理/应用发布接口可写范围核对（只读，供 NAV-05/06）

| 领域 | 读 | 写（当前代码） | 迁移/双视角约束 |
|---|---|---|---|
| 业务对象 `business_object.py` | 登录 + 对象目录范围（`resolveObjectDirectoryScope`） | `POST/PUT/DELETE`：`requireMaintenanceGrant` / `requireObjectMaintenance`（维护范围，当前 `hasMaintenanceGrant` 为 admin 口径） | 业务视角不得仅改前端开放写；若需业务维护者，须后端动作权限方案（P-06），NAV-05 只做呈现/只读适配 |
| 对象工作台 `object_workbench.py` | 登录 + 目录范围 | `PUT /{code}/fields/{propertyId}`、`POST/DELETE /{code}/kpis`：`requireAdmin`（admin-only） | 业务视角字段编辑暂不可开放；技术字段不可被业务修改覆盖 |
| 指标目录/治理 `kpi_catalog.py` / `kpi_diagnose.py` | 目录读登录；`/diagnose`、`governance-summary` 为 `requireAdmin` | `POST/PUT/DELETE` 及治理写面全部 `Depends(getAdminOnlyActor)` | 业务视角指标定义/治理当前非 admin 不可写；如需开放另行授权评审（P-02/P-06） |
| 本体（类/属性/指标/Join/关系）`ontology.py` | 登录（项目/部门 ACL 既有守卫） | 既有 owner/admin 守卫；批量/向量同步 admin | 业务语义/属性/关系投影复用同一资产与授权，不复制物理节点、不绕过既有写守卫 |
| 语义发布 `semantic_releases.py` | 整组 `requireAdmin` + `ENABLE_SEMANTIC_RELEASE`（默认关，关则 404） | `POST`（创建/校验/激活/归档/回滚）同组 `requireAdmin` | 技术视角入口受开关约束；业务可有发起/审阅职责属后续权限方案，不在 NAV-05 擅自放开 |
| 本体发现 `ontology_discovery.py` | 源/快照读登录；候选/运行/提案/评审 `requireAdmin` | `POST/PATCH` 写面 `requireAdmin` | 保持 |
| 治理质量 `gov_quality.py` | 规则/问题/汇总/趋势读登录 | `scan` 需 `ENABLE_GOV_QUALITY_SCAN`（默认关）+ `requireAdmin`；`acknowledge/resolve/recheck/confirm-link` 为 `requireAdmin` | 保持现有 admin 写面；业务治理任务页不臆造接口（P-03） |
| AI 应用 `ai_applications.py` | 运行面 `resolve/sessions/runs` 登录 + 应用授权；设计器读 `requireAdminUser` | 设计/草稿/发布等写面 `requireAdminUser`（DB 级 admin 校验）；设计器另受 `ENABLE_AI_APP_DESIGNER` 404 闸门；整组受 `ENABLE_AI_APPLICATIONS` | 设计权限 ≠ 运行权限；发布 ≠ 对所有角色开放；NAV-06 不得以卡片绕过授权 |

结论：**视角不是授权**；NAV-05 业务视角首期可做只读/建议与既有有权入口，写面开放需单独评审（列为 P-06）。NAV-06 应用运行目录需复用既有可见性/发布/授权接口；采购工作区复用旧叶码 + 当前用户权限，不新建重复应用实体或授权码。

---

## 12. 未决项与变更控制

- 未决产品/授权事项见 `menu-map.json.conflicts.pendingDecisions`（P-01～P-06）；未决期间以本契约的保守口径为准，不得静默选择更宽权限。
- 现场核对事项见 `menu-map.json.conflicts.onSiteVerification`；目标库迁移签认前必须关闭或取得书面例外（见 `evidence/NAV-01.md` 结论②）。
- 本契约变更需在对应 NAV 包提交中明确标注「契约变更」，并同步更新 fixtures 与 `menu-map.json`；不允许下游包单方面改 DTO 字段/权限公式/开关名。
