/** 对象工作台扩展页签注册的可查性探测契约测试。
 *
 * 三个扩展页签（发布治理 / 实例与知识 / 本体动作）的 `isEnabled` 必须以静默方式探测：
 * 服务端开关关闭（404）或非隔离沙箱（403）时只返回 false（页签不出现），不抛错。
 */

import { describe, expect, it, vi } from "vitest";

const govApi = vi.hoisted(() => ({ getObjectGovernancePanel: vi.fn() }));
const knowledgeApi = vi.hoisted(() => ({ getObjectKnowledge: vi.fn() }));
const actionsApi = vi.hoisted(() => ({ getOntologyActionsView: vi.fn() }));
vi.mock("../api/ontologyGovernance", () => govApi);
vi.mock("../api/objectKnowledge", () => knowledgeApi);
vi.mock("../api/ontologyActions", () => actionsApi);
vi.mock("../pages/object-workbench/ObjectGovernancePanel", () => ({
  default: () => null,
}));
vi.mock("../pages/object-workbench/ObjectKnowledgePanel", () => ({
  default: () => null,
}));
vi.mock("../pages/object-workbench/ObjectActionsPanel", () => ({
  default: () => null,
}));

import { EXTRA_WORKBENCH_SECTIONS } from "../pages/object-workbench/objectWorkbenchSections";

function sectionOf(key: string) {
  const found = EXTRA_WORKBENCH_SECTIONS.find((entry) => entry.key === key);
  if (!found) throw new Error(`missing section ${key}`);
  return found;
}

describe("EXTRA_WORKBENCH_SECTIONS 可用性探测", () => {
  it("探测调用带 silentErrors；404/403 ⇒ 返回 false（页签隐藏、不弹 toast）", async () => {
    govApi.getObjectGovernancePanel.mockRejectedValue({ status: 404 });
    knowledgeApi.getObjectKnowledge.mockRejectedValue({ status: 404 });
    actionsApi.getOntologyActionsView.mockRejectedValue({ status: 403 });

    await expect(sectionOf("releaseGovernance").isEnabled("AR")).resolves.toBe(false);
    expect(govApi.getObjectGovernancePanel).toHaveBeenCalledWith("AR", {
      silentErrors: true,
    });

    await expect(sectionOf("objectKnowledge").isEnabled("AR")).resolves.toBe(false);
    expect(knowledgeApi.getObjectKnowledge).toHaveBeenCalledWith("AR", {
      silentErrors: true,
    });

    await expect(sectionOf("ontologyActions").isEnabled("AR")).resolves.toBe(false);
    expect(actionsApi.getOntologyActionsView).toHaveBeenCalledWith("AR", {
      silentErrors: true,
    });
  });

  it("探测成功 ⇒ 返回 true（页签可见）", async () => {
    govApi.getObjectGovernancePanel.mockResolvedValue({});
    knowledgeApi.getObjectKnowledge.mockResolvedValue({});
    actionsApi.getOntologyActionsView.mockResolvedValue({});

    await expect(sectionOf("releaseGovernance").isEnabled("AR")).resolves.toBe(true);
    await expect(sectionOf("objectKnowledge").isEnabled("AR")).resolves.toBe(true);
    await expect(sectionOf("ontologyActions").isEnabled("AR")).resolves.toBe(true);
  });
});
