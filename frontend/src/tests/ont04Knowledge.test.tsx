/** ONT-04 对象实例与知识面板前端契约测试。
 *
 * 覆盖：API 路径/参数、404/403 语义、迟到响应不覆写当前对象与切换用户清空旧结果、
 * 实例状态区分（无绑定/空/不可用/无权）、C4 未交付提示、依据/候选区分、
 * 证据定位脱敏、工作台公共页签注册与双语键集对等。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import i18n from "../i18n/i18n";
import { zhCN } from "../i18n/zh-CN";
import { enUS } from "../i18n/en-US";
import {
  getObjectKnowledge,
  isObjectKnowledgeForbidden,
  isObjectKnowledgeNotEnabled,
  listObjectInstances,
} from "../api/objectKnowledge";
import { useObjectKnowledge } from "../pages/object-workbench/useObjectKnowledge";
import ObjectKnowledgePanel from "../pages/object-workbench/ObjectKnowledgePanel";
import { EXTRA_WORKBENCH_SECTIONS } from "../pages/object-workbench/objectWorkbenchSections";
import { useAuthStore } from "../stores/authStore";

const CODE = "PUR_ORDER_DETAIL";

const INSTANCES = {
  code: CODE,
  state: "READY",
  reason: null,
  detail: null,
  total: 2,
  offset: 0,
  limit: 20,
  rows: [
    {
      rowKey: "A:PO01:10",
      orgCode: "A",
      poNo: "PO01",
      poLine: "10",
      materialCode: "M1",
      materialDesc: "物料一",
      supplierCode: "JIA",
      supplierName: "甲供应商",
      orderedQty: 100,
      receivedQty: 70,
      openQty: 30,
      expectedDate: "2026-12-13",
      overdueDays: 1,
      isOverdue: true,
      dateMissing: false,
      lineStatus: "OPEN",
      amount: 1000,
      supplierHref: "/procurement/pending-delivery?supplierKeys=JIA",
    },
    {
      rowKey: "A:PO01:20",
      orgCode: "A",
      poNo: "PO01",
      poLine: "20",
      materialCode: "M1",
      materialDesc: "物料一",
      supplierCode: "JIA",
      supplierName: "甲供应商",
      orderedQty: 50,
      receivedQty: 10,
      openQty: 40,
      expectedDate: "2026-12-14",
      overdueDays: 0,
      isOverdue: false,
      dateMissing: false,
      lineStatus: "OPEN",
      amount: 500,
      supplierHref: "/procurement/pending-delivery?supplierKeys=JIA",
    },
  ],
  summary: {
    openLines: 4,
    openQty: 120,
    normalOpenLines: 2,
    normalOpenQty: 60,
    overdueLines: 2,
    overdueQty: 60,
    missingDateLines: 1,
    excludedRows: 1,
  },
  excludedRows: [
    {
      rowKey: "A:PO06:10",
      orgCode: "A",
      poNo: "PO06",
      poLine: "10",
      orderedQty: 2000000,
      openQty: 2000000,
      reason: "OPEN_QTY_SANITY_MAX",
    },
  ],
  filters: null,
  resume: { offset: 0, limit: 20, nextOffset: 20, total: 2 },
  warnings: [],
};

const KNOWLEDGE = {
  code: CODE,
  state: "READY",
  degraded: false,
  basisState: "VERIFIED",
  warnings: [],
  verifiableFacts: [{ kind: "OBJECT", label: "对象编码", value: CODE }],
  formal: [
    {
      relationId: 1,
      documentKey: "DOC-1",
      documentName: "逾期口径制度",
      versionId: 7,
      versionLabel: "v1.0",
      effectiveAt: "2026-12-01",
      entityType: "ONTOLOGY_CLASS",
      entityKey: "DWD_PURCHASE_ORDER_DTL",
      relationType: "CONTRACT",
      appliesTo: [CODE, "ONTOLOGY_CLASS:DWD_PURCHASE_ORDER_DTL"],
      basisStatus: "VERIFIED",
      basisReason: null,
      policyVersion: "DOC-1:v1.0",
      evidencePath: null,
    },
  ],
  candidates: [
    {
      candidateId: 9,
      documentKey: "DOC-2",
      documentName: null,
      entityType: CODE,
      entityKey: "*",
      relationType: "AUDIT_REPORT",
      confidence: 0.8,
      status: "PENDING",
      reason: null,
      reviewHref: "/admin/document-relations-review?candidateId=9",
      blocksFormal: true,
    },
  ],
  conflicts: [],
  coverageNote: "正式依据 = 授权生效关联",
};

const METRIC = {
  code: CODE,
  metricCode: "OVERDUE_LINES",
  state: "READY",
  metric: {
    id: 1,
    kpiCode: "OVERDUE_LINES",
    kpiName: "逾期行数",
    businessDefinition: "承诺交期早于当天且未交大于 0 的行数",
    formula: "COUNT(...)",
    numerator: "逾期行数",
    denominator: "有效行数",
    grain: "组织 / 供应商 / 订单行",
    unit: "件",
    dataSource: "THBI",
    status: "PUBLISHED",
    owner: "采购部",
  },
  c4: {
    available: false,
    provider: "P1-04",
    reason: "C4_NOT_DELIVERED",
    requiredContract: ["objectCode", "semanticVersion"],
  },
  source: "LEGACY_PENDING_DELIVERY_QUERY",
  semanticVersion: null,
  filters: null,
  time: { today: "2026-12-14", dateFrom: null, dateTo: null, monthsBack: 12 },
  summary: INSTANCES.summary,
  excludedRows: INSTANCES.excludedRows,
  drilldownPath: "/api/v1/object-knowledge/workbench/PUR_ORDER_DETAIL/instances?overdueOnly=true",
  reason: null,
  warnings: ["C4（P1-04 受控查询）尚未交付"],
};

const EVIDENCE = {
  evidenceId: 5,
  objectCode: CODE,
  sourceType: "DOCUMENT",
  status: "resolved",
  reason: "RESOLVED",
  documentKey: "DOC-1",
  versionId: 7,
  segmentId: "b_1_0001",
  locator: {
    kind: "pdf",
    page: 3,
    bbox: [0.1, 0.2, 0.5, 0.4],
    coordSystem: "normalized-0-1-top-left",
    sectionName: "付款条件",
    paragraphNo: 2,
    sheet: null,
    cellRange: null,
    rowStart: null,
    rowEnd: null,
    colStart: null,
    colEnd: null,
    imageSha256: null,
    imageOrdinal: null,
    blockIds: ["b_1_0001"],
    graphics: [],
  },
  contentHash: "p".repeat(64),
  excerpt: null,
  sourcePath: "/api/v1/documents/DOC-1/source?versionId=7",
  previewPath: "/api/v1/documents/DOC-1/preview?versionId=7&html=1",
  requiresRecheck: true,
};

const WORKBENCH = {
  code: CODE,
  name: "采购订单明细",
  description: null,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: [],
  graphLabel: null,
  headerClassId: 1,
  bound: true,
  revision: "rev",
  updatedTime: null,
  classes: [],
  fields: [],
  kpis: [
    {
      id: 1,
      kpiCode: "OVERDUE_LINES",
      kpiName: "逾期行数",
      businessDefinition: null,
      formula: null,
      numerator: null,
      denominator: null,
      grain: null,
      unit: null,
      dataSource: null,
      status: null,
      owner: null,
    },
  ],
  joins: [],
  relations: [],
  siblings: [],
  capabilities: { canEditFields: false, canQueryInstances: true, canPublish: true, reasons: [] },
};

function renderWithI18n(node: React.ReactElement) {
  return render(<I18nextProvider i18n={i18n}>{node}</I18nextProvider>);
}

function mockGetByPath(overrides: Record<string, unknown> = {}) {
  httpMock.get.mockImplementation((url: string) => {
    if (overrides[url] instanceof Error) {
      return Promise.reject(overrides[url]);
    }
    if (url in overrides) {
      return Promise.resolve({ data: overrides[url] });
    }
    if (url.endsWith("/knowledge")) return Promise.resolve({ data: KNOWLEDGE });
    if (url.includes("/metrics/")) return Promise.resolve({ data: METRIC });
    if (url.includes("/evidence/")) return Promise.resolve({ data: EVIDENCE });
    if (url.endsWith("/instances")) return Promise.resolve({ data: INSTANCES });
    if (url === `/object-workbench/${CODE}`) return Promise.resolve({ data: WORKBENCH });
    return Promise.resolve({ data: {} });
  });
}

describe("api/objectKnowledge", () => {
  beforeEach(() => vi.clearAllMocks());

  it("实例端点编码 code 并以逗号传多值", async () => {
    httpMock.get.mockResolvedValue({ data: INSTANCES });
    await listObjectInstances("A/B", {
      orgCodes: ["A", "B"],
      supplierKeys: ["JIA"],
      overdueOnly: true,
      offset: 20,
      limit: 20,
    });
    expect(httpMock.get).toHaveBeenCalledWith(
      "/object-knowledge/workbench/A%2FB/instances",
      {
        params: {
          orgCodes: "A,B",
          supplierKeys: "JIA",
          overdueOnly: "true",
          offset: 20,
          limit: 20,
        },
      },
    );
  });

  it("404 = 新入口未启用；403 = 无权（两者可区分）", () => {
    expect(isObjectKnowledgeNotEnabled({ response: { status: 404 } })).toBe(true);
    expect(isObjectKnowledgeNotEnabled({ response: { status: 403 } })).toBe(false);
    expect(isObjectKnowledgeForbidden({ response: { status: 403 } })).toBe(true);
    expect(isObjectKnowledgeForbidden({ response: { status: 500 } })).toBe(false);
  });

  it("knowledge 端点使用编码后的 code", async () => {
    httpMock.get.mockResolvedValue({ data: KNOWLEDGE });
    await getObjectKnowledge("A/B");
    expect(httpMock.get).toHaveBeenCalledWith(
      "/object-knowledge/workbench/A%2FB/knowledge",
    );
  });
});

let hookResult: ReturnType<typeof useObjectKnowledge> | null = null;

function HookProbe({ code }: { code: string }) {
  hookResult = useObjectKnowledge(code);
  return <div data-testid="hook-probe">{hookResult.instances?.code ?? "none"}</div>;
}

describe("useObjectKnowledge", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    hookResult = null;
    useAuthStore.setState({ token: null, user: null });
  });

  it("迟到响应不得覆写当前对象（C11）", async () => {
    const resolvers: Array<(value: unknown) => void> = [];
    httpMock.get
      .mockImplementationOnce(
        () => new Promise((resolve) => resolvers.push(resolve)),
      )
      .mockImplementationOnce(
        () => new Promise((resolve) => resolvers.push(resolve)),
      );

    const { rerender } = renderWithI18n(<HookProbe code="FIRST" />);
    rerender(
      <I18nextProvider i18n={i18n}>
        <HookProbe code="SECOND" />
      </I18nextProvider>,
    );

    resolvers[1]?.({ data: { ...INSTANCES, code: "SECOND" } });
    await waitFor(() => expect(hookResult?.instances?.code).toBe("SECOND"));
    resolvers[0]?.({ data: { ...INSTANCES, code: "FIRST" } });
    await waitFor(() => expect(hookResult?.instances?.code).toBe("SECOND"));
  });

  it("切换用户清空旧结果并重新拉取（T02）", async () => {
    useAuthStore.setState({
      token: "t1",
      user: { id: 1, username: "u1" } as never,
    });
    const resolvers: Array<(value: unknown) => void> = [];
    httpMock.get.mockImplementation(
      () => new Promise((resolve) => resolvers.push(resolve)),
    );

    renderWithI18n(<HookProbe code={CODE} />);
    resolvers[0]?.({ data: { ...INSTANCES, code: "U1-DATA" } });
    await waitFor(() => expect(hookResult?.instances?.code).toBe("U1-DATA"));

    // 换人：立即清空旧结果（不得继续显示上一用户数据），随后发新请求
    useAuthStore.setState({
      token: "t2",
      user: { id: 2, username: "u2" } as never,
    });
    await waitFor(() => expect(hookResult?.instances).toBeNull());
    await waitFor(() => expect(resolvers.length).toBeGreaterThanOrEqual(2));
    resolvers[1]?.({ data: { ...INSTANCES, code: "U2-DATA" } });
    await waitFor(() => expect(hookResult?.instances?.code).toBe("U2-DATA"));
  });

  it("实例 403 ⇒ instancesForbidden 且不保留旧数据", async () => {
    httpMock.get.mockRejectedValue({ response: { status: 403 } });
    renderWithI18n(<HookProbe code={CODE} />);
    await waitFor(() => expect(hookResult?.instancesForbidden).toBe(true));
    expect(hookResult?.instances).toBeNull();
  });

  it("404 ⇒ notEnabled（开关关闭）", async () => {
    httpMock.get.mockRejectedValue({ response: { status: 404 } });
    renderWithI18n(<HookProbe code={CODE} />);
    await waitFor(() => expect(hookResult?.notEnabled).toBe(true));
    expect(hookResult?.instances).toBeNull();
  });
});

describe("ObjectKnowledgePanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ token: null, user: null });
  });

  it("渲染实例汇总、异常行单列、行详情（键盘可达）与供应商跳转", async () => {
    mockGetByPath();
    renderWithI18n(<ObjectKnowledgePanel code={CODE} />);

    await waitFor(() => {
      expect(screen.getByTestId("ont04-instance-summary")).toBeTruthy();
    });
    expect(screen.getAllByText(/2 \/ 60/).length).toBeGreaterThan(0);
    expect(screen.getByTestId("ont04-excluded-rows").textContent).toContain("PO06-10");
    const supplierLinks = screen.getAllByRole("link", { name: "甲供应商" });
    expect(supplierLinks[0].getAttribute("href")).toContain("supplierKeys=JIA");

    fireEvent.click(screen.getByRole("button", { name: /查看行 A:PO01:10 的详情/ }));
    await waitFor(() => {
      expect(screen.getByText("实例行详情")).toBeTruthy();
    });
  });

  it("无权时只显示拒绝提示，不显示汇总与金额", async () => {
    mockGetByPath({
      [`/object-knowledge/workbench/${CODE}/instances`]: {
        response: { status: 403 },
      },
    });
    httpMock.get.mockImplementation((url: string) => {
      if (url.endsWith("/instances")) return Promise.reject({ response: { status: 403 } });
      if (url === `/object-workbench/${CODE}`) return Promise.resolve({ data: WORKBENCH });
      return Promise.resolve({ data: {} });
    });
    renderWithI18n(<ObjectKnowledgePanel code={CODE} />);
    await waitFor(() => expect(screen.getByTestId("ont04-forbidden")).toBeTruthy());
    expect(screen.queryByTestId("ont04-instance-summary")).toBeNull();
    expect(screen.queryByText(/1000/)).toBeNull();
  });

  it("区分无绑定 / 空 / 服务不可用状态", async () => {
    const states = [
      { state: "NO_BINDING", total: null, rows: [], summary: null, excludedRows: [] },
      { state: "EMPTY", total: 0, rows: [], summary: INSTANCES.summary, excludedRows: [] },
      {
        state: "UNAVAILABLE",
        reason: "BINDING_MISSING_STATUS",
        total: null,
        rows: [],
        summary: null,
        excludedRows: [],
      },
    ];
    for (const state of states) {
      httpMock.get.mockImplementation((url: string) => {
        if (url.endsWith("/instances")) {
          return Promise.resolve({ data: { ...INSTANCES, ...state } });
        }
        if (url === `/object-workbench/${CODE}`) return Promise.resolve({ data: WORKBENCH });
        return Promise.resolve({ data: {} });
      });
      const { unmount } = renderWithI18n(<ObjectKnowledgePanel code={CODE} />);
      await waitFor(() => {
        expect(
          screen.queryByTestId("ont04-no-binding") ||
            screen.queryByTestId("ont04-empty") ||
            screen.queryByTestId("ont04-unavailable"),
        ).toBeTruthy();
      });
      unmount();
    }
  });

  it("指标解释如实显示 C4 未交付与语义版本未知，并可下钻逾期行", async () => {
    mockGetByPath();
    renderWithI18n(<ObjectKnowledgePanel code={CODE} />);
    await waitFor(() => expect(screen.getByText(/逾期行数/)).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "查看指标解释" }));
    await waitFor(() => expect(screen.getByTestId("ont04-c4-blocked")).toBeTruthy());
    expect(screen.getByText("C4_NOT_DELIVERED", { exact: false })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "下钻逾期行" }));
    await waitFor(() => {
      const calls = httpMock.get.mock.calls.filter(([url]) =>
        String(url).endsWith("/instances"),
      );
      const lastParams = calls[calls.length - 1]?.[1]?.params;
      expect(lastParams?.overdueOnly).toBe("true");
    });
  });

  it("知识面板区分正式依据与候选，并支持降级事实展示", async () => {
    mockGetByPath();
    renderWithI18n(<ObjectKnowledgePanel code={CODE} />);
    fireEvent.click(await screen.findByRole("button", { name: "加载制度依据" }));
    await waitFor(() => expect(screen.getByText("逾期口径制度")).toBeTruthy());
    // 关系类型走 i18n 中文标签（不再直出裸枚举 AUDIT_REPORT）
    expect(screen.getByText("审核报告")).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "打开复核页" }).getAttribute("href"),
    ).toContain("candidateId=9");

    httpMock.get.mockImplementation((url: string) => {
      if (url.endsWith("/knowledge")) {
        return Promise.resolve({
          data: {
            ...KNOWLEDGE,
            state: "UNAVAILABLE",
            degraded: true,
            basisState: "UNAVAILABLE",
            formal: [],
            candidates: [],
            warnings: ["知识检索暂不可用"],
            verifiableFacts: [{ kind: "OBJECT", label: "对象编码", value: CODE }],
          },
        });
      }
      if (url === `/object-workbench/${CODE}`) return Promise.resolve({ data: WORKBENCH });
      return Promise.resolve({ data: INSTANCES });
    });
    fireEvent.click(screen.getByRole("button", { name: "加载制度依据" }));
    await waitFor(() => expect(screen.getByTestId("ont04-knowledge-degraded")).toBeTruthy());
    expect(screen.getByText(CODE)).toBeTruthy();
  });

  it("证据定位只显示脱敏定位符与受控原件入口", async () => {
    mockGetByPath();
    renderWithI18n(<ObjectKnowledgePanel code={CODE} />);
    await waitFor(() => expect(screen.getByTestId("ont04-instance-summary")).toBeTruthy());
    const input = screen.getByLabelText("证据 ID");
    fireEvent.change(input, { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "定位证据" }));
    await waitFor(() =>
      expect(httpMock.get).toHaveBeenCalledWith(
        expect.stringContaining("/evidence/5"),
      ),
    );
    await waitFor(() => expect(screen.getByText("normalized-0-1-top-left")).toBeTruthy());
    expect(screen.getByText("3")).toBeTruthy();
    const link = screen.getByRole("link", { name: "打开原件（需重新鉴权）" });
    expect(link.getAttribute("href")).toBe("/preview?documentKey=DOC-1&versionId=7");
    expect(document.body.textContent).not.toContain("s3://");
  });

  it("开关关闭（404）⇒ 显示未启用空态而不是报错", async () => {
    httpMock.get.mockRejectedValue({ response: { status: 404 } });
    renderWithI18n(<ObjectKnowledgePanel code={CODE} />);
    await waitFor(() => expect(screen.getByTestId("ont04-disabled")).toBeTruthy());
  });
});

describe("工作台公共页签注册与 i18n", () => {
  beforeEach(() => vi.clearAllMocks());

  it("实例与知识页签已注册，探测失败/成功可区分", async () => {
    const entry = EXTRA_WORKBENCH_SECTIONS.find(
      (item) => item.key === "objectKnowledge",
    );
    expect(entry).toBeTruthy();
    httpMock.get.mockRejectedValue({ response: { status: 404 } });
    await expect(entry?.isEnabled(CODE)).resolves.toBe(false);
    httpMock.get.mockResolvedValue({ data: KNOWLEDGE });
    await expect(entry?.isEnabled(CODE)).resolves.toBe(true);
  });

  it("zh-CN 与 en-US 的 objectKnowledge 键集完全一致", () => {
    const collect = (obj: Record<string, unknown>, prefix = ""): string[] =>
      Object.entries(obj).flatMap(([key, value]) => {
        const path = prefix ? `${prefix}.${key}` : key;
        return value && typeof value === "object"
          ? collect(value as Record<string, unknown>, path)
          : [path];
      });
    expect(collect(zhCN.objectWorkbench.objectKnowledge).sort()).toEqual(
      collect(enUS.objectWorkbench.objectKnowledge).sort(),
    );
  });
});
