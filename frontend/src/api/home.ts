/** 默认首页（工作台）只读 API 客户端（批 6 T7）。
 *
 * 端点（挂载于 `/api/v1`）：
 * - `GET  /home/overview`      → `HomeOverview`
 * - `GET  /home/copilot-cards` → `HomeCopilotCards`
 * - `GET  /home/favorites`     → `{ codes: string[] }`
 * - `PUT  /home/favorites`     → `{ codes: string[] }`（全量覆盖，幂等）
 *
 * 响应为裸 DTO（无信封）⇒ 直接取 `res.data`。收藏码必须是**当前用户可见的**
 * 菜单码（`menu_config.code`）；后端会过滤不可见/不存在的码。
 *
 * 返回类型见 `../types/home`，与后端 `home_schemas.py` 逐字段对齐。
 */

import { httpClient } from "./client";
import type {
  HomeCopilotCards,
  HomeOverview,
} from "../types/home";

const BASE = "/home";

/** 拉取首页六块汇总（问候 / 指标 / 待办 / 近期提问 / 本体资产 / 收藏）。 */
export async function fetchHomeOverview(): Promise<HomeOverview> {
  const res = await httpClient.get<HomeOverview>(`${BASE}/overview`);
  return res.data;
}

/** 拉取常用智能体卡（独立降级：该端点失败只影响卡，不影响其余六块）。 */
export async function fetchHomeCopilotCards(): Promise<HomeCopilotCards> {
  const res = await httpClient.get<HomeCopilotCards>(`${BASE}/copilot-cards`);
  return res.data;
}

/** 读取收藏的菜单码列表（空 ⇒ 后端回落默认组）。 */
export async function fetchHomeFavorites(): Promise<string[]> {
  const res = await httpClient.get<{ codes: string[] }>(`${BASE}/favorites`);
  return res.data.codes;
}

/** 全量覆盖收藏的菜单码，返回落库后的码列表。 */
export async function saveHomeFavorites(codes: string[]): Promise<string[]> {
  const res = await httpClient.put<{ codes: string[] }>(`${BASE}/favorites`, {
    codes,
  });
  return res.data.codes;
}
