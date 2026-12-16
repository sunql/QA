# D02 · ONT-01 业务对象目录授权 —— design

## 1. 口径与唯一归属

- **范围**：仅业务对象读路径——`GET /api/v1/business-objects`（列表/搜索/统计/分页的数据源）、`GET /api/v1/business-objects/{code}`（详情直达）、`frontend/src/pages/BusinessObjectPage.tsx`（目录页/详情路由门禁）、`frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx`（同一目录 API 的消费页）、`DataDomainPage` 不改（域元数据不承载对象级计数）。
- **不归本包**：本体类页（D03/ONT-02）、工作台后端读模型（`object_workbench.py/service.py` 既有 ONT-02 能力位口径）、D01 授权夹具生成。
- **无迁移 / 无新表 / 无新菜单 / 无新接口**：沿用 `business_object` + 既有授权行表 + `schema_cache` 目录。
- **响应兼容**：列表仍是 `BusinessObjectRead[]` 数组；`/{code}` 语义不变（授权通过返回原 DTO，无权返回 403 通用错误）。

## 2. 后端设计（`business_object_scope.py`）

### 2.1 可见范围解析

`resolveObjectDirectoryScope(session, user=CurrentUser, objects=Sequence[BusinessObject]) -> ObjectDirectoryScope`
（`visibleCodes` / `queryableCodes` / `maintenanceCodes`，均为 code 冻结集合）：

1. **身份**：`isAdmin = "admin" in user.roles and (user.dbUserId is not None or user.userId == "anonymous")`。
   - 已核验 DB 账号（dbUserId）或本地默认桩（无头 dev/test 默认身份）才允许 admin 旁路；
   - 伪造 `X-User-Id` 查无 DB 账号却带 `X-User-Roles: admin` ⇒ 不授 admin（fail-closed，新增用例 `test_d02_unresolved_admin_claim_fails_closed`）。
   - 非 admin 且 `dbUserId is None` ⇒ 空范围（不回落全量）。
   - `canMaintain = isAdmin`（当前对象维护写面为 admin 口径；未绑类对象仅维护可见不可查询）。
2. **按数据源上下文推导对象 → 完整资产键**（`_objectAssetKeysForDatasource`）：
   `BusinessObject.header_class_id → OntologyClass.source_table → parseAssetKeyReference(dialect) → loadDatasourceAssetCatalog → AssetCatalog.resolve(owner+name, defaultOwners) → canonicalAssetKey(datasourceId, database, owner, objectType, name)`。
   资源目录读取失败 ⇒ 该源下对象无可查询键（fail-closed，不回退全量）。
3. **逐数据源合并三主体并集授权**：`resolveEffectiveAssets(user_id, datasource_id, username)`；授权解析异常 ⇒ 跳过该源（保守 fail-closed），绝不回退全量。
4. **判定本体复用** `deriveObjectScope`（P0-01）：同一对象在多数据源下可查询则并集；主附域不参与授权（附域只表归属）；未绑类/未解析源表无必需资产键 ⇒ 仅维护位可见。
5. **缓存纪律**：**不引入跨请求进程内缓存**；每次请求实时读权威授权行 ⇒ 撤权立即生效；响应显式 `Cache-Control: no-store` 防止浏览器缓存旧记录（V13-02）。

### 2.2 API 接线

- `listBusinessObjects`：先 `service.listObjects(session)` 取全量行 → `resolveObjectDirectoryScope` → `visibleRows` → `listObjectReads(session, rows=visibleRows)`。过滤在装配/统计/搜索/排序/分页之前；隐藏对象不进入响应，不露名称/计数/附域。SQL 仍为常数条（10/30 对象 `sql=3`、`attachedSelects=1`，见 verification）。
- `getBusinessObject`：取行 → 用 `[row]` 解析范围 → `row.code not in visibleCodes` ⇒ `PermissionDeniedError("无权访问该业务对象")`（403；响应体 `{success:false,error:"无权访问该业务对象",detail:null,details:null}`，不含名称/域/类/源表/描述）。
- 列表与详情均返回 `Cache-Control: no-store`。
- 写接口（POST/PUT/DELETE）不改（本包只读路径授权）。

## 3. 前端设计

- **身份隔离（X02/C06）**：`BusinessObjectPage` / `ObjectWorkbenchListPage` 订阅 `authStore` 的 `token/user.id/user.username` 组合 `identityKey`；变化时先使在途请求失效（`loadSeqRef` 递增 / effect cancelled）、清空旧行、清掉跨身份 `ont01:focusCode`，再重拉；迟到旧响应按序号被丢弃。服务端范围校验始终是唯一安全边界，前端不替代授权。
- **错误态不显示假零（C08）**：`ont01:total` 仅在 `!loading && !loadError` 时渲染；超时/失败显示错误 Alert + 重试，不显示「共 0 个」/空态；重试只重拉摘要（列表），不重拉类/域等整页依赖；若已有已授权基础行，失败时保留基础表不重建。
- **返回定位（C05）**：新增 `loadedRef`，只有数据加载完成后才允许恢复滚动/焦点；进入详情前 `openDetail` 重置 `restoredRef`，返回列表后恢复 `scrollY` 与焦点 code（修复原实现提前消费恢复标记的缺陷）。
- **详情直达门禁（C04/V13-01）**：`/business-objects/:code` 先调 `getBusinessObject(detailCode)` 复核服务端范围；403/404 只显示通用拒绝文案（「无法访问该业务对象 / 无权访问该对象，或对象不存在」），不挂载 `ObjectWorkbenchPage`，不渲染名称/字段/关联导航；通过后才加载工作台。
- **目录视图一致性**：列表与卡片共用同一份服务端已过滤响应与同一过滤器；域导航主/附域只做匹配，供应商跨两域只出现一次。

## 4. 安全与边界

- 越权直达 403 响应不含受限元数据（实测断言「供应商 / SUPPLIER / QUALITY / PURCHASE / Supplier / 采购订单」均不出现）。
- 权限解析失败/目录失败/身份不可解析均 fail-closed，不回退全量。
- 没有前端过滤替代授权：后端过滤在响应前完成；前端仅展示服务端结果并做交互门禁。
- **D03 边界（未改）**：`GET /api/v1/object-workbench/{code}` 读模型与能力位属于既有 ONT-02 契约（`test_ont_02_acceptance.py::TestObjectQueryAccess` 明确：无授权用户读工作台返回 200 且 `canQueryInstances=false`）。D02 未改该后端以不破坏 D03 既有证据；业务对象目录 API 与详情页面门禁已闭环。若后续联合验收要求工作台详情 API 本身也对无权账号 403，需 D03/D07 统一决策后在该包改造。
