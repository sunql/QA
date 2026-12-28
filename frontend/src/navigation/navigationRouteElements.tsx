/** NAV-09 · App 路由与 C 线页面之间的接线组件。
 *
 * - `/applications`：centers 模式把 Outlet 导航树转成有效叶传给应用目录；
 *   legacy 模式不传 leaves，由目录页回退旧 `/menu-config`（与旧壳一致）。
 * - `/procurement/*`：无 path 的 layout route 包裹原七条字面量路由，唯一 Outlet
 *   由 `ProcurementWorkspaceLayout` 提供；`/procurement` 根路由按同一有效叶重定向。
 * - 导航加载中（mode=loading）不提前回退旧接口，避免 centers 模式闪发旧请求。
 *
 * ⚠️ 运维前置：`ENABLE_NAV_CENTERS=true` 前必须先完成 NAV-07 存量迁移。
 * 若未迁移就开开关，新接口仍返回 200，但旧根会被判为 `OUTSIDE_CENTER` 排除，
 * 结果 `centers: []` ⇒ 前端显示「暂无授权菜单」空态，**不会**回退旧壳。
 */
import { useOutletContext } from "react-router-dom";

import ApplicationDirectoryPage from "../components/applications/ApplicationDirectoryPage";
import ProcurementWorkspaceLayout, {
  ProcurementWorkspaceRedirect,
} from "../components/applications/ProcurementWorkspace";
import type { NavigationOutletContext } from "./navigationContext";
import { applicationLeavesForShell } from "./navigationLeaves";

function readShellContext(): NavigationOutletContext {
  return useOutletContext<NavigationOutletContext>();
}

function isShellLoading(context: NavigationOutletContext | undefined): boolean {
  return !context || context.mode === "loading" || context.loading;
}

/** `/applications` 路由元素。 */
export function ApplicationsRouteElement(): JSX.Element | null {
  const context = readShellContext();
  if (isShellLoading(context)) return null;
  const leaves = applicationLeavesForShell(context);
  if (leaves === undefined) {
    return <ApplicationDirectoryPage />;
  }
  return (
    <ApplicationDirectoryPage leaves={leaves} leavesSource="navigation" />
  );
}

/** `/procurement/*` 无 path layout route 元素（唯一 Outlet 由工作区布局持有）。 */
export function ProcurementRouteLayout(): JSX.Element | null {
  const context = readShellContext();
  if (isShellLoading(context)) return null;
  const leaves = applicationLeavesForShell(context);
  if (leaves === undefined) {
    return <ProcurementWorkspaceLayout />;
  }
  return (
    <ProcurementWorkspaceLayout leaves={leaves} leavesSource="navigation" />
  );
}

/** `/procurement` 根入口重定向元素（与 layout 同级，直接读取 AppLayout Outlet 上下文）。 */
export function ProcurementRootRouteElement(): JSX.Element | null {
  const context = readShellContext();
  if (isShellLoading(context)) return null;
  const leaves = applicationLeavesForShell(context);
  if (leaves === undefined) {
    return <ProcurementWorkspaceRedirect />;
  }
  return <ProcurementWorkspaceRedirect leaves={leaves} />;
}
