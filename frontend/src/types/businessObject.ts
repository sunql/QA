// BusinessObject types (Phase 4.4 + Phase 4.6 dynamic registry)
// feat-data-domain-layer：primaryDomainId 必填（有且只有一个主域）+ attachedDomainIds 附域
// snake_case DB fields are camelCased by backend CamelModel alias_generator

/** Business object — DB-backed, codes live in `business_object` table.
 *  Use string at the type level since codes are now dynamically configurable. */
export type BusinessObjectCode = string;

/** Read shape returned by GET /api/v1/business-objects. */
export interface BusinessObject {
  code: string;
  name: string;
  headerClassId: number | null;
  primaryDomainId: string;
  attachedDomainIds: string[];
  graphLabel?: string | null;
  description?: string | null;
  createdTime: string;
  updatedTime: string;
  /** 责任部门标识（organizations.code）——来自头表类 ontology_class 的维护元数据。
   *  ⚠️ 不是 `objectOwner`：那是 ACL 归属（创建者部门），不是责任部门。 */
  responsibleDepartment?: string | null;
  /** 责任部门显示名（organizations.name）；标识解析不到实体时为 null（未建立关联 = 未填）。 */
  responsibleDepartmentName?: string | null;
  /** 责任人标识（users.username）。 */
  responsibleUser?: string | null;
  /** 责任人显示名（users.display_name）；标识解析不到实体时为 null。 */
  responsibleUserName?: string | null;
  /** 发布状态（UI-B03 · 迁移 0234）。
   *  取值由服务端从**权威发布指针** `semantic_release.status` 映射而来：
   *  `PUBLISHED`（ACTIVE）/ `ARCHIVED` / `DRAFT` / `PENDING`。
   *  ⚠️ null = **未知**（从未发布 / 无权威来源）——不得回落成「已发布」。
   *  ⚠️ 不得用 `enabled`、是否关联本体或责任完整性推导发布状态。 */
  publishStatus?: string | null;
  /** 权威发布指针（semantic_release.id）；null = 从未发布。 */
  publishedReleaseId?: number | null;
  /** 发布版本号（semantic_release.version），展示用。 */
  publishedReleaseVersion?: string | null;
}

/** Shape for POST /api/v1/business-objects. */
export interface BusinessObjectCreate {
  code: string;
  name: string;
  headerClassId?: number | null;
  primaryDomainId: string;
  attachedDomainIds?: string[];
  graphLabel?: string | null;
  description?: string | null;
}

/** Shape for PUT /api/v1/business-objects/{code}.
 *  0133 后 header_class_id NOT NULL：不再允许清空（不传 = 保持原值）。 */
export interface BusinessObjectUpdate {
  name?: string;
  headerClassId?: number | null;
  primaryDomainId?: string;
  /** 全量替换语义：不传 = 不动，传数组 = 替换整组附域 */
  attachedDomainIds?: string[];
  graphLabel?: string | null;
  description?: string | null;
}
