/** V1.5.2 R13 · RULE 候选详情里的「转业务规则草稿」专区。
 *
 * 管理员在候选详情（展开行）里对 **RULE 候选**执行专用动作：
 * - 转业务规则草稿：`POST /api/v1/business-rules/from-candidate/{candidateId}`（只生成 DRAFT）；
 * - 模型未生成有效规则定义时：提供**重新发起建模**入口（用同一运行范围重新提取）。
 *
 * 文案遵循《界面可用性与可理解性规范》：动作一句话说明代价（只生成规则草稿，
 * 生效版不变）、前置条件未满足时提前禁用并写清原因、不展示裸枚举码。
 */

import { Button, Space, Typography } from "antd";
import type { ModelingCandidate } from "../../api/ontologyModeling";
import {
  inspectRuleDefinition,
  ruleConvertBlock,
  ruleConvertBlockHint,
} from "./ruleCandidate";
import type { Translate } from "./modelingLabels";

const { Text } = Typography;

/** RULE 候选专用区（非 RULE 候选不渲染）。 */
export function ModelingRuleSection(props: {
  candidate: ModelingCandidate;
  t: Translate;
  converting?: boolean;
  onConvert: (candidate: ModelingCandidate) => void;
  onRegenerate: (candidate: ModelingCandidate) => void;
}): JSX.Element | null {
  const { candidate, t, converting } = props;
  if (candidate.candidateType !== "RULE") return null;
  const block = ruleConvertBlock(candidate);
  const definitionState = inspectRuleDefinition(candidate.payload);
  const definitionText =
    definitionState === "ok"
      ? t("ontologyModeling.ruleDefinitionOk")
      : definitionState === "missing"
        ? t("ontologyModeling.ruleDefinitionMissing")
        : t("ontologyModeling.ruleDefinitionInvalid");
  const hint =
    block === null
      ? t("ontologyModeling.ruleConvertHint")
      : ruleConvertBlockHint(block, t);
  return (
    <Space
      direction="vertical"
      size={4}
      style={{ width: "100%" }}
      data-testid="ontology-modeling-rule-section"
    >
      <Text strong>{t("ontologyModeling.ruleSectionTitle")}</Text>
      <Text type="secondary">{t("ontologyModeling.ruleActionHint")}</Text>
      <Text>
        {t("ontologyModeling.ruleDefinitionState")}：{definitionText}
      </Text>
      <Space wrap>
        <Button
          size="small"
          type="primary"
          data-testid="ontology-modeling-convert-rule"
          disabled={block !== null || converting === true}
          loading={converting === true}
          onClick={() => props.onConvert(candidate)}
        >
          {t("ontologyModeling.convertRule")}
        </Button>
        <Button
          size="small"
          data-testid="ontology-modeling-regenerate-rule"
          onClick={() => props.onRegenerate(candidate)}
        >
          {t("ontologyModeling.regenerateRule")}
        </Button>
      </Space>
      <Text type="secondary" data-testid="ontology-modeling-rule-convert-hint">
        {hint}
      </Text>
      <Text type="secondary">{t("ontologyModeling.regenerateRuleHint")}</Text>
    </Space>
  );
}
