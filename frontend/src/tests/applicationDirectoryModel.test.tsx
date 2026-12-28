/** NAV-06 · 应用目录模型与契约回归（P0）。
 *
 * 覆盖：有效叶码聚合（默认 Copilot / 仅催货直达 / 隐藏三项不注入）、
 * 路径边界高亮、设计/使用权限互不推导、编排开关矩阵、
 * 旧采购/研究/Agent 路由与 seed 路径回归、NAV-06 i18n 专属块同步。
 */

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { zhCN } from "../i18n/zh-CN";
import { enUS } from "../i18n/en-US";
import {
  buildApplicationDirectoryModel,
  menuItemsToLeaves,
  resolveActiveProcurementLeaf,
  resolveProcurementEntryPath,
  resolveProcurementLeaves,
  type ApplicationLeafInput,
} from "../components/applications/applicationDirectoryModel";

const COPILOT: ApplicationLeafInput = {
  code: "item.procurementCopilot",
  path: "/procurement/copilot",
  placement: "workspace",
};
const AGENTS: ApplicationLeafInput = {
  code: "item.procurementAgents",
  path: "/procurement/agents",
  placement: "workspace",
};
const PENDING: ApplicationLeafInput = {
  code: "item.procurementPendingDelivery",
  path: "/procurement/pending-delivery",
  placement: "workspace",
};
const CHASE: ApplicationLeafInput = {
  code: "item.procurementChase",
  path: "/procurement/chase",
  placement: "workspace",
};
const RFQ: ApplicationLeafInput = {
  code: "item.procurementRfq",
  path: "/procurement/rfq",
  placement: "workspace",
};
const KNOWLEDGE: ApplicationLeafInput = {
  code: "item.procurementKnowledge",
  path: "/procurement/knowledge",
  placement: "workspace",
};
const FULL_PROCUREMENT: ApplicationLeafInput[] = [CHASE, PENDING, COPILOT, AGENTS];

function menuItem(code: string, path: string, sortOrder: number) {
  return {
    code,
    labelKey: code,
    iconCode: null,
    sortOrder,
    permissionCode: null,
    roles: [],
    path,
  };
}

describe("NAV-06 应用目录模型（授权入口聚合）", () => {
  it("采购子页按契约顺序：默认 Copilot；只有催货时首个合法子页=催货；不注入隐藏三项", () => {
    const leaves = resolveProcurementLeaves(FULL_PROCUREMENT);
    expect(leaves.map((leaf) => leaf.code)).toEqual([
      "item.procurementCopilot",
      "item.procurementAgents",
      "item.procurementPendingDelivery",
      "item.procurementChase",
    ]);
    expect(resolveProcurementEntryPath(FULL_PROCUREMENT)).toBe(
      "/procurement/copilot",
    );

    const chaseOnly = resolveProcurementLeaves([CHASE]);
    expect(chaseOnly.map((leaf) => leaf.code)).toEqual(["item.procurementChase"]);
    expect(resolveProcurementEntryPath([CHASE])).toBe("/procurement/chase");

    // 聚合不得把 seed 隐藏三项（rfq / bindings / knowledge）塞进来
    expect(leaves.map((l) => l.code)).not.toContain("item.procurementRfq");
    expect(leaves.map((l) => l.code)).not.toContain("item.procurementBindings");
    expect(leaves.map((l) => l.code)).not.toContain("item.procurementKnowledge");
    expect(resolveProcurementEntryPath([])).toBeNull();
  });

  it("隐藏（visible=false）、非 workspace 位置、未知码全部忽略；不原地修改入参", () => {
    const input: ApplicationLeafInput[] = [
      { ...RFQ, visible: false },
      { ...CHASE, placement: "global" },
      { code: "item.unknownProcurement", path: "/procurement/unknown" },
      { ...KNOWLEDGE, visible: true },
    ];
    const snapshot = JSON.parse(JSON.stringify(input));
    const leaves = resolveProcurementLeaves(input);
    expect(leaves.map((leaf) => leaf.code)).toEqual([
      "item.procurementKnowledge",
    ]);
    expect(input).toEqual(snapshot);
  });

  it("高亮：路径边界最长匹配，忽略 query 与末尾斜杠；未知不高亮（不回落首个）", () => {
    const leaves = resolveProcurementLeaves(FULL_PROCUREMENT);
    expect(resolveActiveProcurementLeaf("/procurement/copilot", leaves)?.code).toBe(
      "item.procurementCopilot",
    );
    expect(
      resolveActiveProcurementLeaf("/procurement/pending-delivery", leaves)?.code,
    ).toBe("item.procurementPendingDelivery");
    expect(
      resolveActiveProcurementLeaf("/procurement/chase/", leaves)?.code,
    ).toBe("item.procurementChase");
    expect(
      resolveActiveProcurementLeaf("/procurement/chase/export", leaves)?.code,
    ).toBe("item.procurementChase");
    expect(resolveActiveProcurementLeaf("/procurement/other", leaves)).toBeNull();
    expect(resolveActiveProcurementLeaf("/home", leaves)).toBeNull();
  });

  it("设计权与使用权互不推导；编排/任务受开关控制；研究与 Agent 原入口保留", () => {
    const leaves: ApplicationLeafInput[] = [
      { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
      ...FULL_PROCUREMENT,
      { code: "item.agents", path: "/agents", placement: "global" },
      { code: "item.agentRuntime", path: "/agents/run", placement: "global" },
      { code: "item.agentOrchestration", path: "/agent-orchestrations", placement: "global" },
      { code: "item.agentTasks", path: "/agent-tasks", placement: "global" },
      { code: "item.researchSession", path: "/research", placement: "global" },
      { code: "item.researchCompare", path: "/research/compare", placement: "global" },
    ];

    const enabled = buildApplicationDirectoryModel({
      leaves,
      aiApplications: "enabled",
      agentOrchestration: "enabled",
    });
    expect(enabled.designEntry?.path).toBe("/admin/ai-applications");
    expect(enabled.procurement?.entryPath).toBe("/procurement/copilot");
    expect(enabled.agentEntries.map((entry) => entry.code)).toEqual([
      "item.agents",
      "item.agentRuntime",
      "item.agentOrchestration",
      "item.agentTasks",
    ]);
    expect(enabled.researchEntries.map((entry) => entry.code)).toEqual([
      "item.researchSession",
      "item.researchCompare",
    ]);

    // 使用叶存在但没有设计授权叶 ⇒ 不推导设计入口
    const usageOnly = buildApplicationDirectoryModel({
      leaves: FULL_PROCUREMENT,
      aiApplications: "enabled",
      agentOrchestration: "enabled",
    });
    expect(usageOnly.designEntry).toBeNull();
    expect(usageOnly.procurement?.entryPath).toBe("/procurement/copilot");

    // 只有设计叶、没有采购叶 ⇒ 只有设计入口，没有采购卡片
    const designOnly = buildApplicationDirectoryModel({
      leaves: [
        { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
      ],
      aiApplications: "enabled",
      agentOrchestration: "disabled",
    });
    expect(designOnly.designEntry?.path).toBe("/admin/ai-applications");
    expect(designOnly.procurement).toBeNull();

    // 开关关闭：设计/编排/任务隐藏，其他不受影响
    const flagsOff = buildApplicationDirectoryModel({
      leaves,
      aiApplications: "disabled",
      agentOrchestration: "disabled",
    });
    expect(flagsOff.designEntry).toBeNull();
    expect(flagsOff.procurement?.entryPath).toBe("/procurement/copilot");
    expect(flagsOff.agentEntries.map((entry) => entry.code)).toEqual([
      "item.agents",
      "item.agentRuntime",
    ]);
  });

  it("旧 /menu-config 叶子映射：采购叶标记 workspace，可选叶带已知开关", () => {
    const leaves = menuItemsToLeaves([
      menuItem("item.procurementChase", "/procurement/chase", 2750),
      menuItem("item.aiApplications", "/admin/ai-applications", 385),
      menuItem("item.agentOrchestration", "/agent-orchestrations", 383),
    ]);
    expect(leaves.find((leaf) => leaf.code === "item.procurementChase")).toMatchObject({
      placement: "workspace",
      flag: null,
    });
    expect(leaves.find((leaf) => leaf.code === "item.aiApplications")).toMatchObject({
      placement: "global",
      flag: "ENABLE_AI_APPLICATIONS",
    });
    expect(
      leaves.find((leaf) => leaf.code === "item.agentOrchestration"),
    ).toMatchObject({
      placement: "global",
      flag: "ENABLE_AGENT_ORCHESTRATION",
    });
  });
});


describe("NAV-06 旧采购/研究/Agent 链接回归与 i18n 同步", () => {
  const REPO_ROOT = resolve(__dirname, "..", "..", "..");

  it("App.tsx 保留旧采购七条、研究历史/对比/报告与 Agent 管理原路由", () => {
    const appSrc = readFileSync(resolve(REPO_ROOT, "frontend/src/App.tsx"), "utf8");
    for (const route of [
      'path="procurement/rfq"',
      'path="procurement/chase"',
      'path="procurement/bindings"',
      'path="procurement/knowledge"',
      'path="procurement/agents"',
      'path="procurement/copilot"',
      'path="procurement/pending-delivery"',
      'path="research"',
      'path="research/history"',
      'path="research/compare"',
      'path="research/:id"',
      'path="research/:id/report"',
      'path="agents"',
      'path="agents/run"',
      'path="agent-orchestrations"',
      'path="agent-tasks"',
      'path="admin/ai-applications"',
    ]) {
      expect(appSrc, `App.tsx 缺路由 ${route}`).toContain(route);
    }
  });

  it("模型中的采购/入口路径与 seed / App 路由逐字一致（不新增第二套路由）", () => {
    const seed = readFileSync(
      resolve(REPO_ROOT, "backend/scripts/seed_menu_config.py"),
      "utf8",
    );
    const expected = [
      ["item.procurementCopilot", "/procurement/copilot"],
      ["item.procurementAgents", "/procurement/agents"],
      ["item.procurementPendingDelivery", "/procurement/pending-delivery"],
      ["item.procurementChase", "/procurement/chase"],
      ["item.procurementRfq", "/procurement/rfq"],
      ["item.procurementBindings", "/procurement/bindings"],
      ["item.procurementKnowledge", "/procurement/knowledge"],
    ];
    for (const [code, path] of expected) {
      expect(seed).toContain(`"code": "${code}"`);
      expect(seed).toContain(`"path": "${path}"`);
      const leaf = resolveProcurementLeaves([
        { code, path, placement: "workspace" },
      ])[0];
      expect(leaf?.path).toBe(path);
    }
    const designOnly = buildApplicationDirectoryModel({
      leaves: [
        { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
      ],
      aiApplications: "enabled",
      agentOrchestration: "disabled",
    });
    expect(designOnly.designEntry?.path).toBe("/admin/ai-applications");
  });

  it("i18n NAV-06 专属块在 zh-CN / en-US 同步齐全且文案非空", () => {
    const zhSrc = readFileSync(resolve(REPO_ROOT, "frontend/src/i18n/zh-CN.ts"), "utf8");
    const enSrc = readFileSync(resolve(REPO_ROOT, "frontend/src/i18n/en-US.ts"), "utf8");
    expect(zhSrc).toContain("// --- NAV-06 ---");
    expect(enSrc).toContain("// --- NAV-06 ---");
    // 专属块位于文件末尾（最后一个顶层 key 之后不再新增其他区块）
    expect(zhSrc.trimEnd().endsWith("} as const;")).toBe(true);
    expect(enSrc.trimEnd().endsWith("} as const;")).toBe(true);

    const zhBlock = zhCN.applicationDirectory as unknown as Record<string, unknown>;
    const enBlock = enUS.applicationDirectory as unknown as Record<string, unknown>;
    expect(zhBlock).toBeTruthy();
    expect(enBlock).toBeTruthy();

    function flatten(obj: Record<string, unknown>, prefix: string): string[] {
      return Object.entries(obj).flatMap(([key, value]) => {
        const full = prefix ? `${prefix}.${key}` : key;
        if (typeof value === "string") return [full];
        if (value && typeof value === "object") {
          return flatten(value as Record<string, unknown>, full);
        }
        return [];
      });
    }
    const zhKeys = flatten(zhBlock, "").sort();
    const enKeys = flatten(enBlock, "").sort();
    expect(zhKeys.length).toBeGreaterThan(10);
    expect(enKeys).toEqual(zhKeys);
    for (const key of zhKeys) {
      const zhValue = key
        .split(".")
        .reduce<unknown>((acc, part) => (acc as Record<string, unknown>)?.[part], zhBlock);
      const enValue = key
        .split(".")
        .reduce<unknown>((acc, part) => (acc as Record<string, unknown>)?.[part], enBlock);
      expect(typeof zhValue).toBe("string");
      expect((zhValue as string).trim()).not.toBe("");
      expect((enValue as string).trim()).not.toBe("");
    }
  });

});

describe("NAV-R05 导航叶来源与开关裁决（组件侧契约）", () => {
  it("navigation 来源不以本地开关二次否决：叶在即其已知开关视为开启（关闭/待定均不否决）", () => {
    const leaves: ApplicationLeafInput[] = [
      {
        code: "item.aiApplications",
        path: "/admin/ai-applications",
        placement: "global",
        flag: "ENABLE_AI_APPLICATIONS",
      },
      { code: "item.agents", path: "/agents", placement: "global", flag: null },
      {
        code: "item.agentOrchestration",
        path: "/agent-orchestrations",
        placement: "global",
        flag: "ENABLE_AGENT_ORCHESTRATION",
      },
      {
        code: "item.agentTasks",
        path: "/agent-tasks",
        placement: "global",
        flag: "ENABLE_AGENT_ORCHESTRATION",
      },
    ];
    const model = buildApplicationDirectoryModel({
      leaves,
      leavesSource: "navigation",
      aiApplications: "disabled",
      agentOrchestration: "pending",
    });
    expect(model.designEntry?.code).toBe("item.aiApplications");
    expect(model.agentEntries.map((entry) => entry.code)).toEqual([
      "item.agents",
      "item.agentOrchestration",
      "item.agentTasks",
    ]);
  });

  it("legacy 来源仍按本地探测开关裁决（含 pending/error 不下发）", () => {
    const leaves: ApplicationLeafInput[] = [
      { code: "item.aiApplications", path: "/admin/ai-applications", placement: "global" },
      { code: "item.agents", path: "/agents", placement: "global" },
      { code: "item.agentOrchestration", path: "/agent-orchestrations", placement: "global" },
      { code: "item.agentTasks", path: "/agent-tasks", placement: "global" },
    ];
    const pending = buildApplicationDirectoryModel({
      leaves,
      leavesSource: "legacy",
      aiApplications: "pending",
      agentOrchestration: "pending",
    });
    expect(pending.designEntry).toBeNull();
    expect(pending.agentEntries.map((entry) => entry.code)).toEqual(["item.agents"]);

    const errorState = buildApplicationDirectoryModel({
      leaves,
      leavesSource: "legacy",
      aiApplications: "error",
      agentOrchestration: "error",
    });
    expect(errorState.designEntry).toBeNull();
    expect(errorState.agentEntries.map((entry) => entry.code)).toEqual(["item.agents"]);
  });

  it("未知 flag 两来源均 fail-closed：含入口叶与采购叶一律丢弃", () => {
    const leaves: ApplicationLeafInput[] = [
      {
        code: "item.aiApplications",
        path: "/admin/ai-applications",
        placement: "global",
        flag: "ENABLE_UNKNOWN_FLAG",
      },
      {
        code: "item.procurementChase",
        path: "/procurement/chase",
        placement: "workspace",
        flag: "ENABLE_UNKNOWN_FLAG",
      },
      {
        code: "item.researchSession",
        path: "/research",
        placement: "global",
        flag: "ENABLE_ANOTHER_UNKNOWN",
      },
    ];
    for (const leavesSource of ["navigation", "legacy"] as const) {
      const model = buildApplicationDirectoryModel({
        leaves,
        leavesSource,
        aiApplications: "enabled",
        agentOrchestration: "enabled",
      });
      expect(model.designEntry).toBeNull();
      expect(model.procurement).toBeNull();
      expect(model.researchEntries).toEqual([]);
    }
  });

  it("叶自带 path 作为路由事实源（卡片入口/子页/目录入口与高亮）", () => {
    const leaves: ApplicationLeafInput[] = [
      {
        code: "item.procurementChase",
        path: "/procurement/chase",
        placement: "workspace",
        flag: null,
      },
      {
        code: "item.procurementCopilot",
        path: "/procurement/copilot-v2",
        placement: "workspace",
        flag: null,
      },
      {
        code: "item.aiApplications",
        path: "/admin/ai-applications",
        placement: "global",
        flag: "ENABLE_AI_APPLICATIONS",
      },
    ];
    const model = buildApplicationDirectoryModel({
      leaves,
      leavesSource: "navigation",
      aiApplications: "disabled",
      agentOrchestration: "disabled",
    });
    expect(model.procurement?.entryPath).toBe("/procurement/copilot-v2");
    expect(model.procurement?.leaves.map((leaf) => leaf.path)).toEqual([
      "/procurement/copilot-v2",
      "/procurement/chase",
    ]);
    expect(model.designEntry?.path).toBe("/admin/ai-applications");
    expect(
      resolveActiveProcurementLeaf("/procurement/copilot-v2", model.procurement?.leaves ?? [])
        ?.code,
    ).toBe("item.procurementCopilot");
  });

  it("高亮：路径边界最长匹配（较长叶路径优先），前缀非边界与未授权路径返回 null", () => {
    const leaves = resolveProcurementLeaves([
      {
        code: "item.procurementChase",
        path: "/procurement/chase",
        placement: "workspace",
        flag: null,
      },
      {
        code: "item.procurementRfq",
        path: "/procurement/chase/rfq",
        placement: "workspace",
        flag: null,
      },
    ]);
    expect(
      resolveActiveProcurementLeaf("/procurement/chase/rfq/1", leaves)?.code,
    ).toBe("item.procurementRfq");
    expect(
      resolveActiveProcurementLeaf("/procurement/chase", leaves)?.code,
    ).toBe("item.procurementChase");
    expect(resolveActiveProcurementLeaf("/procurement/chaser", leaves)).toBeNull();
    expect(resolveActiveProcurementLeaf("/procurement/copilot", leaves)).toBeNull();
  });

  it("placement 过滤与重复叶去重：utility 不进卡片/入口；workspace 不进入口；global 不进采购", () => {
    const leaves: ApplicationLeafInput[] = [
      { code: "item.procurementChase", path: "/procurement/chase", placement: "utility" },
      { code: "item.aiApplications", path: "/admin/ai-applications", placement: "utility" },
      { code: "item.agents", path: "/agents", placement: "workspace" },
      { ...COPILOT, placement: "global" },
      { ...CHASE, placement: "workspace" },
      { ...CHASE, placement: "workspace" },
      { code: "item.researchSession", path: "/research", placement: "global" },
      { code: "item.researchSession", path: "/research", placement: "global" },
    ];
    const model = buildApplicationDirectoryModel({
      leaves,
      leavesSource: "navigation",
      aiApplications: "enabled",
      agentOrchestration: "enabled",
    });
    expect(model.procurement?.leaves.map((leaf) => leaf.code)).toEqual([
      "item.procurementChase",
    ]);
    expect(model.designEntry).toBeNull();
    expect(model.agentEntries).toEqual([]);
    expect(model.researchEntries.map((entry) => entry.code)).toEqual([
      "item.researchSession",
    ]);
  });
});
