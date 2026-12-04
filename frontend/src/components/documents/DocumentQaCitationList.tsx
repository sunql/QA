import { Card, Tag, Typography } from "antd";
import { useTranslation } from "../../i18n";
import { fetchDocumentSource } from "../../api/document";
import type { DocQaCitation } from "../../types/document";

const { Paragraph } = Typography;

// blob URL 延迟回收窗口（与 DocumentsPage.handleOpenSource 同口径）
const BLOB_REVOKE_DELAY_MS = 60_000;

interface Props {
  citations: DocQaCitation[];
}

/** 位置副标题：「第 N 页 · 章节名」。两段都缺 ⇒ null（不渲染副标题行）。 */
function buildLocationSubtitle(
  citation: DocQaCitation,
  pageLabel: (page: number) => string,
): string | null {
  const parts: string[] = [];
  if (typeof citation.pageNumber === "number") {
    parts.push(pageLabel(citation.pageNumber));
  }
  if (typeof citation.sectionName === "string" && citation.sectionName.length > 0) {
    parts.push(citation.sectionName);
  }
  return parts.length > 0 ? parts.join(" · ") : null;
}

export function DocumentQaCitationList({ citations }: Props) {
  const { t } = useTranslation();

  /** 打开引用源件（新窗口 inline）。
   *
   * ⚠️ 必须直调 ``/source``（Task 2 硬验收项）：``/preview`` 对 PDF/图片 302 到
   * ``/source`` 时会**丢弃 query 参数** ⇒ 给 /preview 加 versionId 会静默返回当前版
   * （不报错、版本错）。⇒ 统一走 fetchDocumentSource（打 ``/source``、带鉴权）。
   *
   * ⚠️ 也不能 window.open 裸路径：source 端点要 Bearer（裸 URL 会被后端判
   * 「请先登录」，见 fetchDocumentSource 注释）⇒ 与全仓「取 blob 再开」同一形态。
   */
  const openCitationSource = async (citation: DocQaCitation): Promise<void> => {
    try {
      // versionId 非 null ⇒ 按引用当时版本取；null/undefined ⇒ 当前版（现状行为）
      const { url, filename, revoke } = await fetchDocumentSource(
        citation.document_id,
        "inline",
        citation.versionId ?? undefined,
      );
      const opened = window.open(url, "_blank");
      if (!opened) {
        // 弹窗被拦 ⇒ 退化成下载（与 DocumentsPage.handleOpenSource 同口径；
        // 文件名用 fetchDocumentSource 返回的 filename，不硬编码）
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
      }
      window.setTimeout(() => revoke(), BLOB_REVOKE_DELAY_MS);
    } catch {
      // handled by interceptor
    }
  };

  if (!citations.length) return null;
  return (
    <div className="doc-qa-citation-list">
      {citations.map((c) => {
        const location = buildLocationSubtitle(c, (page) => t("docQaCitation.page", { page }));
        return (
          <Card
            key={c.id}
            size="small"
            title={
              <span>
                <a
                  className="doc-qa-citation-link"
                  href="#"
                  title={t("docQaCitation.openSource")}
                  aria-label={t("docQaCitation.openSourceAria", { name: c.document_name })}
                  onClick={(e) => {
                    e.preventDefault();
                    void openCitationSource(c);
                  }}
                >
                  <span className="doc-qa-citation-id">[{c.id}]</span> {c.document_name}
                </a>
                {c.versionId != null && (
                  <Tag
                    className="doc-qa-citation-version"
                    data-testid="doc-qa-citation-version"
                    title={t("docQaCitation.versionBadgeTitle", { versionId: c.versionId })}
                  >
                    {t("docQaCitation.versionBadge", { versionId: c.versionId })}
                  </Tag>
                )}
              </span>
            }
            extra={<span className="doc-qa-citation-score">{(c.score * 100).toFixed(1)}%</span>}
            style={{ marginBottom: 8 }}
            data-citation-id={c.id}
          >
            {location !== null && (
              <div
                className="doc-qa-citation-location"
                data-testid="doc-qa-citation-location"
                style={{ fontSize: 12, color: "var(--color-text-secondary, #888)", marginBottom: 4 }}
              >
                {location}
              </div>
            )}
            <Paragraph ellipsis={{ rows: 4, expandable: true, symbol: "展开" }} style={{ marginBottom: 0, fontSize: 13 }}>
              {c.chunk_text}
            </Paragraph>
          </Card>
        );
      })}
    </div>
  );
}
