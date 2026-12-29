/** UI-B03 / C01 · 业务对象卡片的责任归属与发布状态契约（前端消费侧）。
 *
 * C01 字段契约收口后：
 * - 责任部门 / 责任人**各自独立**（只维护部门 ⇒ 责任人必须为 null / 待维护）；
 * - 真实契约字段：`responsibleDepartmentName` / `responsibleUserName` /
 *   `publishStatus` / `publishedReleaseVersion`；
 * - 标识解析不到实体（显示名 null）⇒ 视为未填，不显示成别的名字；
 * - **不得**把 ACL 归属 `objectOwner` 或旧合并字段当「责任人」；
 * - **空责任不得覆盖状态**：已发布但无责任 ⇒ 仍显示「已发布」，责任另示「待维护」；
 * - 未知状态值回退原文（不回落成「已发布」、不吞掉原文）；
 * - 「已发布」用真实已发布绿（作用域变量 `--nav-published-color`，不硬编码）。
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { i18n } from "../i18n";
import BusinessObjectCardGrid from "../pages/business-object/BusinessObjectCardGrid";
import { readBusinessObjectCardMeta } from "../pages/business-object/businessObjectCardMeta";
import type { BusinessObject } from "../types/businessObject";

function baseRow(overrides: Partial<BusinessObject> = {}): BusinessObject {
  return {
    code: "SUPPLIER",
    name: "供应商",
    headerClassId: 3,
    primaryDomainId: "PROCUREMENT",
    attachedDomainIds: [],
    graphLabel: "DIM_SUPPLIER",
    description: null,
    createdTime: "2026-12-01T00:00:00Z",
    updatedTime: "2026-12-01T00:00:00Z",
    ...overrides,
  };
}

function renderGrid(rows: BusinessObject[]): void {
  render(
    <MemoryRouter>
      <ConfigProvider locale={zhCNLocale}>
        <I18nextProvider i18n={i18n}>
          <BusinessObjectCardGrid
            rows={rows}
            nameByCode={new Map([["PROCUREMENT", "采购域"]])}
            canMaintain={false}
            onEdit={() => undefined}
            onDelete={() => undefined}
            onOpenDetail={() => undefined}
          />
        </I18nextProvider>
      </ConfigProvider>
    </MemoryRouter>,
  );
}

describe("UI-B03 / C01 · 责任归属读取（各自独立）", () => {
  it("部门与责任人各自读取，不合并：都全时两项都在", () => {
    const row = baseRow({
      responsibleDepartment: "procurement",
      responsibleDepartmentName: "采购部门",
      responsibleUser: "CG004",
      responsibleUserName: "采购CG004",
    });
    expect(readBusinessObjectCardMeta(row)).toEqual({
      department: "采购部门",
      user: "采购CG004",
      status: null,
      releaseVersion: null,
    });
  });

  it("只有责任部门：部门有值，责任人必须为 null（不把部门当人）", () => {
    const row = baseRow({
      responsibleDepartment: "tc",
      responsibleDepartmentName: "技术部门",
      responsibleUser: null,
      responsibleUserName: null,
    });
    const meta = readBusinessObjectCardMeta(row);
    expect(meta.department).toBe("技术部门");
    expect(meta.user).toBeNull();
  });

  it("只有责任人：责任人有值，责任部门必须为 null", () => {
    const row = baseRow({
      responsibleDepartment: null,
      responsibleDepartmentName: null,
      responsibleUser: "CG004",
      responsibleUserName: "采购CG004",
    });
    const meta = readBusinessObjectCardMeta(row);
    expect(meta.department).toBeNull();
    expect(meta.user).toBe("采购CG004");
  });

  it("标识解析不到实体（显示名为空）⇒ 视为未填（不以标识冒充名字）", () => {
    const row = baseRow({
      responsibleDepartment: "ghost_dept",
      responsibleDepartmentName: null,
      responsibleUser: "ghost_user",
      responsibleUserName: null,
    });
    expect(readBusinessObjectCardMeta(row)).toMatchObject({
      department: null,
      user: null,
    });
  });

  it("完全没有责任元数据 ⇒ null（展示层显示「待维护」）", () => {
    const meta = readBusinessObjectCardMeta(baseRow());
    expect(meta.department).toBeNull();
    expect(meta.user).toBeNull();
  });

  it("不得把 ACL 归属 objectOwner / 旧合并字段当「责任人」", () => {
    const row = baseRow({
      objectOwner: "采购部",
      responsibility: "采购部",
      owner: "采购部",
    } as Partial<BusinessObject>);
    const meta = readBusinessObjectCardMeta(row);
    expect(meta.department).toBeNull();
    expect(meta.user).toBeNull();
  });
});

describe("UI-B03 / C01 · 卡片渲染（部门/责任人独立 + 状态互不覆盖）", () => {
  it("真实责任 ⇒ 卡片分别显示责任部门与责任人", () => {
    renderGrid([
      baseRow({
        responsibleDepartment: "procurement",
        responsibleDepartmentName: "采购部门",
        responsibleUser: "CG004",
        responsibleUserName: "采购CG004",
      }),
    ]);
    const card = screen.getByTestId("ont01-card-item-SUPPLIER");
    const responsibility = within(card).getByTestId(
      "ont01-card-responsibility-SUPPLIER",
    );
    expect(responsibility.textContent).toContain("采购部门");
    expect(responsibility.textContent).toContain("采购CG004");
    expect(within(card).getByTestId("ont01-card-department-SUPPLIER")).toHaveTextContent(
      "责任部门：采购部门",
    );
    expect(within(card).getByTestId("ont01-card-user-SUPPLIER")).toHaveTextContent(
      "责任人：采购CG004",
    );
  });

  it("只有责任部门时责任人显示「待维护」（不把部门当人）", () => {
    renderGrid([
      baseRow({
        responsibleDepartment: "tc",
        responsibleDepartmentName: "技术部门",
      }),
    ]);
    const card = screen.getByTestId("ont01-card-item-SUPPLIER");
    expect(within(card).getByTestId("ont01-card-department-SUPPLIER")).toHaveTextContent(
      "责任部门：技术部门",
    );
    expect(within(card).getByTestId("ont01-card-user-SUPPLIER")).toHaveTextContent(
      "责任人：待维护",
    );
  });

  it("空责任不得覆盖状态：已发布但无责任 ⇒ 仍显示「已发布」，责任另示「待维护」", () => {
    renderGrid([baseRow({ publishStatus: "PUBLISHED" })]);
    const card = screen.getByTestId("ont01-card-item-SUPPLIER");
    const status = within(card).getByTestId("ont01-card-status-SUPPLIER");
    const responsibility = within(card).getByTestId(
      "ont01-card-responsibility-SUPPLIER",
    );
    expect(status.textContent).toContain("已发布");
    expect(status.textContent).not.toContain("PUBLISHED");
    expect(responsibility.textContent).toContain("待维护");
  });

  it("未知状态值回退原文（不吞信息、不回落成「已发布」）", () => {
    renderGrid([baseRow({ publishStatus: "CUSTOM_STATE" })]);
    const card = screen.getByTestId("ont01-card-item-SUPPLIER");
    const status = within(card).getByTestId("ont01-card-status-SUPPLIER");
    expect(status.textContent).toContain("CUSTOM_STATE");
    expect(status.textContent).not.toContain("已发布");
  });

  it("已发布用真实已发布绿作用域变量（不硬编码颜色）", () => {
    const css = readFileSync(
      resolve(
        __dirname,
        "..",
        "pages",
        "business-object",
        "BusinessObjectCardGrid.module.css",
      ),
      "utf8",
    );
    expect(css).toContain("var(--nav-published-color");
    expect(css).toContain("ant-tag-success");
  });
});

describe("UI-B03 / C01 · 发布状态（权威发布指针）", () => {
  it("publishStatus=PUBLISHED ⇒ 卡片显示「已发布」并用 success 绿标签", () => {
    renderGrid([
      baseRow({
        publishStatus: "PUBLISHED",
        publishedReleaseId: 21,
        publishedReleaseVersion: "2026.11.22-1",
      }),
    ]);
    const card = screen.getByTestId("ont01-card-item-SUPPLIER");
    const status = within(card).getByTestId("ont01-card-status-SUPPLIER");
    expect(status.textContent).toContain("已发布");
    expect(status.querySelector(".ant-tag-success")).not.toBeNull();
  });

  it("publishStatus=ARCHIVED ⇒ 显示「已归档」（不是「已发布」）", () => {
    renderGrid([baseRow({ publishStatus: "ARCHIVED" })]);
    const card = screen.getByTestId("ont01-card-item-SUPPLIER");
    const status = within(card).getByTestId("ont01-card-status-SUPPLIER");
    expect(status.textContent).toContain("已归档");
    expect(status.textContent).not.toContain("已发布");
  });

  it("publishStatus 为空 ⇒ 未知（显示「待维护」，不回落成「已发布」）", () => {
    renderGrid([baseRow({ publishStatus: null })]);
    const card = screen.getByTestId("ont01-card-item-SUPPLIER");
    const status = within(card).getByTestId("ont01-card-status-SUPPLIER");
    expect(status.textContent).toContain("待维护");
    expect(status.textContent).not.toContain("已发布");
  });

  it("适配层只读契约字段 publishStatus（不读旧 status 别名）", () => {
    expect(
      readBusinessObjectCardMeta(baseRow({ publishStatus: "PUBLISHED" })).status,
    ).toBe("PUBLISHED");
    expect(
      readBusinessObjectCardMeta(baseRow({ publishStatus: null })).status,
    ).toBeNull();
    expect(
      readBusinessObjectCardMeta(
        baseRow({ status: "PUBLISHED" } as Partial<BusinessObject>),
      ).status,
    ).toBeNull();
  });
});
