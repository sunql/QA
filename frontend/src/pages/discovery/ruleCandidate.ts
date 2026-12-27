/** V1.5.2 R13 · RULE 候选转业务规则草稿 —— 纯展示判定（不依赖 React，可单测）。
 *
 * 口径与后端 `rule_review.parseCandidateDefinition` / `modeling_review` 对齐：
 * - 只有 RULE / PROPOSED / 有来源 且 `payload.definition` 是（可解析为）对象才可转草稿；
 * - 前端**提前**判这些前提（不让用户点完才吃 422/409）；更深层的定义校验
 *   （运算符白名单 / 域字段目录 / 编码一致）由后端 `parseTable` 拒绝并回传中文提示。
 * - 注释：`definition` 允许是对象或可解析为对象的 JSON 字符串（与 B2 契约一致）。
 */

import type { ModelingCandidate } from "../../api/ontologyModeling";
import type { Translate } from "./modelingLabels";

/** `payload.definition` 的本地可判定状态。 */
export type RuleDefinitionState = "ok" | "missing" | "invalid";

/** 不能转规则草稿的原因（`null` = 可以转）。 */
export type RuleConvertBlock =
  | "notRule"
  | "decided"
  | "noSource"
  | "definitionMissing"
  | "definitionInvalid"
  | null;

/** 检查 `payload.definition`（缺失 / 非对象 / JSON 字符串解析失败）。 */
export function inspectRuleDefinition(payload: unknown): RuleDefinitionState {
  const record =
    payload !== null && typeof payload === "object" && !Array.isArray(payload)
      ? (payload as Record<string, unknown>)
      : {};
  const raw = record.definition;
  if (raw === undefined || raw === null) return "missing";
  if (typeof raw === "string") {
    if (raw.trim().length === 0) return "missing";
    try {
      const parsed: unknown = JSON.parse(raw);
      if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        return "invalid";
      }
      return "ok";
    } catch {
      return "invalid";
    }
  }
  if (typeof raw !== "object" || Array.isArray(raw)) return "invalid";
  return "ok";
}

/** 该候选能否转规则草稿（按后端拒绝前提的前端子集提前禁用）。 */
export function ruleConvertBlock(candidate: ModelingCandidate): RuleConvertBlock {
  if (candidate.candidateType !== "RULE") return "notRule";
  if (candidate.status !== "PROPOSED") return "decided";
  if (!Array.isArray(candidate.sourceRefs) || candidate.sourceRefs.length === 0) {
    return "noSource";
  }
  const state = inspectRuleDefinition(candidate.payload);
  if (state === "missing") return "definitionMissing";
  if (state === "invalid") return "definitionInvalid";
  return null;
}

/** 不能用「转业务规则草稿」时的中文原因（可操作）。 */
export function ruleConvertBlockHint(
  block: RuleConvertBlock,
  t: Translate,
): string {
  if (block === "notRule") return t("ontologyModeling.ruleConvertBlock.notRule");
  if (block === "decided") return t("ontologyModeling.ruleConvertBlock.decided");
  if (block === "noSource") return t("ontologyModeling.ruleConvertBlock.noSource");
  if (block === "definitionMissing") {
    return t("ontologyModeling.ruleConvertBlock.definitionMissing");
  }
  if (block === "definitionInvalid") {
    return t("ontologyModeling.ruleConvertBlock.definitionInvalid");
  }
  return "";
}

/** 规则草稿引用 `rule:{code}@{version}` ⇒ 拆出规则号 / 版本（解析失败 ⇒ null）。 */
export function parseRuleDraftRef(
  draftRef: string | null | undefined,
): { code: string; version: number } | null {
  if (typeof draftRef !== "string" || !draftRef.startsWith("rule:")) return null;
  const body = draftRef.slice("rule:".length);
  const at = body.lastIndexOf("@");
  if (at <= 0) return null;
  const code = body.slice(0, at).trim();
  const version = Number.parseInt(body.slice(at + 1), 10);
  if (!code || !Number.isFinite(version) || version <= 0) return null;
  return { code, version };
}

/** 规则版本状态 ⇒ 中文（未知状态回退原值，不吞信息）。 */
export function ruleStatusLabel(status: string, t: Translate): string {
  const key = `ontologyModeling.ruleStatusLabels.${status}`;
  const label = t(key);
  return label === key ? status : label;
}
