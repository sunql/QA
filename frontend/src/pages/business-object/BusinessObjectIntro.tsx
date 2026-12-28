/** 业务对象页的**使用帮助正文**（这页是干什么的 + 四步工作流 + 副作用边界）。
 *
 * UI-02 改造：原先作为页面顶部常驻 Alert（`BusinessObjectIntro`）占满首屏；
 * 现在正文不改一字、四步顺序不变，收进标题右侧「使用帮助」抽屉（HelpDrawer），
 * 默认关闭 ⇒ 首屏直接出现搜索与对象卡片（V31）。
 *
 * ⚠️ 单独成文件的理由：这段说明是**给非本体专家看**的独立信息块
 * （《界面可用性与可理解性规范》§2.1）⇒ 与数据加载无关，
 * 放在页面里只会把页面文件撑大。
 */

import { Divider, Space, Typography } from "antd";
import type { Translate } from "./businessObjectLabels";

const { Text } = Typography;

/** 使用帮助抽屉正文（原文 + 四步顺序；由 HelpDrawer 承载，不自行发请求）。 */
export function BusinessObjectHelpContent(props: { t: Translate }): JSX.Element {
  const { t } = props;
  return (
    <Space direction="vertical" size={4} style={{ width: "100%" }}>
      <Text strong>{t("businessObject.intro.title")}</Text>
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
  );
}
