/** Object actions / rules / functions sandbox API (ONT-05 · V1.4). */
import { httpClient } from "./client";
import type {
  ActionBinding,
  BindingUpsertPayload,
  CapabilitiesView,
} from "../types/ontologyActions";

const BASE = "/ontology-actions";

/** GET /ontology-actions/capabilities?objectCode=... — registered items + bindings. */
export async function getOntologyActionsView(
  objectCode: string,
  options?: { silentErrors?: boolean },
): Promise<CapabilitiesView> {
  const res = await httpClient.get<CapabilitiesView>(`${BASE}/capabilities`, {
    params: { objectCode },
    ...(options?.silentErrors ? { silentErrors: true } : {}),
  });
  return res.data;
}

/** PUT /ontology-actions/bindings — save binding with optimistic revision. */
export async function saveOntologyBinding(
  payload: BindingUpsertPayload,
): Promise<ActionBinding> {
  const res = await httpClient.put<ActionBinding>(`${BASE}/bindings`, payload);
  return res.data;
}

/** 404 ⇒ feature flag off / new entry not enabled. */
export function isActionsNotEnabled(error: unknown): boolean {
  return actionErrorStatus(error) === 404;
}

export function actionErrorStatus(error: unknown): number | undefined {
  return (error as { response?: { status?: number } } | undefined)?.response
    ?.status;
}

export function isActionTimeout(error: unknown): boolean {
  const candidate = error as { code?: string } | undefined;
  return candidate?.code === "ECONNABORTED";
}
