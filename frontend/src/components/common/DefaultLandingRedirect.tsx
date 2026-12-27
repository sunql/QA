/** 根路径 `/` 的落地重定向（契约 §5.3 D1/D2/D3/D9）。
 *
 * - 旧壳（开关关闭/404）：保持既有 `/home` 落地，行为不变；
 * - 新壳：item.home → `/home`；否则 item.chat；否则首个有效 global 叶；
 *   否则采购 workspace 优先级；否则首个 utility；空授权回落 `/home`
 *   由外壳呈现空态。
 *
 * loading 阶段先按既有 `/home` 跳转并带 `fromRoot` 标记，新导航到达后
 * 由 CentersShell 校验首页权限并纠正到默认落地（避免误入无权限首页）。
 */
import { Navigate, useOutletContext } from "react-router-dom";

import { resolveDefaultLandingPath } from "../../navigation/centerNavigationAdapter";
import type { NavigationOutletContext } from "../../navigation/navigationContext";

export default function DefaultLandingRedirect(): JSX.Element {
  const context = useOutletContext<NavigationOutletContext>();
  if (context.mode === "loading" || context.loading) {
    return <Navigate to="/home" replace state={{ fromRoot: true }} />;
  }
  if (context.legacy) {
    return <Navigate to="/home" replace />;
  }
  const target = context.navigation
    ? resolveDefaultLandingPath(context.navigation) ?? "/home"
    : "/home";
  return <Navigate to={target} replace />;
}
