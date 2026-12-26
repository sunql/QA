/** 业务对象页顶部的**中文说明**（这页是干什么的 + 四步工作流 + 副作用边界）。
 *
 * ⚠️ 单独成文件的理由：这段说明是**给非本体专家看**的独立信息块
 * （《界面可用性与可理解性规范》§2.1）⇒ 与数据加载无关，
 * 放在页面里只会把页面文件撑大。
 */

import { Alert, Divider, Space, Typography } from "antd";
import type { Translate } from "./businessObjectLabels";

const { Text } = Typography;

/** 顶部说明块。 */
export function BusinessObjectIntro(props: { t: Translate }): JSX.Element {
  const { t } = props;
  return (
    <Alert
      type="info"
      showIcon
      message={t("businessObject.intro.title")}
      style={{ marginBottom: 12 }}
      description={
        <Space direction="vertical" size={2}>
          <Text>{t("businessObject.intro.purpose")}</Text>
          <Text type="secondary">{t("businessObject.intro.analogy")}</Text>
          <Divider style={{ margin: "6px 0" }} />
          <Text strong>{t("businessObject.intro.workflowTitle")}</Text>
          <Text>{t("businessObject.intro.step1")}</Text>
          <Text>{t("businessObject.intro.step2")}</Text>
          <Text>{t("businessObject.intro.step3")}</Text>
          <Text>{t("businessObject.intro.step4")}</Text>
          <Divider style={{ margin: "6px 0" }} />
          <Text strong>{t("businessObject.intro.boundaryTitle")}</Text>
          <Text>{t("businessObject.intro.boundaryRegistry")}</Text>
          <Text>{t("businessObject.intro.boundaryOntology")}</Text>
          <Text>{t("businessObject.intro.boundaryModeling")}</Text>
        </Space>
      }
    />
  );
}
