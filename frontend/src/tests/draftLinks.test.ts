/** 草稿链接与键校验（utils/draftLinks）：RULE / 候选号 / 术语号不得当 draftKey。 */

import { describe, expect, it } from "vitest";
import {
  buildDraftManagementPath,
  buildSemanticReleasePath,
  isKnowledgeDraftKey,
} from "../utils/draftLinks";

describe("utils/draftLinks", () => {
  it("真知识草稿键通过校验", () => {
    for (const key of ["ont08-7", "ont09-abc123", "ont07-canvas-1700000", "c5-test"]) {
      expect(isKnowledgeDraftKey(key)).toBe(true);
    }
  });

  it("rule: / term: / 候选号 / 术语号 / 命名空间引用一律拒绝", () => {
    for (const value of [
      "rule:ORDER_APPROVAL@2",
      "rule-PUR-1",
      "term:成本降低金额",
      "term-1",
      "candidate:7",
      "7",
      "42",
      "anything:with-colon",
      "x@1",
      "",
      " x ",
      "a".repeat(65),
      null,
      undefined,
      123,
    ]) {
      expect(isKnowledgeDraftKey(value)).toBe(false);
    }
  });

  it("统一链接：草稿键编码、releaseId 编码", () => {
    expect(buildDraftManagementPath("ont08-7")).toBe(
      "/ontology?tab=drafts&draftKey=ont08-7",
    );
    expect(buildDraftManagementPath("a/b c")).toBe(
      "/ontology?tab=drafts&draftKey=a%2Fb%20c",
    );
    expect(buildSemanticReleasePath(12)).toBe("/semantic-release?releaseId=12");
  });
});
