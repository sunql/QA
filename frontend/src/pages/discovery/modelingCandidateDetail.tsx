/** ONT-08 · 候选表格**展开行**的内容（候选载荷原文 + 处置流水）。
 *
 * ⚠️ 单独成文件的理由：展开行是**自解释**的展示（载荷原文 + 一句说明 + 流水），
 * 与面板的取数逻辑无关 ⇒ 拆出来后面板只管「点开看什么」。
 */

import { Button, Space, Tag, Typography } from "antd";
import type {
  KnowledgeDraftGroup,
  ModelingCandidate,
  ModelingCandidateEvent,
} from "../../api/ontologyModeling";
import { eventActionLabel, type Translate } from "./modelingLabels";
import { ModelingRuleSection } from "./modelingRuleSection";
import { parseRuleDraftRef } from "./ruleCandidate";
import { AppNavLink } from "../../components/AppNavLink";
import {
  buildDraftManagementPath,
  isKnowledgeDraftKey,
} from "../../utils/draftLinks";

const { Text, Paragraph } = Typography;

/** 生成的草稿（**回读**：只读，不改生效本体）。 */
function DraftSection(props: {
  candidate: ModelingCandidate;
  draft: KnowledgeDraftGroup | null;
  draftLoading: boolean;
  t: Translate;
  onLoadDraft: (draftRef: string) => void;
}): JSX.Element | null {
  const { candidate, draft, draftLoading, t, onLoadDraft } = props;
  if (!candidate.draftRef) return null;
  if (!isKnowledgeDraftKey(candidate.draftRef)) {
    // rule:CODE@version / 候选号 / 术语号不是知识草稿键 ⇒ 不提供草稿页入口。
    const ruleRef = parseRuleDraftRef(candidate.draftRef);
    return (
      <Paragraph data-testid="ontology-modeling-non-knowledge-draft">
        <Text strong>{t("ontologyModeling.draftSection")}</Text>
        <Text type="secondary">
          {" "}
          {t("ontologyModeling.draftRefLabel")}：{candidate.draftRef}
        </Text>
        {ruleRef ? (
          <>
            <Text style={{ marginLeft: 8 }} data-testid="ontology-modeling-rule-draft-ref">
              {t("ontologyModeling.ruleDraftRefExplain", {
                code: ruleRef.code,
                version: ruleRef.version,
              })}
            </Text>
            <Text type="secondary" style={{ marginLeft: 8 }}>
              {t("ontologyModeling.ruleDraftSectionHint")}
            </Text>
          </>
        ) : (
          <Text type="secondary" style={{ marginLeft: 8 }}>
            {t("ontologyModeling.nonDraftRefHint")}
          </Text>
        )}
      </Paragraph>
    );
  }
  return (
    <Paragraph>
      <Text strong>{t("ontologyModeling.draftSection")}</Text>
      <Text type="secondary">
        {" "}
        {t("ontologyModeling.draftRefLabel")}：{candidate.draftRef}
      </Text>
      <Button
        size="small"
        style={{ marginLeft: 8 }}
        loading={draftLoading}
        data-testid="ontology-modeling-load-draft"
        onClick={() => onLoadDraft(candidate.draftRef as string)}
      >
        {t("ontologyModeling.loadDraft")}
      </Button>
      <AppNavLink
        to={buildDraftManagementPath(candidate.draftRef)}
        testId="ontology-modeling-detail-open-draft-management"
        style={{ marginLeft: 8 }}
      >
        {t("ontologyModeling.openDraftManagement")}
      </AppNavLink>
      {draft ? (
        <Space direction="vertical" size={2} style={{ marginTop: 4 }}>
          <Text>
            {t("ontologyModeling.draftStatus")}：{draft.status}
          </Text>
          {(draft.items ?? []).length === 0 ? (
            <Text type="secondary">{t("ontologyModeling.draftEmpty")}</Text>
          ) : (
            (draft.items ?? []).map((item) => (
              <Tag key={item.id} data-testid="ontology-modeling-draft-item">
                {item.kind} · {item.operation}
                {" — "}
                {JSON.stringify(item.payload ?? {})}
              </Tag>
            ))
          )}
        </Space>
      ) : null}
    </Paragraph>
  );
}

/** 展开行：**候选载荷（JSON 原文 + 中文说明）+ 规则转草稿 + 草稿回读 + 处置流水**。 */
export function ModelingCandidateDetail(props: {
  candidate: ModelingCandidate;
  events: ModelingCandidateEvent[];
  draft?: KnowledgeDraftGroup | null;
  draftLoading?: boolean;
  convertingRule?: boolean;
  t: Translate;
  onLoadHistory: (candidate: ModelingCandidate) => void;
  onLoadDraft?: (draftRef: string) => void;
  onConvertRule?: (candidate: ModelingCandidate) => void;
  onRegenerateRule?: (candidate: ModelingCandidate) => void;
}): JSX.Element {
  const { candidate, events, t, onLoadHistory } = props;
  const draft = props.draft ?? null;
  const draftLoading = props.draftLoading ?? false;
  const onLoadDraft = props.onLoadDraft ?? (() => undefined);
  const onConvertRule = props.onConvertRule ?? (() => undefined);
  const onRegenerateRule = props.onRegenerateRule ?? (() => undefined);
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
      <ModelingRuleSection
        candidate={candidate}
        t={t}
        converting={props.convertingRule}
        onConvert={onConvertRule}
        onRegenerate={onRegenerateRule}
      />
      <DraftSection
        candidate={candidate}
        draft={draft}
        draftLoading={draftLoading}
        t={t}
        onLoadDraft={onLoadDraft}
      />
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
