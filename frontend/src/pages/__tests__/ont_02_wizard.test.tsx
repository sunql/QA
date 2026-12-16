/**
 * ONT-02 建模向导交互测试（T05）。
 *
 * 覆盖：查重（重名提醒可复用）/ 确认域 / 绑定 / 补字段和来源 / 校验 / 转送审，
 * 以及「空绑定禁发布」的前置说明。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { App as AntApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../../i18n";

const api = vi.hoisted(() => ({
  checkObjectModeling: vi.fn(),
  createClass: vi.fn(),
  createProperty: vi.fn(),
  listClasses: vi.fn(),
  listPropertiesByClass: vi.fn(),
  listDataDomains: vi.fn(),
  createBusinessObject: vi.fn(),
}));

vi.mock("../../api/objectWorkbench", async () => {
  const actual =
    await vi.importActual<typeof import("../../api/objectWorkbench")>(
      "../../api/objectWorkbench",
    );
  return { ...actual, checkObjectModeling: api.checkObjectModeling };
});

vi.mock("../../api/ontology", () => ({
  listClasses: api.listClasses,
  createClass: api.createClass,
  createProperty: api.createProperty,
  listPropertiesByClass: api.listPropertiesByClass,
}));

vi.mock("../../api/dataDomain", () => ({
  listDataDomains: api.listDataDomains,
}));

vi.mock("../../api/businessObject", () => ({
  createBusinessObject: api.createBusinessObject,
}));

import ObjectModelingWizard from "../object-workbench/ObjectModelingWizard";

function renderWizard(onCreated = vi.fn()) {
  const utils = render(
    <ConfigProvider locale={zhCN}>
      <AntApp>
        <I18nextProvider i18n={i18n}>
          <ObjectModelingWizard open onClose={vi.fn()} onCreated={onCreated} />
        </I18nextProvider>
      </AntApp>
    </ConfigProvider>,
  );
  return { ...utils, onCreated };
}

describe("ONT-02 建模向导", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.checkObjectModeling.mockResolvedValue({
      duplicateCodes: [],
      duplicateClassNames: [],
      suggestedCode: null,
    });
    api.listClasses.mockResolvedValue([
      { id: 1, className: "PurchaseOrder", classAlias: "采购订单" },
    ]);
    api.listDataDomains.mockResolvedValue([
      { code: "PROCUREMENT", name: "采购域", enabled: true },
    ]);
    api.createClass.mockResolvedValue({ id: 42, className: "Invoice" });
    api.listPropertiesByClass.mockResolvedValue([
      {
        id: 900,
        classId: 42,
        propertyName: "AMT",
        propertyAlias: "金额",
        dataType: "DECIMAL",
        isPrimaryKey: false,
        isForeignKey: false,
        refClassId: null,
        sourceColumn: "AMT",
        unit: null,
        createdTime: null,
        updatedTime: null,
      },
    ]);
    api.createProperty.mockResolvedValue({});
    api.createBusinessObject.mockResolvedValue({});
  });

  it("第 1 步查重：重名提醒可复用（建议代码可一键采用）", async () => {
    api.checkObjectModeling.mockResolvedValue({
      duplicateCodes: ["PO"],
      duplicateClassNames: ["PurchaseOrder"],
      suggestedCode: "PO_2",
    });
    renderWizard();
    fireEvent.change(screen.getByLabelText("对象代码"), {
      target: { value: "PO" },
    });
    fireEvent.change(screen.getByLabelText("对象名称"), {
      target: { value: "采购订单" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    expect(await screen.findByText("重名提醒：以下名称已被占用")).toBeTruthy();
    expect(api.checkObjectModeling).toHaveBeenCalledWith({
      code: "PO",
      className: undefined,
    });
    fireEvent.click(screen.getByRole("button", { name: /使用建议代码/ }));
    expect((screen.getByLabelText("对象代码") as HTMLInputElement).value).toBe(
      "PO_2",
    );
  });

  it("查重失败时给出错误提示且不阻断", async () => {
    api.checkObjectModeling.mockRejectedValue(new Error("boom"));
    renderWizard();
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    expect(await screen.findByText(/查重失败：boom/)).toBeTruthy();
  });

  it("校验未通过时列出问题；补齐后可转送审并落库", async () => {
    const { onCreated } = renderWizard();
    fireEvent.change(screen.getByLabelText("对象代码"), {
      target: { value: "INVOICE" },
    });
    fireEvent.change(screen.getByLabelText("对象名称"), {
      target: { value: "发票" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 确认域
    await waitFor(() => expect(screen.getByText("主数据域")).toBeTruthy());
    fireEvent.mouseDown(screen.getByRole("combobox"));
    await waitFor(() =>
      expect(screen.getByText("采购域（PROCUREMENT）")).toBeTruthy(),
    );
    fireEvent.click(screen.getByText("采购域（PROCUREMENT）"));
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 绑定：新建类
    await waitFor(() => expect(screen.getByLabelText("本体类名")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("本体类名"), {
      target: { value: "Invoice" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 补字段和来源
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /添加字段/ })).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: /添加字段/ }));
    const nameInputs = screen.getAllByLabelText("技术标识");
    fireEvent.change(nameInputs[nameInputs.length - 1], {
      target: { value: "AMT" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 校验（本次已补齐全部必填项）
    expect(await screen.findByText("校验通过，可以转送审")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 转送审 ⇒ 复用既有受控维护能力落库
    fireEvent.click(screen.getByRole("button", { name: /提交建模/ }));
    await waitFor(() => {
      expect(api.createClass).toHaveBeenCalledWith({
        className: "Invoice",
        classAlias: "发票",
      });
      expect(api.createProperty).toHaveBeenCalledWith({
        classId: 42,
        propertyName: "AMT",
        propertyAlias: undefined,
        dataType: "STRING",
        sourceColumn: undefined,
        unit: undefined,
      });
      expect(api.createBusinessObject).toHaveBeenCalledWith({
        code: "INVOICE",
        name: "发票",
        headerClassId: 42,
        primaryDomainId: "PROCUREMENT",
        graphLabel: "Invoice",
        description: "发票",
      });
      expect(onCreated).toHaveBeenCalledWith("INVOICE");
    });
  });

  it("校验不通过时列出具体问题", async () => {
    renderWizard();
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    await waitFor(() => expect(screen.getByText("主数据域")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    await waitFor(() => expect(screen.getByLabelText("本体类名")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /添加字段/ })).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    expect(await screen.findByText("校验未通过")).toBeTruthy();
    expect(screen.getByText("对象代码必须为大写字母 / 数字 / 下划线，1-20 字符")).toBeTruthy();
    expect(screen.getByText("必须选择主数据域")).toBeTruthy();
  });
  it("补字段和来源：可填写业务名 / 源列 / 单位并切换数据类型", async () => {
    renderWizard();
    fireEvent.change(screen.getByLabelText("对象代码"), {
      target: { value: "INVOICE" },
    });
    fireEvent.change(screen.getByLabelText("对象名称"), {
      target: { value: "发票" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    await waitFor(() => expect(screen.getByText("主数据域")).toBeTruthy());
    // 选择主数据域
    const domainSelector = document.querySelector(
      ".ant-select-selector",
    ) as HTMLElement;
    fireEvent.mouseDown(domainSelector);
    const domainOptions = Array.from(
      document.querySelectorAll<HTMLElement>(".ant-select-item-option"),
    ).filter((option) => option.textContent === "采购域（PROCUREMENT）");
    expect(domainOptions.length).toBeGreaterThan(0);
    fireEvent.click(domainOptions[0]);
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    await waitFor(() => expect(screen.getByLabelText("本体类名")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("本体类名"), {
      target: { value: "Invoice" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /添加字段/ })).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: /添加字段/ }));

    fireEvent.change(screen.getAllByLabelText("技术标识")[0], {
      target: { value: "AMT" },
    });
    fireEvent.change(screen.getAllByLabelText("业务名")[0], {
      target: { value: "金额" },
    });
    fireEvent.change(screen.getAllByLabelText("源列")[0], {
      target: { value: "INVOICE_AMT" },
    });
    fireEvent.change(screen.getAllByLabelText("单位")[0], {
      target: { value: "元" },
    });
    // antd Select：mouseDown 打在 .ant-select-selector 上才会展开下拉
    const selector = document.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(selector);
    const options = Array.from(
      document.querySelectorAll<HTMLElement>(".ant-select-item-option"),
    ).filter((option) => option.textContent === "DECIMAL");
    expect(options.length).toBeGreaterThan(0);
    fireEvent.click(options[0]);

    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    await screen.findByText("校验通过，可以转送审");
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));
    fireEvent.click(screen.getByRole("button", { name: /提交建模/ }));
    await waitFor(() => {
      expect(api.createProperty).toHaveBeenCalledWith({
        classId: 42,
        propertyName: "AMT",
        propertyAlias: "金额",
        dataType: "DECIMAL",
        sourceColumn: "INVOICE_AMT",
        unit: "元",
      });
    });
  });
});

// ── 字段名非空校验（2026-12-15 本地反馈：留空字段名 ⇒ 后端 422）────────────
describe("建模向导 · 字段名非空校验", () => {
  beforeEach(() => {
    api.checkObjectModeling.mockReset();
    api.checkObjectModeling.mockResolvedValue({
      duplicateCodes: [],
      duplicateClassNames: [],
      suggestedCode: "NEWOBJ",
    });
    api.listClasses.mockReset();
    api.listClasses.mockResolvedValue([]);
    api.listDataDomains.mockReset();
    api.listDataDomains.mockResolvedValue([
      {
        code: "PROCUREMENT",
        name: "采购域",
        primaryOrgId: null,
        primaryOrgName: null,
        description: null,
        enabled: true,
        createdTime: null,
        updatedTime: null,
      },
    ]);
    api.listPropertiesByClass.mockReset();
    api.listPropertiesByClass.mockResolvedValue([]);
    // 写接口也要清（兄弟 describe 的用例调过 createProperty ⇒ 会串味）
    api.createProperty.mockReset();
    api.createProperty.mockResolvedValue({});
    api.createBusinessObject.mockReset();
    api.createBusinessObject.mockResolvedValue({});
    api.createClass.mockReset();
    api.createClass.mockResolvedValue({ id: 42, className: "NewObjClass" });
  });

  it("字段名留空 ⇒ 校验列出「字段名」问题且不落库", async () => {
    renderWizard();
    fireEvent.change(screen.getByLabelText("对象代码"), {
      target: { value: "NEWOBJ" },
    });
    fireEvent.change(screen.getByLabelText("对象名称"), {
      target: { value: "新对象" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 确认域
    await waitFor(() => expect(screen.getByText("主数据域")).toBeTruthy());
    fireEvent.mouseDown(screen.getByRole("combobox"));
    await waitFor(() =>
      expect(screen.getByText("采购域（PROCUREMENT）")).toBeTruthy(),
    );
    fireEvent.click(screen.getByText("采购域（PROCUREMENT）"));
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 绑定：新建类
    await waitFor(() => expect(screen.getByLabelText("本体类名")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("本体类名"), {
      target: { value: "NewObjClass" },
    });
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 补字段：只点「添加字段」，**技术标识留空**
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /添加字段/ })).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: /添加字段/ }));
    fireEvent.click(screen.getByRole("button", { name: /下一步/ }));

    // 校验列出「字段名」问题
    expect(
      await screen.findByText("每个字段都必须填写字段名（技术标识）"),
    ).toBeTruthy();
    expect(api.createProperty).not.toHaveBeenCalled();
    expect(api.createBusinessObject).not.toHaveBeenCalled();
  });
});
