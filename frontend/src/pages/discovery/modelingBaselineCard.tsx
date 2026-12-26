/** ONT-08 · **效果基线**卡片（模型这次「提得准不准」的自评）。
 *
 * ⚠️ 单独成文件的理由：这是一块**自解释**的展示（数字 + 一句「跟治理效果无关」），
 * 与面板的数据加载无关 ⇒ 拆出来后面板只管取数。
 */

import { Card, Descriptions, Empty, Space, Typography } from "antd";
import type { ModelingBaseline } from "../../api/ontologyModeling";
import type { Translate } from "./modelingLabels";

const { Text } = Typography;

/** 效果基线卡片。 */
export function ModelingBaselineCard(props: {
  baseline: ModelingBaseline | null;
  t: Translate;
}): JSX.Element {
  const { baseline, t } = props;
  return (
    <Card size="small" title={t("ontologyModeling.baselineTitle")}>
      {baseline ? (
        <Space direction="vertical" size={4} style={{ width: "100%" }}>
          <Descriptions size="small" column={4} bordered>
            <Descriptions.Item label={t("ontologyModeling.truthVersion")}>
              {baseline.truthVersion}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.recommended")}>
              {baseline.totalRecommended}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.correct")}>
              {baseline.totalCorrect}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.missed")}>
              {baseline.totalMissed}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.falsePositive")}>
              {baseline.totalFalsePositive}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.decided")}>
              {baseline.decided}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.adopted")}>
              {baseline.adopted}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.adoptionRate")}>
              {baseline.adoptionRate === null
                ? t("ontologyModeling.unknown")
                : `${(baseline.adoptionRate * 100).toFixed(1)}%`}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.elapsed")}>
              {t("ontologyModeling.elapsedValue", { value: baseline.elapsedMs })}
            </Descriptions.Item>
            <Descriptions.Item label={t("ontologyModeling.scopeNote")} span={3}>
              <Text type="secondary">{baseline.scopeNote}</Text>
            </Descriptions.Item>
          </Descriptions>
          <Text type="secondary">{t("ontologyModeling.baselineNote")}</Text>
        </Space>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} />
      )}
    </Card>
  );
}
