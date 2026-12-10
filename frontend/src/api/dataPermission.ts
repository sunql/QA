/** 表级数据权限（data table permission）前端客户端。
 *
 * 语义（后端已定稿，见 .superpowers/sdd/2026-12-09-data-table-permission/）：
 * - 三主体（USER / ROLE / ORGANIZATION）取**并集**：用户授权不会覆盖角色授权；
 * - 写路径按 (主体, 数据源) **set-replace**：
 *   `fullAccess=true` ⇒ 该主体对该数据源全表授权；
 *   `fullAccess=false` + `tables=[]` ⇒ 清空该主体在该数据源上的表级授权（≠ 全表）；
 * - `subjectId` 是主体表 PK（用户 / 角色 / 组织的 id），不是角色 code。
 */
import { httpClient } from "./client";

const BASE = "/data-permissions";
const DATASOURCE_BASE = "/datasources";

/**
 * 采购确定性功能（到货跟踪 / 待到货 / 催货单）的物理表绑定在运行期由**后端**
 * 本体绑定解析，数据源是硬规则 THBI（后端 `THBI_DATASOURCE_ID = 1`，见
 * `services/ontology_binding_resolver.py`）。前端只传该 id，表清单不落前端。
 */
export const THBI_DATASOURCE_ID = 1;

/** 授权主体类型：用户 / 角色 / 组织（三主体并集）。 */
export type PermissionSubjectType = "USER" | "ROLE" | "ORGANIZATION";

/** 单条表级授权行：全表授权行的 tableName 为 null。 */
export interface DataPermissionGrantRead {
  id: number;
  subjectType: PermissionSubjectType;
  subjectId: number;
  datasourceId: number;
  /** 归一后的大写裸表名；全表授权时为 null。 */
  tableName: string | null;
  fullAccess: boolean;
}

/** 当前登录用户在该数据源上的有效授权（三主体并集后）。 */
export interface EffectiveTableAccess {
  fullAccess: boolean;
  tables: string[];
}

/** 单个确定性功能的可用性（后端按本体绑定解析所需表后计算）。 */
export interface FeatureAccessItem {
  /** 功能码，与页面入口一致（如 `delivery_tracking`）。 */
  code: string;
  allowed: boolean;
  /** 未授权的必需表（归一后大写裸表名）；allowed=true 时为空。 */
  missingTables: string[];
}

/** 当前用户在该数据源上的确定性功能可用性清单。 */
export interface FeatureAccessRead {
  features: FeatureAccessItem[];
}

/** set-replace 请求体。
 *
 * `fullAccess` 恒显式下发，避免「清空」与「全表授权」两种语义在请求体上无法区分：
 * `fullAccess=true` ⇒ 全表授权；`fullAccess=false` + `tables=[]` ⇒ 清空该主体的表级授权。
 */
export interface TableAclPayload {
  datasourceId: number;
  fullAccess: boolean;
  tables: string[];
}

/** 读取该数据源上的全部表级授权行。 */
export async function listGrants(
  datasourceId: number,
): Promise<DataPermissionGrantRead[]> {
  const res = await httpClient.get<DataPermissionGrantRead[]>(BASE, {
    params: { datasourceId },
  });
  return res.data;
}

/** set-replace：替换该用户在该数据源上的表级授权。 */
export async function replaceUserGrants(
  subjectId: number,
  payload: TableAclPayload,
): Promise<void> {
  await httpClient.put(`${BASE}/users/${subjectId}`, payload);
}

/** set-replace：替换该角色在该数据源上的表级授权。 */
export async function replaceRoleGrants(
  subjectId: number,
  payload: TableAclPayload,
): Promise<void> {
  await httpClient.put(`${BASE}/roles/${subjectId}`, payload);
}

/** set-replace：替换该组织在该数据源上的表级授权。 */
export async function replaceOrganizationGrants(
  subjectId: number,
  payload: TableAclPayload,
): Promise<void> {
  await httpClient.put(`${BASE}/organizations/${subjectId}`, payload);
}

/** 删除单条表级授权行（按授权行 id）。 */
export async function deleteGrant(grantId: number): Promise<void> {
  await httpClient.delete(`${BASE}/${grantId}`);
}

/** 读取当前登录用户在该数据源上的有效授权（任何登录用户可读）。 */
export async function getEffectiveAccess(
  datasourceId: number,
): Promise<EffectiveTableAccess> {
  const res = await httpClient.get<EffectiveTableAccess>(`${BASE}/effective`, {
    params: { datasourceId },
  });
  return res.data;
}

/** 读取当前登录用户在该数据源上的确定性功能可用性（任何登录用户可读）。 */
export async function getFeatureAccess(
  datasourceId: number,
): Promise<FeatureAccessRead> {
  const res = await httpClient.get<FeatureAccessRead>(`${BASE}/feature-access`, {
    params: { datasourceId },
  });
  return res.data;
}

/** 开关该数据源的表级权限（table_acl_enabled）。关闭即回到「不按表过滤」的现行行为。 */
export async function setTableAcl(
  datasourceId: number,
  enabled: boolean,
): Promise<void> {
  await httpClient.patch(`${DATASOURCE_BASE}/${datasourceId}/table-acl`, { enabled });
}
