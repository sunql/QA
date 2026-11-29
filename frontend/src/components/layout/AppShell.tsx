/** 全局外壳：16px 留白 + 间距，100dvh，禁止整页滚动（滚动交给 PageWorkspace）。 */
import type { ReactNode } from "react";

import type { ResponsiveMode } from "../../hooks/useResponsiveLayout";
import styles from "./layout.module.css";

interface AppShellProps {
  mode: ResponsiveMode;
  children: ReactNode;
}

export default function AppShell({ mode, children }: AppShellProps) {
  return (
    <div className={styles.appShell} data-mode={mode}>
      {children}
    </div>
  );
}
