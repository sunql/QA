import { Avatar, Badge, Dropdown, message, type MenuProps } from "antd";
import { useNavigate } from "react-router-dom";
import { i18n, useTranslation } from "../../i18n";
import { CheckOutlined, UserOutlined } from "@ant-design/icons";
import { useAuthStore } from "../../stores/authStore";
import { useThemeStore } from "../../stores/themeStore";
import { translateNavLabel } from "../../navigation/navigationI18n";
import { renderIcon } from "./menuIcons";
import { buildLanguageMenuItems } from "./languageMenu";
import type { NavPage } from "../../types/menuConfig";
import styles from "./userMenu.module.css";

interface UserMenuProps {
  /** 图标轨/窄容器模式：只留头像，不渲染用户名（标题栏仍有完整菜单）。 */
  compact?: boolean;
  /**
   * 新导航 `utilities` 有效叶（NAV-09）：已知 utility（改密/个人信息）复用其
   * 路径与文案；其余 utility 追加为菜单项；`item.home` 仍由品牌/首页快纳入口承载。
   */
  utilities?: readonly NavPage[];
}

const KNOWN_UTILITY_CODES = new Set([
  "item.home",
  "item.profile",
  "item.changePassword",
]);

/** 未选中主题项图标占位，与语言项左对齐。 */
const THEME_ICON_SPACER = (
  <span style={{ display: "inline-block", width: 14 }} />
);

export default function UserMenu({ compact = false, utilities = [] }: UserMenuProps) {
  const { t, locale } = useTranslation();
  const nav = useNavigate();
  const user = useAuthStore((s) => s.user);
  const mustChange = useAuthStore((s) => s.mustChangePassword);
  const logout = useAuthStore((s) => s.logout);
  const isDark = useThemeStore((s) => s.isDark);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);

  const profileUtility = utilities.find(
    (page) => page.code === "item.profile" && Boolean(page.path),
  );
  const changePasswordUtility = utilities.find(
    (page) => page.code === "item.changePassword" && Boolean(page.path),
  );
  const extraUtilities = utilities
    .filter((page) => page.path && !KNOWN_UTILITY_CODES.has(page.code))
    .slice()
    .sort((a, b) => a.sortOrder - b.sortOrder || a.code.localeCompare(b.code));

  const languageItems = buildLanguageMenuItems({
    locale,
    keyPrefix: "user-lang",
    onLanguageChange: (value) => {
      i18n.changeLanguage(value).catch(() => {
        // 切换失败必须显式告知用户（不得静默吞掉）。
        message.error(t("common.errors.failed"));
      });
    },
  });

  const items: MenuProps["items"] = [
    {
      key: "header",
      type: "group",
      label: user ? t("userMenu.displayName", { displayName: user.displayName, username: user.username }) : "—",
    },
    { type: "divider" },
    {
      key: "profile",
      label: profileUtility
        ? translateNavLabel(t, profileUtility.labelKey)
        : t("userMenu.profile"),
      icon: <UserOutlined />,
      onClick: () => nav(profileUtility?.path ?? "/profile"),
    },
    {
      key: "changePassword",
      label: (
        <span>
          {changePasswordUtility
            ? translateNavLabel(t, changePasswordUtility.labelKey)
            : t("userMenu.changePassword")}
          {mustChange && (
            <Badge dot style={{ marginLeft: 8 }} title={t("userMenu.changePasswordHint")} />
          )}
        </span>
      ),
      onClick: () => nav(changePasswordUtility?.path ?? "/change-password"),
    },
    ...extraUtilities.map((page) => ({
      key: `utility-${page.code}`,
      label: translateNavLabel(t, page.labelKey),
      icon: renderIcon(page.iconCode ?? undefined),
      onClick: () => nav(page.path),
    })),
    { type: "divider" },
    {
      key: "language",
      type: "group",
      label: t("ui04.language"),
      children: languageItems,
    },
    {
      key: "theme",
      type: "group",
      label: t("ui04.theme"),
      children: [
        {
          key: "theme-toggle",
          icon: isDark ? <CheckOutlined /> : THEME_ICON_SPACER,
          label: (
            <span data-testid="user-menu-theme-toggle">
              {t("ui04.themeDark")}
            </span>
          ),
          onClick: () => toggleTheme(),
        },
      ],
    },
    { type: "divider" },
    {
      key: "logout",
      label: t("userMenu.logout"),
      onClick: async () => {
        await logout();
        nav("/login", { replace: true });
      },
    },
  ];

  const initial = user?.username?.[0]?.toUpperCase() ?? "?";

  return (
    <Dropdown menu={{ items }} placement="bottomRight" trigger={["click"]}>
      <button
        type="button"
        className={styles.trigger}
        data-testid="user-menu-trigger"
        aria-label={t("ui04.accountMenu")}
        aria-haspopup="menu"
      >
        <Avatar size="small">{initial}</Avatar>
        {!compact && <span>{user?.username ?? "—"}</span>}
      </button>
    </Dropdown>
  );
}
