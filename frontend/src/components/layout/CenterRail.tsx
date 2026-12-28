/** 88px 一级中心轨：七中心图标 + 短名称（竖排），选中态圆角蓝底。 */
import { useTranslation } from "../../i18n";
import { translateNavLabel } from "../../navigation/navigationI18n";
import type { NavCenter } from "../../types/menuConfig";
import { renderIcon } from "../common/menuIcons";
import styles from "./centers.module.css";

interface CenterRailProps {
  centers: readonly NavCenter[];
  activeCenterCode: string | null;
  onCenterClick: (center: NavCenter, trigger: HTMLElement) => void;
}

export default function CenterRail({
  centers,
  activeCenterCode,
  onCenterClick,
}: CenterRailProps): JSX.Element {
  const { t } = useTranslation();
  return (
    <nav
      className={styles.rail}
      data-testid="center-rail"
      aria-label={t("appLayout.primaryNav")}
    >
      <div className={styles.railItems}>
        {centers.map((center) => {
          const isActive = center.code === activeCenterCode;
          const label = translateNavLabel(t, center.labelKey);
          const shortLabel = translateNavLabel(t, center.shortLabelKey);
          return (
            <button
              key={center.code}
              type="button"
              className={styles.railButton}
              data-rail-center={center.code}
              data-active={isActive}
              aria-label={label}
              aria-current={isActive ? "page" : undefined}
              title={label}
              onClick={(event) => onCenterClick(center, event.currentTarget)}
            >
              <span className={styles.railIcon} aria-hidden="true">
                {renderIcon(center.iconCode ?? undefined)}
              </span>
              <span className={styles.railLabel} aria-hidden="true">
                {shortLabel}
              </span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
