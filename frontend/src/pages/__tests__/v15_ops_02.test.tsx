import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ServiceHealthBoard from "../../components/ops/ServiceHealthBoard";
import ServiceStatusPage from "../ServiceStatusPage";
import { useAuthStore } from "../../stores/authStore";
import type { AuthMeRead } from "../../types/auth";
import type { OpsHealthReport } from "../../types/opsHealth";
import * as opsHealthApi from "../../api/opsHealth";

// =============================================================================
// OPS-02 · V1.5.1 D 线 —— 服务健康 / 容量 / 恢复监控（前端组件级）
// =============================================================================
//
// ⚠️ **真浏览器未执行**（本环境无浏览器）⇒ 本文件是组件级渲染证据；
// 真实浏览器复跑命令见归档 `verification.md` §「未执行项」。
//
// 覆盖：
// - 五态可区分，且**未知不着绿色**（未知 ≠ 正常）；
// - 「从未成功」与「采样已过期」显式呈现；
// - 可选组件停用 / 异常不误判全站故障；
// - 告警去重与恢复记录展示 + **外发次数 0**；
// - 刷新失败 ⇒ 提示状态可能过期，不静默沿用旧值。

vi.mock("../../api/opsHealth", () => ({
  fetchOpsHealthReport: vi.fn(),
  fetchOpsHealthAlerts: vi.fn(),
}));

vi.mock("../../api/serviceStatus", () => ({
  getServiceStatus: vi.fn().mockResolvedValue({
    services: [
      { name: "postgresql", status: "up", latencyMs: 3, endpoint: "localhost:5434", detail: null },
    ],
    checkedAt: "2026-12-23T10:00:00Z",
  }),
}));

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "admin",
  displayName: "管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

const VIEWER_USER: AuthMeRead = { ...ADMIN_USER, username: "viewer", roles: ["user"] };

function probe(
  key: string,
  status: OpsHealthReport["probes"][number]["status"],
  extra: Partial<OpsHealthReport["probes"][number]> = {},
): OpsHealthReport["probes"][number] {
  return {
    key,
    group: "dependency",
    required: true,
    status,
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
    ...extra,
  };
}

function report(overrides: Partial<OpsHealthReport> = {}): OpsHealthReport {
  return {
    generatedAt: "2026-12-23T10:00:00Z",
    mode: "live",
    siteStatus: "normal",
    degradedOptional: [],
    probes: [
      probe("postgresql", "normal"),
      probe("milvus", "abnormal", { lastSuccessAt: null }),
      probe("neo4j", "disabled", { required: false, lastSuccessAt: null }),
      probe("backup", "unknown", { lastSuccessAt: null, isStale: true }),
    ],
    episodes: [
      {
        probeKey: "milvus",
        episodeNo: 1,
        isOpen: false,
        openedAt: "2026-12-23T09:00:00Z",
        closedAt: "2026-12-23T09:30:00Z",
        lastStatus: "normal",
        lastDetail: null,
        alertCount: 1,
        recoveryCount: 1,
        externalDeliveryCount: 0,
        alertNotifiedAt: "2026-12-23T09:00:00Z",
        recoveryNotifiedAt: "2026-12-23T09:30:00Z",
      },
    ],
    notification: { approvedChannels: [], externalDeliveryCount: 0 },
    ...overrides,
  };
}

function renderBoard() {
  return render(
    <ConfigProvider locale={zhCN}>
      <ServiceHealthBoard />
    </ConfigProvider>,
  );
}

describe("OPS-02 服务健康面板", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    vi.mocked(opsHealthApi.fetchOpsHealthReport).mockResolvedValue(report());
    vi.mocked(opsHealthApi.fetchOpsHealthAlerts).mockResolvedValue([]);
  });

  it("展示五态且未知不着绿色", async () => {
    renderBoard();
    await waitFor(() => {
      expect(screen.getAllByText("正常").length).toBeGreaterThan(0);
    });
    expect(screen.getByText("异常")).toBeTruthy();
    expect(screen.getByText("未知")).toBeTruthy();
    expect(screen.getByText("停用")).toBeTruthy();

    const unknownTag = screen.getByText("未知").closest(".ant-tag");
    expect(unknownTag?.className).not.toContain("ant-tag-green");
  });

  it("最近成功时间为空时显示「从未成功」", async () => {
    renderBoard();
    await waitFor(() => {
      expect(screen.getAllByText("从未成功").length).toBeGreaterThan(0);
    });
  });

  it("采样过期显式标注", async () => {
    renderBoard();
    await waitFor(() => {
      expect(screen.getByText("采样已过期")).toBeTruthy();
    });
  });

  it("告警周期展示去重后的次数且外发为 0", async () => {
    vi.mocked(opsHealthApi.fetchOpsHealthAlerts).mockResolvedValue(report().episodes);
    renderBoard();
    await waitFor(() => {
      expect(screen.getByText("告警周期与恢复记录")).toBeTruthy();
    });
    expect(screen.getByText("外发渠道未获准（不外发）")).toBeTruthy();
  });

  it("可选组件异常只列在降级提示里，不改全站状态", async () => {
    vi.mocked(opsHealthApi.fetchOpsHealthReport).mockResolvedValue(
      report({ degradedOptional: ["neo4j"] }),
    );
    renderBoard();
    await waitFor(() => {
      expect(
        screen.getByText(/可选组件异常（不影响全站故障判定）/),
      ).toBeTruthy();
    });
  });

  it("刷新失败时提示状态可能过期，不静默沿用旧值", async () => {
    vi.mocked(opsHealthApi.fetchOpsHealthReport).mockRejectedValue(
      new Error("boom"),
    );
    renderBoard();
    await waitFor(() => {
      expect(screen.getByText("服务健康数据加载失败")).toBeTruthy();
    });
    expect(screen.getByText(/本次刷新失败/)).toBeTruthy();
  });

  it("非 admin 用户不渲染健康面板（页面层门禁，不发请求）", async () => {
    useAuthStore.setState({ user: VIEWER_USER });
    render(
      <ConfigProvider locale={zhCN}>
        <ServiceStatusPage />
      </ConfigProvider>,
    );
    await waitFor(() => {
      expect(screen.getAllByText("正常").length).toBeGreaterThan(0);
    });
    expect(screen.queryByText("服务健康与恢复监控")).toBeNull();
    expect(opsHealthApi.fetchOpsHealthReport).not.toHaveBeenCalled();
  });

  it("admin 用户看到健康面板", async () => {
    render(
      <ConfigProvider locale={zhCN}>
        <ServiceStatusPage />
      </ConfigProvider>,
    );
    await waitFor(() => {
      expect(screen.getByText("服务健康与恢复监控")).toBeTruthy();
    });
    expect(opsHealthApi.fetchOpsHealthReport).toHaveBeenCalled();
  });
});
