/** NAV-03：未保存守卫（引用计数 + beforeunload + 重置）。 */
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import {
  hasUnsavedChanges,
  resetUnsavedChangesGuard,
  useUnsavedChangesGuard,
} from "../navigation/unsavedChangesGuard";

describe("unsavedChangesGuard", () => {
  afterEach(() => {
    resetUnsavedChangesGuard();
  });

  it("无脏页时为 false；登记脏页后为 true，卸载自动清理", () => {
    expect(hasUnsavedChanges()).toBe(false);
    const { unmount } = renderHook(() => useUnsavedChangesGuard(true));
    expect(hasUnsavedChanges()).toBe(true);
    unmount();
    expect(hasUnsavedChanges()).toBe(false);
  });

  it("多个组件引用计数互不覆盖", () => {
    const first = renderHook(() => useUnsavedChangesGuard(true));
    const second = renderHook(() => useUnsavedChangesGuard(true));
    first.unmount();
    expect(hasUnsavedChanges()).toBe(true);
    second.unmount();
    expect(hasUnsavedChanges()).toBe(false);
  });

  it("isDirty 切换为 false 时解除守卫", () => {
    const { rerender } = renderHook(
      ({ dirty }: { dirty: boolean }) => useUnsavedChangesGuard(dirty),
      { initialProps: { dirty: true } },
    );
    expect(hasUnsavedChanges()).toBe(true);
    rerender({ dirty: false });
    expect(hasUnsavedChanges()).toBe(false);
  });

  it("有脏页时挂 beforeunload 并阻止默认刷新行为", () => {
    renderHook(() => useUnsavedChangesGuard(true));
    const event = new Event("beforeunload", { cancelable: true });
    act(() => {
      window.dispatchEvent(event);
    });
    expect(event.defaultPrevented).toBe(true);
  });

  it("无脏页时不拦截 beforeunload", () => {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(false);
  });
});
