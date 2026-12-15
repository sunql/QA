/** 对象工作台 API（ONT-02）。 */
import { httpClient } from "./client";
import type {
  ObjectModelingCheck,
  ObjectWorkbench,
  WorkbenchMetricOption,
  WorkbenchConflictDetails,
  WorkbenchFieldUpdate,
  WorkbenchFieldUpdateResult,
} from "../types/objectWorkbench";

const BASE = "/object-workbench";

/** GET /object-workbench/{code} —— 对象上下文（主类/关联类/字段/指标/Join/语义关系/能力位）。 */
export async function getObjectWorkbench(code: string): Promise<ObjectWorkbench> {
  const res = await httpClient.get<ObjectWorkbench>(
    `${BASE}/${encodeURIComponent(code)}`,
  );
  return res.data;
}

/**
 * PUT /object-workbench/{code}/fields/{propertyId} —— 字段写入（乐观并发）。
 *
 * 409 时的 `details` 会被抽出来抛成 {@link WorkbenchConflictError}，
 * 调用方据此区分「并发冲突」与「共享字段禁写」，并保留用户输入。
 */
export async function updateObjectWorkbenchField(
  code: string,
  propertyId: number,
  payload: WorkbenchFieldUpdate,
): Promise<WorkbenchFieldUpdateResult> {
  try {
    const res = await httpClient.put<WorkbenchFieldUpdateResult>(
      `${BASE}/${encodeURIComponent(code)}/fields/${propertyId}`,
      payload,
    );
    return res.data;
  } catch (error: unknown) {
    throw toWorkbenchError(error);
  }
}

/** GET /object-workbench/modeling-check —— 建模向导「查重」。 */
export async function checkObjectModeling(params: {
  code?: string;
  className?: string;
}): Promise<ObjectModelingCheck> {
  const res = await httpClient.get<ObjectModelingCheck>(`${BASE}/modeling-check`, {
    params,
  });
  return res.data;
}

/** 409 冲突（携带服务端当前值）。 */
export class WorkbenchConflictError extends Error {
  readonly details: WorkbenchConflictDetails;

  constructor(details: WorkbenchConflictDetails) {
    super(details.code);
    this.name = "WorkbenchConflictError";
    this.details = details;
  }
}

function toWorkbenchError(error: unknown): unknown {
  const response = (error as { response?: { status?: number; data?: unknown } })
    .response;
  if (response?.status !== 409) return error;
  const data = response.data as { details?: WorkbenchConflictDetails } | undefined;
  const details = data?.details;
  if (!details || typeof details.code !== "string") return error;
  return new WorkbenchConflictError(details);
}

/** GET /object-workbench/{code}/metrics/attachable —— 可挂载指标清单（含已挂载标记）。 */
export async function listAttachableMetrics(
  code: string,
): Promise<WorkbenchMetricOption[]> {
  const res = await httpClient.get<WorkbenchMetricOption[]>(
    `${BASE}/${encodeURIComponent(code)}/metrics/attachable`,
  );
  return res.data;
}

/** POST /object-workbench/{code}/metrics —— 挂载指标（幂等；返回本次新增的 id）。 */
export async function attachWorkbenchMetrics(
  code: string,
  metricIds: number[],
): Promise<number[]> {
  const res = await httpClient.post<number[]>(
    `${BASE}/${encodeURIComponent(code)}/metrics`,
    { metricIds },
  );
  return res.data;
}

/** DELETE /object-workbench/{code}/metrics/{metricId} —— 取消挂载。 */
export async function detachWorkbenchMetric(
  code: string,
  metricId: number,
): Promise<void> {
  await httpClient.delete(
    `${BASE}/${encodeURIComponent(code)}/metrics/${metricId}`,
  );
}
