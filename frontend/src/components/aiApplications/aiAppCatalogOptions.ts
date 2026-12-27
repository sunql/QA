/** APP-01 · 设计器**获准资源目录**的下拉项（中文可见 + 原键可反查）。
 *
 * 为什么不全用后端 `label`：
 * - 后端标签里混着**裸英文枚举**（`2026.12.1（ACTIVE）` / `m（chat）`）
 *   ⇒ 违反《界面可用性与可理解性规范》§1.1；
 * - 后端标签里混着**内部键**（知识快照 ID / 数据集键）⇒ 违反 §1.2
 *   （内部键不直接示人）。
 *
 * 这里重新拼装：
 * - `label` = **可读的中文**（枚举走 i18n，内部键换成可读描述）；
 * - `title` = **后端原始标签**（浏览器悬浮提示里保留原键，便于反查接口 / 日志）。
 */
import {
  isRuleSelectable,
  modelCapabilityLabel,
  releaseStatusLabel,
  ruleStateMarks,
  type Translate,
} from "./aiAppLabels";
import type { AiAppDesignerCatalog } from "../../types/aiApplications";

/** antd Select 的下拉项（`title` ⇒ 悬浮提示里显示原键）。 */
export interface CatalogOption {
  value: string | number;
  label: string;
  title?: string;
  /** 不可选（前端先禁用 ⇒ 不许填完才炸；后端仍会拒绝）。 */
  disabled?: boolean;
}

export interface CatalogOptions {
  releases: CatalogOption[];
  objects: CatalogOption[];
  metrics: CatalogOption[];
  snapshots: CatalogOption[];
  models: CatalogOption[];
  tools: CatalogOption[];
  roles: CatalogOption[];
  rules: CatalogOption[];
  datasets: CatalogOption[];
  queryKinds: CatalogOption[];
}

const EMPTY_OPTIONS: CatalogOptions = {
  releases: [],
  objects: [],
  metrics: [],
  snapshots: [],
  models: [],
  tools: [],
  roles: [],
  rules: [],
  datasets: [],
  queryKinds: [],
};

/**
 * 由目录载荷拼出下拉项。
 *
 * ⚠️ 载荷缺失一律降级为空数组（渲染期不得抛错 —— 见 `normalizeCatalog` 注释）。
 */
export function buildCatalogOptions(
  catalog: AiAppDesignerCatalog | null,
  t: Translate,
): CatalogOptions {
  if (catalog === null) return EMPTY_OPTIONS;
  return {
    releases: catalog.semanticReleases.map((item) => ({
      value: item.releaseId,
      label: `${t("aiApplications.designer.releaseLabel", {
        version: item.version,
      })}（${releaseStatusLabel(t, item.status)}）`,
    })),
    objects: catalog.objects.map((item) => ({
      value: item.objectCode,
      label: item.label,
      title: item.label,
    })),
    metrics: catalog.metrics.map((item) => ({
      value: `${item.metricCode}@${item.version}`,
      label: item.label,
      title: item.label,
    })),
    snapshots: catalog.knowledgeSnapshots.map((item) => ({
      value: item.snapshotId,
      // 内部键不直接示人 ⇒ 只显示「知识快照（N 条）」；原键放在悬浮提示里。
      label: `${t("aiApplications.designer.snapshotLabel", {
        count: item.itemCount,
      })}${item.expired ? `（${t("aiApplications.designer.snapshotExpired")}）` : ""}`,
      title: item.label,
    })),
    models: catalog.modelConfigs.map((item) => ({
      value: item.modelConfigId,
      label: `${item.modelName}（${modelCapabilityLabel(t, item.capabilityType)}）`,
      title: item.label,
    })),
    tools: catalog.tools.map((item) => ({
      value: item.name,
      label: item.label,
      title: item.label,
    })),
    roles: catalog.roles.map((item) => ({
      value: item.roleCode,
      label: item.label,
      title: item.label,
    })),
    rules: catalog.rules.map((item) => {
      // 决策表：原键 + 中文名 + 中文状态；退役 / 过期 / 尚未生效 ⇒ 禁用并说明。
      const selectable = isRuleSelectable(item);
      const marks = ruleStateMarks(t, item).filter((mark) => mark !== "");
      if (!selectable) {
        marks.push(t("aiApplications.designer.ruleNotSelectable"));
      }
      const suffix = marks.length > 0 ? `（${marks.join(" · ")}）` : "";
      return {
        value: `${item.code}@${item.version}`,
        label: `${item.code}@${item.version} · ${item.name}${suffix}`,
        title: item.label,
        disabled: !selectable,
      };
    }),
    datasets: catalog.datasets.map((item) => ({
      value: item.datasetKey,
      // ⚠️ 数据集**没有中文名**（契约里只有 key）⇒ 只能「中文前缀 + key」。
      label: `${t("aiApplications.designer.datasetLabel")} · ${item.datasetKey}`,
      title: item.label,
    })),
    queryKinds: (catalog.queryKinds ?? []).map((kind) => {
      const label = t(`aiApplications.designer.queryKinds.${kind}`);
      return {
        value: kind,
        label: label === `aiApplications.designer.queryKinds.${kind}` ? kind : label,
        title: label === `aiApplications.designer.queryKinds.${kind}` ? kind : label,
      };
    }),
  };
}
