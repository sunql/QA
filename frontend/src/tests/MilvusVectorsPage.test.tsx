/**
 * MilvusVectorsPage —— 列表分页口径守卫（2026-12-21）。
 *
 * 背景：该页原先硬编码 `pagination={{ pageSize: 20, showSizeChanger: false }}`
 * ⇒ 无 showSizeChanger / showQuickJumper / showTotal，且不在仓库通用分页模板
 * `useTablePagination()` 口径内（见 `Harness/rules/前端列表分页规范.md`）。
 * 白名单理由写的是「服务端取数」，但后端 `GET /system/vectors/embeddings`
 * **返回全部匹配行、无 limit/无分页参数** ⇒ 实际是**客户端分页** ⇒ 模板适用。
 *
 * 覆盖两条行为（不是渲染快照）：
 *   1. 分页器带 showTotal + 可切页大小（模板口径；硬编码版两者皆无）；
 *   2. 过滤条件变化时回到第 1 页（模板的 setPage(1)，保留用户选的 pageSize）。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import MilvusVectorsPage from "../pages/MilvusVectorsPage";

const api = vi.hoisted(() => ({
  getVectorStats: vi.fn(),
  listEmbeddings: vi.fn(),
}));

vi.mock("../api/systemViewer", () => api);

/** 造 25 行 ⇒ 模板默认 pageSize=20 ⇒ 恰好有第 2 页（可测翻页）。 */
const mockRows = Array.from({ length: 25 }, (_, i) => ({
  ontology_id: i + 1,
  type: i % 3 === 0 ? "class" : "property",
  name: `entity_${i + 1}`,
  alias: `别名_${i + 1}`,
  description: `描述 ${i + 1}`,
  dim: 1024,
}));

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <MilvusVectorsPage />
    </ConfigProvider>,
  );
}

/** 当前页码（antd 用 .ant-pagination-item-active 标记）。 */
function currentPage(container: HTMLElement): string | undefined {
  return container
    .querySelector(".ant-pagination-item-active")
    ?.textContent?.trim();
}

describe("MilvusVectorsPage —— 分页走仓库通用模板", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getVectorStats.mockResolvedValue({ class: 9, property: 12, metric: 4 });
    api.listEmbeddings.mockResolvedValue(mockRows);
  });

  it("分页器带总数与页大小切换（模板口径，不再是硬编码的固定 20 条）", async () => {
    const { container } = renderPage();
    await waitFor(() => expect(api.listEmbeddings).toHaveBeenCalled());

    // showTotal：模板用 i18n `common.totalItems` ⇒ 「共 25 条」
    expect(await screen.findByText(/共 25 条/)).toBeInTheDocument();
    // showSizeChanger：模板开着（硬编码版是 false ⇒ 无 .ant-pagination-options）
    await waitFor(() =>
      expect(container.querySelector(".ant-pagination-options")).not.toBeNull(),
    );
  });

  it("翻到第 2 页后改过滤条件 ⇒ 回到第 1 页", async () => {
    const { container } = renderPage();
    await waitFor(() => expect(api.listEmbeddings).toHaveBeenCalled());
    await screen.findByText("entity_1");

    // 先翻到第 2 页
    await userEvent.click(screen.getByTitle("2"));
    await waitFor(() => expect(currentPage(container)).toBe("2"));

    // 再改过滤条件（搜索框）⇒ 过滤后结果集变了 ⇒ 必须回第 1 页
    await userEvent.type(screen.getByPlaceholderText("搜索名称 / 别名"), "abc");
    await waitFor(() => expect(currentPage(container)).toBe("1"));
  });

  it("过滤条件变化会带上新条件重新取数", async () => {
    renderPage();
    await waitFor(() => expect(api.listEmbeddings).toHaveBeenCalled());

    await userEvent.type(screen.getByPlaceholderText("搜索名称 / 别名"), "abc");
    await waitFor(() =>
      expect(
        api.listEmbeddings.mock.calls.some(
          (call) => call[1] === "abc",
        ),
      ).toBe(true),
    );
  });
});
