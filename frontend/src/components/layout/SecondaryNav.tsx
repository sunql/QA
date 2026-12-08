/** 二级导航面板（240px 面板 / 浮层 / Drawer 共用同一渲染树）。 */
import { Alert, Button, Spin } from "antd";

import { useTranslation } from "../../i18n";
import type { MenuSection } from "../../types/menuConfig";
import type { NavigationVariant } from "../../navigation/navigation.types";
import BrandLogo from "./BrandLogo";
import NavGroup from "./NavGroup";
import styles from "./layout.module.css";

export interface SecondaryNavProps {
  variant: NavigationVariant;
  sections: MenuSection[];
  loading: boolean;
  error: string | null;
  activeItemCode: string | null;
  expandedCodes: readonly string[];
  favoriteCodes?: readonly string[];
  onToggleFavorite?: (code: string) => void;
  onToggleSection: (sectionCode: string) => void;
  onNavigate: (path: string) => void;
  onRetry: () => void;
}

export default function SecondaryNav({
  variant,
  sections,
  loading,
  error,
  activeItemCode,
  expandedCodes,
  favoriteCodes,
  onToggleFavorite,
  onToggleSection,
  onNavigate,
  onRetry,
}: SecondaryNavProps) {
  const { t } = useTranslation();
  const isEmpty = !loading && error === null && sections.length === 0;

  return (
    <nav
      className={styles.secondaryNav}
      data-variant={variant}
      aria-label={t("appLayout.secondaryNav")}
    >
      <div className={styles.secondaryNavHeader}>
        <BrandLogo variant="expanded" />
      </div>

      {loading ? (
        <div className={styles.navStatus} role="status">
          <Spin size="small" />
        </div>
      ) : error !== null ? (
        <Alert
          type="error"
          showIcon
          message={t("appLayout.menuLoadFailed")}
          description={error}
          action={
            <Button size="small" onClick={onRetry}>
              {t("common.retry")}
            </Button>
          }
          className={styles.navStatus}
        />
      ) : isEmpty ? (
        <div className={styles.navEmpty}>{t("appLayout.menuEmpty")}</div>
      ) : (
        <div className={styles.navScrollArea}>
          {sections.map((section) => (
            <NavGroup
              key={section.code}
              section={section}
              expanded={expandedCodes.includes(section.code)}
              activeItemCode={activeItemCode}
              favoriteCodes={favoriteCodes}
              onToggleFavorite={onToggleFavorite}
              onToggle={onToggleSection}
              onNavigate={onNavigate}
            />
          ))}
        </div>
      )}
    </nav>
  );
}
