/** 侧边栏底部固定用户区。
 *
 * 展开态：主题开关 + 语言切换 + 用户菜单；
 * 图标轨态：只留头像（主题/语言在 TopBar，保证任何模式都可达）。
 */
import { Switch } from "antd";

import { useTranslation } from "../../i18n";
import { useThemeStore } from "../../stores/themeStore";
import LanguageSwitch from "../common/LanguageSwitch";
import UserMenu from "../common/UserMenu";
import styles from "./layout.module.css";

interface UserDockProps {
  collapsed: boolean;
}

export default function UserDock({ collapsed }: UserDockProps) {
  const { t } = useTranslation();
  const isDark = useThemeStore((state) => state.isDark);
  const toggleTheme = useThemeStore((state) => state.toggleTheme);

  return (
    <div
      className={`${styles.userDock} ${
        collapsed ? styles.userDockCompact : ""
      }`}
      data-collapsed={collapsed}
    >
      {!collapsed && (
        <>
          <Switch
            checked={isDark}
            onChange={() => toggleTheme()}
            aria-label={t("appLayout.themeToggle")}
            checkedChildren={t("appLayout.themeDark")}
            unCheckedChildren={t("appLayout.themeLight")}
          />
          <div className={styles.userDockLanguage}>
            <LanguageSwitch />
          </div>
        </>
      )}
      <UserMenu compact={collapsed} />
    </div>
  );
}
