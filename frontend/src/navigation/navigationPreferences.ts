/** 按身份记忆最近访问中心页（NAV-03）。
 *
 * 键：`user:<id>` → 中心 code → 最近访问路径（含 query）。只存导航偏好，
 * 不存菜单真值；读取时若路径已无权由调用方校验后回退默认入口。
 * 不同用户完全隔离（切人不串页）；匿名（无 userId）不记录。
 */
export const NAVIGATION_PREFERENCES_KEY = "easy-ai-navigation-pref-v1";

export interface NavigationPreferences {
  centerPaths: Record<string, Record<string, string>>;
}

function userKey(userId: number | string | null | undefined): string | null {
  if (userId === null || userId === undefined || userId === "") return null;
  return `user:${String(userId)}`;
}

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function sanitizePreferences(raw: unknown): NavigationPreferences {
  if (!isPlainRecord(raw) || !isPlainRecord(raw.centerPaths)) {
    return { centerPaths: {} };
  }
  const centerPaths: Record<string, Record<string, string>> = {};
  for (const [user, centers] of Object.entries(raw.centerPaths)) {
    if (!isPlainRecord(centers)) continue;
    const clean: Record<string, string> = {};
    for (const [centerCode, path] of Object.entries(centers)) {
      if (typeof path === "string" && path.length > 0) clean[centerCode] = path;
    }
    if (Object.keys(clean).length > 0) centerPaths[user] = clean;
  }
  return { centerPaths };
}

export function readNavigationPreferences(): NavigationPreferences {
  if (typeof window === "undefined" || !window.localStorage) {
    return { centerPaths: {} };
  }
  try {
    const raw = window.localStorage.getItem(NAVIGATION_PREFERENCES_KEY);
    if (!raw) return { centerPaths: {} };
    return sanitizePreferences(JSON.parse(raw));
  } catch {
    return { centerPaths: {} };
  }
}

function writeNavigationPreferences(preferences: NavigationPreferences): void {
  if (typeof window === "undefined" || !window.localStorage) return;
  try {
    window.localStorage.setItem(
      NAVIGATION_PREFERENCES_KEY,
      JSON.stringify(preferences),
    );
  } catch {
    // 浏览器存储不可写时导航仍照常工作（偏好只是体验增强）。
  }
}

export function rememberCenterPath(
  userId: number | string | null | undefined,
  centerCode: string,
  path: string,
): void {
  const key = userKey(userId);
  if (!key || !centerCode || !path) return;
  const previous = readNavigationPreferences();
  const previousForUser = previous.centerPaths[key] ?? {};
  const next: NavigationPreferences = {
    centerPaths: {
      ...previous.centerPaths,
      [key]: {
        ...previousForUser,
        [centerCode]: path,
      },
    },
  };
  writeNavigationPreferences(next);
}

export function getRememberedCenterPath(
  userId: number | string | null | undefined,
  centerCode: string,
): string | null {
  const key = userKey(userId);
  if (!key) return null;
  const preferences = readNavigationPreferences();
  return preferences.centerPaths[key]?.[centerCode] ?? null;
}

export function clearNavigationPreferences(): void {
  if (typeof window === "undefined" || !window.localStorage) return;
  try {
    window.localStorage.removeItem(NAVIGATION_PREFERENCES_KEY);
  } catch {
    // 清理失败不抛错。
  }
}
