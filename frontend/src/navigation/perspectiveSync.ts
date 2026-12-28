/** NAV-09 · 视角（perspective）与 URL 查询参数同步（纯函数）。
 *
 * 契约依据（docs/nav/contract.md §7.1 与 NAV-05 dataPerspective.ts 头注释）：
 * - 视角参数放 URL query `perspective=business|technical`，**不占用** `view=card|list`；
 * - 写入视角时必须**保留其它 query**（tab / draftKey / view / domain / q / status / page）；
 * - 读取时只接受 `business` / `technical`，其它值一律视为「未指定」，由调用方回落
 *   到该中心自己的默认视角；
 * - URL 是外壳与 DataPerspectiveProvider 的单一真值来源：两侧都只读同一个参数。
 */
import type { NavPerspective } from "../types/menuConfig";

export const PERSPECTIVE_QUERY_KEY = "perspective";

const VALID_PERSPECTIVES: readonly NavPerspective[] = ["business", "technical"];

function splitQuery(path: string): [string, string] {
  const index = path.indexOf("?");
  if (index < 0) return [path, ""];
  return [path.slice(0, index), path.slice(index + 1)];
}

/** 从 query 串读取视角；非法值返回 null（调用方回落默认视角）。 */
export function readPerspectiveParam(search: string): NavPerspective | null {
  const raw = new URLSearchParams(search).get(PERSPECTIVE_QUERY_KEY);
  if (raw === null) return null;
  return VALID_PERSPECTIVES.includes(raw as NavPerspective)
    ? (raw as NavPerspective)
    : null;
}

/**
 * 在给定 query 串上写入（或清理）视角参数，**保留其它 query**。
 *
 * - `perspective` 为 null ⇒ 删除该参数（回落默认视角时不留脏参数）；
 * - 返回值以 `?` 开头；没有剩余参数时返回空串。
 */
export function writePerspectiveParam(
  search: string,
  perspective: NavPerspective | null,
): string {
  const params = new URLSearchParams(search);
  if (perspective) params.set(PERSPECTIVE_QUERY_KEY, perspective);
  else params.delete(PERSPECTIVE_QUERY_KEY);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** 给路径追加视角参数（已有 query 时合并，不覆盖其它参数）。 */
export function appendPerspectiveParam(
  path: string,
  perspective: NavPerspective | null,
): string {
  const [pathname, query] = splitQuery(path);
  const params = new URLSearchParams(query);
  if (perspective) params.set(PERSPECTIVE_QUERY_KEY, perspective);
  else params.delete(PERSPECTIVE_QUERY_KEY);
  const text = params.toString();
  return text ? `${pathname}?${text}` : pathname;
}

/** 路径是否属于给定视角授权的中心（用于切换视角时判断能否原地保留页面）。 */
export function stripPerspectiveParam(path: string): string {
  const [pathname, query] = splitQuery(path);
  const params = new URLSearchParams(query);
  params.delete(PERSPECTIVE_QUERY_KEY);
  const text = params.toString();
  return text ? `${pathname}?${text}` : pathname;
}

/**
 * 按指定中心的可用视角解析 URL 视角：合法值优先，否则回落该中心默认视角，
 * 再否则取首个可用视角；空列表返回 null。
 */
export function resolveCenterPerspectiveParam(
  search: string,
  perspectives: readonly NavPerspective[],
  defaultPerspective: NavPerspective | null,
): NavPerspective | null {
  const requested = readPerspectiveParam(search);
  if (requested && perspectives.includes(requested)) return requested;
  if (defaultPerspective && perspectives.includes(defaultPerspective)) {
    return defaultPerspective;
  }
  return perspectives[0] ?? null;
}
