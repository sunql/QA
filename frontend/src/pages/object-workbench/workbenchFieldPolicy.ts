/**
 * NAV-05 · 对象工作台字段写入策略（业务视角字段白名单 + 技术字段保护）。
 *
 * 服务端 PUT /object-workbench/{code}/fields/{propertyId} 以 requireAdmin +
 * 对象作用域 + expectedRevision（乐观并发）+ 共享字段禁写 + 未发布草稿阻塞
 * 作为最终裁决；前端在业务视角下只发送**业务字段白名单**，技术字段
 * （来源列 / 数据类型 / 主外键 / 技术标识 / 来源表）绝不由业务修改覆盖。
 */
import type { WorkbenchField, WorkbenchFieldUpdate } from "../../types/objectWorkbench";
import type { DataPerspective } from "../data-perspective/dataPerspective";

export const BUSINESS_FIELD_WRITABLE_KEYS = [
  "businessName",
  "description",
  "unit",
  "allowedValues",
] as const;

export const TECHNICAL_FIELD_KEYS = [
  "technicalName",
  "dataType",
  "source",
  "sourceColumn",
  "isNullable",
  "isPrimaryKey",
  "isForeignKey",
  "refClassId",
] as const;

export interface WorkbenchFieldDraftLike {
  businessName: string | null;
  description: string | null;
  unit: string | null;
  allowedValues?: string[];
  sourceColumn: string | null;
}

function sameNullable(
  left: string | null | undefined,
  right: string | null | undefined,
): boolean {
  return (left ?? null) === (right ?? null);
}

/**
 * 业务视角下若草稿改动技术字段（来源列）⇒ 返回 i18n 拒绝键；否则返回 null。
 * 未改动技术字段时允许保存（payload 仍只含业务字段白名单）。
 */
export function describeDisallowedBusinessFieldChange(
  draft: WorkbenchFieldDraftLike,
  field: Pick<WorkbenchField, "sourceColumn">,
  perspective: DataPerspective | null | undefined,
): string | null {
  if (perspective !== "business") return null;
  if (!sameNullable(draft.sourceColumn, field.sourceColumn)) {
    return "nav05.workbench.technicalFieldsLocked";
  }
  return null;
}

/**
 * 构造字段写入 payload：
 * - business：仅包含白名单业务字段 + expectedRevision；
 * - technical / null（旧壳）：保持既有行为（含 sourceColumn）。
 */
export function buildWorkbenchFieldUpdatePayload(
  draft: WorkbenchFieldDraftLike,
  expectedRevision: string,
  perspective: DataPerspective | null | undefined,
): WorkbenchFieldUpdate {
  if (perspective === "business") {
    return {
      expectedRevision,
      businessName: draft.businessName,
      description: draft.description,
      unit: draft.unit,
      allowedValues: draft.allowedValues,
    };
  }
  return {
    expectedRevision,
    businessName: draft.businessName,
    description: draft.description,
    unit: draft.unit,
    allowedValues: draft.allowedValues,
    sourceColumn: draft.sourceColumn,
  };
}
