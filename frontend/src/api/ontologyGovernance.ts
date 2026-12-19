/** 本体治理面板 API（ONT-03 · V1.4）。 */
import { httpClient } from "./client";
import type { GovernancePanel } from "../types/ontologyGovernance";

const BASE = "/ontology-governance";

/**
 * GET /ontology-governance/workbench/{code} —— 对象治理面板（待办 + 差异 + 影响面）。
 *
 * ⚠️ 服务端开关关闭时整组 **404** ⇒ 调用方据此判定「新入口未启用」
 * （工作台回落到原页面），而不是把它当成错误。
 */
export async function getObjectGovernancePanel(
  code: string,
): Promise<GovernancePanel> {
  const res = await httpClient.get<GovernancePanel>(
    `${BASE}/workbench/${encodeURIComponent(code)}`,
  );
  return res.data;
}

/** 404 ⇒ 新入口未启用（服务端开关关闭）；其它错误是真错误。 */
export function isGovernanceNotEnabled(error: unknown): boolean {
  const status = (error as { response?: { status?: number } } | undefined)?.response
    ?.status;
  return status === 404;
}
