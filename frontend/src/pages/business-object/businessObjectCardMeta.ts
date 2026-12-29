/**
 * NAV-05 / UI-03 · UI-B03 · C01 · 业务对象卡片元数据（责任 / 状态）只读适配。
 *
 * ## 责任归属（B01 稳定契约 · 各自独立）
 *
 * 服务端 `BusinessObjectRead` 下发真实责任字段（来源 = 头表类
 * `ontology_class` 的维护元数据 `responsible_department` / `responsible_user`，
 * 显示名由服务端解析）：
 *
 * - `responsibleDepartmentName` —— 责任部门显示名（`organizations.name`）
 * - `responsibleUserName` —— 责任人显示名（`users.display_name`）
 *
 * **部门与责任人各自独立**：只维护部门 ⇒ 责任人必须为 null（显示「待维护」），
 * 不得把部门当人；反之亦然。
 *
 * 标识解析不到实体（组织 / 用户被删）时**显示名为空** ⇒ 展示层按
 * 「未建立关联 = 未填」处理（C01 不得把「有标识但无显示名」渲染成别的名字）。
 *
 * ⚠️ **不读 `objectOwner`**：那是 **ACL 归属**（创建者部门，
 * `ontology_class.object_owner`），不是责任部门/责任人。
 *
 * ## 发布状态（UI-B03 · 迁移 0234：权威发布指针；B01 映射）
 *
 * 后端下发 `publishStatus`：来源是**权威发布指针**
 * `business_object.published_release_id` → `semantic_release.status`
 * （由发布写路径写入，读侧**不**用「对象是否出现在 ACTIVE manifest 里」推导）。
 *
 * 取值（服务端映射，**不新造生命周期**）：
 * `ACTIVE → PUBLISHED` / `ARCHIVED → ARCHIVED` / `VALIDATED → PENDING` /
 * `DRAFT → DRAFT`；指针为空 ⇒ `null` = **未知**。
 *
 * - **不得**把 `enabled` 布尔、是否关联本体、责任是否完整解释成「已发布」；
 * - **空责任不得覆盖已发布**：责任与状态是两条独立取值，
 *   已发布但无责任 ⇒ 仍显示「已发布」，责任另示「待维护」；
 * - 未知状态值回退**原文**（不吞信息、不显示 undefined、不回落成「已发布」）；
 * - 旧合并字段（`responsibility` / `owner` / `status`）**不再读取**（字段契约收口）。
 */
import type { BusinessObject } from "../../types/businessObject";
import type { Translate } from "./businessObjectLabels";

export interface BusinessObjectCardMeta {
  /** 责任部门显示名；null ⇒ 展示层显示「待维护」。 */
  department: string | null;
  /** 责任人显示名；null ⇒ 展示层显示「待维护」（**绝不**用部门冒充）。 */
  user: string | null;
  /** 发布状态（PUBLISHED / ARCHIVED / DRAFT / PENDING / null=未知）。 */
  status: string | null;
  /** 发布版本号（展示用；无指针 ⇒ null）。 */
  releaseVersion: string | null;
}

/** 读取可空文本：非字符串 / 空串 / 纯空白 ⇒ null。 */
function readText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

/** 读取卡片责任 / 状态（只读 B01 契约字段；不读旧合并字段与 ACL 归属）。 */
export function readBusinessObjectCardMeta(
  row: BusinessObject,
): BusinessObjectCardMeta {
  return {
    department: readText(row.responsibleDepartmentName),
    user: readText(row.responsibleUserName),
    status: readText(row.publishStatus),
    releaseVersion: readText(row.publishedReleaseVersion),
  };
}

const BUSINESS_OBJECT_STATUS_KEYS: Readonly<Record<string, string>> = {
  PUBLISHED: "ui03.objectStatus.PUBLISHED",
  DRAFT: "ui03.objectStatus.DRAFT",
  PENDING: "ui03.objectStatus.PENDING",
  ARCHIVED: "ui03.objectStatus.ARCHIVED",
  DEPRECATED: "ui03.objectStatus.DEPRECATED",
};

/** 状态值本地化：已知状态走中文标签，未知值回退原文；null/空 ⇒ 待维护（未知）。 */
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
