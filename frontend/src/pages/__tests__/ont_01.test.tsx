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
  getBusinessObject: vi.fn(),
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
    api.getBusinessObject.mockReset();
    api.getBusinessObject.mockResolvedValue(ROWS[0]);
  });

  it("renders all six objects sorted by code", async () => {
    renderRoute();
    await waitFor(() => expect(listCodes()).toEqual(["GR", "MATERIAL", "NCR", "PO", "PO_LINE", "SUPPLIER"]));
  });

  it("domain nav filters by primary or attached domain", async () => {
    renderRoute();
    await waitFor(() => expect(screen.getByText(/共 6 个/)).toBeInTheDocument());

    // UI-V07：数据域从「一排按钮」改成可搜索单选下拉 ⇒ 改从下拉里选
    const domainHolder = screen.getByTestId("bizobj-domain-select");
    fireEvent.mouseDown(
      domainHolder.querySelector(".ant-select-selector") as HTMLElement,
    );
    const dropdown = await waitFor(() => {
      const el = document.querySelector(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
      ) as HTMLElement | null;
      if (!el) throw new Error("下拉未打开");
      return el;
    });
    fireEvent.click(within(dropdown).getByText("质量域"));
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
    fireEvent.click(await within(document.body).findByText("待完善（未绑本体类）"));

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
    await waitFor(() => expect(screen.getByText(/没有匹配的业务对象/)).toBeInTheDocument(), { timeout: 2000 });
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

// ---------------------------------------------------------------------------
// D02 · ONT-01 业务对象目录授权（V1.3）
// ---------------------------------------------------------------------------

import { afterEach } from "vitest";
import { act } from "@testing-library/react";
import { useAuthStore } from "../../stores/authStore";
import type { AuthMeRead } from "../../types/auth";

const authUser = (
  username: string,
  roles: string[] = ["user"],
): AuthMeRead => ({
  id: username.length,
  username,
  displayName: username,
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles,
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
});

const setIdentity = (username: string | null, roles: string[] = ["user"]) => {
  if (username === null) {
    useAuthStore.setState({ token: null, user: null, mustChangePassword: false });
    return;
  }
  useAuthStore.setState({
    token: `token-${username}`,
    user: authUser(username, roles),
    mustChangePassword: false,
  });
};

const longRows = (count: number) =>
  Array.from({ length: count }, (_, i) =>
    row(`D02O${String(i + 1).padStart(2, "0")}`, `对象${i + 1}`, 100 + i, "PROCUREMENT"),
  );

describe("D02 目录授权（V13-01 / C02 / C05 / C06 / X02 / C08）", () => {
  beforeEach(() => {
    setIdentity(null);
    sessionStorage.clear();
    api.listBusinessObjects.mockReset();
    api.listBusinessObjects.mockResolvedValue(ROWS);
    api.getBusinessObject.mockReset();
    api.getBusinessObject.mockResolvedValue(ROWS[0]);
  });
  afterEach(() => {
    setIdentity(null);
    sessionStorage.clear();
  });

  it("C02 仅授权订单/明细时目录 2，搜索与卡片联想均无供应商", async () => {
    api.listBusinessObjects.mockResolvedValue(
      ROWS.filter((r) => ["PO", "PO_LINE"].includes(r.code)),
    );
    renderRoute();
    await waitFor(() => expect(listCodes()).toEqual(["PO", "PO_LINE"]));
    expect(screen.getByText(/共 2 个/)).toBeInTheDocument();
    expect(screen.queryByText("供应商")).toBeNull();

    const search = screen.getByPlaceholderText(/搜索业务对象/);
    fireEvent.change(search, { target: { value: "供应商" } });
    await waitFor(
      () => expect(screen.getByTestId("loc").textContent).toContain("q="),
      { timeout: 2000 },
    );
    expect(listCodes()).toEqual([]);
    expect(screen.queryByText("SUPPLIER")).toBeNull();
    expect(screen.queryByText("供应商")).toBeNull();
    expect(screen.getByText(/共 0 个/)).toBeInTheDocument();

    fireEvent.click(screen.getByText("卡片"));
    await waitFor(() => expect(cardCodes()).toEqual([]));
    expect(document.body.textContent).not.toContain("供应商");
  });

  it("V13-01 6/2/0 三组在列表、卡片和计数一致，换身份后旧对象不残留", async () => {
    const analyst = ROWS.filter((r) => ["PO", "PO_LINE"].includes(r.code));
    api.listBusinessObjects.mockImplementation(async () => {
      const u = useAuthStore.getState().user?.username;
      if (u === "d02-analyst") return analyst;
      if (u === "d02-readonly") return [];
      return ROWS;
    });
    setIdentity("d02-admin", ["admin"]);
    renderRoute();
    await waitFor(() => expect(listCodes()).toHaveLength(6));
    expect(screen.getByText(/共 6 个/)).toBeInTheDocument();

    fireEvent.click(screen.getByText("卡片"));
    await waitFor(() => expect(cardCodes()).toHaveLength(6));

    await act(async () => {
      setIdentity("d02-analyst");
    });
    await waitFor(() => expect(cardCodes()).toEqual(["PO", "PO_LINE"]));
    expect(screen.getByText(/共 2 个/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("SUPPLIER");

    await act(async () => {
      setIdentity("d02-readonly");
    });
    await waitFor(() => expect(cardCodes()).toHaveLength(0));
    expect(screen.getByText(/共 0 个/)).toBeInTheDocument();
    expect(screen.getByText(/没有匹配的业务对象/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("采购订单");
  });

  it("X02/C06 切换身份时首请求迟到，旧响应不能覆盖当前用户视图", async () => {
    let resolveFirst: ((rows: typeof ROWS) => void) | undefined;
    const first = new Promise<typeof ROWS>((resolve) => {
      resolveFirst = resolve;
    });
    const analyst = ROWS.filter((r) => ["PO", "PO_LINE"].includes(r.code));
    let call = 0;
    api.listBusinessObjects.mockImplementation(() => {
      call += 1;
      if (call === 1) return first;
      return Promise.resolve(analyst);
    });
    setIdentity("d02-admin", ["admin"]);
    renderRoute();
    await waitFor(() => expect(listCodes()).toEqual([]));

    await act(async () => {
      setIdentity("d02-analyst");
    });
    await waitFor(() => expect(listCodes()).toEqual(["PO", "PO_LINE"]));

    await act(async () => {
      resolveFirst?.(ROWS);
      await Promise.resolve();
    });
    // 旧响应迟到 ⇒ 仍是当前用户的 2 个对象
    expect(listCodes()).toEqual(["PO", "PO_LINE"]);
    expect(document.body.textContent).not.toContain("SUPPLIER");
  });

  it("C08 摘要超时后不显示假零、不重建整页；重试后恢复", async () => {
    api.listBusinessObjects.mockRejectedValueOnce(
      new Error("timeout of 30000ms exceeded"),
    );
    const { listClasses } = await import("../../api/ontology");
    const { listDataDomains } = await import("../../api/dataDomain");
    vi.mocked(listClasses).mockClear();
    vi.mocked(listDataDomains).mockClear();

    renderRoute();
    await waitFor(() =>
      expect(screen.getByText(/加载业务对象失败/)).toBeInTheDocument(),
    );
    // 失败/超时不得显示「共 0 个」假零，也不得显示空态
    expect(screen.queryByText(/共 0 个/)).toBeNull();
    expect(screen.queryByText(/没有匹配的业务对象/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /重\s*试/ }));
    await waitFor(() => expect(listCodes()).toHaveLength(6));
    expect(screen.getByText(/共 6 个/)).toBeInTheDocument();
    // 重试只重拉摘要（列表），不重拉整页依赖（类/域）
    expect(api.listBusinessObjects).toHaveBeenCalledTimes(2);
    expect(listClasses).toHaveBeenCalledTimes(1);
    expect(listDataDomains).toHaveBeenCalledTimes(1);
  });

  it("C07 同页 10 / 30 个对象：摘要 HTTP 请求不逐卡递增", async () => {
    for (const count of [10, 30]) {
      api.listBusinessObjects.mockReset();
      api.listBusinessObjects.mockResolvedValue(longRows(count));
      const view = renderRoute("/business-objects?view=card");
      // 一次 HTTP 返回整批摘要（总数 10 / 30），卡片当前页默认 20 条
      await waitFor(() =>
        expect(screen.getByText(new RegExp(`共 ${count} 个`))).toBeInTheDocument(),
      );
      await waitFor(() =>
        expect(cardCodes()).toHaveLength(Math.min(count, 20)),
      );
      expect(api.listBusinessObjects).toHaveBeenCalledTimes(1);
      view.unmount();
    }
  });

  it("V13-01 越权直达详情：页面只显示通用拒绝，不渲染对象名称/字段", async () => {
    api.getBusinessObject.mockRejectedValue(
      Object.assign(new Error("无权访问该业务对象"), { status: 403 }),
    );
    renderRoute("/business-objects/SUPPLIER");
    await waitFor(() =>
      expect(screen.getByText("无法访问该业务对象")).toBeInTheDocument(),
    );
    expect(screen.getByText(/无权访问该对象，或对象不存在/)).toBeInTheDocument();
    expect(screen.queryByText("供应商")).toBeNull();
    expect(screen.queryByText("PROCUREMENT")).toBeNull();
    expect(screen.queryByText("Supplier")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /返回列表/ }));
  });

  it("C05 列表第 2 页进入详情再返回：过滤、页码、焦点和滚动恢复", async () => {
    const rows = longRows(25);
    api.listBusinessObjects.mockResolvedValue(rows);
    const scrollTo = vi.fn();
    Object.defineProperty(window, "scrollTo", { value: scrollTo, writable: true });
    Object.defineProperty(window, "scrollY", { value: 180, configurable: true });

    renderRoute("/business-objects?page=2");
    await waitFor(() => expect(screen.getByText(/共 25 个/)).toBeInTheDocument());
    await waitFor(() => expect(listCodes()).toEqual(["D02O21", "D02O22", "D02O23", "D02O24", "D02O25"]));

    fireEvent.click(screen.getByTestId("ont01-link-D02O21"));
    await waitFor(() => {
      expect(screen.getByTestId("loc").textContent).toContain("/business-objects/D02O21");
    });
    expect(await screen.findByText("PROCUREMENT")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /返回列表/ }));
    await waitFor(() => {
      expect(screen.getByTestId("loc").textContent).toContain("page=2");
    });
    await waitFor(() =>
      expect(listCodes()).toEqual(["D02O21", "D02O22", "D02O23", "D02O24", "D02O25"]),
    );
    await waitFor(() => expect(scrollTo).toHaveBeenCalledWith(0, 180));
    await waitFor(() =>
      expect(document.activeElement?.getAttribute("data-ont01-code")).toBe("D02O21"),
    );
  });
});
