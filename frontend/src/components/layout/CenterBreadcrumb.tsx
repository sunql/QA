/** 工作区面包屑：由路由匹配结果还原 中心 / 分组 / 叶子（契约 §7.1 第 8 条）。 */
import { Fragment } from "react";

import { useTranslation } from "../../i18n";
import type { BreadcrumbSegment } from "../../navigation/centerRouteMatcher";
import { translateNavLabel } from "../../navigation/navigationI18n";
import styles from "./centers.module.css";

interface CenterBreadcrumbProps {
  segments: readonly BreadcrumbSegment[];
  onCenterClick?: (segment: BreadcrumbSegment) => void;
}

export default function CenterBreadcrumb({
  segments,
  onCenterClick,
}: CenterBreadcrumbProps): JSX.Element {
  const { t } = useTranslation();
  return (
    <nav
      className={styles.breadcrumb}
      data-testid="center-breadcrumb"
      aria-label={t("appLayout.breadcrumb")}
    >
      {segments.map((segment, index) => {
        const label = translateNavLabel(t, segment.labelKey);
        const separator =
          index > 0 ? (
            <span className={styles.breadcrumbSeparator} aria-hidden="true">
              /
            </span>
          ) : null;
        if (segment.kind === "center" && onCenterClick) {
          return (
            <Fragment key={`${segment.kind}:${segment.code}`}>
              {separator}
              <button
                type="button"
                className={styles.breadcrumbLink}
                data-breadcrumb-kind={segment.kind}
                onClick={() => onCenterClick(segment)}
              >
                {label}
              </button>
            </Fragment>
          );
        }
        return (
          <Fragment key={`${segment.kind}:${segment.code}:${index}`}>
            {separator}
            <span
              className={
                segment.kind === "leaf"
                  ? styles.breadcrumbLeaf
                  : styles.breadcrumbText
              }
              data-breadcrumb-kind={segment.kind}
              aria-current={segment.kind === "leaf" ? "page" : undefined}
            >
              {label}
            </span>
          </Fragment>
        );
      })}
    </nav>
  );
}
