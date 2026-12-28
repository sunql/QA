/**
 * NAV-05 · 业务对象卡片元数据（责任 / 状态）只读适配。
 *
 * 服务端现有 BusinessObjectRead 不含责任与发布状态字段 ⇒ 缺失一律返回 null，
 * 由卡片显示「待维护」，**不得**把示例/默认值伪装成已发布。
 * 若后续接口扩展同名字段（owner / responsibility / status），自动按真实值展示。
 */
import type { BusinessObject } from "../../types/businessObject";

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

/** 读取卡片责任 / 状态；接口未返回 ⇒ null（展示层显示「待维护」）。 */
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
