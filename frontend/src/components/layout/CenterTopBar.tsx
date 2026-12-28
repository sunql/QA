/** 七中心全宽顶栏（72px）：品牌（授权首页）+ 导航开关 + 全局操作/用户区。 */
import {
  HomeOutlined,
  MenuFoldOutlined,
  MenuOutlined,
  MenuUnfoldOutlined,
} from "@ant-design/icons";
import { Button, Switch, theme } from "antd";

import { useTranslation } from "../../i18n";
import { useThemeStore } from "../../stores/themeStore";
import LanguageSwitch from "../common/LanguageSwitch";
import UserMenu from "../common/UserMenu";
import MessageBell from "../MessageBell";
import BrandLogo from "./BrandLogo";
import type { SidebarToggle } from "./TopBar";
import type { NavPage } from "../../types/menuConfig";
import styles from "./centers.module.css";

const { useToken } = theme;

interface CenterTopBarProps {
  brandTarget: string | null;
  onBrandClick: (path: string) => void;
  sidebarToggle: SidebarToggle;
  showHomeShortcut: boolean;
  onHomeShortcut: () => void;
  utilities?: readonly NavPage[];
}

export default function CenterTopBar({
  brandTarget,
  onBrandClick,
  sidebarToggle,
  showHomeShortcut,
  onHomeShortcut,
  utilities,
}: CenterTopBarProps): JSX.Element {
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
      data-testid="center-topbar"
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
        {brandTarget !== null ? (
          <button
            type="button"
            className={styles.brandButton}
            data-testid="brand-home"
            aria-label={t("appLayout.brandHome")}
            onClick={() => onBrandClick(brandTarget)}
          >
            <BrandLogo variant="expanded" />
          </button>
        ) : (
          <span className={styles.brandStatic} data-testid="brand-home-disabled">
            <BrandLogo variant="expanded" />
          </span>
        )}
      </div>

      <div className={styles.topBarRight}>
        <Switch
          checked={isDark}
          onChange={() => toggleTheme()}
          aria-label={t("appLayout.themeToggle")}
          checkedChildren={t("appLayout.themeDark")}
          unCheckedChildren={t("appLayout.themeLight")}
        />
        <LanguageSwitch />
        <MessageBell />
        {showHomeShortcut && (
          <Button
            type="text"
            className={styles.homeShortcut}
            aria-label={t("appLayout.homeShortcut")}
            data-testid="topbar-home-shortcut"
            icon={<HomeOutlined style={{ fontSize: 18 }} />}
            onClick={onHomeShortcut}
          />
        )}
        <UserMenu utilities={utilities} />
      </div>
    </header>
  );
}
