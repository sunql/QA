/** 对象工作台扩展页签探测 API 的静默错误契约测试（ONT-03/04/05）。
 *
 * 探测（治理 / 知识 / 动作）在开关关闭或非沙箱时返回 404/403，属于「页签不可用」信号：
 * 宿主调用通过 `{ silentErrors: true }` 让响应拦截器不弹全局 toast；默认调用保持原样。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import { getObjectGovernancePanel } from "../api/ontologyGovernance";
import { getObjectKnowledge } from "../api/objectKnowledge";
import { getOntologyActionsView } from "../api/ontologyActions";

describe("对象工作台页签探测 API：silentErrors 透传", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockResolvedValue({ data: {} });
  });

  it("默认调用不带 silentErrors（保持既有契约）", async () => {
    await getObjectGovernancePanel("AR");
    expect(httpMock.get).toHaveBeenLastCalledWith("/ontology-governance/workbench/AR");

    await getObjectKnowledge("AR");
    expect(httpMock.get).toHaveBeenLastCalledWith(
      "/object-knowledge/workbench/AR/knowledge",
    );

    await getOntologyActionsView("AR");
    expect(httpMock.get).toHaveBeenLastCalledWith("/ontology-actions/capabilities", {
      params: { objectCode: "AR" },
    });
  });

  it("探测调用带 silentErrors: true（不弹全局 toast）", async () => {
    await getObjectGovernancePanel("AR", { silentErrors: true });
    expect(httpMock.get).toHaveBeenLastCalledWith(
      "/ontology-governance/workbench/AR",
      { silentErrors: true },
    );

    await getObjectKnowledge("AR", { silentErrors: true });
    expect(httpMock.get).toHaveBeenLastCalledWith(
      "/object-knowledge/workbench/AR/knowledge",
      { silentErrors: true },
    );

    await getOntologyActionsView("AR", { silentErrors: true });
    expect(httpMock.get).toHaveBeenLastCalledWith("/ontology-actions/capabilities", {
      params: { objectCode: "AR" },
      silentErrors: true,
    });
  });
});
