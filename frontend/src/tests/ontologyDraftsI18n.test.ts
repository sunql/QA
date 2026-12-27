/** 草稿管理 i18n 双语键集对等 + 枚举中文标签齐全（C5 · ONT-10）。 */

import { describe, expect, it } from "vitest";
import { enUS, zhCN } from "../i18n";

function leafKeys(obj: unknown, prefix = ""): string[] {
  if (obj === null || typeof obj !== "object") return [prefix];
  const out: string[] = [];
  for (const [key, value] of Object.entries(obj as Record<string, unknown>)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (value !== null && typeof value === "object") {
      out.push(...leafKeys(value, path));
    } else {
      out.push(path);
    }
  }
  return out.sort();
}

describe("ontologyDrafts i18n", () => {
  it("zh-CN 与 en-US 的 ontologyDrafts 键集完全一致且无空值", () => {
    const zhKeys = leafKeys(zhCN.ontologyDrafts, "ontologyDrafts");
    const enKeys = leafKeys(enUS.ontologyDrafts, "ontologyDrafts");
    expect(enKeys).toEqual(zhKeys);
    expect(zhKeys.length).toBeGreaterThan(80);
    for (const key of zhKeys) {
      expect(key).toBeTruthy();
    }
  });

  it("状态 / 类型 / 操作 / 投影目标 / 来源枚举都有中文标签", () => {
    for (const status of [
      "DRAFT",
      "APPROVED",
      "PUBLISHING",
      "PUBLISHED",
      "REJECTED",
      "REVOKED",
    ] as const) {
      expect(zhCN.ontologyDrafts.status[status]).toBeTruthy();
      expect(enUS.ontologyDrafts.status[status]).toBeTruthy();
      expect(zhCN.ontologyDrafts.statusHint[status]).toBeTruthy();
    }
    for (const kind of ["CLASS", "PROPERTY", "DOCUMENT_RELATION", "SEMANTIC_RELATION"] as const) {
      expect(zhCN.ontologyDrafts.kind[kind]).toBeTruthy();
    }
    for (const op of ["CREATE", "UPDATE", "DELETE"] as const) {
      expect(zhCN.ontologyDrafts.operation[op]).toBeTruthy();
    }
    for (const target of ["DOCUMENT_RELATION", "SEMANTIC_RELATION", "GRAPH", "VECTOR"] as const) {
      expect(zhCN.ontologyDrafts.projectionTarget[target]).toBeTruthy();
      expect(zhCN.ontologyDrafts.projectionStatus.MISSING).toBeTruthy();
    }
    expect(zhCN.forms.ontology.tabs.drafts).toBe("草稿管理");
    expect(enUS.forms.ontology.tabs.drafts).toBeTruthy();
  });
});
