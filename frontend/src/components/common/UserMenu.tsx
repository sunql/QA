import { Avatar, Badge, Dropdown, type MenuProps } from "antd";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "../../i18n";
import { UserOutlined } from "@ant-design/icons";
import { useAuthStore } from "../../stores/authStore";
import { translateNavLabel } from "../../navigation/navigationI18n";
import { renderIcon } from "./menuIcons";
import type { NavPage } from "../../types/menuConfig";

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

export default function UserMenu({ compact = false, utilities = [] }: UserMenuProps) {
  const { t } = useTranslation();
  const nav = useNavigate();
  const user = useAuthStore((s) => s.user);
  const mustChange = useAuthStore((s) => s.mustChangePassword);
  const logout = useAuthStore((s) => s.logout);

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
      <span style={{ cursor: "pointer", display: "inline-flex", alignItems: "center", gap: 8 }}>
        <Avatar size="small">{initial}</Avatar>
        {!compact && <span>{user?.username ?? "—"}</span>}
      </span>
    </Dropdown>
  );
}
