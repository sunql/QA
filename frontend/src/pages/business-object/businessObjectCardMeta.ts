/**
 * NAV-05 / UI-03 · 业务对象卡片元数据（责任 / 状态）只读适配。
 *
 * 服务端现有 BusinessObjectRead 不含责任与发布状态字段 ⇒ 缺失一律返回 null，
 * 由卡片显示「待维护」，**不得**把示例/默认值或 `enabled` 布尔标记伪装成已发布。
 * 若后续接口扩展同名字段（owner / responsibility / status / publishStatus），
 * 自动按真实值展示；未知状态值回退原文（不吞信息、不显示 undefined）。
 */
import type { BusinessObject } from "../../types/businessObject";
import type { Translate } from "./businessObjectLabels";

export interface BusinessObjectCardMeta {
  responsibility: string | null;
  status: string | null;
}

function readString(source: Record<string, unknown>, key: string): string | null {
  const value = source[key];
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

/** 读取卡片责任 / 状态；接口未返回 ⇒ null（展示层显示「待维护」）。
 *
 * ⚠️ 只认明确的文本状态字段（status / publishStatus）；
 *    `enabled: true` 只表示启用标记，不得据此推断「已发布」。
 */
export function readBusinessObjectCardMeta(
  row: BusinessObject,
): BusinessObjectCardMeta {
  const source = row as unknown as Record<string, unknown>;
  return {
    responsibility:
      readString(source, "responsibility") ??
      readString(source, "owner") ??
      readString(source, "objectOwner"),
    status:
      readString(source, "status") ?? readString(source, "publishStatus"),
  };
}

const BUSINESS_OBJECT_STATUS_KEYS: Readonly<Record<string, string>> = {
  PUBLISHED: "ui03.objectStatus.PUBLISHED",
  DRAFT: "ui03.objectStatus.DRAFT",
  PENDING: "ui03.objectStatus.PENDING",
  ARCHIVED: "ui03.objectStatus.ARCHIVED",
  DEPRECATED: "ui03.objectStatus.DEPRECATED",
};

/** 状态值本地化：已知状态走中文标签，未知值回退原文。 */
export function formatBusinessObjectStatus(
  status: string | null | undefined,
  t: Translate,
): string {
  if (!status) return t("nav05.objectCard.pending");
  const key = BUSINESS_OBJECT_STATUS_KEYS[status];
  return key ? t(key) : status;
}

/** 状态标签配色（仅视觉，不影响真值）。 */
export function businessObjectStatusColor(status: string | null): string {
  if (status === "PUBLISHED") return "success";
  if (status === "PENDING") return "warning";
  return "default";
}
