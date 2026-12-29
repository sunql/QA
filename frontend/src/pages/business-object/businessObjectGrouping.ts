/** C01 · 业务对象分组（对象类型 / 责任部门 / 责任人 + 未维护组；纯函数）。
 *
 * 口径：
 * - **对象类型** = 头表类 `ontology_class.objectType`（Master / Transaction /
 *   Reference / Event；与本体类分组同一口径）。头表类缺失 / 类型为空 ⇒ `null`；
 * - **责任部门** = `responsibleDepartmentName`（显示名）；
 * - **责任人** = `responsibleUserName`（显示名）；
 * - `null`（未维护 / 标识解析不到实体）⇒ 归入「未维护」组，**排最后**；
 * - 仅部门 / 仅人：各自独立，缺哪项进哪项的未维护组（不把部门当人）。
 */
import type { BusinessObject } from "../../types/businessObject";
import type { OntologyClass } from "../../types/ontology";

export type BusinessObjectGroupDimension = "none" | "type" | "department" | "user";

export const BUSINESS_OBJECT_GROUP_DIMENSIONS: readonly BusinessObjectGroupDimension[] =
  ["none", "type", "department", "user"];

export type ActiveGroupDimension = Exclude<BusinessObjectGroupDimension, "none">;

/** URL 原始值 ⇒ 合法分组维度（未知 / 空 ⇒ `none`）。 */
export function resolveBusinessObjectGroupDimension(
  raw: string | null | undefined,
): BusinessObjectGroupDimension {
  return raw === "type" || raw === "department" || raw === "user"
    ? raw
    : "none";
}

export interface BusinessObjectGroup {
  /** 稳定组键（用于 React key 与 data-testid）。 */
  key: string;
  dimension: ActiveGroupDimension;
  /** 组值（类型枚举 / 部门显示名 / 责任人显示名）；未维护组为 null。 */
  value: string | null;
  missing: boolean;
  rows: BusinessObject[];
}

function trimText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

/** 头表类对象类型（`ontology_class.objectType`）；缺失 ⇒ null。 */
export function resolveBusinessObjectObjectType(
  row: BusinessObject,
  classById: ReadonlyMap<number, OntologyClass>,
): string | null {
  if (row.headerClassId == null) return null;
  const cls = classById.get(row.headerClassId);
  return trimText(cls?.objectType ?? null);
}

/** 某一分组维度下对象对应的组值（未维护 ⇒ null）。 */
export function businessObjectGroupValue(
  row: BusinessObject,
  dimension: ActiveGroupDimension,
  classById: ReadonlyMap<number, OntologyClass>,
): string | null {
  if (dimension === "type") return resolveBusinessObjectObjectType(row, classById);
  if (dimension === "department") return trimText(row.responsibleDepartmentName);
  return trimText(row.responsibleUserName);
}

const OBJECT_TYPE_ORDER: readonly string[] = [
  "Master",
  "Transaction",
  "Reference",
  "Event",
];

/**
 * 按维度把行分组：已维护组在前（类型按固定序；其余按显示名），「未维护」组在后。
 * 输入行顺序在组内保持不变（渲染顺序与筛选结果一致）。
 */
export function groupBusinessObjects(
  rows: readonly BusinessObject[],
  dimension: ActiveGroupDimension,
  classById: ReadonlyMap<number, OntologyClass>,
): BusinessObjectGroup[] {
  const buckets = new Map<string, { value: string | null; rows: BusinessObject[] }>();
  for (const row of rows) {
    const value = businessObjectGroupValue(row, dimension, classById);
    const bucketKey = value === null ? "__unassigned__" : `v:${value}`;
    const existing = buckets.get(bucketKey);
    if (existing) existing.rows.push(row);
    else buckets.set(bucketKey, { value, rows: [row] });
  }
  const groups: BusinessObjectGroup[] = Array.from(buckets.entries()).map(
    ([, bucket]) => ({
      key: `${dimension}:${bucket.value === null ? "unassigned" : bucket.value}`,
      dimension,
      value: bucket.value,
      missing: bucket.value === null,
      rows: bucket.rows,
    }),
  );
  return groups.sort((a, b) => {
    const missingDiff = (a.missing ? 1 : 0) - (b.missing ? 1 : 0);
    if (missingDiff !== 0) return missingDiff;
    if (a.dimension === "type") {
      const ia = OBJECT_TYPE_ORDER.indexOf(a.value ?? "");
      const ib = OBJECT_TYPE_ORDER.indexOf(b.value ?? "");
      const oa = ia < 0 ? OBJECT_TYPE_ORDER.length : ia;
      const ob = ib < 0 ? OBJECT_TYPE_ORDER.length : ib;
      if (oa !== ob) return oa - ob;
    }
    return (a.value ?? "").localeCompare(b.value ?? "");
  });
}
