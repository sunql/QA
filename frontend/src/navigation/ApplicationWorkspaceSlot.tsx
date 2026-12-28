/** NAV-09 · 二级侧栏的 applicationWorkspace 默认适配器（C 线局部导航接入）。
 *
 * 插槽 props `{center, pages, onNavigate}` 由 NAV-03 外壳传入：
 * - `pages` 是当前中心过滤后的 workspace 叶；先用 NAV-06 的
 *   `resolveProcurementLeaves` 按契约顺序/白名单收敛（无授权不注入、隐藏项不显示），
 *   非采购中心时退化为按 pages 顺序渲染通用工作区叶；
 * - 高亮取 `useLocation()` 当前路径（边界最长匹配，未知/未授权不高亮）；
 * - 收藏复用共享 `useHomeFavorites` store（与首页/外壳同一份收藏）。
 */
import { useCallback, useMemo } from "react";
import { useLocation } from "react-router-dom";
import { message } from "antd";

import { useTranslation } from "../i18n";
import { useHomeFavorites } from "../hooks/useHomeFavorites";
import {
  resolveActiveProcurementLeaf,
  resolveProcurementLeaves,
  type ProcurementWorkspaceLeaf,
} from "../components/applications/applicationDirectoryModel";
import NavItem from "../components/layout/NavItem";
import layoutStyles from "../components/layout/layout.module.css";
import type { ApplicationWorkspaceProps } from "./navigationSlots";
import {
  navPageToApplicationLeaf,
  type ApplicationLeafInput,
} from "./navigationLeaves";

export interface SlotItem {
  code: string;
  labelKey: string;
  iconCode?: string | null;
  path: string | null;
}

function normalizePath(pathname: string): string {
  const withoutQuery = pathname.split("?")[0]?.split("#")[0] ?? "";
  if (!withoutQuery) return "/";
  return withoutQuery.length > 1
    ? withoutQuery.replace(/\/+$/, "")
    : withoutQuery;
}

function pathMatches(pathname: string, target: string): boolean {
  return pathname === target || pathname.startsWith(`${target}/`);
}

function resolveActiveGenericCode(
  pathname: string,
  pages: readonly SlotItem[],
): string | null {
  const normalized = normalizePath(pathname);
  let matched: SlotItem | null = null;
  let matchedLength = -1;
  for (const page of pages) {
    if (!page.path) continue;
    const target = normalizePath(page.path);
    if (!pathMatches(normalized, target)) continue;
    if (target.length > matchedLength) {
      matched = page;
      matchedLength = target.length;
    }
  }
  return matched?.code ?? null;
}

function procurementLeafToItem(leaf: ProcurementWorkspaceLeaf): SlotItem {
  return {
    code: leaf.code,
    labelKey: leaf.labelKey,
    iconCode: leaf.iconCode,
    path: leaf.path,
  };
}

function dedupeGenericPages(pages: ApplicationWorkspaceProps["pages"]): SlotItem[] {
  const seen = new Set<string>();
  const items: SlotItem[] = [];
  for (const page of pages) {
    if (seen.has(page.code) || !page.path) continue;
    seen.add(page.code);
    items.push({
      code: page.code,
      labelKey: page.labelKey,
      iconCode: page.iconCode,
      path: page.path,
    });
  }
  return items;
}

export default function ApplicationWorkspaceSlot({
  center,
  pages,
  onNavigate,
}: ApplicationWorkspaceProps): JSX.Element {
  const { t } = useTranslation();
  const location = useLocation();
  const { codes, toggle } = useHomeFavorites();

  const leafInputs = useMemo<ApplicationLeafInput[]>(
    () => pages.map(navPageToApplicationLeaf),
    [pages],
  );
  const procurementLeaves = useMemo(
    () => resolveProcurementLeaves(leafInputs),
    [leafInputs],
  );
  const items = useMemo<SlotItem[]>(
    () =>
      procurementLeaves.length > 0
        ? procurementLeaves.map(procurementLeafToItem)
        : dedupeGenericPages(pages),
    [procurementLeaves, pages],
  );

  const activeCode = useMemo(() => {
    if (procurementLeaves.length > 0) {
      return resolveActiveProcurementLeaf(location.pathname, procurementLeaves)
        ?.code ?? null;
    }
    return resolveActiveGenericCode(location.pathname, items);
  }, [items, location.pathname, procurementLeaves]);

  const handleToggleFavorite = useCallback(
    (code: string): void => {
      void toggle(code).catch(() => {
        void message.error(t("applicationDirectory.workspace.favoriteError"));
      });
    },
    [toggle, t],
  );

  return (
    <div
      data-testid="application-workspace-slot"
      data-center={center.code}
      aria-label={t("applicationDirectory.workspace.navLabel")}
    >
      <ul className={layoutStyles.navGroupItems}>
        {items.map((item) => (
          <NavItem
            key={item.code}
            item={item}
            isActive={item.code === activeCode}
            onNavigate={onNavigate}
            isFavorite={codes.includes(item.code)}
            onToggleFavorite={handleToggleFavorite}
          />
        ))}
      </ul>
    </div>
  );
}
