/** NAV-09 · shell.warnings 开发期诊断消费（不展示给用户）测试。 */
import { describe, expect, it, vi } from "vitest";

import {
  NAVIGATION_WARNINGS_LOG_TAG,
  reportNavigationWarnings,
} from "../navigation/navigationDiagnostics";

describe("NAV-09 navigationDiagnostics", () => {
  it("有 warnings 时通过诊断通道记录一次（含 tag 与原数组）", () => {
    const warnings = [
      { code: "item.bad", reason: "DUPLICATE_CODE" },
      { code: "section.old", reason: "OUTSIDE_CENTER" },
    ];
    const logger = vi.fn();
    reportNavigationWarnings(warnings, logger);
    expect(logger).toHaveBeenCalledTimes(1);
    expect(logger).toHaveBeenCalledWith(NAVIGATION_WARNINGS_LOG_TAG, warnings);
  });

  it("空/缺失 warnings 不产生诊断日志", () => {
    const logger = vi.fn();
    reportNavigationWarnings([], logger);
    reportNavigationWarnings(null, logger);
    reportNavigationWarnings(undefined, logger);
    expect(logger).not.toHaveBeenCalled();
  });

  it("默认使用 console.warn 渠道", () => {
    const spy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    reportNavigationWarnings([{ code: "item.x", reason: "UNKNOWN_FLAG" }]);
    expect(spy).toHaveBeenCalledTimes(1);
    spy.mockRestore();
  });
});
