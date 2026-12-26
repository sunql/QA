/** ONT-08 · AI 建模页签顶部的**中文说明**（这个页签是干什么的 + 三步工作流）。
 *
 * ⚠️ 单独成文件的理由：这段说明是**给非本体专家看**的独立信息块
 * （2026-12-26 用户反馈「英文太多、一般用户看不懂」）⇒ 与数据加载无关，
 * 放在面板里只会把文件撑大。
 */

import { Alert, Space, Typography } from "antd";
import type { Translate } from "./modelingLabels";

const { Text } = Typography;

/** 顶部说明块。 */
export function ModelingIntro(props: { t: Translate }): JSX.Element {
  const { t } = props;
  return (
    <Alert
      type="info"
      showIcon
      message={t("ontologyModeling.introTitle")}
      description={
        <Space direction="vertical" size={2}>
          <Text>{t("ontologyModeling.introStep1")}</Text>
          <Text>{t("ontologyModeling.introStep2")}</Text>
          <Text>{t("ontologyModeling.introStep3")}</Text>
          <Text strong>{t("ontologyModeling.draftOnlyHint")}</Text>
          <Text>{t("ontologyModeling.draftOnlyDesc")}</Text>
        </Space>
      }
    />
  );
}
