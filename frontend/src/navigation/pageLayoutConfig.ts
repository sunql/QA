/** 业务页面布局模板映射（设计规范 §10）。
 *
 * 纯数据映射：页面布局**不承担权限判断**，也不改变路由本身。未列出的
 * 路径一律回落 standard（标题/操作/筛选/表格/分页模板）。
 */
import { normalizePath } from "./routeMatcher";

export type PageLayoutMode =
  | "standard"
  | "dashboard"
  | "canvas"
  | "chat"
  | "form";

export const PAGE_LAYOUTS: Readonly<Record<string, PageLayoutMode>> = {
  "/chat": "chat",
  "/wiki-chat": "chat",
  "/procurement/copilot": "chat",
  "/ontology": "canvas",
  "/graph": "canvas",
  "/lineage": "canvas",
  "/admin/wiki-graph": "canvas",
  "/status": "dashboard",
  "/usage": "dashboard",
  "/ops-dashboard": "dashboard",
  "/models": "form",
  "/embeddings": "form",
  "/admin/system-config": "form",
};

/** 根据 pathname 选页面模板；未登记路径 → standard。 */
export function resolvePageLayout(pathname: string): PageLayoutMode {
  return PAGE_LAYOUTS[normalizePath(pathname)] ?? "standard";
}
