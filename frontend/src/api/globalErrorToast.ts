/** 全局错误提示（单槽位）。
 *
 * 背景（DEV-16）：后端断开瞬间，页面上多个互不相干的探针接口并发失败
 * （导航 / 业务对象列表 / 本体类 / 数据域 / 收藏 / 未读消息 / 当前用户），
 * axios 响应拦截器对**每一个**失败都弹一条全局 message ⇒ 实测 13 条
 * 「请求失败 (HTTP 500)」纵向堆叠铺满工作区，遮挡内容（违反视觉验收标准
 * 「无遮挡 / 越界 / 无意义横滚」）。
 *
 * 口径：
 * - **单槽位**：固定 antd `key` ⇒ 同一条 notice 原地更新内容，不会新增第二条
 *   ⇒ 同一时刻最多 1 条全局错误提示；
 * - **不吞错**：同一轮里的多条错误会计数（文案尾部 `×N`），且每条都另写
 *   控制台诊断痕迹（方法 / URL / 状态），错误可见且可诊断。
 */

/** 全局错误提示的固定 antd key（同 key ⇒ 同一条 notice 原地更新）。 */
export const GLOBAL_ERROR_TOAST_KEY = "qa-system-global-error";

/** 单轮聚合里最多保留多少条不同文案（防止内存无限增长）。 */
const MAX_TRACKED_MESSAGES = 20;

/** 本轮（一次提示生命周期内）全局错误的聚合快照。 */
export interface GlobalErrorSnapshot {
  /** 本轮聚合的错误条数（重复的也计） */
  count: number;
  /** 最近一条错误文案 */
  lastMessage: string;
  /** 本轮出现过的不同文案（按首次出现顺序） */
  messages: string[];
}

const EMPTY_SNAPSHOT: GlobalErrorSnapshot = {
  count: 0,
  lastMessage: "",
  messages: [],
};

let snapshot: GlobalErrorSnapshot = EMPTY_SNAPSHOT;

/**
 * 记一条全局错误，返回本轮聚合快照。
 *
 * 不可变：每次都产出新对象与新数组，调用方拿到的快照改不到内部状态。
 */
export function recordGlobalError(content: string): GlobalErrorSnapshot {
  const messages = snapshot.messages.includes(content)
    ? [...snapshot.messages]
    : [...snapshot.messages, content].slice(-MAX_TRACKED_MESSAGES);
  snapshot = { count: snapshot.count + 1, lastMessage: content, messages };
  return getGlobalErrorSnapshot();
}

/** 读取本轮聚合快照（副本）。 */
export function getGlobalErrorSnapshot(): GlobalErrorSnapshot {
  return { ...snapshot, messages: [...snapshot.messages] };
}

/** 结束本轮聚合（提示被关闭时调用，下一轮重新计数）。 */
export function resetGlobalErrorSnapshot(): void {
  snapshot = EMPTY_SNAPSHOT;
}

/**
 * 展示文案：只有一条错误时原样展示；多条时追加语言中性的计数后缀
 * （`请求失败 (HTTP 500) ×13`）—— 用户看得见一共发生了几条错误。
 */
export function formatGlobalErrorContent(content: string, count: number): string {
  return count > 1 ? `${content} ×${count}` : content;
}
