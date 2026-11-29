import { describe, it, expect, vi, beforeEach } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import {
  listWorkflowInstances,
  getWorkflowInstance,
  submitWorkflowInstance,
  cancelWorkflowInstance,
  listMyApprovals,
  decideWorkflowApproval,
  listWorkflowDefinitions,
  listWorkflowDefinitionAdmin,
  createWorkflowDefinition,
  updateWorkflowDefinition,
  publishWorkflowDefinition,
  disableWorkflowDefinition,
} from "../api/workflow";

/** 每个 API 包装函数都是 httpClient 的薄封装：断言 URL/参数/返回值透传。 */
describe("api/workflow 薄封装", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("listWorkflowInstances 透传分页参数", async () => {
    httpMock.get.mockResolvedValue({ data: { items: [], total: 0 } });
    await listWorkflowInstances({ status: "RUNNING", limit: 10, offset: 20 });
    expect(httpMock.get).toHaveBeenCalledWith("/workflow/instances", {
      params: { status: "RUNNING", limit: 10, offset: 20 },
    });
  });

  it("getWorkflowInstance 走 /instances/{id}", async () => {
    httpMock.get.mockResolvedValue({ data: { id: 7 } });
    const out = await getWorkflowInstance(7);
    expect(httpMock.get).toHaveBeenCalledWith("/workflow/instances/7");
    expect(out).toEqual({ id: 7 });
  });

  it("submitWorkflowInstance POST body 原样", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 1 } });
    const payload = { definitionId: 3, payloadJson: {} } as never;
    await submitWorkflowInstance(payload);
    expect(httpMock.post).toHaveBeenCalledWith("/workflow/instances", payload);
  });

  it("cancelWorkflowInstance 无 reason ⇒ reason 为 null", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 1 } });
    await cancelWorkflowInstance(9);
    expect(httpMock.post).toHaveBeenCalledWith("/workflow/instances/9/cancel", {
      reason: null,
    });
  });

  it("cancelWorkflowInstance 携带 reason", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 1 } });
    await cancelWorkflowInstance(9, "参数错了");
    expect(httpMock.post).toHaveBeenCalledWith("/workflow/instances/9/cancel", {
      reason: "参数错了",
    });
  });

  it("listMyApprovals 透传审批过滤", async () => {
    httpMock.get.mockResolvedValue({ data: { items: [], total: 0 } });
    await listMyApprovals({ limit: 5 });
    expect(httpMock.get).toHaveBeenCalledWith("/workflow/approvals", {
      params: { limit: 5 },
    });
  });

  it("decideWorkflowApproval POST 到任务决策端点", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 2 } });
    const decision = { action: "APPROVE", comment: "ok" } as never;
    await decideWorkflowApproval(12, decision);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/workflow/approvals/12/decision",
      decision,
    );
  });

  it("listWorkflowDefinitions 默认 limit=100", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await listWorkflowDefinitions();
    expect(httpMock.get).toHaveBeenCalledWith("/workflow/definitions", {
      params: { limit: 100 },
    });
  });

  it("listWorkflowDefinitionAdmin 透传 admin 过滤", async () => {
    httpMock.get.mockResolvedValue({ data: { items: [], total: 0 } });
    await listWorkflowDefinitionAdmin({ status: "PUBLISHED", limit: 50 });
    expect(httpMock.get).toHaveBeenCalledWith("/workflow/admin/definitions", {
      params: { status: "PUBLISHED", limit: 50 },
    });
  });

  it("createWorkflowDefinition POST body 原样", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 4 } });
    const payload = { name: "wf", steps: [] } as never;
    await createWorkflowDefinition(payload);
    expect(httpMock.post).toHaveBeenCalledWith("/workflow/admin/definitions", payload);
  });

  it("updateWorkflowDefinition PUT 到 /admin/definitions/{id}", async () => {
    httpMock.put.mockResolvedValue({ data: { id: 4 } });
    const payload = { name: "wf2", steps: [] } as never;
    await updateWorkflowDefinition(4, payload);
    expect(httpMock.put).toHaveBeenCalledWith("/workflow/admin/definitions/4", payload);
  });

  it("publishWorkflowDefinition POST publish 端点（空 body）", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 4, status: "PUBLISHED" } });
    await publishWorkflowDefinition(4);
    expect(httpMock.post).toHaveBeenCalledWith("/workflow/admin/definitions/4/publish", {});
  });

  it("disableWorkflowDefinition POST disable 端点（空 body）", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 4, status: "DISABLED" } });
    await disableWorkflowDefinition(4);
    expect(httpMock.post).toHaveBeenCalledWith("/workflow/admin/definitions/4/disable", {});
  });
});
