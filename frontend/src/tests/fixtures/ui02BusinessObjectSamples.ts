/**
 * UI-02 / UI-03 共享 · 业务对象隔离样本（测试级夹具，非产品数据）。
 *
 * 两组样本刻意隔离：
 * - `PUBLISHED_OBJECT_SAMPLE`：有数据（已绑主类、有主域/附域/图标签/描述）；
 * - `PENDING_MAINTENANCE_OBJECT_SAMPLE`：待维护（未绑主类、无责任人/状态、
 *   无描述）⇒ 卡片显示「待完善 / 待维护」，不得伪装成已发布。
 *
 * 只用于单测 / 页面测试，不导入任何产品代码，不进覆盖率分母。
 */
import type { BusinessObject } from "../../types/businessObject";

/** 有数据样本：已绑定头表类，带描述与附加数据域。 */
export const PUBLISHED_OBJECT_SAMPLE: BusinessObject = {
  code: "PURCHASE_ORDER",
  name: "采购订单",
  graphLabel: "PurchaseOrder",
  headerClassId: 11,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: ["FINANCE"],
  description: "采购订单主数据",
  createdTime: "2026-12-01T00:00:00Z",
  updatedTime: "2026-12-01T00:00:00Z",
};

/** 待维护样本：未绑头表类，无责任人与发布状态 ⇒ 界面显示「待维护」。 */
export const PENDING_MAINTENANCE_OBJECT_SAMPLE: BusinessObject = {
  code: "SUPPLIER_PENDING",
  name: "待维护对象",
  graphLabel: null,
  headerClassId: null,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: [],
  description: null,
  createdTime: "2026-12-01T00:00:00Z",
  updatedTime: "2026-12-01T00:00:00Z",
};
