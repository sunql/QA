/** AppLayout 通过 Outlet context 暴露给壳内路由（如默认落地重定向）的导航态。 */
import type { NormalizedNavigation } from "./centerNavigationAdapter";

export type ShellContextMode = "loading" | "centers" | "legacy" | "error";

export interface NavigationOutletContext {
  mode: ShellContextMode;
  legacy: boolean;
  loading: boolean;
  navigation: NormalizedNavigation | null;
}
