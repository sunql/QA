/** 常用功能卡：展示生效收藏码对应的菜单项，⭐ 点击即取消收藏。
 *
 * 空收藏是合法状态（后端读路径可能回落默认组；若用户显式清空则返回 []），
 * 显示引导文案而不是错误。新增收藏由侧栏交互负责（T9）。
 */
import { StarFilled } from "@ant-design/icons";
import { Card } from "antd";

import { useTranslation } from "../../i18n";
import styles from "../../pages/HomeDashboardPage.module.css";
import type { MenuItem } from "../../types/menuConfig";

interface HomeFavoritesCardProps {
  codes: string[];
  menuItems: MenuItem[];
  onToggle: (code: string) => void;
}

export default function HomeFavoritesCard({
  codes,
  menuItems,
  onToggle,
}: HomeFavoritesCardProps): JSX.Element {
  const { t } = useTranslation();

  const labelFor = (code: string): string => {
    const item = menuItems.find((candidate) => candidate.code === code);
    return item ? t(item.labelKey) : code;
  };

  return (
    <div data-testid="home-favorites-card">
      <Card size="small" title={t("home.sections.favorites")}>
        {codes.length === 0 ? (
          <p className={styles.emptyText}>{t("home.favorites.empty")}</p>
        ) : (
          <ul className={styles.favoriteList}>
            {codes.map((code) => {
              const label = labelFor(code);
              return (
                <li key={code} className={styles.favoriteItem}>
                  <button
                    type="button"
                    className={styles.starButton}
                    aria-label={t("home.favorites.removeFavorite", {
                      name: label,
                    })}
                    aria-pressed
                    onClick={() => onToggle(code)}
                  >
                    <StarFilled aria-hidden />
                  </button>
                  <span>{label}</span>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}
