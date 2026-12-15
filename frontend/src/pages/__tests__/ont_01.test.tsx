/**
 * ONT-01 本体门户与对象目录 — 目录交互测试（T03 / T04）.
 *
 * 覆盖：域导航、状态筛选、搜索防抖、卡片/列表两视图有序 code 一致、
 * URL 参数（刷新/直接访问恢复）、空态、错误重试。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { i18n } from "../../i18n";

const api = vi.hoisted(() => ({
  listBusinessObjects: vi.fn(),
  createBusinessObject: vi.fn().mockResolvedValue({}),
  updateBusinessObject: vi.fn().mockResolvedValue({}),
  deleteBusinessObject: vi.fn(),
}));
vi.mock("../../api/businessObject", () => api);

vi.mock("../../api/dataDomain", () => ({
  listDataDomains: vi.fn().mockResolvedValue([
    {
      code: "PROCUREMENT", name: "采购域", primaryOrgId: null, primaryOrgName: null,
      description: null, enabled: true,
      createdTime: "2026-12-15T00:00:00Z", updatedTime: "2026-12-15T00:00:00Z",
    },
    {
      code: "QUALITY", name: "质量域", primaryOrgId: null, primaryOrgName: null,
      description: null, enabled: true,
      createdTime: "2026-12-15T00:00:00Z", updatedTime: "2026-12-15T00:00:00Z",
    },
  ]),
}));
vi.mock("../../api/ontology", () => ({
  listClasses: vi.fn().mockResolvedValue([]),
}));

// ONT-02：详情路由已换成**对象工作台**（原为占位详情页，见 ONT-01 交接
// 「当前为占位详情页，待 ONT-02 的详情组件替换」）。
vi.mock("../../api/objectWorkbench", () => ({
  getObjectWorkbench: vi.fn().mockResolvedValue({
    code: "SUPPLIER",
    name: "供应商",
    description: null,
    primaryDomainId: "PROCUREMENT",
    attachedDomainIds: [],
    graphLabel: null,
    headerClassId: null,
    bound: false,
    revision: "rev",
    updatedTime: null,
    classes: [],
    fields: [],
    metrics: [],
    joins: [],
    relations: [],
    siblings: [],
    capabilities: {
      canEditFields: false,
      canQueryInstances: false,
      canPublish: false,
      reasons: [],
    },
  }),
  updateObjectWorkbenchField: vi.fn(),
  checkObjectModeling: vi.fn(),
}));

import BusinessObjectPage from "../BusinessObjectPage";

const row = (
  code: string,
  name: string,
  headerClassId: number | null,
  primaryDomainId: string,
  attachedDomainIds: string[] = [],
) => ({
  code,
  name,
  graphLabel: headerClassId == null ? null : name,
  headerClassId,
  primaryDomainId,
  attachedDomainIds,
  description: null,
  createdTime: "2026-12-15T00:00:00Z",
  updatedTime: "2026-12-15T00:00:00Z",
});

const ROWS = [
  row("PO", "采购订单", 22, "PROCUREMENT"),
  row("PO_LINE", "采购订单明细", 23, "PROCUREMENT"),
  row("MATERIAL", "物料", 24, "PROCUREMENT"),
  row("GR", "到货", 25, "PROCUREMENT"),
  row("SUPPLIER", "供应商", 11, "PROCUREMENT", ["QUALITY"]),
  row("NCR", "质量异常", null, "QUALITY"),
];

function LocationProbe() {
  const loc = useLocation();
  return <div data-testid="loc">{loc.pathname + loc.search}</div>;
}

function renderRoute(initialEntry = "/business-objects") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <Routes>
            <Route path="/business-objects" element={<BusinessObjectPage />} />
            <Route path="/business-objects/:code" element={<BusinessObjectPage />} />
          </Routes>
          <LocationProbe />
        </I18nextProvider>
      </ConfigProvider>
    </MemoryRouter>,
  );
}

const listCodes = (): string[] =>
  Array.from(document.querySelectorAll("tr[data-row-key]")).map(
    (tr) => tr.getAttribute("data-row-key") ?? "",
  );

const cardCodes = (): string[] =>
  Array.from(document.querySelectorAll('[data-testid^="ont01-card-item-"]')).map(
    (el) => (el.getAttribute("data-testid") ?? "").replace("ont01-card-item-", ""),
  );

describe("ONT-01 目录交互（T03/T04）", () => {
  beforeEach(() => {
    api.listBusinessObjects.mockReset();
    api.listBusinessObjects.mockResolvedValue(ROWS);
  });

  it("renders all six objects sorted by code", async () => {
    renderRoute();
    await waitFor(() => expect(listCodes()).toEqual(["GR", "MATERIAL", "NCR", "PO", "PO_LINE", "SUPPLIER"]));
  });

  it("domain nav filters by primary or attached domain", async () => {
    renderRoute();
    await waitFor(() => expect(screen.getByText(/共 6 个/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /质量域/ }));
    await waitFor(() => {
      expect(listCodes()).toEqual(["NCR", "SUPPLIER"]);
    });
    expect(screen.getByText(/共 2 个/)).toBeInTheDocument();
  });

  it("status filter separates bound vs unbound (待完善)", async () => {
    renderRoute();
    await waitFor(() => expect(screen.getByText(/共 6 个/)).toBeInTheDocument());

    const statusSelect = document.querySelector(
      ".ant-select-selector",
    ) as HTMLElement;
    // 找不到特定 select 时按文案定位
    const statusItem = screen.getByText("全部状态").closest(".ant-select") as HTMLElement;
    fireEvent.mouseDown(statusItem.querySelector(".ant-select-selector") as HTMLElement);
    fireEvent.click(await within(document.body).findByText("待完善"));

    await waitFor(() => expect(listCodes()).toEqual(["NCR"]));
    void statusSelect;
  });

  it("debounced search writes q to URL and filters", async () => {
    renderRoute();
    await waitFor(() => expect(screen.getByText(/共 6 个/)).toBeInTheDocument());

    const search = screen.getByPlaceholderText(/搜索业务对象/);
    fireEvent.change(search, { target: { value: "供应商" } });

    await waitFor(() => {
      expect(listCodes()).toEqual(["SUPPLIER"]);
    }, { timeout: 2000 });
    await waitFor(() => {
      expect(screen.getByTestId("loc").textContent).toContain("q=");
    });
  });

  it("card and list views render the same ordered code set", async () => {
    renderRoute();
    await waitFor(() => expect(listCodes()).toEqual(["GR", "MATERIAL", "NCR", "PO", "PO_LINE", "SUPPLIER"]));
    const listOrder = listCodes();

    fireEvent.click(screen.getByText("卡片"));
    await waitFor(() => expect(cardCodes().length).toBe(6));
    expect(cardCodes()).toEqual(listOrder);
  });

  it("restores filters from URL on direct access (refresh)", async () => {
    renderRoute("/business-objects?domain=QUALITY&view=card");
    await waitFor(() => expect(cardCodes()).toEqual(["NCR", "SUPPLIER"]));
    expect(screen.getByTestId("loc").textContent).toContain("domain=QUALITY");
  });

  it("shows empty state when no objects match", async () => {
    renderRoute();
    await waitFor(() => expect(screen.getByText(/共 6 个/)).toBeInTheDocument());
    const search = screen.getByPlaceholderText(/搜索业务对象/);
    fireEvent.change(search, { target: { value: "不存在的东西" } });
    await waitFor(() => expect(screen.getByText("暂无匹配对象")).toBeInTheDocument(), { timeout: 2000 });
  });

  it("shows error alert and retries successfully", async () => {
    api.listBusinessObjects.mockRejectedValueOnce(new Error("boom"));
    renderRoute();
    await waitFor(() => expect(screen.getByText(/加载业务对象失败/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /重\s*试/ }));
    await waitFor(() => expect(listCodes().length).toBe(6));
  });

  it("detail link encodes code and back returns to the same filtered list", async () => {
    renderRoute("/business-objects?domain=QUALITY");
    await waitFor(() => expect(listCodes()).toEqual(["NCR", "SUPPLIER"]));

    fireEvent.click(screen.getByTestId("ont01-link-SUPPLIER"));
    await waitFor(() => {
      expect(screen.getByTestId("loc").textContent).toContain(
        "/business-objects/SUPPLIER",
      );
    });
    // ONT-02：详情页 = 对象工作台（页头显示主域）。
    expect(await screen.findByText("PROCUREMENT")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /返回列表/ }));
    await waitFor(() => {
      expect(screen.getByTestId("loc").textContent).toContain("domain=QUALITY");
    });
    await waitFor(() => expect(listCodes()).toEqual(["NCR", "SUPPLIER"]));
  });
});
