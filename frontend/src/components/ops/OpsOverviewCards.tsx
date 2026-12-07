/** 运行看板顶部三张 severity 概览卡（队列 / 失败 / 召回）。 */

import { Card, Col, Row, Statistic, Tag } from "antd";
import { useTranslation } from "../../i18n";
import type { OpsDashboardSummary, OpsSeverityLevel } from "../../types/opsDashboard";
import { SEVERITY_COLOR, SEVERITY_LABEL_KEY, formatRate } from "./opsDashboardFormat";

function SeverityTag({ severity, testId }: { severity: OpsSeverityLevel; testId: string }) {
  const { t } = useTranslation();
  return (
    <Tag data-testid={testId} color={SEVERITY_COLOR[severity]}>
      {t(SEVERITY_LABEL_KEY[severity])}
    </Tag>
  );
}

export function OpsOverviewCards({ summary }: { summary: OpsDashboardSummary }) {
  const { t } = useTranslation();
  const failedCount = summary.failures.byStage.reduce((sum, row) => sum + row.failed, 0);
  const hitAt5 = summary.recall?.metrics.hitAt5 ?? null;
  return (
    <Row gutter={12} style={{ marginBottom: 12 }}>
      <Col xs={24} sm={8}>
        <Card
          size="small"
          title={t("opsDashboard.severitySections.queue")}
          extra={<SeverityTag severity={summary.severity.queue} testId="ops-severity-queue" />}
        >
          <div data-testid="ops-queue-active">
            <Statistic title={t("opsDashboard.queue.active")} value={summary.queue.active} />
          </div>
        </Card>
      </Col>
      <Col xs={24} sm={8}>
        <Card
          size="small"
          title={t("opsDashboard.severitySections.failure")}
          extra={<SeverityTag severity={summary.severity.failure} testId="ops-severity-failure" />}
        >
          <Statistic title={t("opsDashboard.failure.failed")} value={failedCount} />
        </Card>
      </Col>
      <Col xs={24} sm={8}>
        <Card
          size="small"
          title={t("opsDashboard.severitySections.recall")}
          extra={<SeverityTag severity={summary.severity.recall} testId="ops-severity-recall" />}
        >
          <Statistic title={t("opsDashboard.recall.hitAt5")} value={formatRate(hitAt5)} />
        </Card>
      </Col>
    </Row>
  );
}
