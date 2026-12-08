/** 64px 顶栏：左侧导航开关 + 面包屑，右侧站内消息与（窄屏时）用户工具。 */
import {
  HomeOutlined,
  MenuFoldOutlined,
  MenuOutlined,
  MenuUnfoldOutlined,
} from "@ant-design/icons";
import { Button, Switch, theme } from "antd";
import { useNavigate } from "react-router-dom";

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
  const nav = useNavigate();
  const isDark = useThemeStore((state) => state.isDark);
  const toggleTheme = useThemeStore((state) => state.toggleTheme);

  // 一级类（section）自身无 path ⇒ 跳该类**首个可见子项**（= 该类的默认入口）。
  // 面包屑一级可点 = 从任意深层页面一键回到该类首页。
  const sectionTargetPath: string | null =
    section?.path ??
    section?.children.find((child) => Boolean(child.path))?.path ??
    null;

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
            sectionTargetPath ? (
              <button
                type="button"
                className={styles.breadcrumbLink}
                data-testid="breadcrumb-section-link"
                onClick={() => nav(sectionTargetPath)}
              >
                {t(section.labelKey)}
              </button>
            ) : (
              <span className={styles.breadcrumbSection}>
                {t(section.labelKey)}
              </span>
            )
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
        {/* 首页快捷入口（批 6 用户需求）：铃铛旁一键回工作台 */}
        <Button
          type="text"
          className={styles.homeShortcut}
          aria-label={t("appLayout.homeShortcut")}
          data-testid="topbar-home-shortcut"
          icon={<HomeOutlined style={{ fontSize: 18 }} />}
          onClick={() => nav("/home")}
        />
      </div>
    </header>
  );
}
