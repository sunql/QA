/** 首页顶部指标行：5 张 MetricCard（文档 / 待我审批 / 质量问题 / 本体资产 / 数据源）。
 *
 * 本体资产取 `metrics.ontologyAssetTotal`（后端 totals.classCount 的全局合计），
 * **不是**各数据源行相加 —— 同名物理表跨数据源时会被重复计。
 */
import { Col, Row } from "antd";

import { useTranslation } from "../../i18n";
import type { HomeMetrics } from "../../types/home";
import MetricCard from "../common/MetricCard";

interface HomeMetricsRowProps {
  metrics: HomeMetrics;
  /** 待办块是否可用（`approvals.available`）；false ⇒ 待办数显示「—」而非 0。 */
  approvalsAvailable: boolean;
}

export default function HomeMetricsRow({
  metrics,
  approvalsAvailable,
}: HomeMetricsRowProps): JSX.Element {
  const { t } = useTranslation();

  const items = [
    {
      key: "documentCount",
      value: metrics.documentCount,
      label: t("home.metrics.documentCount"),
      status: "success" as const,
    },
    {
      key: "pendingApproval",
      // 待办块降级（未实名 / DB 失败）⇒ 指标卡与待办块联动，显示「—」而非 0
      // （0 会被误读成「确实没有待办」）。2026-12-08 终审 MINOR-4。
      value: approvalsAvailable ? metrics.pendingApprovalCount : "—",
      label: t("home.metrics.pendingApproval"),
      status: !approvalsAvailable
        ? ("offline" as const)
        : metrics.pendingApprovalCount > 0
          ? ("warning" as const)
          : ("success" as const),
    },
    {
      key: "qualityIssues",
      value: metrics.qualityIssueCount,
      label: t("home.metrics.qualityIssues"),
      status: metrics.qualityIssueCount > 0 ? ("error" as const) : ("success" as const),
    },
    {
      key: "ontologyAssets",
      value: metrics.ontologyAssetTotal,
      label: t("home.metrics.ontologyAssets"),
      status: "success" as const,
    },
    {
      key: "datasourceCount",
      value: metrics.datasourceCount,
      label: t("home.metrics.datasourceCount"),
      status: metrics.datasourceCount > 0 ? ("success" as const) : ("offline" as const),
    },
  ];

  return (
    <Row gutter={[16, 16]} data-testid="home-metrics-row">
      {items.map((item) => (
        <Col key={item.key} xs={24} sm={12} md={8} lg={4} xl={4}>
          <MetricCard value={item.value} label={item.label} status={item.status} />
        </Col>
      ))}
    </Row>
  );
}
