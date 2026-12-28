/** NAV-06 · 应用目录与采购协同工作区（纯模型，无 React 依赖）。
 *
 * 边界（NAV-01 契约冻结 §5 / §11）：
 * - 目录是**授权入口聚合**：只消费有效导航叶（`E(user)`）与现有
 *   `GET /me/ai-applications` 已发布应用目录；不新增授权码、不新增应用实体、
 *   不要求设计权限；
 * - 采购协同卡片由**有效采购工作区叶码**推导：无授权无卡片，隐藏三项
 *   （rfq / bindings / knowledge）绝不因聚合被注入；
 * - 设计权与使用权互不推导；设计入口受 `ENABLE_AI_APPLICATIONS` + 原授权叶
 *   （`item.aiApplications`）控制；编排/任务受 `ENABLE_AGENT_ORCHESTRATION`；
 * - 路径沿用旧路由（/procurement/*、/research/*、/agents*、/admin/ai-applications），
 *   不新增第二套业务路由；未知/未授权路径不高亮、不回落首个。
 *
 * 全部函数纯函数、不修改入参。
 */

/** 候选应用目录路由（由 NAV-03 统一挂接 App.tsx；本包不改 App.tsx）。 */
export const APPLICATION_DIRECTORY_PATH = "/applications";

/** 采购协同在目录中的聚合键（不是数据库 appKey，只是前端目录卡片稳定键）。 */
export const PROCUREMENT_APP_KEY = "procurement";

export type LeafPlacement = "global" | "workspace" | "utility" | null;

/** 叶来源：navigation = 新导航 `GET /menu-config/navigation`（服务端已按 E(user) 过滤）。 */
export type LeavesSource = "navigation" | "legacy";

/** 受控导航叶加载态（由上层导航请求持有并传入）。 */
export type LeavesLoadStatus = "loading" | "ready" | "error";

/**
 * 有效叶的入参形状（组件侧唯一契约）。
 *
 * - `navigation` 来源：直接可传 `NavPage`（nav-v1 响应里的 `Page`）——
 *   两者字段**结构兼容**（`code/path/labelKey/placement/flag/sortOrder` 同名同型），
 *   多余字段（`presentationId/canonical/aliasOf/presentations`）被忽略；
 * - `legacy` 来源：旧 `/menu-config` 两层菜单经 `menuItemsToLeaves` 转换。
 *
 * 语义（契约 §5.1）：
 * - `navigation` 来源的叶**已由服务端按「授权 ∩ 全祖先可见 ∩ 功能开关」过滤**
 *   ⇒ 叶在即代表该叶有权且其开关已开；`visible` 缺省或 true 即可，
 *   若显式给 false 则该叶被丢弃（保守）。
 * - `labelKey` 仅作诊断用：组件自用 i18n 键渲染，不依赖调用方传的 labelKey。
 */
export interface ApplicationLeafInput {
  code: string;
  path?: string | null;
  labelKey?: string;
  visible?: boolean;
  placement?: LeafPlacement;
  flag?: string | null;
  sortOrder?: number;
}

export interface ApplicationFlags {
  /** ENABLE_AI_APPLICATIONS：已发布应用目录 + 应用设计入口。 */
  enableAiApplications?: boolean;
  /** ENABLE_AGENT_ORCHESTRATION：通用 Agent 编排 / Agent 任务。 */
  enableAgentOrchestration?: boolean;
  /** ENABLE_AI_APP_DESIGNER：只闸设计器向导端点，不闸原管理页入口。 */
  enableAiAppDesigner?: boolean;
}

/** 开关解析态：pending = 尚未确定；error = 查询失败（显式错误，不冒充空）。 */
export type FlagState = "enabled" | "disabled" | "pending" | "error";

export interface ProcurementWorkspaceLeaf {
  code: string;
  path: string;
  labelKey: string;
  descriptionKey: string;
  iconCode: string;
  hiddenByDefault: boolean;
}

export interface ProcurementCardModel {
  key: typeof PROCUREMENT_APP_KEY;
  nameKey: string;
  descriptionKey: string;
  entryPath: string;
  leaves: ProcurementWorkspaceLeaf[];
}

export interface DirectoryEntryModel {
  code: string;
  path: string;
  labelKey: string;
  descriptionKey: string;
  iconCode: string;
}

export interface ApplicationDirectoryModel {
  procurement: ProcurementCardModel | null;
  designEntry: DirectoryEntryModel | null;
  agentEntries: DirectoryEntryModel[];
  researchEntries: DirectoryEntryModel[];
}

/** 采购工作区子页定义（顺序即契约默认优先级：copilot > agents > pending > chase > rfq > bindings > knowledge）。 */
export const PROCUREMENT_WORKSPACE_DEFINITIONS: readonly ProcurementWorkspaceLeaf[] = [
  {
    code: "item.procurementCopilot",
    path: "/procurement/copilot",
    labelKey: "applicationDirectory.leaf.copilot",
    descriptionKey: "applicationDirectory.leaf.copilotDesc",
    iconCode: "message",
    hiddenByDefault: false,
  },
  {
    code: "item.procurementAgents",
    path: "/procurement/agents",
    labelKey: "applicationDirectory.leaf.agents",
    descriptionKey: "applicationDirectory.leaf.agentsDesc",
    iconCode: "appstore",
    hiddenByDefault: false,
  },
  {
    code: "item.procurementPendingDelivery",
    path: "/procurement/pending-delivery",
    labelKey: "applicationDirectory.leaf.pendingDelivery",
    descriptionKey: "applicationDirectory.leaf.pendingDeliveryDesc",
    iconCode: "tags",
    hiddenByDefault: false,
  },
  {
    code: "item.procurementChase",
    path: "/procurement/chase",
    labelKey: "applicationDirectory.leaf.chase",
    descriptionKey: "applicationDirectory.leaf.chaseDesc",
    iconCode: "partition",
    hiddenByDefault: false,
  },
  {
    code: "item.procurementRfq",
    path: "/procurement/rfq",
    labelKey: "applicationDirectory.leaf.rfq",
    descriptionKey: "applicationDirectory.leaf.rfqDesc",
    iconCode: "file",
    hiddenByDefault: true,
  },
  {
    code: "item.procurementBindings",
    path: "/procurement/bindings",
    labelKey: "applicationDirectory.leaf.bindings",
    descriptionKey: "applicationDirectory.leaf.bindingsDesc",
    iconCode: "partition",
    hiddenByDefault: true,
  },
  {
    code: "item.procurementKnowledge",
    path: "/procurement/knowledge",
    labelKey: "applicationDirectory.leaf.knowledge",
    descriptionKey: "applicationDirectory.leaf.knowledgeDesc",
    iconCode: "book",
    hiddenByDefault: true,
  },
];

type EntrySection = "design" | "agents" | "research";

interface ApplicationEntryDefinition extends DirectoryEntryModel {
  section: EntrySection;
  flag: string | null;
}

const APPLICATION_ENTRY_DEFINITIONS: readonly ApplicationEntryDefinition[] = [
  {
    code: "item.aiApplications",
    path: "/admin/ai-applications",
    labelKey: "applicationDirectory.entries.design",
    descriptionKey: "applicationDirectory.entries.designDesc",
    iconCode: "cluster",
    section: "design",
    flag: "ENABLE_AI_APPLICATIONS",
  },
  {
    code: "item.agents",
    path: "/agents",
    labelKey: "applicationDirectory.entries.agents",
    descriptionKey: "applicationDirectory.entries.agentsDesc",
    iconCode: "appstore",
    section: "agents",
    flag: null,
  },
  {
    code: "item.agentRuntime",
    path: "/agents/run",
    labelKey: "applicationDirectory.entries.agentRuntime",
    descriptionKey: "applicationDirectory.entries.agentRuntimeDesc",
    iconCode: "thunderbolt",
    section: "agents",
    flag: null,
  },
  {
    code: "item.agentOrchestration",
    path: "/agent-orchestrations",
    labelKey: "applicationDirectory.entries.agentOrchestration",
    descriptionKey: "applicationDirectory.entries.agentOrchestrationDesc",
    iconCode: "cluster",
    section: "agents",
    flag: "ENABLE_AGENT_ORCHESTRATION",
  },
  {
    code: "item.agentTasks",
    path: "/agent-tasks",
    labelKey: "applicationDirectory.entries.agentTasks",
    descriptionKey: "applicationDirectory.entries.agentTasksDesc",
    iconCode: "cluster",
    section: "agents",
    flag: "ENABLE_AGENT_ORCHESTRATION",
  },
  {
    code: "item.researchSession",
    path: "/research",
    labelKey: "applicationDirectory.entries.research",
    descriptionKey: "applicationDirectory.entries.researchDesc",
    iconCode: "experiment",
    section: "research",
    flag: null,
  },
  {
    code: "item.researchCompare",
    path: "/research/compare",
    labelKey: "applicationDirectory.entries.researchCompare",
    descriptionKey: "applicationDirectory.entries.researchCompareDesc",
    iconCode: "barchart",
    section: "research",
    flag: null,
  },
];

/** 与 NAV-01 元数据一致的已知叶开关（旧 /menu-config 不返回 flag ⇒ 前端显式标注）。 */
const KNOWN_LEAF_FLAGS: Readonly<Record<string, string>> = Object.freeze(
  Object.fromEntries(
    APPLICATION_ENTRY_DEFINITIONS.filter((entry) => entry.flag !== null).map(
      (entry) => [entry.code, entry.flag as string],
    ),
  ),
);

const KNOWN_LEAF_PLACEMENTS: Readonly<Record<string, "global" | "workspace">> =
  Object.freeze({
    ...Object.fromEntries(
      PROCUREMENT_WORKSPACE_DEFINITIONS.map(
        (leaf) => [leaf.code, "workspace" as const],
      ),
    ),
    ...Object.fromEntries(
      APPLICATION_ENTRY_DEFINITIONS.map(
        (entry) => [entry.code, "global" as const],
      ),
    ),
  });

/** 组件已知的叶开关集合（与 NAV-01 元数据一致）；未知 flag 一律 fail-closed。 */
const KNOWN_FLAGS: ReadonlySet<string> = new Set([
  "ENABLE_AI_APPLICATIONS",
  "ENABLE_AGENT_ORCHESTRATION",
]);

function isKnownFlag(flag: string | null | undefined): boolean {
  return flag === null || flag === undefined || KNOWN_FLAGS.has(flag);
}

function isEffectiveLeaf(leaf: ApplicationLeafInput): boolean {
  return (
    leaf.visible !== false &&
    typeof leaf.code === "string" &&
    leaf.code !== "" &&
    isKnownFlag(leaf.flag)
  );
}

function normalizePath(pathname: string): string {
  const withoutQuery = pathname.split("?")[0]?.split("#")[0] ?? "";
  if (withoutQuery.length === 0) return "/";
  return withoutQuery.length > 1
    ? withoutQuery.replace(/\/+$/, "")
    : withoutQuery;
}

function pathMatches(pathname: string, target: string): boolean {
  return pathname === target || pathname.startsWith(`${target}/`);
}

/** 旧 /menu-config 叶子 → 统一叶输入（采购叶标 workspace，可选叶带已知 flag）。 */
export function menuItemsToLeaves(
  items: readonly {
    code: string;
    path: string | null;
    sortOrder?: number;
    labelKey?: string;
  }[],
): ApplicationLeafInput[] {
  return items.map((item) => ({
    code: item.code,
    path: item.path,
    labelKey: item.labelKey,
    visible: true,
    placement: KNOWN_LEAF_PLACEMENTS[item.code] ?? "global",
    flag: KNOWN_LEAF_FLAGS[item.code] ?? null,
    sortOrder: item.sortOrder,
  }));
}

/**
 * 从有效叶输入中筛选采购工作区子页。
 *
 * 只返回入参中真实存在且有效（visible !== false、位置允许）的叶；
 * 不注入任何静态定义 ⇒ 无授权无卡片、隐藏三项不会因聚合显示。
 *
 * 路径优先取**叶自带**的 path（navigation 来源 = 服务端 `menu_config.path`，
 * 是路由唯一事实源）；叶未给路径时回落静态定义（旧 URL 兜底）。
 */
export function resolveProcurementLeaves(
  leaves: readonly ApplicationLeafInput[] | null | undefined,
): ProcurementWorkspaceLeaf[] {
  if (!leaves || leaves.length === 0) return [];
  const byCode = new Map<string, ApplicationLeafInput>();
  for (const leaf of leaves) {
    if (!isEffectiveLeaf(leaf)) continue;
    if (leaf.placement !== undefined && leaf.placement !== null && leaf.placement !== "workspace") {
      continue;
    }
    byCode.set(leaf.code, leaf);
  }
  return PROCUREMENT_WORKSPACE_DEFINITIONS.filter((definition) =>
    byCode.has(definition.code),
  ).map((definition) => {
    const leaf = byCode.get(definition.code);
    const leafPath = leaf?.path;
    return {
      ...definition,
      path:
        typeof leafPath === "string" && leafPath.length > 0
          ? leafPath
          : definition.path,
    };
  });
}

/** 工作区入口路径：默认 Copilot，无权时按契约顺序取首个合法子页；无授权返回 null。 */
export function resolveProcurementEntryPath(
  leaves: readonly ApplicationLeafInput[] | null | undefined,
): string | null {
  const resolved = resolveProcurementLeaves(leaves);
  return resolved.length > 0 ? resolved[0].path : null;
}

/** 路径 → 当前高亮的授权采购子页（最长路径边界匹配；未知/未授权 ⇒ null，不回落首个）。 */
export function resolveActiveProcurementLeaf(
  pathname: string,
  leaves: readonly ProcurementWorkspaceLeaf[],
): ProcurementWorkspaceLeaf | null {
  const normalized = normalizePath(pathname);
  let matched: ProcurementWorkspaceLeaf | null = null;
  for (const leaf of leaves) {
    if (!pathMatches(normalized, leaf.path)) continue;
    if (matched === null || leaf.path.length > matched.path.length) {
      matched = leaf;
    }
  }
  return matched;
}

/** 路径是否命中已知采购子页定义（用于「直达未授权子页」提示；不用于授权裁决）。 */
export function resolveKnownProcurementLeafByPath(
  pathname: string,
): ProcurementWorkspaceLeaf | null {
  const normalized = normalizePath(pathname);
  let matched: ProcurementWorkspaceLeaf | null = null;
  for (const leaf of PROCUREMENT_WORKSPACE_DEFINITIONS) {
    if (!pathMatches(normalized, leaf.path)) continue;
    if (matched === null || leaf.path.length > matched.path.length) {
      matched = leaf;
    }
  }
  return matched;
}

function isEntryPlacementAllowed(leaf: ApplicationLeafInput): boolean {
  return leaf.placement !== "workspace" && leaf.placement !== "utility";
}

/**
 * 开关裁决（fail-closed）。
 *
 * 契约 §5.1：未知 flag 一律不通过。
 *
 * ⚠️ **来源差异**：`navigation` 来源的叶已由服务端按「授权 ∩ 全祖先可见 ∩
 * 开关开启」过滤（契约 §5.1 的 E(user)）⇒ 叶在即代表其开关已开，
 * 前端**不得**用本地开关状态二次否决；`legacy` 来源的旧 `/menu-config`
 * 不携带 flag，前端才需按探测到的开关状态裁决。
 */
function flagAllows(input: {
  flag: string | null | undefined;
  leavesSource: LeavesSource;
  aiApplications: FlagState;
  agentOrchestration: FlagState;
}): boolean {
  const { flag, leavesSource, aiApplications, agentOrchestration } = input;
  if (flag === null || flag === undefined) return true;
  if (!KNOWN_FLAGS.has(flag)) return false; // 未知 flag fail-closed（契约 §5.1）
  if (leavesSource === "navigation") {
    return true; // 服务端 E(user) 已按 FLAG 过滤；不得本地二次否决
  }
  if (flag === "ENABLE_AI_APPLICATIONS") return aiApplications === "enabled";
  if (flag === "ENABLE_AGENT_ORCHESTRATION") return agentOrchestration === "enabled";
  return false;
}

function allowedEntryLeaves(
  leaves: readonly ApplicationLeafInput[] | null | undefined,
  leavesSource: LeavesSource,
  aiApplications: FlagState,
  agentOrchestration: FlagState,
): Map<string, ApplicationLeafInput> {
  const allowed = new Map<string, ApplicationLeafInput>();
  if (!leaves) return allowed;
  for (const leaf of leaves) {
    if (!isEffectiveLeaf(leaf) || !isEntryPlacementAllowed(leaf)) continue;
    const definition = APPLICATION_ENTRY_DEFINITIONS.find(
      (entry) => entry.code === leaf.code,
    );
    if (!definition) continue;
    const flag =
      leavesSource === "navigation"
        ? leaf.flag !== undefined
          ? leaf.flag
          : definition.flag
        : definition.flag;
    if (
      flagAllows({
        flag,
        leavesSource,
        aiApplications,
        agentOrchestration,
      }) &&
      !allowed.has(definition.code)
    ) {
      allowed.set(definition.code, leaf);
    }
  }
  return allowed;
}

function toEntryModel(
  definition: ApplicationEntryDefinition,
  leaf: ApplicationLeafInput | undefined,
): DirectoryEntryModel {
  const leafPath = leaf?.path;
  return {
    code: definition.code,
    path:
      typeof leafPath === "string" && leafPath.length > 0
        ? leafPath
        : definition.path,
    labelKey: definition.labelKey,
    descriptionKey: definition.descriptionKey,
    iconCode: definition.iconCode,
  };
}

export interface BuildDirectoryModelInput {
  leaves: readonly ApplicationLeafInput[] | null | undefined;
  aiApplications: FlagState;
  agentOrchestration: FlagState;
  /** 叶来源（缺省 legacy，保持旧调用兼容）。 */
  leavesSource?: LeavesSource;
}

/** 组装应用目录模型：采购卡片 + 设计入口 + Agent 管理 + 研究分析。 */
export function buildApplicationDirectoryModel(
  input: BuildDirectoryModelInput,
): ApplicationDirectoryModel {
  const leavesSource: LeavesSource = input.leavesSource ?? "legacy";
  const procurementLeaves = resolveProcurementLeaves(input.leaves);
  const procurement: ProcurementCardModel | null =
    procurementLeaves.length > 0
      ? {
          key: PROCUREMENT_APP_KEY,
          nameKey: "applicationDirectory.procurement.name",
          descriptionKey: "applicationDirectory.procurement.description",
          entryPath: procurementLeaves[0].path,
          leaves: procurementLeaves,
        }
      : null;
  const allowed = allowedEntryLeaves(
    input.leaves,
    leavesSource,
    input.aiApplications,
    input.agentOrchestration,
  );
  const designDefinition = APPLICATION_ENTRY_DEFINITIONS.find(
    (entry) => entry.section === "design" && allowed.has(entry.code),
  );
  return {
    procurement,
    designEntry: designDefinition
      ? toEntryModel(designDefinition, allowed.get(designDefinition.code))
      : null,
    agentEntries: APPLICATION_ENTRY_DEFINITIONS.filter(
      (entry) => entry.section === "agents" && allowed.has(entry.code),
    ).map((entry) => toEntryModel(entry, allowed.get(entry.code))),
    researchEntries: APPLICATION_ENTRY_DEFINITIONS.filter(
      (entry) => entry.section === "research" && allowed.has(entry.code),
    ).map((entry) => toEntryModel(entry, allowed.get(entry.code))),
  };
}

/** 有效叶中是否包含任一受 ENABLE_AGENT_ORCHESTRATION 控制的叶。 */
export function hasOrchestrationLeaf(
  leaves: readonly ApplicationLeafInput[] | null | undefined,
): boolean {
  if (!leaves) return false;
  return leaves.some(
    (leaf) =>
      isEffectiveLeaf(leaf) &&
      (leaf.code === "item.agentOrchestration" || leaf.code === "item.agentTasks"),
  );
}
