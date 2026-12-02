/** 通用字典配置 API 客户端（2026-12-02）。 */

import { httpClient } from "./client";

/** ⚠️ `httpClient` 的 baseURL 已是 `/api/v1`（`src/config.ts`）⇒ 路径**不带** `/api/v1` 前缀。 */
const PREFIX = "/dictionaries";

export interface DictionaryItem {
  id: number;
  dictType: string;
  itemCode: string;
  itemName: string;
  sortOrder: number;
  enabled: boolean;
  remark: string | null;
}

export interface DictionaryItemPayload {
  itemCode: string;
  itemName: string;
  sortOrder: number;
  remark?: string | null;
}

export interface DictionaryItemUpdatePayload {
  itemName?: string;
  sortOrder?: number;
  enabled?: boolean;
  remark?: string | null;
}

/** 列出某字典类型的项（默认启用项，按 sortOrder 升序）。
 *
 * `includeDisabled`：admin 全量读取（配置页需要看到禁用项才能重新启用）；
 * 下拉消费方不传——后端对非 admin 传该参数也只回启用项（防信息泄露）。
 */
export async function listDictionaryItems(
  dictType: string,
  options?: { includeDisabled?: boolean },
): Promise<DictionaryItem[]> {
  const params = options?.includeDisabled
    ? { includeDisabled: true }
    : undefined;
  const res = await httpClient.get<{ items: DictionaryItem[] }>(
    `${PREFIX}/${encodeURIComponent(dictType)}/items`,
    { params },
  );
  return res.data.items ?? [];
}

export async function createDictionaryItem(
  dictType: string,
  payload: DictionaryItemPayload,
): Promise<DictionaryItem> {
  const res = await httpClient.post<DictionaryItem>(
    `${PREFIX}/${encodeURIComponent(dictType)}/items`,
    payload,
  );
  return res.data;
}

export async function updateDictionaryItem(
  itemId: number,
  payload: DictionaryItemUpdatePayload,
): Promise<DictionaryItem> {
  const res = await httpClient.put<DictionaryItem>(
    `${PREFIX}/items/${itemId}`,
    payload,
  );
  return res.data;
}

export async function deleteDictionaryItem(itemId: number): Promise<void> {
  await httpClient.delete(`${PREFIX}/items/${itemId}`);
}
