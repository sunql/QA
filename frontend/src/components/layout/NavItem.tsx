/** 二级菜单叶子项。激活态用 aria-current="page"（而不是只靠颜色）。 */
import { useTranslation } from "../../i18n";
import type { MenuItem } from "../../types/menuConfig";
import { renderIcon } from "../common/menuIcons";
import styles from "./layout.module.css";

interface NavItemProps {
  item: MenuItem;
  isActive: boolean;
  onNavigate: (path: string) => void;
}

export default function NavItem({ item, isActive, onNavigate }: NavItemProps) {
  const { t } = useTranslation();
  const handleClick = (): void => {
    if (item.path) onNavigate(item.path);
  };

  return (
    <li className={styles.navItemRow}>
      <button
        type="button"
        className={`${styles.navItem} ${isActive ? styles.navItemActive : ""}`}
        aria-current={isActive ? "page" : undefined}
        data-nav-item={item.code}
        onClick={handleClick}
      >
        {item.iconCode && (
          <span className={styles.navItemIcon} aria-hidden="true">
            {renderIcon(item.iconCode)}
          </span>
        )}
        <span className={styles.navItemLabel}>{t(item.labelKey)}</span>
      </button>
    </li>
  );
}
