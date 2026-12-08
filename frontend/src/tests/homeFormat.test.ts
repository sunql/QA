import { describe, expect, it } from "vitest";
import {
  formatCount,
  formatDueLabel,
  formatPercent,
  formatRelativeTime,
} from "../components/home/homeFormat";
import { enUS, zhCN } from "../i18n";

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

  it("formatRelativeTime null/非法 ⇒ unknown token", () => {
    expect(formatRelativeTime(null)).toEqual({ key: "home.format.unknown" });
    expect(formatRelativeTime("not-a-date")).toEqual({
      key: "home.format.unknown",
    });
  });

  it("formatRelativeTime 返回键名 + 参数（不硬编码中文）", () => {
    const now = Date.now();
    expect(formatRelativeTime(new Date(now).toISOString())).toEqual({
      key: "home.format.today",
    });
    expect(
      formatRelativeTime(new Date(now - 1.5 * 86_400_000).toISOString()),
    ).toEqual({ key: "home.format.yesterday" });
    expect(
      formatRelativeTime(new Date(now - 3.5 * 86_400_000).toISOString()),
    ).toEqual({ key: "home.format.daysAgo", params: { n: 3 } });
  });

  it("formatDueLabel null/非法 ⇒ noDueDate token", () => {
    expect(formatDueLabel(null)).toEqual({ key: "home.format.noDueDate" });
    expect(formatDueLabel("not-a-date")).toEqual({
      key: "home.format.noDueDate",
    });
  });

  it("formatDueLabel 返回键名 + 参数（剩 N 天 / 今天到期 / 已逾期）", () => {
    const now = Date.now();
    expect(
      formatDueLabel(new Date(now + 3.5 * 86_400_000).toISOString()),
    ).toEqual({ key: "home.format.dueInDays", params: { n: 4 } });
    expect(formatDueLabel(new Date(now).toISOString())).toEqual({
      key: "home.format.dueToday",
    });
    expect(
      formatDueLabel(new Date(now - 2.5 * 86_400_000).toISOString()),
    ).toEqual({ key: "home.format.overdueDays", params: { n: 2 } });
  });
});

describe("home.format i18n 键集（中英一致）", () => {
  const KEYS = [
    "unknown",
    "today",
    "yesterday",
    "daysAgo",
    "noDueDate",
    "dueInDays",
    "dueToday",
    "overdueDays",
  ] as const;

  for (const key of KEYS) {
    it(`zh-CN / en-US 都覆盖 home.format.${key}`, () => {
      expect(zhCN.home.format[key]).toBeTruthy();
      expect(enUS.home.format[key]).toBeTruthy();
    });
  }

  it("en-US 相对时间/到期文案不是中文", () => {
    expect(enUS.home.format.today).toBe("Today");
    expect(enUS.home.format.daysAgo).toBe("{n} days ago");
    expect(enUS.home.format.overdueDays).toBe("Overdue by {n} days");
  });
});
