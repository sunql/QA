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
/** 使用帮助抽屉正文（UI-02）：标题 + 三步工作流（原文与顺序不变）。 */
export function ModelingHelpContent(props: { t: Translate }): JSX.Element {
  const { t } = props;
  return (
    <Space direction="vertical" size={4} style={{ width: "100%" }}>
      <Text strong>{t("ontologyModeling.introTitle")}</Text>
      <Text>{t("ontologyModeling.introStep1")}</Text>
      <Text>{t("ontologyModeling.introStep2")}</Text>
      <Text>{t("ontologyModeling.introStep3")}</Text>
    </Space>
  );
}

/** 执行后果提示（UI-02 拆分）：只生成草稿 / 不改生效本体，留在操作附近。 */
export function ModelingDraftNotice(props: { t: Translate }): JSX.Element {
  const { t } = props;
  return (
    <Alert
      type="info"
      showIcon
      data-testid="ontology-modeling-draft-notice"
      message={t("ontologyModeling.draftOnlyHint")}
      description={t("ontologyModeling.draftOnlyDesc")}
    />
  );
}
