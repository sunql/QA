/** APP-01 · 低代码应用设计器 API 客户端（**真实现** + 只 mock 底层 httpClient）。
 *
 * ⚠️ **为什么要单独一个文件**：向导的组件级测试 `vi.mock(".../api/aiApplications")`
 * 把**整个 API 模块**替掉 ⇒ 设计器那四个端点的**真实现从未执行** ⇒ 覆盖率恒 0。
 * ⇒ 这里直接 import 真实现，只 mock 底层 `api/client`。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import type { AiAppDesignerSelections } from "../types/aiApplications";
import {
  getAiAppDesignerCatalog,
  getAiAppDesignerSelections,
  previewAiAppDesignerManifest,
  saveAiAppDesignerDraft,
} from "../api/aiApplications";

const SELECTIONS: AiAppDesignerSelections = {
  objectCodes: ["PO"],
  metrics: [],
  snapshotIds: [],
  toolNames: [],
  allowedRoles: [],
};

describe("api/aiApplications · 设计器端点", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockResolvedValue({ data: {} });
    httpMock.post.mockResolvedValue({ data: {} });
  });

  it("获准资源目录走 GET /designer/catalog", async () => {
    await getAiAppDesignerCatalog();
    expect(httpMock.get).toHaveBeenCalledWith(
      "/ai-applications/designer/catalog",
    );
  });

  it("预览走 POST /designer/preview（带 appKey + selections）", async () => {
    await previewAiAppDesignerManifest("app01-demo", SELECTIONS);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/ai-applications/designer/preview",
      { appKey: "app01-demo", selections: SELECTIONS },
    );
  });

  it("保存草稿走 POST /designer/drafts（changeReason 缺省为 null）", async () => {
    await saveAiAppDesignerDraft("app01-demo", SELECTIONS);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/ai-applications/designer/drafts",
      { appKey: "app01-demo", selections: SELECTIONS, changeReason: null },
    );
  });

  it("保存草稿带变更原因时原样透传", async () => {
    await saveAiAppDesignerDraft("app01-demo", SELECTIONS, "调整模型");
    expect(httpMock.post).toHaveBeenCalledWith(
      "/ai-applications/designer/drafts",
      { appKey: "app01-demo", selections: SELECTIONS, changeReason: "调整模型" },
    );
  });

  it("恢复草稿选择走 GET /designer/selections（带 appKey + versionNo）", async () => {
    await getAiAppDesignerSelections("app01-demo", 3);
    expect(httpMock.get).toHaveBeenCalledWith(
      "/ai-applications/designer/selections",
      { params: { appKey: "app01-demo", versionNo: 3 } },
    );
  });

  // ⚠ 回归（2026-12-26 用户实测）：恢复草稿后 422「selections.appKey /
  // versionNo / selections: Extra inputs are not permitted」
  // ⇒ 响应是**信封** `{appKey, versionNo, selections}`，客户端必须取 `.selections`。
  it("恢复草稿返回的是**信封里的 selections**（不是整个信封）", async () => {
    httpMock.get.mockResolvedValue({
      data: { appKey: "app01-demo", versionNo: 3, selections: SELECTIONS },
    });

    const restored = await getAiAppDesignerSelections("app01-demo", 3);

    expect(restored).toEqual(SELECTIONS);
    expect(Object.keys(restored)).not.toContain("appKey");
    expect(Object.keys(restored)).not.toContain("versionNo");
    expect(Object.keys(restored)).not.toContain("selections");
  });
});
