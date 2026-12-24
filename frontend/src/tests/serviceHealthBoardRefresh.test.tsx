/** OPS-02 · 服务健康面板的**刷新按钮**补测。
 *
 * 既有 `pages/__tests__/v15_ops_02.test.tsx` 覆盖的是**展示口径**（五态配色 /
 * 从未成功 / 采样过期 / 告警去重 / 降级提示）。本文件补的是面板右上角
 * 「刷新」按钮 ⇒ 重新拉一次报告与告警。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ServiceHealthBoard from "../components/ops/ServiceHealthBoard";
import type { OpsHealthReport } from "../types/opsHealth";
import * as opsHealthApi from "../api/opsHealth";

vi.mock("../api/opsHealth", () => ({
  fetchOpsHealthReport: vi.fn(),
  fetchOpsHealthAlerts: vi.fn(),
}));

function report(): OpsHealthReport {
  return {
    generatedAt: "2026-12-23T10:00:00Z",
    mode: "live",
    siteStatus: "normal",
    degradedOptional: [],
    probes: [
      {
        key: "postgresql",
        group: "dependency",
        required: true,
        status: "normal",
        latencyMs: 12,
        value: null,
        detail: null,
        lastSuccessAt: "2026-12-23T10:00:00Z",
        sampleAgeSeconds: 5,
        isStale: false,
        threshold: null,
        thresholdUnit: "",
        thresholdSource: "建议值（待确认）",
        remediation: "检查依赖连通性",
        owner: "平台运维",
        description: "测试探针",
      },
    ],
    episodes: [],
    notification: { approvedChannels: [], externalDeliveryCount: 0 },
  };
}

describe("ServiceHealthBoard · 刷新", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(opsHealthApi.fetchOpsHealthReport).mockResolvedValue(report());
    vi.mocked(opsHealthApi.fetchOpsHealthAlerts).mockResolvedValue([]);
  });

  it("点「刷新」重新拉取健康报告与告警", async () => {
    render(
      <ConfigProvider locale={zhCN}>
        <ServiceHealthBoard />
      </ConfigProvider>,
    );

    await waitFor(() =>
      expect(opsHealthApi.fetchOpsHealthReport).toHaveBeenCalledTimes(1),
    );

    // antd 会给**两字中文按钮**中间插空格（"刷 新"）⇒ 用正则匹配。
    await userEvent.click(screen.getByRole("button", { name: /刷\s*新/ }));

    await waitFor(() =>
      expect(opsHealthApi.fetchOpsHealthReport).toHaveBeenCalledTimes(2),
    );
    expect(opsHealthApi.fetchOpsHealthAlerts).toHaveBeenCalledTimes(2);
  });
});
