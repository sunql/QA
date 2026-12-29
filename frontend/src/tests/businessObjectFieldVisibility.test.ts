/**
 * DEV-20 · 视角 ⇒ 字段作用域（纯函数单测）。
 *
 * 关键不变量：**只收窄，不放宽** —— 未知 / 无视角仍是技术口径（技术字段可见）。
 */
import { describe, expect, it } from "vitest";

import {
  isTechnicalFieldVisible,
  resolveBusinessObjectFieldScope,
} from "../pages/business-object/businessObjectFieldVisibility";

describe("DEV-20 · 业务对象字段可见性", () => {
  it("业务视角 ⇒ business 作用域（技术字段不可见）", () => {
    const scope = resolveBusinessObjectFieldScope("business");
    expect(scope).toBe("business");
    expect(isTechnicalFieldVisible(scope)).toBe(false);
  });

  it("技术视角 ⇒ technical 作用域（技术字段可见，不收窄技术视角）", () => {
    const scope = resolveBusinessObjectFieldScope("technical");
    expect(scope).toBe("technical");
    expect(isTechnicalFieldVisible(scope)).toBe(true);
  });

  it("无视角 / 未知视角 ⇒ technical（保持旧壳技术列表，只在业务视角收窄）", () => {
    expect(resolveBusinessObjectFieldScope(null)).toBe("technical");
    expect(resolveBusinessObjectFieldScope(undefined)).toBe("technical");
    expect(resolveBusinessObjectFieldScope("")).toBe("technical");
    expect(resolveBusinessObjectFieldScope("unknown")).toBe("technical");
  });
});
