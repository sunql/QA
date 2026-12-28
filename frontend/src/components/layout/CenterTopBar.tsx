/** 七中心全宽顶栏（72px）：品牌（授权首页）+ 导航开关 + 全局操作/用户区。
 *
 * NAV-R04：窄屏（<768px，移动 Drawer 形态）下顶栏左右两组控件会互相重叠，
 * 右侧 `flex-shrink: 0` 的主题开关会盖住左侧菜单按钮的真实点击区。
 * 窄屏收口策略（见 docs/nav/evidence/NAV-R04.md）：
 * - 菜单按钮保留固定 44×44 点击区（`flex-shrink: 0`），永不被压缩/覆盖；
 * - 品牌缩为图标态（BrandLogo rail variant）；
 * - 低频工具（语言）收进「更多」下拉菜单，仍可操作；
 * - 主题开关、站内消息、个人操作留在顶栏右侧，窄屏仍可直接操作。
 */
import { useEffect, useMemo, useState } from "react";
import {
  CheckOutlined,
  HomeOutlined,
  MenuFoldOutlined,
  MenuOutlined,
  MenuUnfoldOutlined,
  MoreOutlined,
} from "@ant-design/icons";
import { Button, Dropdown, Switch, theme, type MenuProps } from "antd";

import { i18n, useTranslation } from "../../i18n";
import { VIEWPORT_QUERIES } from "../../hooks/useResponsiveLayout";
import { useThemeStore } from "../../stores/themeStore";
import LanguageSwitch from "../common/LanguageSwitch";
import UserMenu from "../common/UserMenu";
import MessageBell from "../MessageBell";
import BrandLogo from "./BrandLogo";
import type { SidebarToggle } from "./TopBar";
import styles from "./centers.module.css";

const { useToken } = theme;

/** 窄屏判定与外壳 Drawer 形态共用同一断点（<768px）。 */
const COMPACT_QUERY = VIEWPORT_QUERIES.mobile;

/**
 * 窄屏「更多」菜单里的语言项（与 components/common/LanguageSwitch.tsx 同一
 * i18n 实例）。这里不用 LanguageSwitch 组件：antd Select 嵌在 antd Dropdown
 * 菜单项内时，选项列表（rc-virtual-list）实测高度为 0、选项不可见，
 * 触摸场景下无法完成切换，故改用无二级弹层的菜单项直调 i18n.changeLanguage。
 */
const COMPACT_LANGUAGES = [
  { value: "zh-CN", label: "中文" },
  { value: "en-US", label: "EN" },
] as const;

interface CenterTopBarProps {
  brandTarget: string | null;
  onBrandClick: (path: string) => void;
  sidebarToggle: SidebarToggle;
  showHomeShortcut: boolean;
  onHomeShortcut: () => void;
}

/** 订阅窄屏断点（与 useResponsiveLayout 同源），媒体信息缺失时按宽屏处理。 */
function useCompactTopBar(): boolean {
  const [isCompact, setIsCompact] = useState<boolean>(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return window.matchMedia(COMPACT_QUERY).matches;
  });

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return undefined;
    }
    const media = window.matchMedia(COMPACT_QUERY);
    const update = (): void => setIsCompact(media.matches);
    update();
    if (typeof media.addEventListener === "function") {
      media.addEventListener("change", update);
      return () => media.removeEventListener("change", update);
    }
    media.addListener(update);
    return () => media.removeListener(update);
  }, []);

  return isCompact;
}

export default function CenterTopBar({
  brandTarget,
  onBrandClick,
  sidebarToggle,
  showHomeShortcut,
  onHomeShortcut,
}: CenterTopBarProps): JSX.Element {
  const { t } = useTranslation();
  const { token } = useToken();
  const isDark = useThemeStore((state) => state.isDark);
  const toggleTheme = useThemeStore((state) => state.toggleTheme);
  const isCompact = useCompactTopBar();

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

  const overflowItems = useMemo<MenuProps["items"]>(() => {
    const current = i18n.language;
    const items: MenuProps["items"] = [
      {
        key: "language",
        type: "group",
        label: t("appLayout.languageSwitch"),
        children: COMPACT_LANGUAGES.map((language) => ({
          key: `lang-${language.value}`,
          label: language.label,
          icon:
            current === language.value ? (
              <CheckOutlined />
            ) : (
              <span className={styles.overflowIconSpacer} />
            ),
          onClick: () => {
            void i18n.changeLanguage(language.value);
          },
        })),
      },
    ];
    if (showHomeShortcut) {
      items.push({ type: "divider" });
      items.push({
        key: "home",
        icon: <HomeOutlined />,
        label: t("appLayout.homeShortcut"),
        onClick: onHomeShortcut,
      });
    }
    return items;
  }, [onHomeShortcut, showHomeShortcut, t, i18n.language]);

  return (
    <header
      className={
        isCompact
          ? `${styles.topBar} ${styles.topBarCompact}`
          : styles.topBar
      }
      data-testid="center-topbar"
      data-compact={isCompact ? "true" : "false"}
      style={{ background: token.colorBgContainer }}
    >
      <div className={styles.topBarLeft}>
        {sidebarToggle.show && (
          <Button
            type="text"
            className={
              isCompact
                ? `${styles.menuButton} ${styles.menuButtonCompact}`
                : styles.menuButton
            }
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
            <BrandLogo variant={isCompact ? "rail" : "expanded"} />
          </button>
        ) : (
          <span className={styles.brandStatic} data-testid="brand-home-disabled">
            <BrandLogo variant={isCompact ? "rail" : "expanded"} />
          </span>
        )}
      </div>

      <div className={styles.topBarRight}>
        {isCompact ? (
          <>
            <Switch
              size="small"
              checked={isDark}
              onChange={() => toggleTheme()}
              aria-label={t("appLayout.themeToggle")}
            />
            <MessageBell />
            <UserMenu compact />
            <Dropdown
              menu={{ items: overflowItems }}
              trigger={["click"]}
              placement="bottomRight"
            >
              <Button
                type="text"
                className={styles.overflowTrigger}
                data-testid="topbar-overflow-trigger"
                aria-label={t("common.more")}
                icon={<MoreOutlined style={{ fontSize: 18 }} />}
              />
            </Dropdown>
          </>
        ) : (
          <>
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
            <UserMenu />
          </>
        )}
      </div>
    </header>
  );
}
