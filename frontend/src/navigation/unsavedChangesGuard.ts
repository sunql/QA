/** 未保存更改守卫（NAV-03 外壳切换确认）。
 *
 * 页面通过 `useUnsavedChangesGuard(isDirty)` 登记未保存状态；外壳在离开
 * 当前页前用 `hasUnsavedChanges()` 检查并弹确认，取消时保留页面与表单。
 * 有未保存更改时同时挂浏览器 `beforeunload` 提示刷新/关闭。
 *
 * 模块级计数器（引用计数）而非布尔值：多个页面/组件同时登记时不互相覆盖。
 */
import { useEffect } from "react";

const UNSAVED_EVENT = "beforeunload";

let dirtyCount = 0;
let listening = false;

function handleBeforeUnload(event: BeforeUnloadEvent): void {
  event.preventDefault();
  // 兼容旧浏览器要求设置 returnValue（现代浏览器只显示通用提示）。
  event.returnValue = "";
}

function attachListener(): void {
  if (listening || typeof window === "undefined") return;
  window.addEventListener(UNSAVED_EVENT, handleBeforeUnload);
  listening = true;
}

function detachListener(): void {
  if (!listening || typeof window === "undefined") return;
  window.removeEventListener(UNSAVED_EVENT, handleBeforeUnload);
  listening = false;
}

/** 登记当前页未保存状态；组件卸载或 isDirty 变 false 自动清理。 */
export function useUnsavedChangesGuard(isDirty: boolean): void {
  useEffect(() => {
    if (!isDirty) return undefined;
    dirtyCount += 1;
    attachListener();
    return () => {
      dirtyCount = Math.max(0, dirtyCount - 1);
      if (dirtyCount === 0) detachListener();
    };
  }, [isDirty]);
}

export function hasUnsavedChanges(): boolean {
  return dirtyCount > 0;
}

/** 测试隔离：重置模块级计数与监听。 */
export function resetUnsavedChangesGuard(): void {
  dirtyCount = 0;
  detachListener();
}
