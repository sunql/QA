/** DocumentQaPanel integration tests.
 *
 * 2026-12-02（字典统一批次 Task 7）：文档类型下拉已统一到字典
 * `DOCUMENT_TYPE`（12 种，运行时 SSOT = system_dictionary_item）。
 * 知识问答不再带私有 4 种死开关（POLICY/GUIDE 后端枚举里根本不存在）。
 * 测试环境里字典接口请求会失败，hook 降级到静态兜底常量 ⇒ 打开下拉断言
 * 「含 CONTRACT 且不含 POLICY/GUIDE」覆盖两条语义（接通了字典、杀死了旧死开关）；
 * 12 项计数与种子一致性由源码级守卫 dictionarySeedConsistency.test.ts 覆盖
 * （rc-select 虚拟滚动只渲染可视区，DOM 里数不满 12 个节点）。
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DocumentQaPanel } from "../components/documents/DocumentQaPanel";

describe("DocumentQaPanel integration", () => {
  it("renders message list, input, and history panel", () => {
    render(<DocumentQaPanel />);
    expect(screen.getByPlaceholderText(/输入问题/)).toBeTruthy();
    expect(screen.getByText(/新对话/)).toBeTruthy();
  });

  it("文档类型下拉来自字典（含 CONTRACT，不含 POLICY/GUIDE 死开关）", async () => {
    render(<DocumentQaPanel />);
    // 打开「文档类型」下拉（面板里第 0 个 Select；与 AdminWikiImportPage 同套路）
    await waitFor(() => {
      expect(document.querySelector(".ant-select-selector")).toBeTruthy();
    });
    const typeSelector = document.querySelectorAll(".ant-select-selector")[0] as HTMLElement;
    fireEvent.mouseDown(typeSelector);
    // antd 下拉渲染进 document.body 门户，options 内容节点有专用 class
    const optionTexts = () =>
      [...document.querySelectorAll(".ant-select-item-option-content")].map(
        (n) => n.textContent ?? "",
      );
    await waitFor(() => {
      expect(optionTexts().length).toBeGreaterThan(0);
    });
    // antd rc-select 虚拟滚动只渲染可视区（约 10 行），不能断言恰好 12 个 DOM 节点；
    // 12 项计数与种子一致性由 dictionarySeedConsistency.test.ts 源码级守卫覆盖。
    // 这里断言行为语义：含 CONTRACT（合同），不含 POLICY/GUIDE（制度/指南）。
    expect(optionTexts()).toContain("合同");
    expect(optionTexts()).not.toContain("制度");
    expect(optionTexts()).not.toContain("指南");
  });
});
