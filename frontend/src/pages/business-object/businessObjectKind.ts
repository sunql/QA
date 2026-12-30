/** C01 · 业务对象类型识别（图标区分 + 未知兜底；纯函数）。
 *
 * 来源：UI-V08 §3.3「沿用图标库区分供应商、物料、订单、到货，未知类型有兜底」。
 *
 * ⚠️ 仅用于**展示图标**，不参与状态 / 发布 / 权限判定。
 * 输入可以是对象自身（code / name / graphLabel）与头表类（className / classAlias）；
 * 按关键词从小到大匹配，命中不了的归 `unknown`（兜底图标）。
 */

export type BusinessObjectKind =
  | "supplier"
  | "material"
  | "order"
  | "receipt"
  | "unknown";

export interface BusinessObjectKindInput {
  code?: string | null;
  name?: string | null;
  graphLabel?: string | null;
  className?: string | null;
  classAlias?: string | null;
}

/** 顺序即优先级（到货先于订单：避免「到货订单」被误判成订单）。 */
const KIND_RULES: ReadonlyArray<{
  kind: Exclude<BusinessObjectKind, "unknown">;
  keywords: readonly string[];
}> = [
  { kind: "supplier", keywords: ["supplier", "vendor", "供应商", "供方"] },
  {
    kind: "material",
    keywords: ["material", "itemmaster", "item", "物料", "存货", "inventory"],
  },
  {
    kind: "receipt",
    keywords: ["receipt", "arrival", "incoming", "到货", "收货", "入库"],
  },
  { kind: "order", keywords: ["purchaseorder", "order", "订单", "工单"] },
];

/** 解析业务对象类型（未知 / 空输入 ⇒ `unknown`）。 */
export function resolveBusinessObjectKind(
  input: BusinessObjectKindInput,
): BusinessObjectKind {
  const haystack = [
    input.code,
    input.name,
    input.graphLabel,
    input.className,
    input.classAlias,
  ]
    .filter((part): part is string => typeof part === "string" && part.trim() !== "")
    .join(" ")
    .toLowerCase();
  if (!haystack) return "unknown";
  for (const rule of KIND_RULES) {
    if (rule.keywords.some((keyword) => haystack.includes(keyword))) {
      return rule.kind;
    }
  }
  return "unknown";
}
