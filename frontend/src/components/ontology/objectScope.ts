/**
 * 对象范围（ONT-02.T03）—— 给原五个页签传**可选**的对象范围。
 *
 * 约定：
 * - `scopeClassIds === undefined` ⇒ **全局模式**（原语义不变：旧页签照旧）；
 * - 传了 scope ⇒ 只显示作用域内的类/字段/指标/Join/语义关系；
 * - 范围切换 ⇒ 页签清理旧筛选与分页（`scopeKey` 变化即重置）。
 */

/** 全局模式的范围键（与任何类 id 序列都不冲突）。 */
export const GLOBAL_SCOPE_KEY = "global";

/** 范围键（稳定序列化）：用于「切换范围 ⇒ 清理旧缓存」的依赖。 */
export function scopeKeyOf(scopeClassIds?: number[]): string {
  if (!scopeClassIds) return GLOBAL_SCOPE_KEY;
  return scopeClassIds.slice().sort((a, b) => a - b).join(",");
}

/** 范围集合（undefined ⇒ 全局模式 ⇒ 恒真）。 */
export function scopeSetOf(scopeClassIds?: number[]): Set<number> | null {
  return scopeClassIds ? new Set(scopeClassIds) : null;
}

/** 判定一组类 id 是否落在范围内（全局模式恒真）。 */
export function isInScope(
  classIds: number[],
  scope: Set<number> | null,
): boolean {
  if (!scope) return true;
  return classIds.some((id) => scope.has(id));
}
