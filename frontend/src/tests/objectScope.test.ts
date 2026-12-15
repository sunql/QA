/** 对象范围工具（ONT-02.T03）单测。 */
import { describe, it, expect } from "vitest";
import {
  GLOBAL_SCOPE_KEY,
  isInScope,
  scopeKeyOf,
  scopeSetOf,
} from "../components/ontology/objectScope";

describe("objectScope", () => {
  it("scopeKeyOf 返回全局哨兵（undefined 范围）", () => {
    expect(scopeKeyOf(undefined)).toBe(GLOBAL_SCOPE_KEY);
  });

  it("scopeKeyOf 与顺序无关（切换顺序不触发重置）", () => {
    expect(scopeKeyOf([3, 1, 2])).toBe(scopeKeyOf([1, 2, 3]));
    expect(scopeKeyOf([1, 2])).not.toBe(scopeKeyOf([1, 3]));
  });

  it("scopeSetOf(undefined) ⇒ null（全局模式）", () => {
    expect(scopeSetOf(undefined)).toBeNull();
    expect(scopeSetOf([1, 2])).toEqual(new Set([1, 2]));
  });

  it("isInScope：全局模式恒真", () => {
    expect(isInScope([99], null)).toBe(true);
    expect(isInScope([], null)).toBe(true);
  });

  it("isInScope：任一命中即在范围内", () => {
    const scope = new Set([1, 2]);
    expect(isInScope([2], scope)).toBe(true);
    expect(isInScope([3, 1], scope)).toBe(true);
    expect(isInScope([3], scope)).toBe(false);
    expect(isInScope([], scope)).toBe(false);
  });
});
