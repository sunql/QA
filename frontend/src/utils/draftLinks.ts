/** 草稿管理 / 语义发布 的统一链接与键校验（V1.5.2 C5 · ONT-10）。
 *
 * 定位协议：``/ontology?tab=drafts&draftKey=<编码键>``。
 * ⚠️ 只有**真正的知识草稿键**才生成链接：
 *   - ``rule:CODE@version``（规则审阅引用）、``term:xxx``、候选号 / 术语号（纯数字）
 *     一律不当 draftKey ⇒ 返回 ``false``（RULE 不误入草稿页）。
 * ⚠️ 不依据键前缀推断“权威来源”；这里只判“是不是一个可用的草稿键”。
 */

export const DRAFTS_TAB_KEY = "drafts";

const NON_DRAFT_REF = /^(rule|term|candidate|candidates)\s*[:\-_@]/i;

/** 判断一个值能否作为知识草稿键（用于生成“前往草稿管理”链接）。 */
export function isKnowledgeDraftKey(value: unknown): value is string {
  if (typeof value !== "string") return false;
  const key = value.trim();
  if (!key || key.length > 64) return false;
  if (key !== value) return false;
  // 纯数字 = 候选号 / 术语号（不是草稿键）
  if (/^\d+$/.test(key)) return false;
  // rule:CODE@1 / term:xxx / 任何带命名空间或版本引用的都不是本模块草稿键
  if (key.includes(":") || key.includes("@")) return false;
  if (NON_DRAFT_REF.test(key)) return false;
  return true;
}

/** 草稿管理深链（对草稿键做 URL 编码，禁止截断）。 */
export function buildDraftManagementPath(draftKey: string): string {
  return `/ontology?tab=${DRAFTS_TAB_KEY}&draftKey=${encodeURIComponent(draftKey)}`;
}

/** 语义发布管理深链（按版本定位详情抽屉）。 */
export function buildSemanticReleasePath(releaseId: number): string {
  return `/semantic-release?releaseId=${encodeURIComponent(String(releaseId))}`;
}
