import { useEffect, useRef, useState } from "react";
import { Spin, Typography } from "antd";
import { useLocation } from "react-router-dom";
import { fetchDocumentPreviewHtml } from "../api/document";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";

const { Text } = Typography;
const HIGHLIGHT_CLASS = "doc-anchor-highlight";
const HIGHLIGHT_STYLE = `.${HIGHLIGHT_CLASS}{background:#fff7b2;box-shadow:0 0 0 2px #faad14;border-radius:3px;scroll-margin-top:24px}`;

/**
 * 在 iframe 文档内滚动到锚点并加高亮。
 *
 * 目标不存在 / 锚点为空 ⇒ 返回 false（整篇预览照常可看，不抛错）。
 */
export function applyAnchorHighlight(frameDoc: Document, anchorId: string): boolean {
  if (!anchorId) return false;
  const target = frameDoc.getElementById(anchorId);
  if (!target) return false;
  const style = frameDoc.createElement("style");
  style.textContent = HIGHLIGHT_STYLE;
  frameDoc.head.appendChild(style);
  target.classList.add(HIGHLIGHT_CLASS);
  target.scrollIntoView({ block: "center" });
  return true;
}

/**
 * 文档预览页：走 httpClient 带 Bearer 取回渲染 HTML，再用 iframe 展示。
 *
 * PDF/图片不在本页路径（引用分流时直接开原件）；本页只处理可高亮格式。
 * `#blk-*` hash 由本页在 iframe onLoad 时手动定位（srcDoc 的 iframe 不会
 * 自动响应父页面 hash）。
 */
export default function DocumentPreviewPage() {
  const { t } = useTranslation();
  const location = useLocation();
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [html, setHtml] = useState("");
  const [error, setError] = useState<string | null>(null);
  const params = new URLSearchParams(location.search);
  const documentKey = params.get("documentKey") ?? "";
  const versionIdText = params.get("versionId");
  const versionId = versionIdText !== null && versionIdText !== "" ? Number(versionIdText) : undefined;
  const anchorId = location.hash.replace(/^#/, "");

  useEffect(() => {
    if (!documentKey) {
      setError(t("documentPreviewPage.missingKey"));
      return;
    }
    let cancelled = false;
    fetchDocumentPreviewHtml(documentKey, versionId)
      .then((value) => {
        if (cancelled) return;
        if (!value) setError(t("documentPreviewPage.loadFailed"));
        else setHtml(value);
      })
      .catch(() => {
        if (!cancelled) setError(t("documentPreviewPage.loadFailed"));
      });
    return () => {
      cancelled = true;
    };
  }, [documentKey, versionId, t]);

  const onFrameLoad = (): void => {
    const frameDoc = frameRef.current?.contentDocument;
    if (frameDoc && anchorId) applyAnchorHighlight(frameDoc, anchorId);
  };

  return (
    <div>
      <PageHeader title={t("documentPreviewPage.title")} />
      {error !== null && <Text type="danger">{error}</Text>}
      {error === null && html === "" && <Spin />}
      {html !== "" && (
        <iframe
          ref={frameRef}
          title={t("documentPreviewPage.frameTitle")}
          sandbox="allow-same-origin"
          srcDoc={html}
          onLoad={onFrameLoad}
          style={{ width: "100%", height: "calc(100vh - 140px)", border: 0 }}
        />
      )}
    </div>
  );
}
