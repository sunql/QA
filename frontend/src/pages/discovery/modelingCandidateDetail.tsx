/** ONT-08 · 候选表格**展开行**的内容（候选载荷原文 + 处置流水）。
 *
 * ⚠️ 单独成文件的理由：展开行是**自解释**的展示（载荷原文 + 一句说明 + 流水），
 * 与面板的取数逻辑无关 ⇒ 拆出来后面板只管「点开看什么」。
 */

import { Button, Space, Tag, Typography } from "antd";
import type { ModelingCandidate, ModelingCandidateEvent } from "../../api/ontologyModeling";
import { eventActionLabel, type Translate } from "./modelingLabels";

const { Text, Paragraph } = Typography;

/** 展开行：**候选载荷（JSON 原文 + 中文说明）+ 处置流水**。 */
export function ModelingCandidateDetail(props: {
  candidate: ModelingCandidate;
  events: ModelingCandidateEvent[];
  t: Translate;
  onLoadHistory: (candidate: ModelingCandidate) => void;
}): JSX.Element {
  const { candidate, events, t, onLoadHistory } = props;
  return (
    <Space direction="vertical" size={6} style={{ width: "100%" }}>
      <Paragraph>
        <Text strong>{t("ontologyModeling.payload")}</Text>
        <Text type="secondary">
          {" "}
          {t("ontologyModeling.payloadHint")}
        </Text>
        <pre style={{ margin: 0, whiteSpace: "pre-wrap" }}>
          {JSON.stringify(candidate.payload ?? {}, null, 2)}
        </pre>
      </Paragraph>
      <Paragraph>
        <Text strong>{t("ontologyModeling.history")}</Text>
        <Button
          size="small"
          style={{ marginLeft: 8 }}
          onClick={() => onLoadHistory(candidate)}
        >
          {t("ontologyModeling.loadHistory")}
        </Button>
      </Paragraph>
      {events.length > 0 ? (
        <Space direction="vertical" size={2}>
          {events.map((event) => (
            <Tag key={event.id}>
              {t("ontologyModeling.eventActionWithCode", {
                label: eventActionLabel(event.action, t),
                code: event.action,
              })}
              {" · "}
              {event.actor}
              {" · "}
              {event.createdTime ?? ""}
            </Tag>
          ))}
        </Space>
      ) : null}
    </Space>
  );
}
