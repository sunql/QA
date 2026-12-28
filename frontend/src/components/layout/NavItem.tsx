/** 二级菜单叶子项。激活态用 aria-current="page"（而不是只靠颜色）。
 *
 * 收藏 ☆（批 6 T9）：`onToggleFavorite` 为可选 props —— 不传则不渲染收藏按钮，
 * 既有调用方零改动。两个按钮是同一 `<li>` 内的**兄弟节点**（不是嵌套），
 * Tab 依次到达「菜单项 → 收藏」，键盘可达。
 */
import { useTranslation } from "../../i18n";
import { translateNavLabel } from "../../navigation/navigationI18n";
import { renderIcon } from "../common/menuIcons";
import styles from "./layout.module.css";

/** 叶子项最小投影：旧 MenuItem 与七中心 NavPage 均结构兼容。 */
export interface NavItemData {
  code: string;
  labelKey: string;
  iconCode?: string | null;
  path: string | null;
}

interface NavItemProps {
  item: NavItemData;
  isActive: boolean;
  onNavigate: (path: string) => void;
  isFavorite?: boolean;
  onToggleFavorite?: (code: string) => void;
}

export default function NavItem({
  item,
  isActive,
  onNavigate,
  isFavorite = false,
  onToggleFavorite,
}: NavItemProps) {
  const { t } = useTranslation();
  const handleClick = (): void => {
    if (item.path) onNavigate(item.path);
  };

  const itemLabel = translateNavLabel(t, item.labelKey);
  const favoriteLabel = isFavorite
    ? t("home.favorites.removeFavorite", { name: itemLabel })
    : t("home.favorites.addFavorite");

  return (
    <li
      className={`${styles.navItemRow} ${
        onToggleFavorite ? styles.navItemRowWithFavorite : ""
      }`}
    >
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
        <span className={styles.navItemLabel} title={itemLabel}>
          {itemLabel}
        </span>
      </button>
      {onToggleFavorite ? (
        <button
          type="button"
          className={`${styles.navItemFavorite} ${
            isFavorite ? styles.navItemFavoriteActive : ""
          }`}
          aria-label={favoriteLabel}
          aria-pressed={isFavorite}
          data-nav-favorite={item.code}
          onClick={(event) => {
            event.stopPropagation();
            onToggleFavorite(item.code);
          }}
        >
          {isFavorite ? "★" : "☆"}
        </button>
      ) : null}
    </li>
  );
}
