/** UI-05：列表页统一的错误重试与 empty / no-match 状态（三页样板共用）。
 *
 * - `ListErrorAlert`：内联错误 + 重试动作（保留拦截器 toast，不静默吞错）；
 * - `ListEmptyState`：区分「无数据」与「筛选无匹配（带清除筛选）」。
 */
import { Alert, Button, Empty } from "antd";

export interface ListErrorAlertProps {
  message: string;
  detail?: string | null;
  retryText: string;
  onRetry: () => void;
}

export function ListErrorAlert({
  message,
  detail,
  retryText,
  onRetry,
}: ListErrorAlertProps): JSX.Element {
  return (
    <div data-testid="list-error" style={{ marginBottom: 12 }}>
      <Alert
        type="error"
        showIcon
        message={message}
        description={detail ?? undefined}
        action={
          <Button size="small" onClick={onRetry}>
            {retryText}
          </Button>
        }
      />
    </div>
  );
}

export interface ListEmptyStateProps {
  hasFilters: boolean;
  noMatchText: string;
  noDataText: string;
  clearText: string;
  onClear: () => void;
  /** data-testid 前缀：`${prefix}-no-match` / `${prefix}-empty`。 */
  testIdPrefix: string;
}

export function ListEmptyState({
  hasFilters,
  noMatchText,
  noDataText,
  clearText,
  onClear,
  testIdPrefix,
}: ListEmptyStateProps): JSX.Element {
  if (!hasFilters) {
    return (
      <div data-testid={`${testIdPrefix}-empty`}>
        <Empty description={noDataText} />
      </div>
    );
  }
  return (
    <div data-testid={`${testIdPrefix}-no-match`}>
      <Empty description={noMatchText}>
        <Button size="small" onClick={onClear}>
          {clearText}
        </Button>
      </Empty>
    </div>
  );
}
