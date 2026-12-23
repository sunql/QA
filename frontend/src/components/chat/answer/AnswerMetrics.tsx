/** 回答卡片的指标区（CHAT-01 · V1.5.1 A 线）。
 *
 * 指标值与单位**逐字来自服务端**（`AnswerMetric.value` / `.unit`）——前端不重算、
 * 不换算、不补零。服务端没给的指标就**不出现**（不填 0）。
 *
 * 空值（`value === null`）显示为「无」而不是 0：「查不到」不是「等于零」。
 */

import { Col, Row, Statistic } from "antd";
import { useTranslation } from "../../../i18n";
import type { AnswerMetric } from "../../../types/answerCard";

export interface AnswerMetricsProps {
  metrics: AnswerMetric[];
}

function formatValue(metric: AnswerMetric): string | number {
  if (metric.value === null) return "—";
  if (typeof metric.value === "number") {
    // 保留服务端给的精度（达成率 73.33 不四舍五入成 73）。
    return Number.isInteger(metric.value) ? metric.value : metric.value;
  }
  return metric.value;
}

export function AnswerMetrics({ metrics }: AnswerMetricsProps) {
  const { t } = useTranslation();
  if (metrics.length === 0) return null;
  return (
    <div data-testid="answer-metrics">
      <Row gutter={[12, 12]}>
        {metrics.map((metric) => (
          <Col key={metric.key} xs={12} sm={8} md={6} lg={4}>
            <Statistic
              title={metric.label}
              value={formatValue(metric)}
              // 空值不挂单位后缀（"—%" 会把「无」说成「零个百分点」）。
              suffix={metric.value === null ? undefined : (metric.unit ?? undefined)}
              data-testid={`answer-metric-${metric.key}`}
              valueStyle={{ fontSize: 20 }}
            />
            {metric.value === null ? (
              <span style={{ fontSize: 12, color: "var(--color-text-secondary, #888)" }}>
                {t("answerCard.metrics.noValue")}
              </span>
            ) : null}
          </Col>
        ))}
      </Row>
    </div>
  );
}
