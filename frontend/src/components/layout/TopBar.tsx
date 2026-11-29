/** 64px 顶栏：左侧导航开关 + 面包屑，右侧站内消息与（窄屏时）用户工具。 */
import {
  MenuFoldOutlined,
  MenuOutlined,
  MenuUnfoldOutlined,
} from "@ant-design/icons";
import { Button, Switch, theme } from "antd";

import { useTranslation } from "../../i18n";
import type { MenuItem, MenuSection } from "../../types/menuConfig";
import { useThemeStore } from "../../stores/themeStore";
import LanguageSwitch from "../common/LanguageSwitch";
import MessageBell from "../MessageBell";
import styles from "./layout.module.css";

const { useToken } = theme;

export interface SidebarToggle {
  show: boolean;
  opened: boolean;
  mode: "drawer" | "collapse";
  onClick: () => void;
}

interface TopBarProps {
  section: MenuSection | null;
  item: MenuItem | null;
  showUserUtilities: boolean;
  sidebarToggle: SidebarToggle;
}

export default function TopBar({
  section,
  item,
  showUserUtilities,
  sidebarToggle,
}: TopBarProps) {
  const { t } = useTranslation();
  const { token } = useToken();
  const isDark = useThemeStore((state) => state.isDark);
  const toggleTheme = useThemeStore((state) => state.toggleTheme);

  const toggleLabel =
    sidebarToggle.mode === "drawer"
      ? t("appLayout.openMenu")
      : sidebarToggle.opened
        ? t("appLayout.collapseSidebar")
        : t("appLayout.expandSidebar");

  const ToggleIcon =
    sidebarToggle.mode === "drawer"
      ? MenuOutlined
      : sidebarToggle.opened
        ? MenuFoldOutlined
        : MenuUnfoldOutlined;

  return (
    <header
      className={styles.topBar}
      style={{ background: token.colorBgContainer }}
    >
      <div className={styles.topBarLeft}>
        {sidebarToggle.show && (
          <Button
            type="text"
            className={styles.menuButton}
            aria-label={toggleLabel}
            icon={<ToggleIcon />}
            onClick={sidebarToggle.onClick}
          />
        )}
        <nav className={styles.breadcrumb} aria-label={t("appLayout.breadcrumb")}>
          {section && (
            <span className={styles.breadcrumbSection}>
              {t(section.labelKey)}
            </span>
          )}
          {section && item && (
            <span className={styles.breadcrumbSeparator} aria-hidden="true">
              /
            </span>
          )}
          {item && (
            <span className={styles.breadcrumbItem}>{t(item.labelKey)}</span>
          )}
        </nav>
      </div>

      <div className={styles.topBarRight}>
        {showUserUtilities && (
          <Switch
            checked={isDark}
            onChange={() => toggleTheme()}
            aria-label={t("appLayout.themeToggle")}
            checkedChildren={t("appLayout.themeDark")}
            unCheckedChildren={t("appLayout.themeLight")}
          />
        )}
        {showUserUtilities && <LanguageSwitch />}
        <MessageBell />
      </div>
    </header>
  );
}
