/**
 * 对象工作台的**公共页签注册**（ONT-03 · V1.4）。
 *
 * 任务书口径：「ONT-03 统一提交工作台公共页签注册，ONT-04 提供独立面板和
 * 接入测试」⇒ 本模块是**注册机制**的唯一权威：
 *
 * - 每一项声明自己的 `key`、导航文案 i18n key、以及**可用性探测**
 *   （服务端决定：开关关闭 ⇒ 探测失败 ⇒ **该页签不出现** ⇒ 工作台
 *   回落到原页面，验收 C05 / C12）；
 * - 消费方（ONT-04）只需往 `EXTRA_WORKBENCH_SECTIONS` 里追加一项，
 *   **不改** `ObjectWorkbenchPage`（避免工作台页面变成「谁都能加一段」的
 *   拼装场）。
 */
import type { ComponentType } from "react";
import { getObjectGovernancePanel } from "../../api/ontologyGovernance";
import { getObjectKnowledge } from "../../api/objectKnowledge";
import { getOntologyActionsView } from "../../api/ontologyActions";
import ObjectActionsPanel from "./ObjectActionsPanel";
import ObjectGovernancePanel from "./ObjectGovernancePanel";
import ObjectKnowledgePanel from "./ObjectKnowledgePanel";

export interface WorkbenchSectionProps {
  /** 当前对象 code。 */
  code: string;
}

export interface WorkbenchExtraSection {
  /** 唯一 key（导航与内容区共用）。 */
  key: string;
  /** 导航文案 i18n key。 */
  labelKey: string;
  /** 可用性探测：resolve false ⇒ 该页签**不出现**在导航里。 */
  isEnabled: (code: string) => Promise<boolean>;
  /** 面板组件。 */
  Component: ComponentType<WorkbenchSectionProps>;
}

/** 治理页签的可用性探测：服务端开关关闭 ⇒ 整组 404 ⇒ 不显示。 */
async function probeGovernance(code: string): Promise<boolean> {
  try {
    // 探测不弹全局错误 toast（404/403 都是「不可用」信号，由是否显示页签表达）。
    await getObjectGovernancePanel(code, { silentErrors: true });
    return true;
  } catch {
    // 404 = 新入口未启用（服务端开关关闭）；其它失败同样不显示该页签 ——
    // 治理面故障不该把整个工作台导航搞坏。
    return false;
  }
}

/** 实例与知识页签的可用性探测：服务端开关关闭 ⇒ 整组 404 ⇒ 不显示。 */
async function probeObjectKnowledge(code: string): Promise<boolean> {
  try {
    await getObjectKnowledge(code, { silentErrors: true });
    return true;
  } catch {
    // 404 = ONT-04 新入口未启用；其它失败同样不显示该页签（不拖坏工作台导航）。
    return false;
  }
}

/** ONT-05 动作配置页签探测：服务端开关关闭 ⇒ 整组 404 ⇒ 不显示。 */
async function probeActions(code: string): Promise<boolean> {
  try {
    // ONT-05 仅隔离测试沙箱可用（非沙箱 ⇒ 403）；探测静默，失败即不显示页签。
    await getOntologyActionsView(code, { silentErrors: true });
    return true;
  } catch {
    return false;
  }
}

/** 已注册的工作台扩展页签（追加即可扩展，勿改工作台页面本体）。 */
export const EXTRA_WORKBENCH_SECTIONS: WorkbenchExtraSection[] = [
  {
    key: "releaseGovernance",
    labelKey: "objectWorkbench.sections.releaseGovernance",
    isEnabled: probeGovernance,
    Component: ObjectGovernancePanel,
  },
  {
    key: "objectKnowledge",
    labelKey: "objectWorkbench.sections.objectKnowledge",
    isEnabled: probeObjectKnowledge,
    Component: ObjectKnowledgePanel,
  },
  {
    key: "ontologyActions",
    labelKey: "objectWorkbench.sections.ontologyActions",
    isEnabled: probeActions,
    Component: ObjectActionsPanel,
  },
];
