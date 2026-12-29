/** 全局外壳：16px 留白 + 间距，100dvh，禁止整页滚动（滚动交给 PageWorkspace）。 */
import type { CSSProperties, ReactNode } from "react";

import type { ResponsiveMode } from "../../hooks/useResponsiveLayout";
import styles from "./layout.module.css";

interface AppShellProps {
  mode: ResponsiveMode;
  children: ReactNode;
  /** 外壳根节点的 inline style（样板作用域的 CSS 变量覆写挂在这里 ⇒ 向页面级联）。 */
  style?: CSSProperties;
}

export default function AppShell({ mode, children, style }: AppShellProps) {
  return (
    <div className={styles.appShell} data-mode={mode} style={style}>
      {children}
    </div>
  );
}
