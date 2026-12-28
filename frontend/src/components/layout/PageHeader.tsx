/** 统一页面标题容器（UI-01 基础样式基准）。
 *
 * 插槽约定（02～05 共用）：
 * - `title`：唯一可见主标题（渲染为 h1），由页面从 i18n 传入；
 * - `actions`：标题行右侧主操作（新建/刷新/导出等），窄屏自动换行；
 * - `help`：页面说明/帮助入口（长篇说明收起由 UI-02 负责）；
 * - `toolbar`：搜索/筛选/视图切换工具栏（表格页由 UI-05 对接）。
 *
 * 约束：
 * - 全站面包屑只由外壳（CenterBreadcrumb）输出一次，本组件不输出面包屑；
 * - 外壳已提供 24px 内容边距，页面根节点不得再叠加自身 padding；
 * - 所有尺寸/颜色走主题 CSS 变量，不覆盖全局 Ant Design 选择器。
 */
import type { ReactNode } from "react";

import styles from "./pageHeader.module.css";

export interface PageHeaderProps {
  /** 页面唯一可见主标题。 */
  title: ReactNode;
  /** 标题行右侧主操作区。 */
  actions?: ReactNode;
  /** 页面说明 / 帮助入口。 */
  help?: ReactNode;
  /** 搜索、筛选、视图切换等工具栏。 */
  toolbar?: ReactNode;
  /** 附加类名（不用于覆盖内容边距）。 */
  className?: string;
}

export default function PageHeader({
  title,
  actions,
  help,
  toolbar,
  className,
}: PageHeaderProps): JSX.Element {
  const classes = className ? `${styles.pageHeader} ${className}` : styles.pageHeader;
  return (
    <header className={classes} data-testid="page-header">
      <div className={styles.headingRow}>
        <h1 className={styles.title} data-slot="title">
          {title}
        </h1>
        {actions ? (
          <div className={styles.actions} data-slot="actions">
            {actions}
          </div>
        ) : null}
      </div>
      {help ? (
        <div className={styles.help} data-slot="help">
          {help}
        </div>
      ) : null}
      {toolbar ? (
        <div className={styles.toolbar} data-slot="toolbar">
          {toolbar}
        </div>
      ) : null}
    </header>
  );
}
