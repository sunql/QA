/**
 * NAV-05 / UI-03 · UI-B03 · 业务对象卡片元数据（责任 / 状态）只读适配。
 *
 * ## 责任归属（UI-B03 已落地）
 *
 * 服务端 `BusinessObjectRead` 现已下发真实责任字段（来源 = 头表类
 * `ontology_class` 的**维护元数据** `responsible_department` /
 * `responsible_user`，显示名由服务端解析）：
 *
 * - `responsibleUserName` —— 责任人显示名（`users.display_name`）
 * - `responsibleDepartmentName` —— 责任部门显示名（`organizations.name`）
 *
 * 标识解析不到实体（组织/用户被删）时**显示名为空** ⇒ 展示层按
 * 「未建立关联 = 未填」处理（与本体类卡片视图同口径），不会显示成别的名字。
 *
 * ⚠️ **不读 `objectOwner`**：那是 **ACL 归属**（创建者部门，
 * `ontology_class.object_owner`），不是责任部门；把它当「责任人」等于
 * 让「改责任人」变成「改权限」。
 *
 * ## 发布状态（UI-B03 结论：对象级无权威来源）
 *
 * 后端**未**下发对象级发布状态（业务对象没有权威发布状态来源 ⇒
 * `docs/nav/evidence/UI-B03.md` 的 BLOCKED 结论）⇒ `status` 当前恒为 `null`，
 * 卡片显示「待维护」。
 *
 * - **不得**把 `enabled` 布尔、是否关联本体、责任是否完整解释成「已发布」；
 * - `publishStatus` 是**预留的契约名**：后端一旦有了权威来源，只需下发该字段，
 *   本适配层即可直接点亮「已发布」（无需再改卡片）；
 * - 未知状态值回退**原文**（不吞信息、不显示 undefined、不回落成「已发布」）。
 */
import type { BusinessObject } from "../../types/businessObject";
import type { Translate } from "./businessObjectLabels";

export interface BusinessObjectCardMeta {
  /** 责任归属展示文本：责任人显示名优先，其次责任部门显示名；都无 ⇒ null（展示层显示「待维护」）。 */
  responsibility: string | null;
  /** 发布状态（真实字段）；当前后端未下发 ⇒ null。 */
  status: string | null;
}

/** 读取可空文本：非字符串 / 空串 / 纯空白 ⇒ null。 */
function readText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

/** 读取卡片责任 / 状态。
 *
 * ⚠️ 只认明确的文本状态字段（status / publishStatus）；
 *    `enabled: true` 只表示启用标记，不得据此推断「已发布」。
 */
export function readBusinessObjectCardMeta(
  row: BusinessObject,
): BusinessObjectCardMeta {
  const source = row as unknown as Record<string, unknown>;
  const user = readText(row.responsibleUserName);
  const department = readText(row.responsibleDepartmentName);
  return {
    responsibility:
      user ??
      department ??
      // 旧契约（UI-03 冻结样本用）：真实字段优先，这两项只是向后兼容。
      readText(source.responsibility) ??
      readText(source.owner),
    status:
      readText(source.status) ?? readText(source.publishStatus),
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
