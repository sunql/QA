import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import NavItem from "../components/layout/NavItem";
import type { MenuItem } from "../types/menuConfig";

const ITEM: MenuItem = {
  code: "item.chat",
  labelKey: "menu.item.chat",
  iconCode: null,
  sortOrder: 110,
  permissionCode: null,
  roles: [],
  path: "/chat",
};

describe("NavItem favorite", () => {
  it("点击 ☆ 调 onToggleFavorite 并带菜单码", async () => {
    const onToggle = vi.fn();
    render(
      <NavItem
        item={ITEM}
        isActive={false}
        onNavigate={() => undefined}
        isFavorite
        onToggleFavorite={onToggle}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /收藏/i }));
    expect(onToggle).toHaveBeenCalledWith("item.chat");
  });

  it("已收藏 ⇒ aria-pressed=true 且 data-nav-favorite 带菜单码", () => {
    render(
      <NavItem
        item={ITEM}
        isActive={false}
        onNavigate={() => undefined}
        isFavorite
        onToggleFavorite={() => undefined}
      />,
    );

    const star = screen.getByRole("button", { name: /取消收藏/i });
    expect(star).toHaveAttribute("aria-pressed", "true");
    expect(star).toHaveAttribute("data-nav-favorite", "item.chat");
  });

  it("未收藏 ⇒ aria-pressed=false；不传 onToggleFavorite 则不渲染 ☆（既有调用方零改动）", () => {
    const { rerender } = render(
      <NavItem
        item={ITEM}
        isActive={false}
        onNavigate={() => undefined}
        isFavorite={false}
        onToggleFavorite={() => undefined}
      />,
    );
    expect(screen.getByRole("button", { name: /添加常用功能/i })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    rerender(<NavItem item={ITEM} isActive={false} onNavigate={() => undefined} />);
    expect(
      screen.queryByRole("button", { name: /添加常用功能/i }),
    ).not.toBeInTheDocument();
  });
});
