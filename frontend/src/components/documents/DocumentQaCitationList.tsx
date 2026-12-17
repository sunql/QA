import { useEffect, useState } from "react";
import { Button, Card, Tag, Typography } from "antd";
import { useTranslation } from "../../i18n";
import {
  fetchDocumentImages,
  fetchDocumentPreviewAnchors,
  fetchDocumentSource,
  fetchImageBlob,
  isHighlightableDocument,
} from "../../api/document";
import type { DocQaCitation, DocumentImageObject } from "../../types/document";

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

interface CitationImageBadgeProps {
  documentId: string;
  versionId?: number | null;
  blockIds?: string[];
}

/** 按块链拉取命中图片；失败 / 无块链 ⇒ 空数组（「含图」是增强信息）。 */
function useCitationImages(
  documentId: string,
  versionId: number | null | undefined,
  wanted: string,
): DocumentImageObject[] {
  const [images, setImages] = useState<DocumentImageObject[]>([]);

  useEffect(() => {
    if (!documentId || !wanted) {
      setImages([]);
      return;
    }
    let cancelled = false;
    void fetchDocumentImages(documentId, versionId ?? undefined, wanted.split(","))
      .then((rows) => {
        if (cancelled) return;
        // 空结果且当前也为空 ⇒ 复用原引用（React 按 Object.is 跳过更新）
        setImages((prev) => (rows.length === 0 && prev.length === 0 ? prev : rows));
      })
      .catch(() => {
        // 失败降级为「不显示含图」；具体错误由 httpClient 拦截器处理
        if (!cancelled) setImages((prev) => (prev.length === 0 ? prev : []));
      });
    return () => {
      cancelled = true;
    };
  }, [documentId, versionId, wanted]);

  return images;
}

/**
 * 引用块链命中图片对象 ⇒ 显示「含图」徽标并可打开原图。
 *
 * 原图端点要 Bearer ⇒ 走 `fetchImageBlob` 取 blob 再打开（不能裸 URL）。
 */
function CitationImageBadge({
  documentId,
  versionId,
  blockIds,
}: CitationImageBadgeProps) {
  const { t } = useTranslation();
  // 逗号串作依赖：父级每次渲染重建 blockIds 数组也不会触发重复请求
  const wanted = (blockIds ?? []).join(",");
  const images = useCitationImages(documentId, versionId, wanted);

  if (images.length === 0) return null;
  const firstImage = images[0];

  const openImage = async (): Promise<void> => {
    if (!firstImage.mediaUrl) return;
    try {
      const url = await fetchImageBlob(firstImage.mediaUrl);
      window.open(url, "_blank", "noopener");
      window.setTimeout(() => URL.revokeObjectURL(url), BLOB_REVOKE_DELAY_MS);
    } catch {
      // 错误已由 httpClient 拦截器提示
    }
  };

  return (
    <span className="doc-qa-citation-images" data-testid="doc-qa-citation-images">
      <Tag color="blue" style={{ marginInlineStart: 4 }}>
        {t("documents.citation.hasImage")} · {firstImage.pageNumber}
      </Tag>
      {firstImage.mediaUrl !== null && (
        <Button size="small" onClick={() => void openImage()}>
          {t("documents.citation.openImage")}
        </Button>
      )}
    </span>
  );
}

export function DocumentQaCitationList({ citations }: Props) {
  const { t } = useTranslation();

  /** 打开引用源件（新窗口）。
   *
   * 批 5d T2 分流（T1 设计裁决）：
   * - 可高亮格式（Office/TXT/MD/HTML）⇒ 打开前端 ``/preview`` 页（同源、可带
   *   ``#blk-*`` hash；blob URL 带 hash 会被浏览器丢弃）。
   * - PDF/图片 ⇒ 维持 ``/source`` 取 blob 再开原件。
   *
   * ⚠️ PDF/图片不能走 ``/preview`` 的 blob 分支：``/preview`` 对它们 302 到
   * ``/source``（后端已保留 ``versionId``，见 ``documents.py`` 的 302 分支），
   * 但 blob URL 带 query 会被浏览器丢弃 ⇒ 这条分支仍直调
   * ``fetchDocumentSource``（打 ``/source``、带鉴权、带 ``versionId``）。
   *
   * ⚠️ ``versionId`` 为 null（v1 检索态，引用**没有版本维度**）⇒ 打开的是
   * **当前版**，不是引用当时那一份 ⇒ 卡片上会显式标注「版本未知」，
   * 避免把最新版当成被引用的原文（P1-03.V1.3 A03.03）。
   *
   * ⚠️ 也不能 window.open 裸 source 路径：source 端点要 Bearer（裸 URL 会被
   * 后端判「请先登录」）⇒ 与全仓「取 blob 再开」同一形态。
   */
  const openCitationSource = async (citation: DocQaCitation): Promise<void> => {
    if (isHighlightableDocument(citation.document_name)) {
      // 锚点失败/为空 ⇒ 降级为整篇预览（不打断用户）
      let hash = "";
      try {
        const anchors = await fetchDocumentPreviewAnchors(
          citation.document_id,
          citation.versionId ?? undefined,
          citation.blockIds ?? [],
        );
        if (anchors.length > 0) hash = `#${anchors[0].anchorId}`;
      } catch {
        // 错误已由 httpClient 拦截器处理；整篇预览照常可看
      }
      const query = new URLSearchParams({ documentKey: citation.document_id });
      if (citation.versionId != null) query.set("versionId", String(citation.versionId));
      const previewUrl = `/preview?${query.toString()}${hash}`;
      const opened = window.open(previewUrl, "_blank");
      if (!opened) {
        // 弹窗被拦 ⇒ 当前窗口导航（hash 仍有效，用户仍能落到锚点）
        window.location.assign(previewUrl);
      }
      return;
    }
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
                {c.versionId != null ? (
                  <Tag
                    className="doc-qa-citation-version"
                    data-testid="doc-qa-citation-version"
                    title={t("docQaCitation.versionBadgeTitle", { versionId: c.versionId })}
                  >
                    {t("docQaCitation.versionBadge", { versionId: c.versionId })}
                  </Tag>
                ) : (
                  <Tag
                    className="doc-qa-citation-version-unknown"
                    data-testid="doc-qa-citation-version-unknown"
                    color="warning"
                    title={t("docQaCitation.versionUnknownBadgeTitle")}
                  >
                    {t("docQaCitation.versionUnknownBadge")}
                  </Tag>
                )}
              </span>
            }
            extra={<span className="doc-qa-citation-score">{(c.score * 100).toFixed(1)}%</span>}
            style={{ marginBottom: 8 }}
            data-citation-id={c.id}
          >
            <CitationImageBadge
              documentId={c.document_id}
              versionId={c.versionId}
              blockIds={c.blockIds}
            />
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
