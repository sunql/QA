import { describe, expect, it } from "vitest";
import { applyAnchorHighlight } from "../pages/DocumentPreviewPage";

function makeDoc(html: string): Document {
  return new DOMParser().parseFromString(html, "text/html");
}

describe("applyAnchorHighlight", () => {
  it("目标存在 ⇒ 加高亮 class 并注入样式", () => {
    const doc = makeDoc('<html><head></head><body><p id="blk-0002">命中</p></body></html>');
    const scrolled: string[] = [];
    const target = doc.getElementById("blk-0002");
    expect(target).not.toBeNull();
    if (target) {
      target.scrollIntoView = () => scrolled.push("blk-0002");
    }
    expect(applyAnchorHighlight(doc, "blk-0002")).toBe(true);
    expect(target?.classList.contains("doc-anchor-highlight")).toBe(true);
    expect(doc.head.textContent).toContain(".doc-anchor-highlight");
    expect(scrolled).toEqual(["blk-0002"]);
  });

  it("目标不存在 ⇒ 返回 false，不抛错", () => {
    const doc = makeDoc("<html><head></head><body></body></html>");
    expect(applyAnchorHighlight(doc, "blk-9999")).toBe(false);
  });

  it("空锚点 ⇒ 返回 false", () => {
    const doc = makeDoc("<html><head></head><body></body></html>");
    expect(applyAnchorHighlight(doc, "")).toBe(false);
  });
});
