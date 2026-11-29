/** 暗色语义色对比度守卫（WCAG AA：正文 ≥ 4.5:1）。
 *
 * 暗色底 #0f172a 上，旧的 error #dc2626（3.70:1）与 info #0284c7（4.40:1）
 * 均未达标；Task 07 调亮为 #f87171 / #38bdf8，success/warning 维持原值。
 */
import { describe, expect, it } from "vitest";

import { DARK_TOKEN } from "./tokens";

const WCAG_AA_MIN_RATIO = 4.5;

/** sRGB 通道 → 相对亮度（WCAG 2.2 §relative luminance）。 */
function relativeLuminance(hex: string): number {
  const channels = hex
    .replace("#", "")
    .match(/.{2}/g)
    ?.map((channel) => parseInt(channel, 16) / 255) ?? [];
  const linear = channels.map((channel) =>
    channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrastRatio(foreground: string, background: string): number {
  const lighter = Math.max(
    relativeLuminance(foreground),
    relativeLuminance(background),
  );
  const darker = Math.min(
    relativeLuminance(foreground),
    relativeLuminance(background),
  );
  return (lighter + 0.05) / (darker + 0.05);
}

describe("DARK_TOKEN 语义色对比度", () => {
  it("error / info 使用调亮后的新色值", () => {
    expect(DARK_TOKEN.colorError).toBe("#f87171");
    expect(DARK_TOKEN.colorInfo).toBe("#38bdf8");
  });

  it.each([
    ["success", DARK_TOKEN.colorSuccess],
    ["warning", DARK_TOKEN.colorWarning],
    ["error", DARK_TOKEN.colorError],
    ["info", DARK_TOKEN.colorInfo],
  ])("%s 与暗色底 #0f172a 的对比度 ≥ 4.5:1", (_name, color) => {
    expect(contrastRatio(color, DARK_TOKEN.colorBgBase)).toBeGreaterThanOrEqual(
      WCAG_AA_MIN_RATIO,
    );
  });
});
