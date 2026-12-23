/** 回答卡片的筛选范围区（CHAT-01 · V1.5.1 A 线）。
 *
 * 显示**服务端回显**的本次口径（组织 / 供应商 / 期间 / 基地 / 单位 / 数据时点），
 * 并提供两个动作：
 *
 * - **追问修改范围**：把范围变更交给上层（上层重新取数）——本组件**不自己**改
 *   范围，也不在本地过滤当前页的行；
 * - **重置**：回到进入时的初始范围（同样由上层执行）。
 *
 * ⚠️ 范围值逐字来自服务端（`AnswerCardModel.scope`），前端不推断、不补默认值。
 */

import { Button, Space, Tag, Typography } from "antd";
import { useTranslation } from "../../../i18n";
import type { AnswerScope } from "../../../types/answerCard";

const { Text } = Typography;

export interface AnswerScopeBarProps {
  scope: AnswerScope;
  /** 数据时点（服务端给；缺省 = 未知，不显示）。 */
  asOfDate?: string | null;
  /** 是否有可追问的范围（缺省 = 不显示追问入口）。 */
  canFollowUp?: boolean;
  /** 是否可重置（缺省 = 不显示重置入口）。 */
  canReset?: boolean;
  /** 追问修改范围（由上层执行重新取数）。 */
  onFollowUp?: () => void;
  /** 重置范围（由上层执行重新取数）。 */
  onReset?: () => void;
  /** 范围摘要（供上层做重置基准）。 */
  children?: React.ReactNode;
}

function renderValues(values: string[]): string {
  return values.length > 0 ? values.join("、") : "—";
}

export function AnswerScopeBar({
  scope,
  asOfDate,
  canFollowUp = false,
  canReset = false,
  onFollowUp,
  onReset,
  children,
}: AnswerScopeBarProps) {
  const { t } = useTranslation();
  const items: Array<{ key: string; label: string; value: string }> = [
    { key: "org", label: t("answerCard.scope.org"), value: renderValues(scope.organizationCodes) },
    {
      key: "supplier",
      label: t("answerCard.scope.supplier"),
      value: renderValues(scope.supplierKeys),
    },
    { key: "period", label: t("answerCard.scope.period"), value: scope.period ?? "—" },
    { key: "site", label: t("answerCard.scope.site"), value: scope.siteCode ?? "—" },
    { key: "unit", label: t("answerCard.scope.unit"), value: scope.unit ?? "—" },
  ];

  return (
    <div data-testid="answer-scope">
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        {asOfDate ? (
          <div data-testid="answer-scope-asof">
            <Text type="secondary">{t("answerCard.scope.asOf")}：</Text>
            <Text>{asOfDate}</Text>
          </div>
        ) : null}
        <Space size={[8, 4]} wrap>
          {items.map((item) => (
            <Tag key={item.key} data-testid={`answer-scope-${item.key}`}>
              {item.label}：{item.value}
            </Tag>
          ))}
        </Space>
        {scope.conditions && scope.conditions.length > 0 ? (
          <Space size={[8, 4]} wrap data-testid="answer-scope-conditions">
            {scope.conditions.map((condition) => (
              <Tag key={condition}>{condition}</Tag>
            ))}
          </Space>
        ) : null}
        {canFollowUp || canReset ? (
          <Space size={8}>
            {canFollowUp ? (
              <Button size="small" onClick={onFollowUp} data-testid="answer-follow-up">
                {t("answerCard.scope.followUp")}
              </Button>
            ) : null}
            {canReset ? (
              <Button size="small" onClick={onReset} data-testid="answer-reset">
                {t("answerCard.scope.reset")}
              </Button>
            ) : null}
          </Space>
        ) : null}
        {children}
      </Space>
    </div>
  );
}
