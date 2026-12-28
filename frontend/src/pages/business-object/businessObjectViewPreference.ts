/** UI-03 · 业务对象页展示形态（卡片 / 列表）个人偏好。
 *
 * 解析优先级（任务书 §3）：
 * 1. URL 显式 `?view=card|list`（深链/分享始终优先）；
 * 2. 当前身份 + 当前视角的个人偏好（localStorage，按 user + 视角隔离）；
 * 3. 视角默认：业务视角首次进入优先卡片，技术视角 / 无视角保持既有列表。
 *
 * 只存展示偏好，不存权限或业务数据；localStorage 不可用 / 损坏时静默回落默认，
 * 写失败不影响页面操作（与 navigationPreferences 同口径）。
 */
export type BusinessObjectView = "list" | "card";
export type BusinessObjectViewScope = "business" | "technical";

export const BUSINESS_OBJECT_VIEW_STORAGE_KEY = "easy-ai-business-object-view-v1";

interface StoredViewPreferences {
  views: Record<string, Partial<Record<BusinessObjectViewScope, BusinessObjectView>>>;
}

function userKey(userId: number | string | null | undefined): string | null {
  if (userId === null || userId === undefined || userId === "") return null;
  return `user:${String(userId)}`;
}

function scopeOf(
  perspective: string | null | undefined,
): BusinessObjectViewScope | null {
  if (perspective === "business") return "business";
  if (perspective === "technical") return "technical";
  // 旧壳 / 无视角（既有列表）不受个人卡片偏好影响
  return null;
}

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isBusinessObjectView(value: unknown): value is BusinessObjectView {
  return value === "list" || value === "card";
}

function sanitizePreferences(raw: unknown): StoredViewPreferences {
  if (!isPlainRecord(raw) || !isPlainRecord(raw.views)) return { views: {} };
  const views: StoredViewPreferences["views"] = {};
  for (const [user, scopes] of Object.entries(raw.views)) {
    if (!isPlainRecord(scopes)) continue;
    const clean: Partial<Record<BusinessObjectViewScope, BusinessObjectView>> = {};
    for (const [scope, view] of Object.entries(scopes)) {
      if (
        (scope === "business" || scope === "technical") &&
        isBusinessObjectView(view)
      ) {
        clean[scope] = view;
      }
    }
    if (Object.keys(clean).length > 0) views[user] = clean;
  }
  return { views };
}

export function readBusinessObjectViewPreferences(): StoredViewPreferences {
  if (typeof window === "undefined" || !window.localStorage) return { views: {} };
  try {
    const raw = window.localStorage.getItem(BUSINESS_OBJECT_VIEW_STORAGE_KEY);
    if (!raw) return { views: {} };
    return sanitizePreferences(JSON.parse(raw));
  } catch {
    return { views: {} };
  }
}

function writeBusinessObjectViewPreferences(
  preferences: StoredViewPreferences,
): void {
  if (typeof window === "undefined" || !window.localStorage) return;
  try {
    window.localStorage.setItem(
      BUSINESS_OBJECT_VIEW_STORAGE_KEY,
      JSON.stringify(preferences),
    );
  } catch {
    // 存储不可写时仅影响偏好记忆，不影响页面展示与操作。
  }
}

export function readBusinessObjectViewPreference(
  userId: number | string | null | undefined,
  perspective: string | null | undefined,
): BusinessObjectView | null {
  const key = userKey(userId);
  const scope = scopeOf(perspective);
  if (!key || !scope) return null;
  const preferences = readBusinessObjectViewPreferences();
  return preferences.views[key]?.[scope] ?? null;
}

/** 保存偏好：按 user + 视角不可变更新，保留其它用户/视角条目。 */
export function saveBusinessObjectViewPreference(
  userId: number | string | null | undefined,
  perspective: string | null | undefined,
  view: BusinessObjectView,
): void {
  const key = userKey(userId);
  const scope = scopeOf(perspective);
  if (!key || !scope) return;
  const previous = readBusinessObjectViewPreferences();
  const previousForUser = previous.views[key] ?? {};
  const next: StoredViewPreferences = {
    views: {
      ...previous.views,
      [key]: {
        ...previousForUser,
        [scope]: view,
      },
    },
  };
  writeBusinessObjectViewPreferences(next);
}

/** URL 显式 view > 个人偏好 > 视角默认（业务卡片 / 技术列表）。 */
export function resolveBusinessObjectView(
  rawView: string | null | undefined,
  userId: number | string | null | undefined,
  perspective: string | null | undefined,
): BusinessObjectView {
  if (rawView === "card" || rawView === "list") return rawView;
  const preference = readBusinessObjectViewPreference(userId, perspective);
  if (preference) return preference;
  return perspective === "business" ? "card" : "list";
}
