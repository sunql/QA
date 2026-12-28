/** UI-02 · 全站可复用的「使用帮助」抽屉。
 *
 * 为什么要这个组件：
 * - 页面上常驻的长篇教程（用途 / 类比 / 四步操作）会挤掉首屏主体（V31 首屏要
 *   先出搜索与对象卡片）⇒ 统一收进按需打开的 Drawer；
 * - 危险操作、权限不足、数据错误、未发布、执行后果、必填规则与恢复方式**不**
 *   收进来，它们仍由各页面留在操作附近（本组件只承载可收起的说明正文）。
 *
 * 行为契约：
 * - 触发按钮带可访问名称（默认「使用帮助」），默认关闭；
 * - 按需打开 Drawer，宽度自适应窄屏（默认 `min(520px, 100vw)`）；
 * - 支持 Esc 关闭（Ant Design Drawer 内建），关闭后焦点回到触发按钮；
 * - 纯展示：不发起请求、不持有页面筛选状态 ⇒ 开关不会重置筛选或重复请求；
 * - 标题由调用方传入（建议「页面名 · 使用帮助」），正文避免重复页面标题。
 */
import { QuestionCircleOutlined } from "@ant-design/icons";
import { Button, Drawer } from "antd";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "../../i18n";

/** 窄屏自适应宽度：桌面 520px，窄于 520px 时占满视口。 */
const DEFAULT_DRAWER_WIDTH = "min(520px, 100vw)";

export interface HelpDrawerProps {
  /** 抽屉标题（已本地化；建议「页面名 · 使用帮助」）。 */
  title: string;
  /** 触发按钮可见文字；缺省取 `ui02.help.open`（使用帮助）。 */
  triggerLabel?: string;
  /** 触发按钮可访问名称；缺省由可见文字提供。 */
  triggerAriaLabel?: string;
  /** 帮助正文：沿用原页面说明原文与原有顺序。 */
  children: ReactNode;
  /** 抽屉宽度；缺省响应式 `min(520px, 100vw)`。 */
  width?: number | string;
  /** 触发按钮 data-testid。 */
  triggerTestId?: string;
  /** 抽屉正文根节点 data-testid。 */
  drawerTestId?: string;
}

export default function HelpDrawer({
  title,
  triggerLabel,
  triggerAriaLabel,
  children,
  width,
  triggerTestId,
  drawerTestId,
}: HelpDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const label = triggerLabel ?? t("ui02.help.open");

  const handleOpen = useCallback(() => setOpen(true), []);

  const restoreTriggerFocus = useCallback(() => {
    triggerRef.current?.focus();
  }, []);

  const handleClose = useCallback(() => {
    setOpen(false);
    restoreTriggerFocus();
  }, [restoreTriggerFocus]);

  // Esc 关闭：Drawer 内建焦点陷阱只在焦点位于抽屉内时生效；
  // 若打开后焦点仍留在触发按钮（或页面其他位置），这里兜底确保 Esc 总能关闭。
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open]);

  // 关闭动画结束后再次确保焦点回到触发按钮（覆盖 Drawer 内建的焦点恢复）。
  const handleAfterOpenChange = useCallback(
    (nextOpen: boolean) => {
      if (!nextOpen) restoreTriggerFocus();
    },
    [restoreTriggerFocus],
  );

  return (
    <>
      <Button
        ref={triggerRef}
        icon={<QuestionCircleOutlined />}
        aria-label={triggerAriaLabel}
        data-testid={triggerTestId}
        onClick={handleOpen}
      >
        {label}
      </Button>
      <Drawer
        open={open}
        onClose={handleClose}
        afterOpenChange={handleAfterOpenChange}
        title={title}
        width={width ?? DEFAULT_DRAWER_WIDTH}
        placement="right"
      >
        <div data-testid={drawerTestId}>{children}</div>
      </Drawer>
    </>
  );
}
