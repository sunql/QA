/** ONT-07 · 画布**布局偏好**（纯函数 + 浏览器本地存储）。
 *
 * 一族边界
 * --------
 * - **布局偏好 ≠ 本体定义**：节点拖动只改本文件里的坐标（浏览器
 *   ``localStorage``），**绝不**提交为业务变更 / 草稿项；
 * - **按用户隔离**：存储键含用户 id ⇒ 换账号不会串用布局；
 * - **不信任本地数据**：``localStorage`` 内容按不可信输入校验（非有限数 /
 *   非对象 ⇒ 丢弃），解析失败退化为确定性网格布局，不阻断画布。
 */

/** 画布上一个点的坐标（像素）。 */
export interface CanvasPoint {
  x: number;
  y: number;
}

/** 布局偏好：统一对象键 → 坐标（只读视图）。 */
export type CanvasLayout = Readonly<Record<string, CanvasPoint>>;

/** 画布节点在 SVG 里的尺寸 / 网格常量（确定性网格布局用）。 */
export const NODE_WIDTH = 150;
export const NODE_HEIGHT = 46;
export const GRID_COLUMNS = 4;
export const GRID_GAP_X = 60;
export const GRID_GAP_Y = 70;

/** 布局偏好的本地存储键前缀。 */
export const LAYOUT_STORAGE_PREFIX = "ont07.canvas.layout.v1";

/** 按用户生成布局偏好的存储键。 */
export function layoutStorageKey(
  userId: number | string | null | undefined,
): string {
  if (userId === null || userId === undefined || userId === "") {
    return `${LAYOUT_STORAGE_PREFIX}:anonymous`;
  }
  return `${LAYOUT_STORAGE_PREFIX}:${String(userId)}`;
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** 校验一个本地存储的坐标点。 */
export function isCanvasPoint(value: unknown): value is CanvasPoint {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return false;
  }
  const point = value as Record<string, unknown>;
  return isFiniteNumber(point.x) && isFiniteNumber(point.y);
}

/** 读取布局偏好（缺失 / 损坏 ⇒ 空布局，不抛错）。 */
export function loadCanvasLayout(key: string): CanvasLayout {
  if (typeof localStorage === "undefined") return {};
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      return {};
    }
    const result: Record<string, CanvasPoint> = {};
    for (const [objectKey, point] of Object.entries(
      parsed as Record<string, unknown>,
    )) {
      if (isCanvasPoint(point)) {
        result[objectKey] = { x: point.x, y: point.y };
      }
    }
    return result;
  } catch {
    // 本地存储不可用或内容不是合法 JSON ⇒ 视为没有偏好
    return {};
  }
}

/** 写入布局偏好（存储不可用 / 配额满 ⇒ 忽略：偏好不阻断画布）。 */
export function saveCanvasLayout(key: string, layout: CanvasLayout): void {
  if (typeof localStorage === "undefined") return;
  try {
    localStorage.setItem(key, JSON.stringify(layout));
  } catch {
    // 存储不可用 ⇒ 偏好不持久化，功能仍可用
  }
}

/** 清除布局偏好（「重置布局」⇒ 回到确定性网格）。 */
export function clearCanvasLayout(key: string): void {
  if (typeof localStorage === "undefined") return;
  try {
    localStorage.removeItem(key);
  } catch {
    // 存储不可用 ⇒ 无偏好可清
  }
}

/** 确定性网格布局（每次渲染位置一致、可复算）。 */
export function computeGridPositions(
  nodes: readonly { objectKey: string }[],
): Record<string, CanvasPoint> {
  const positions: Record<string, CanvasPoint> = {};
  nodes.forEach((node, index) => {
    positions[node.objectKey] = {
      x: (index % GRID_COLUMNS) * (NODE_WIDTH + GRID_GAP_X),
      y: Math.floor(index / GRID_COLUMNS) * (NODE_HEIGHT + GRID_GAP_Y),
    };
  });
  return positions;
}

/** 合并网格默认布局与已保存偏好（偏好优先）。 */
export function mergeLayoutPositions(
  nodes: readonly { objectKey: string }[],
  saved: CanvasLayout,
): Map<string, CanvasPoint> {
  const grid = computeGridPositions(nodes);
  const merged = new Map<string, CanvasPoint>();
  for (const node of nodes) {
    const savedPoint = saved[node.objectKey];
    const gridPoint = grid[node.objectKey];
    if (savedPoint) merged.set(node.objectKey, savedPoint);
    else if (gridPoint) merged.set(node.objectKey, gridPoint);
  }
  return merged;
}

/** 移动一个节点（不可变：返回新布局；坐标取整且不小于 0）。 */
export function moveNodeInLayout(
  layout: CanvasLayout,
  objectKey: string,
  x: number,
  y: number,
): CanvasLayout {
  const next: Record<string, CanvasPoint> = {
    ...layout,
    [objectKey]: {
      x: Math.max(0, Math.round(x)),
      y: Math.max(0, Math.round(y)),
    },
  };
  return next;
}
