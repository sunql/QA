# ONT-01 交付入口（T08 交接）

## 交给 ONT-02：目录定位 / 返回参数 / C1 类型

- **目录路由**：`/business-objects`（旧入口，保留）；search params 均为非敏感筛选：
  - `domain`：主域或附域 code（客户端过滤：`primaryDomainId === domain || attachedDomainIds.includes(domain)`）
  - `q`：关键词（code / name，300ms 防抖后写入 URL）
  - `status`：`all` | `bound`（已绑类）| `unbound`（待完善，`headerClassId == null`）
  - `view`：`list` | `card`
  - `page`：1-based（每页 10 条）
- **详情深链**：`/business-objects/{encodeURIComponent(code)}`（当前为占位详情页，待 ONT-02 的详情组件替换）；「返回列表」`navigate(-1)` 回到原来的筛选 URL。
- **滚动/焦点**：进入详情前用 sessionStorage 记 `scrollY` 与 `focusCode`；返回列表后恢复滚动并聚焦该 code。
- **C1 类型（BusinessObjectRead，camelCase JSON）**：
  `code, name, description, primaryDomainId, attachedDomainIds[], headerClassId (可空), graphLabel, createdTime, updatedTime`
  列表 `GET /api/v1/business-objects` 仍返回数组（兼容旧读者）。

## 交给 ONT-03：待办过滤协议

- 待办（待完善）= `headerClassId == null` → 目录 `?status=unbound` 可筛选并给出 code 列表；
- 孤立类（`ontology_class` 未被任何 `business_object.header_class_id` 引用）由治理侧列出（本包只提供「不被 BO 绑定」这一判据）。

## 旧菜单 / 旧链接

- 未新增菜单项（改造的是既有 `/business-objects` 页面与旧菜单 `item.businessObjects`）⇒ 关闭任何新入口开关时旧链接与原对象维护（新建/编辑/删除 Modal）依然可用。
- 旧路由 `/business-objects` 仍在 `App.tsx`；新增 `/business-objects/:code` 与旧路由并存。
