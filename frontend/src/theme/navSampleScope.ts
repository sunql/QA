/**
 * NAV 视觉样板作用域（V1.3 · UI-V01 / UI-V05）。
 *
 * 为什么要有「作用域」而不是直接改全局 token：
 * - 《视觉验收标准》是**样板页**（数据中心 / 业务对象管理，V1.3 矩阵里的 V31）的判定基准；
 * - V1.3 总控要求「样板仅对隔离候选的 V31 路由启用」「G1 前其他页面仅做防回归」，
 *   UI-V01 验收标准另写明「普通路由与暗色模式不受试验样式影响」，UI-V05 要求
 *   「先挂样板根节点」「关闭样板后原有布局还原」；
 * - 因此标准值一律以 **CSS 变量** 表达：全局 token 保持原值（其它路由零影响），
 *   样板路由上由**外壳根节点**局部覆写 ⇒ 去掉覆写即整体还原。
 *
 * 各组件用 `var(--xxx, <改标准前的全局默认值>)` 消费本作用域变量；
 * 本模块是「样板路由判定」与「标准值 → CSS 变量」的唯一事实源。
 */
import type { CSSProperties } from "react";
import { useLocation } from "react-router-dom";

import { useThemeStore } from "../stores/themeStore";

/** 样板路由前缀（业务对象管理，含其对象工作台详情）。 */
export const NAV_SAMPLE_PATH_PREFIX = "/business-objects";

/**
 * 是否是样板路由。
 *
 * @param pathname 当前路由 pathname（不含 query/hash）。
 */
export function isNavSamplePath(pathname: string | null | undefined): boolean {
  if (!pathname) return false;
  if (pathname === NAV_SAMPLE_PATH_PREFIX) return true;
  return pathname.startsWith(`${NAV_SAMPLE_PATH_PREFIX}/`);
}

/**
 * 样板作用域内的 CSS 变量覆写（键 = CSS 变量名）。
 *
 * 取值逐条来自 `docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md` 的「桌面样板判定」表：
 * - 通栏 64±2px、无灰缝；
 * - 一级：普通文字 #B8CBE0（选中底 #3267A2 / 白字为全局值，不变）；
 * - 二级：中心标题 18px、分组 16px（叶 14px 为全局值，不变）、叶子选中文字 #2563C5
 *   （选中底 #DCE9FA 为全局值，不变）；
 * - 工作区：标题 20px/600、标题色 #161B22（页标题 / 二级中心标题 / 卡片名同色；
 *   辅助 #64748B 为全局值，不变）；
 * - 卡片：名称 16px 突出；正文 14px、辅助 13px；真实已发布绿 #21966A。
 */
export const NAV_SAMPLE_SCOPE_VARS: Readonly<Record<string, string>> = {
  // 通栏 64±2px
  "--header-height": "64px",
  // 通栏无灰缝（白底贯穿 ⇒ 无分隔线；全局仍是原色，普通路由不受影响）
  "--topbar-divider-color": "transparent",
  // 标题色 #161B22：二级中心标题与卡片名（页标题走 --page-title-color）
  "--nav-panel-title-color": "#161b22",
  "--card-name-color": "#161b22",
  // 一级：普通文字 #B8CBE0
  "--nav-rail-text": "#b8cbe0",
  // 二级：中心标题 18px / 分组 16px
  "--nav-panel-title-font-size": "18px",
  "--nav-group-font-size": "16px",
  // 二级：叶子选中文字 #2563C5
  "--nav-text-active": "#2563c5",
  // 工作区：标题 20px/600、标题色 #161B22
  "--page-title-font-size": "20px",
  "--page-title-color": "#161b22",
  // 卡片：名称 16px 突出；真实已发布绿 #21966A
  "--card-name-font-size": "16px",
  "--nav-published-color": "#21966a",
  // 卡片：正文 14px / 辅助 13px（DEV-09：实测域 13px、编码/描述/责任人 12px）
  "--card-body-font-size": "14px",
  "--card-aux-font-size": "13px",
};

/**
 * 当前是否应启用样板作用域（挂在**外壳根节点**上 ⇒ 变量向下级联到通栏/导航/页面/卡片）。
 *
 * 生效条件：① 当前是样板路由；② 浅色主题（暗色模式不受试验样式影响）。
 */
export function useNavSampleScope(): boolean {
  const location = useLocation();
  const isDark = useThemeStore((state) => state.isDark);
  return !isDark && isNavSamplePath(location.pathname);
}

/** 样板作用域的 inline style（未启用时返回 undefined ⇒ 走全局默认值）。 */
export function navSampleScopeStyle(enabled: boolean): CSSProperties | undefined {
  if (!enabled) return undefined;
  return NAV_SAMPLE_SCOPE_VARS as CSSProperties;
}
