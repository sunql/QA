import { describe, expect, it } from "vitest";
import {
  formatCount,
  formatDueLabel,
  formatPercent,
  formatRelativeTime,
} from "../components/home/homeFormat";

describe("homeFormat", () => {
  it("formatCount 千分位", () => {
    expect(formatCount(1204)).toBe("1,204");
    expect(formatCount(0)).toBe("0");
  });

  it("formatPercent 入参已是百分数，不得再 ×100", () => {
    expect(formatPercent(null)).toBe("—");
    // 到货率 82.5 就是 82.5%（回归 8250% 地雷）
    expect(formatPercent(82.5)).toBe("82.5%");
    expect(formatPercent(0)).toBe("0.0%");
    expect(formatPercent(Number.NaN)).toBe("—");
  });

  it("formatRelativeTime null/非法 ⇒ 破折号", () => {
    expect(formatRelativeTime(null)).toBe("—");
    expect(formatRelativeTime("not-a-date")).toBe("—");
  });

  it("formatRelativeTime 相对天", () => {
    const now = Date.now();
    expect(formatRelativeTime(new Date(now).toISOString())).toBe("今天");
    expect(
      formatRelativeTime(new Date(now - 1.5 * 86_400_000).toISOString()),
    ).toBe("昨天");
    expect(
      formatRelativeTime(new Date(now - 3.5 * 86_400_000).toISOString()),
    ).toBe("3 天前");
  });

  it("formatDueLabel null/非法 ⇒ 无期限", () => {
    expect(formatDueLabel(null)).toBe("无期限");
    expect(formatDueLabel("not-a-date")).toBe("无期限");
  });

  it("formatDueLabel 剩 N 天 / 今天到期 / 已逾期", () => {
    const now = Date.now();
    expect(
      formatDueLabel(new Date(now + 3.5 * 86_400_000).toISOString()),
    ).toBe("剩 4 天");
    expect(formatDueLabel(new Date(now).toISOString())).toBe("今天到期");
    expect(
      formatDueLabel(new Date(now - 2.5 * 86_400_000).toISOString()),
    ).toBe("已逾期 2 天");
  });
});
