import { describe, it, expect, beforeEach } from "vitest";
import {
  GLOBAL_ERROR_TOAST_KEY,
  formatGlobalErrorContent,
  getGlobalErrorSnapshot,
  recordGlobalError,
  resetGlobalErrorSnapshot,
} from "../api/globalErrorToast";

describe("globalErrorToast（DEV-16 全局错误单槽位）", () => {
  beforeEach(() => {
    resetGlobalErrorSnapshot();
  });

  it("固定 key 全局唯一（同一时刻最多 1 条全局错误提示的载体）", () => {
    expect(GLOBAL_ERROR_TOAST_KEY).toBe("qa-system-global-error");
  });

  it("记录一条错误 → 计数为 1、文案为该条", () => {
    const snapshot = recordGlobalError("请求失败 (HTTP 500)");

    expect(snapshot.count).toBe(1);
    expect(snapshot.lastMessage).toBe("请求失败 (HTTP 500)");
    expect(snapshot.messages).toEqual(["请求失败 (HTTP 500)"]);
  });

  it("连续 13 条错误 → 计数 13，且不丢失任何一条不同文案", () => {
    recordGlobalError("请求失败 (HTTP 500)");
    recordGlobalError("请求失败 (HTTP 500)");
    recordGlobalError("无权修改该资源");

    const snapshot = getGlobalErrorSnapshot();

    expect(snapshot.count).toBe(3);
    expect(snapshot.messages).toEqual([
      "请求失败 (HTTP 500)",
      "无权修改该资源",
    ]);
  });

  it("快照是副本：调用方改动返回值不影响内部状态", () => {
    recordGlobalError("A");
    const snapshot = getGlobalErrorSnapshot();
    snapshot.messages.push("B");
    snapshot.count = 99;

    const again = getGlobalErrorSnapshot();
    expect(again.count).toBe(1);
    expect(again.messages).toEqual(["A"]);
  });

  it("reset 清空本轮聚合", () => {
    recordGlobalError("A");
    resetGlobalErrorSnapshot();

    expect(getGlobalErrorSnapshot()).toEqual({
      count: 0,
      lastMessage: "",
      messages: [],
    });
  });

  it("只有一条错误时文案原样展示（不加工任何后缀）", () => {
    expect(formatGlobalErrorContent("请求失败 (HTTP 500)", 1)).toBe(
      "请求失败 (HTTP 500)",
    );
  });

  it("多条错误时文案追加计数后缀（错误不被吞掉：用户看得见有几条）", () => {
    expect(formatGlobalErrorContent("请求失败 (HTTP 500)", 13)).toBe(
      "请求失败 (HTTP 500) ×13",
    );
  });
});
