/** UI-03 · 共享卡片外观容器（仅在多个页面确实共享时提取）。
 *
 * 使用方：业务对象卡片网格、应用目录采购协同卡片、文档语义检索知识卡。
 * 只统一外观（白底 / 1px #DFE6EF 边框 / 8–10px 圆角），不改动任何业务语义。
 */
import type { HTMLAttributes, ReactNode } from "react";

import styles from "./CardSurface.module.css";

export interface CardSurfaceProps extends HTMLAttributes<HTMLDivElement> {
  /** 可选卡片标题区（图标 + 名称等）。 */
  header?: ReactNode;
  children?: ReactNode;
}

export default function CardSurface({
  header,
  children,
  className,
  ...rest
}: CardSurfaceProps): JSX.Element {
  const classes = className ? `${styles.surface} ${className}` : styles.surface;
  return (
    <div className={classes} data-card-surface="true" {...rest}>
      {header ? <div className={styles.header}>{header}</div> : null}
      {children}
    </div>
  );
}
