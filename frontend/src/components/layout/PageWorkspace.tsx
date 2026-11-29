/** 工作区：TopBar 固定在顶部，Outlet 在独立滚动容器内。 */
import type { ReactNode } from "react";

import type { PageLayoutMode } from "../../navigation/pageLayoutConfig";
import styles from "./layout.module.css";

interface PageWorkspaceProps {
  mode: PageLayoutMode;
  header: ReactNode;
  children: ReactNode;
}

export default function PageWorkspace({
  mode,
  header,
  children,
}: PageWorkspaceProps) {
  return (
    <div className={styles.pageWorkspace} data-page-mode={mode}>
      {header}
      <div className={styles.pageScrollArea}>{children}</div>
    </div>
  );
}
