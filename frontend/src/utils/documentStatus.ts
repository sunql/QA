/** UI-03 · 文档/知识状态中文标签。
 *
 * 界面不得直接暴露 ACTIVE / EXPIRED；未知状态回退原值（不吞信息、不显示 undefined）。
 */
export type DocumentStatusTranslate = (
  key: string,
  vars?: Record<string, string | number | boolean>,
) => string;

const DOCUMENT_STATUS_KEYS: Readonly<Record<string, string>> = {
  ACTIVE: "ui03.documentStatus.ACTIVE",
  EXPIRED: "ui03.documentStatus.EXPIRED",
};

export function formatDocumentStatus(
  status: string | null | undefined,
  t: DocumentStatusTranslate,
): string {
  if (!status) return t("ui03.documentStatus.unknown");
  const key = DOCUMENT_STATUS_KEYS[status];
  return key ? t(key) : status;
}
