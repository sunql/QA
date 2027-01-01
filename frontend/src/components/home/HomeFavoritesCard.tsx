/** 常用功能卡：展示生效收藏码对应的菜单项，⭐ 点击即取消收藏。
 *
 * 空收藏是合法状态（后端读路径可能回落默认组；若用户显式清空则返回 []），
 * 显示引导文案而不是错误。新增收藏由侧栏交互负责（T9）。
 *
 * ⚠️ **菜单项文字可点击导航**（批 6 用户反馈修复）：此前只渲染成 `<span>`，
 * 「常用功能」看起来是几个字却点不动 ⇒ 白色��户反馈「无法导航」。
 * 现在文字用 `useNavigate` 跳该菜单项的 `path`（与侧栏同一套跳转）。
 */
import { useState } from "react";
import { StarFilled } from "@ant-design/icons";
import { Card } from "antd";
import { useNavigate } from "react-router-dom";

import { useTranslation } from "../../i18n";
import styles from "../../pages/HomeDashboardPage.module.css";
import type { MenuItem } from "../../types/menuConfig";

/** UI-V13：常用功能默认展示 6～8 项（取上限 8），其余可展开。 */
export const FAVORITE_DEFAULT_VISIBLE = 8;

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
  const nav = useNavigate();
  const [expanded, setExpanded] = useState(false);

  const itemFor = (code: string): MenuItem | undefined =>
    menuItems.find((candidate) => candidate.code === code);

  const labelFor = (code: string): string => {
    const item = itemFor(code);
    return item ? t(item.labelKey) : code;
  };

  const canExpand = codes.length > FAVORITE_DEFAULT_VISIBLE;
  const visibleCodes =
    expanded || !canExpand ? codes : codes.slice(0, FAVORITE_DEFAULT_VISIBLE);

  return (
    <div data-testid="home-favorites-card">
      <Card size="small" title={t("home.sections.favorites")}>
        {codes.length === 0 ? (
          <p className={styles.emptyText}>{t("home.favorites.empty")}</p>
        ) : (
          <>
            <ul className={styles.favoriteList}>
              {visibleCodes.map((code) => {
                const label = labelFor(code);
                const item = itemFor(code);
                const targetPath = item?.path ?? null;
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
                    {targetPath ? (
                      <button
                        type="button"
                        className={styles.favoriteLink}
                        data-testid={`home-favorite-link-${code}`}
                        onClick={() => nav(targetPath)}
                      >
                        {label}
                      </button>
                    ) : (
                      // 菜单项不可见（无 path）⇒ 退化为纯文本，不给假链接
                      <span className={styles.favoriteText}>{label}</span>
                    )}
                  </li>
                );
              })}
            </ul>
            {canExpand ? (
              <button
                type="button"
                className={styles.favoriteToggle}
                data-testid="home-favorites-toggle"
                aria-expanded={expanded}
                onClick={() => setExpanded((value) => !value)}
              >
                {expanded
                  ? t("chartExport.showTopN", {
                      limit: String(FAVORITE_DEFAULT_VISIBLE),
                    })
                  : t("chartExport.showAll", { total: String(codes.length) })}
              </button>
            ) : null}
          </>
        )}
      </Card>
    </div>
  );
}
