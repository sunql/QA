import { beforeEach, describe, expect, it } from "vitest";

import {
  LAYOUT_STORAGE_KEY,
  useLayoutStore,
  type SidebarMode,
} from "../stores/layoutStore";

describe("layoutStore", () => {
  beforeEach(() => {
    localStorage.clear();
    useLayoutStore.setState({ sidebarMode: "auto" });
  });

  it("默认 auto", () => {
    expect(useLayoutStore.getState().sidebarMode).toBe("auto");
  });

  it("setSidebarMode 三种模式都可切换", () => {
    const modes: SidebarMode[] = ["expanded", "rail", "auto"];
    for (const mode of modes) {
      useLayoutStore.getState().setSidebarMode(mode);
      expect(useLayoutStore.getState().sidebarMode).toBe(mode);
    }
  });

  it("只持久化 sidebarMode（不存菜单/展开等临时状态）", () => {
    useLayoutStore.getState().setSidebarMode("rail");

    const raw = localStorage.getItem(LAYOUT_STORAGE_KEY);
    expect(raw).not.toBeNull();
    const persisted = JSON.parse(raw!) as {
      state: Record<string, unknown>;
    };
    expect(persisted.state).toEqual({ sidebarMode: "rail" });
  });

  it("持久化键名固定为 easy-ai-layout-v1", () => {
    expect(LAYOUT_STORAGE_KEY).toBe("easy-ai-layout-v1");
  });
});
