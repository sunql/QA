/** UI-01：统一页面标题容器（PageHeader）与布局基准守卫。
 *
 * 覆盖：title / actions / help / toolbar 插槽、唯一 h1、不重复输出面包屑、
 * 暗色主题 token、英语长文案、浏览器前进/后退、窄屏与 token 守卫、
 * 全站仅外壳输出一处面包屑。
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";

import PageHeader from "../components/layout/PageHeader";
import ThemedRoot from "../components/common/ThemedRoot";
import { useThemeStore } from "../stores/themeStore";
import {
  LAYOUT_CSS_VARS,
  LAYOUT_TOKENS,
} from "../theme/layoutTokens";
import { buildCssVariableMap } from "../theme/cssVariables";
import { DARK_TOKEN, LIGHT_TOKEN } from "../theme/tokens";

const SRC_ROOT = resolve(__dirname, "..");

function readSource(relativePath: string): string {
  return readFileSync(resolve(SRC_ROOT, relativePath), "utf8");
}

function collectTsxFiles(dir: string): string[] {
  const files: string[] = [];
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) {
      files.push(...collectTsxFiles(full));
    } else if (name.endsWith(".tsx") || name.endsWith(".ts")) {
      files.push(full);
    }
  }
  return files;
}

describe("PageHeader 插槽接口", () => {
  it("渲染唯一 h1 主标题与 actions/help/toolbar 插槽，不输出面包屑", () => {
    render(
      <PageHeader
        title="业务对象"
        actions={<button type="button">新建业务对象</button>}
        help={<div>这页是干什么的？</div>}
        toolbar={<div>筛选工具栏</div>}
      />,
    );

    expect(screen.getByTestId("page-header")).toBeInTheDocument();
    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent("业务对象");
    expect(screen.getByRole("button", { name: "新建业务对象" })).toBeInTheDocument();
    expect(screen.getByText("这页是干什么的？")).toBeInTheDocument();
    expect(screen.getByText("筛选工具栏")).toBeInTheDocument();
    expect(screen.queryByTestId("center-breadcrumb")).toBeNull();
  });

  it("未传入的可选插槽不渲染对应节点", () => {
    render(<PageHeader title="审计日志" />);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("审计日志");
    expect(document.querySelector('[data-slot="actions"]')).toBeNull();
    expect(document.querySelector('[data-slot="help"]')).toBeNull();
    expect(document.querySelector('[data-slot="toolbar"]')).toBeNull();
  });

  it("英语长文案完整渲染且不截断（标题与操作均保留）", () => {
    const longTitle =
      "Business Object Master Data Management and Governance Console";
    render(
      <PageHeader
        title={longTitle}
        actions={
          <>
            <button type="button">Create a new business object record</button>
            <button type="button">Refresh list</button>
          </>
        }
      />,
    );

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(longTitle);
    expect(
      screen.getByRole("button", { name: "Create a new business object record" }),
    ).toBeInTheDocument();
  });

  it("暗色主题下仍使用主题 token（工作区底色与文字色随主题切换）", async () => {
    localStorage.clear();
    useThemeStore.setState({ isDark: true });
    render(
      <ThemedRoot>
        <PageHeader title="业务对象" />
      </ThemedRoot>,
    );

    await waitFor(() => {
      const root = document.documentElement.style;
      expect(root.getPropertyValue("--color-bg-container")).toBe(
        DARK_TOKEN.colorBgContainer.toLowerCase(),
      );
      expect(root.getPropertyValue("--color-text")).toBe(
        DARK_TOKEN.colorText.toLowerCase(),
      );
      expect(root.getPropertyValue("--page-title-font-size")).toBe(
        `${LAYOUT_TOKENS.pageTitleFontSize}px`,
      );
    });
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
  });

  it("浏览器前进/后退切换页面时标题随路由恢复", async () => {
    function NavButtons(): JSX.Element {
      const navigate = useNavigate();
      return (
        <div>
          <button type="button" onClick={() => navigate("/documents")}>
            go-documents
          </button>
          <button type="button" onClick={() => navigate(-1)}>
            go-back
          </button>
          <button type="button" onClick={() => navigate(1)}>
            go-forward
          </button>
        </div>
      );
    }

    render(
      <MemoryRouter initialEntries={["/business-objects"]}>
        <NavButtons />
        <Routes>
          <Route
            path="/business-objects"
            element={<PageHeader title="业务对象" />}
          />
          <Route path="/documents" element={<PageHeader title="文档中心" />} />
        </Routes>
      </MemoryRouter>,
    );

    const user = userEvent.setup();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("业务对象");

    await user.click(screen.getByRole("button", { name: "go-documents" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("文档中心");

    await user.click(screen.getByRole("button", { name: "go-back" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("业务对象");

    await user.click(screen.getByRole("button", { name: "go-forward" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("文档中心");
  });
});

describe("UI-01 视觉基准 token 与 CSS 守卫", () => {
  it("内容边距 24 / 正文 14 / 标题 20–24 / 间距 12–16 由 token 定义", () => {
    expect(LAYOUT_TOKENS.pageContentPadding).toBe(24);
    expect(LAYOUT_TOKENS.pageBodyFontSize).toBe(14);
    expect(LAYOUT_TOKENS.pageTitleFontSize).toBeGreaterThanOrEqual(20);
    expect(LAYOUT_TOKENS.pageTitleFontSize).toBeLessThanOrEqual(24);
    expect(LAYOUT_TOKENS.pageSectionGap).toBeGreaterThanOrEqual(12);
    expect(LAYOUT_TOKENS.pageSectionGap).toBeLessThanOrEqual(16);
    expect(LAYOUT_TOKENS.pageHeaderGap).toBeGreaterThanOrEqual(12);
    expect(LAYOUT_TOKENS.pageHeaderGap).toBeLessThanOrEqual(16);

    expect(LAYOUT_CSS_VARS["--page-content-padding"]).toBe("24px");
    expect(LAYOUT_CSS_VARS["--page-body-font-size"]).toBe("14px");
    expect(LAYOUT_CSS_VARS["--page-title-font-size"]).toBe(
      `${LAYOUT_TOKENS.pageTitleFontSize}px`,
    );

    for (const token of [LIGHT_TOKEN, DARK_TOKEN]) {
      const vars = buildCssVariableMap(token);
      expect(vars["--page-content-padding"]).toBe("24px");
      expect(vars["--page-title-font-size"]).toBe("22px");
    }
  });

  it("PageHeader 样式走 token、支持窄屏换行且无 nowrap/硬编码色值", () => {
    const css = readSource("components/layout/pageHeader.module.css");
    expect(css).toContain("var(--page-title-font-size");
    expect(css).toContain("var(--page-body-font-size");
    expect(css).toContain("var(--page-section-gap");
    expect(css).toContain("var(--page-header-gap");
    expect(css).toContain("flex-wrap: wrap");
    expect(css).toContain("overflow-wrap: anywhere");
    expect(css).not.toContain("white-space: nowrap");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    // 不设置固定宽度/最大宽度（窄屏由父容器约束换行）
    expect(css).not.toMatch(/(?<![-a-z])width:\s*\d/);
  });

  it("全站仅外壳一处输出面包屑：页面不得引入 CenterBreadcrumb", () => {
    const pageFiles = collectTsxFiles(join(SRC_ROOT, "pages"));
    for (const file of pageFiles) {
      const content = readFileSync(file, "utf8");
      expect(content, `${file} 不应输出面包屑`).not.toContain("CenterBreadcrumb");
      expect(content, `${file} 不应输出面包屑 testid`).not.toContain(
        "center-breadcrumb",
      );
    }

    const centersShell = readSource("components/layout/CentersShell.tsx");
    expect(centersShell.match(/<CenterBreadcrumb/g)?.length).toBe(1);
    expect(centersShell.match(/data-testid="center-breadcrumb"/g)).toBeNull();
  });

  it("外壳工作区内容边距走 page token（centers.module.css 仅追加）", () => {
    const centersCss = readSource("components/layout/centers.module.css");
    expect(centersCss).toContain(
      "padding: var(--page-content-padding, 24px)",
    );
    const layoutCss = readSource("components/layout/layout.module.css");
    expect(layoutCss).toContain(
      "padding: var(--page-content-padding, 24px)",
    );
  });
});
