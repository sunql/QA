/**
 * NAV-05 · 局部组件共用的「弹窗是否打开」脏表单探测。
 *
 * 本体页签 / 指标目录的编辑弹窗由既有子组件内部持有（不在本包文件 owner 内）
 * ⇒ 切换视角前通过 DOM 检查可见的 antd Modal 是否需要确认，避免丢弃未保存输入。
 * 只读检测、不修改任何业务状态。
 */
export function hasOpenDialog(): boolean {
  if (typeof document === "undefined") return false;
  const wraps = Array.from(
    document.querySelectorAll<HTMLElement>(".ant-modal-wrap"),
  );
  return wraps.some(
    (el) =>
      el.style.display !== "none" &&
      el.getAttribute("aria-hidden") !== "true",
  );
}
