/** api/objectWorkbench 契约测试（ONT-02）。 */
import { describe, it, expect, vi, beforeEach } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import {
  WorkbenchConflictError,
  checkObjectModeling,
  getObjectWorkbench,
  updateObjectWorkbenchField,
} from "../api/objectWorkbench";

describe("api/objectWorkbench", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("getObjectWorkbench uses path with encoded code", async () => {
    httpMock.get.mockResolvedValue({ data: { code: "PO" } });
    const result = await getObjectWorkbench("PO");
    expect(httpMock.get).toHaveBeenCalledWith("/object-workbench/PO");
    expect(result.code).toBe("PO");
  });

  it("getObjectWorkbench encodes the code", async () => {
    httpMock.get.mockResolvedValue({ data: {} });
    await getObjectWorkbench("A/B");
    expect(httpMock.get).toHaveBeenCalledWith("/object-workbench/A%2FB");
  });

  it("updateObjectWorkbenchField sends expectedRevision", async () => {
    httpMock.put.mockResolvedValue({ data: { revision: "r2" } });
    const result = await updateObjectWorkbenchField("PO", 7, {
      expectedRevision: "r1",
      businessName: "承诺交期",
    });
    expect(httpMock.put).toHaveBeenCalledWith(
      "/object-workbench/PO/fields/7",
      { expectedRevision: "r1", businessName: "承诺交期" },
    );
    expect(result.revision).toBe("r2");
  });

  it("updateObjectWorkbenchField raises a typed conflict on 409", async () => {
    httpMock.put.mockRejectedValue({
      response: {
        status: 409,
        data: {
          details: {
            code: "REVISION_CONFLICT",
            currentRevision: "r2",
          },
        },
      },
    });
    await expect(
      updateObjectWorkbenchField("PO", 7, { expectedRevision: "r1" }),
    ).rejects.toBeInstanceOf(WorkbenchConflictError);
  });

  it("updateObjectWorkbenchField rethrows non-409 errors unchanged", async () => {
    const original = new Error("boom");
    httpMock.put.mockRejectedValue(original);
    await expect(
      updateObjectWorkbenchField("PO", 7, { expectedRevision: "r1" }),
    ).rejects.toBe(original);
  });

  it("checkObjectModeling passes the query params", async () => {
    httpMock.get.mockResolvedValue({ data: { duplicateCodes: [] } });
    await checkObjectModeling({ code: "PO", className: "PurchaseOrder" });
    expect(httpMock.get).toHaveBeenCalledWith("/object-workbench/modeling-check", {
      params: { code: "PO", className: "PurchaseOrder" },
    });
  });
});
