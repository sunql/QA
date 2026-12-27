/** 本体治理面板的前端契约测试（ONT-03 · V1.4）。
 *
 * 覆盖：API 路径、404 ⇒ 新入口未启用、迟到响应不覆写当前对象（C10）、
 * 面板渲染（待办 / 差异 / 影响）与「影响未知 ⇒ 禁用激活」的服务端口径。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import i18n from "../i18n/i18n";
import {
  getObjectGovernancePanel,
  isGovernanceNotEnabled,
} from "../api/ontologyGovernance";
import { useObjectGovernance } from "../pages/object-workbench/useObjectGovernance";
import ObjectGovernancePanel from "../pages/object-workbench/ObjectGovernancePanel";
import { EXTRA_WORKBENCH_SECTIONS } from "../pages/object-workbench/objectWorkbenchSections";

const PANEL = {
  code: "PUR_ORDER_DETAIL",
  canMaintain: true,
  enabled: true,
  coverageNote: "已核验维度：对象 / 指标 / 语义关系",
  todos: [
    {
      kind: "RELEASE_VALIDATION",
      stableKey: "RELEASE_VALIDATION:7",
      recordId: 7,
      title: "语义发布 v2-draft",
      status: "DRAFT",
      source: "release",
      href: "/semantic-release?releaseId=7",
      ownerState: "ASSIGNED",
      owner: "ont03",
      updatedTime: null,
    },
  ],
  diff: {
    baselineReleaseId: 1,
    baselineVersion: "v1",
    candidateReleaseId: 7,
    candidateVersion: "v2-draft",
    candidateStatus: "DRAFT",
    changeCount: 1,
    breakingCount: 0,
    additiveCount: 1,
    cosmeticCount: 0,
    hasBreakingChanges: false,
    overallRiskLevel: "LOW",
    coveredSections: ["classes", "properties"],
    uncoveredSections: ["metrics", "kpis"],
    partial: true,
    changes: [
      {
        kind: "PROPERTY_UNIT_CHANGED",
        severity: "COSMETIC",
        riskLevel: "INFO",
        section: "properties",
        target: "PurOrderDetail.promisedDate",
        field: "unit",
        before: null,
        after: "天",
      },
    ],
    note: "差异按稳定字段键比较",
  },
  impact: {
    state: "UNKNOWN",
    blocksActivation: true,
    coveredDimensions: ["OBJECTS"],
    pendingDimensions: ["LISTS", "APPLICATIONS", "DOCUMENTS"],
    items: [],
    redactedCount: 2,
    detail: "影响面评估未能完成 ⇒ 按「影响未知」处理。",
  },
};

function renderWithI18n(node: React.ReactElement) {
  return render(
    <I18nextProvider i18n={i18n}>{node}</I18nextProvider>,
  );
}

describe("api/ontologyGovernance", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("面板端点用编码后的对象码", async () => {
    httpMock.get.mockResolvedValue({ data: PANEL });
    const result = await getObjectGovernancePanel("A/B");
    expect(httpMock.get).toHaveBeenCalledWith(
      "/ontology-governance/workbench/A%2FB",
    );
    expect(result.code).toBe("PUR_ORDER_DETAIL");
  });

  it("404 表示新入口未启用（不是错误）", () => {
    expect(isGovernanceNotEnabled({ response: { status: 404 } })).toBe(true);
    expect(isGovernanceNotEnabled({ response: { status: 500 } })).toBe(false);
    expect(isGovernanceNotEnabled(new Error("boom"))).toBe(false);
  });
});

describe("useObjectGovernance", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("迟到响应不得覆写当前对象（C10）", async () => {
    const resolvers: Array<(value: unknown) => void> = [];
    httpMock.get
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolvers.push(resolve);
          }),
      )
      .mockResolvedValueOnce({ data: { ...PANEL, code: "SECOND" } });

    const { rerender } = renderWithI18n(<HookProbe code="FIRST" />);
    rerender(
      <I18nextProvider i18n={i18n}>
        <HookProbe code="SECOND" />
      </I18nextProvider>,
    );

    await waitFor(() => {
      expect(hookResult?.panel?.code).toBe("SECOND");
    });
    // 第一个请求的迟到响应被丢弃（不得覆写当前对象）。
    resolvers[0]?.({ data: { ...PANEL, code: "FIRST" } });
    await waitFor(() => {
      expect(hookResult?.panel?.code).toBe("SECOND");
    });
  });

  it("404 ⇒ notEnabled（工作台回落原页面）", async () => {
    httpMock.get.mockRejectedValue({ response: { status: 404 } });
    renderWithI18n(<HookProbe code="PO" />);

    await waitFor(() => {
      expect(hookResult?.notEnabled).toBe(true);
    });
    expect(hookResult?.panel).toBeNull();
    expect(hookResult?.error).toBeNull();
  });
});

describe("ObjectGovernancePanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("显示待办 / 差异 / 影响面", async () => {
    httpMock.get.mockResolvedValue({ data: PANEL });
    renderWithI18n(<ObjectGovernancePanel code="PUR_ORDER_DETAIL" />);

    await waitFor(() => {
      expect(screen.getByText("语义发布 v2-draft")).toBeTruthy();
    });
    // 差异：未覆盖分区必须提示（「无破坏性变更」只在覆盖范围内成立）。
    expect(screen.getByText(/未覆盖/)).toBeTruthy();
    // 影响面：未知 ⇒ 禁用激活（服务端判据，前端如实显示）。
    // 影响结论走 i18n 中文标签（不再直出裸枚举 UNKNOWN）
    expect(screen.getByText("无法核验（不允许激活）")).toBeTruthy();
    expect(screen.getByText(/不得激活/)).toBeTruthy();
    // 已裁剪条数如实显示（不是「没有影响」）。
    expect(screen.getByText(/已裁剪 2 条/)).toBeTruthy();
  });

  it("开关关闭（404）⇒ 空态而不是报错", async () => {
    httpMock.get.mockRejectedValue({ response: { status: 404 } });
    renderWithI18n(<ObjectGovernancePanel code="PUR_ORDER_DETAIL" />);

    await waitFor(() => {
      expect(screen.getByText("暂无治理面板数据")).toBeTruthy();
    });
  });
});

describe("工作台公共页签注册", () => {
  it("治理页签已注册，且探测失败 ⇒ 不显示", async () => {
    const entry = EXTRA_WORKBENCH_SECTIONS.find(
      (item) => item.key === "releaseGovernance",
    );
    expect(entry).toBeTruthy();

    httpMock.get.mockRejectedValue({ response: { status: 404 } });
    await expect(entry?.isEnabled("PO")).resolves.toBe(false);

    httpMock.get.mockResolvedValue({ data: PANEL });
    await expect(entry?.isEnabled("PO")).resolves.toBe(true);
  });
});

/** 捕获 hook 结果的探针（测试里直接读 `hookResult`）。 */
let hookResult: ReturnType<typeof useObjectGovernance> | null = null;

function HookProbe({ code }: { code: string }) {
  hookResult = useObjectGovernance(code);
  return (
    <span>
      {hookResult.panel?.code ??
        (hookResult.notEnabled ? "not-enabled" : "loading")}
    </span>
  );
}
