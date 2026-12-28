/** 七中心全宽顶栏（72px）：品牌（授权首页）+ 导航开关 + 全局操作/用户区。
 *
 * NAV-R04：窄屏（<768px，移动 Drawer 形态）下顶栏左右两组控件会互相重叠，
 * 右侧 `flex-shrink: 0` 的主题开关会盖住左侧菜单按钮的真实点击区。
 * UI-04 宽屏精简：顶栏右侧只保留站内消息与个人入口；主题/语言收进个人菜单，
 * 品牌可回授权首页时不再并排冗余「首页快捷」（仅品牌不可回首页时保留），
 * 无真实全局搜索时不放搜索图标。
 * 窄屏收口策略（见 docs/nav/evidence/NAV-R04.md）：
 * - 菜单按钮保留固定 44×44 点击区（`flex-shrink: 0`），永不被压缩/覆盖；
 * - 品牌缩为图标态（BrandLogo rail variant）；
 * - 低频工具（语言）收进「更多」下拉菜单，仍可操作；
 * - 主题开关、站内消息、个人操作留在顶栏右侧，窄屏仍可直接操作。
 */
import { useEffect, useState } from "react";
import {
  HomeOutlined,
  MenuFoldOutlined,
  MenuOutlined,
  MenuUnfoldOutlined,
  MoreOutlined,
} from "@ant-design/icons";
import { App, Button, Dropdown, Switch, theme, type MenuProps } from "antd";

import { i18n, useTranslation } from "../../i18n";
import { VIEWPORT_QUERIES } from "../../hooks/useResponsiveLayout";
import { useThemeStore } from "../../stores/themeStore";
import { buildLanguageMenuItems } from "../common/languageMenu";
import UserMenu from "../common/UserMenu";
import MessageBell from "../MessageBell";
import BrandLogo from "./BrandLogo";
import type { SidebarToggle } from "./TopBar";
import type { NavPage } from "../../types/menuConfig";
import styles from "./centers.module.css";

const { useToken } = theme;

/** 窄屏判定与外壳 Drawer 形态共用同一断点（<768px）。 */
const COMPACT_QUERY = VIEWPORT_QUERIES.mobile;

interface CenterTopBarProps {
  brandTarget: string | null;
  onBrandClick: (path: string) => void;
  sidebarToggle: SidebarToggle;
  showHomeShortcut: boolean;
  onHomeShortcut: () => void;
  utilities?: readonly NavPage[];
}

interface OverflowItemsInput {
  /** 当前语言（来自 useTranslation 的 locale，随语言变化）。 */
  locale: string;
  showHomeShortcut: boolean;
  onHomeShortcut: () => void;
  onLanguageChange: (value: string) => void;
  labels: { group: string; home: string };
  spacerClassName: string;
}

/** 构造窄屏「更多」菜单项（语言分组 + 首页快捷），纯函数便于单测覆盖。 */
function buildOverflowItems({
  locale,
  showHomeShortcut,
  onHomeShortcut,
  onLanguageChange,
  labels,
  spacerClassName,
}: OverflowItemsInput): MenuProps["items"] {
  const items: MenuProps["items"] = [
    {
      key: "language",
      type: "group",
      label: labels.group,
      children: buildLanguageMenuItems({
        locale,
        onLanguageChange,
        spacerClassName,
      }),
    },
  ];
  if (showHomeShortcut) {
    items.push({ type: "divider" });
    items.push({
      key: "home",
      icon: <HomeOutlined />,
      label: labels.home,
      onClick: onHomeShortcut,
    });
  }
  return items;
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
  utilities,
}: CenterTopBarProps): JSX.Element {
  const { t, locale } = useTranslation();
  const { token } = useToken();
  const { message } = App.useApp();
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

  const overflowItems = buildOverflowItems({
    locale,
    showHomeShortcut,
    onHomeShortcut,
    onLanguageChange: (value) => {
      i18n
        .changeLanguage(value)
        .catch(() => {
          // 切换失败必须显式告知用户（不得静默吞掉）。
          message.error(t("common.errors.failed"));
        });
    },
    labels: {
      group: t("appLayout.languageSwitch"),
      home: t("appLayout.homeShortcut"),
    },
    spacerClassName: styles.overflowIconSpacer,
  });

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
            data-testid="center-menu-button"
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
            {/* 视觉尺寸 28×16，但触控命中区补到 44×44（WCAG 2.5.5/2.5.8）。 */}
            <span className={styles.compactSwitchSlot}>
              <Switch
                size="small"
                checked={isDark}
                onChange={() => toggleTheme()}
                aria-label={t("appLayout.themeToggle")}
                title={
                  isDark ? t("appLayout.themeDark") : t("appLayout.themeLight")
                }
              />
            </span>
            <MessageBell />
            <UserMenu compact utilities={utilities} />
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
                aria-haspopup="menu"
                icon={<MoreOutlined style={{ fontSize: 18 }} />}
              />
            </Dropdown>
          </>
        ) : (
          <>
            <MessageBell />
            {/* 宽屏品牌已可点回授权首页 ⇒ 首页快捷冗余；仅品牌不可回首页时保留。 */}
            {showHomeShortcut && brandTarget === null && (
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
          </>
        )}
      </div>
    </header>
  );
}
