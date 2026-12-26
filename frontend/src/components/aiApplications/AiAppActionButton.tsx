/** AI 应用 · **动作按钮**（带一句话说明 + 禁用原因）。
 *
 * 规范：《界面可用性与可理解性规范》§2.2（每个动作要说清代价）+
 * §2.4（禁用条件覆盖后端拒绝前提 ⇒ 禁用时必须给出**为什么**）。
 *
 * ⚠️ antd 的禁用按钮**不派发鼠标事件** ⇒ 悬浮提示要显示在**外层 span** 上。
 */
import { Button, Tooltip } from "antd";

export interface AiAppActionButtonProps {
  testId: string;
  /** 按钮文案。 */
  label: string;
  /** 这个动作做了什么、有什么不可逆后果（悬浮提示）。 */
  hint: string;
  /** 禁用原因（`null` ⇒ 不给原因，仅按 `disabled` 置灰）。 */
  disabledReason?: string | null;
  disabled?: boolean;
  danger?: boolean;
  primary?: boolean;
  link?: boolean;
  onClick: () => void;
}

export default function AiAppActionButton({
  testId,
  label,
  hint,
  disabledReason = null,
  disabled = false,
  danger = false,
  primary = false,
  link = false,
  onClick,
}: AiAppActionButtonProps) {
  const title = disabled && disabledReason ? disabledReason : hint;
  return (
    <Tooltip title={title}>
      <span data-testid={`${testId}-wrap`} data-hint={title}>
        <Button
          size="small"
          type={primary ? "primary" : link ? "link" : "default"}
          danger={danger}
          disabled={disabled}
          data-testid={testId}
          onClick={onClick}
        >
          {label}
        </Button>
      </span>
    </Tooltip>
  );
}
