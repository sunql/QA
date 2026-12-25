/** 负责人 / 组织范围候选项（APP-01 需求 1）。
 *
 * 候选来自 `GET /api/v1/users` 与 `GET /api/v1/organizations`（**不是自由文本**）：
 * - 负责人取值 = 用户名（与 `ai_application.owner` 的既有口径一致）；
 * - 组织范围取值 = 组织编码（与 `ai_application.organization_scope` 一致）。
 *
 * 失败或形状异常一律降级为空清单：这两个选择项只是**元信息维护**，
 * 取不到候选不该让页面 / 向导整体不可用（其它步骤照常可走）。
 */
import { useEffect, useState } from "react";
import { listOrganizations } from "../api/organizations";
import { listUsers } from "../api/users";

export interface OwnerScopeOption {
  value: string;
  label: string;
}

export interface OwnerScopeOptions {
  ownerOptions: OwnerScopeOption[];
  organizationOptions: OwnerScopeOption[];
  /** 候选加载失败（展示层降级为空清单，调用方可提示用户刷新）。 */
  loadError: string | null;
}

export function useOwnerScopeOptions(): OwnerScopeOptions {
  const [ownerOptions, setOwnerOptions] = useState<OwnerScopeOption[]>([]);
  const [organizationOptions, setOrganizationOptions] = useState<OwnerScopeOption[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void (async () => {
      // ⚠️ 两个清单**各自降级**（``allSettled``）⇒ 一个失败不至于让另一个也变空
      const [usersResult, orgsResult] = await Promise.allSettled([
        listUsers(),
        listOrganizations(),
      ]);
      if (!alive) return;
      const failed: string[] = [];
      if (usersResult.status === "fulfilled") {
        setOwnerOptions(
          usersResult.value
            // 停用账号不能当负责人
            .filter((user) => user.enabled)
            .map((user) => ({
              value: user.username,
              label: `${user.displayName} · ${user.username}`,
            })),
        );
      } else {
        failed.push("users");
        console.warn("[owner-scope] 用户候选加载失败", usersResult.reason);
      }
      if (orgsResult.status === "fulfilled") {
        setOrganizationOptions(
          orgsResult.value.map((org) => ({
            value: org.code,
            label: `${org.name} · ${org.code}`,
          })),
        );
      } else {
        failed.push("organizations");
        console.warn("[owner-scope] 组织候选加载失败", orgsResult.reason);
      }
      setLoadError(failed.length > 0 ? failed.join(",") : null);
    })();
    return () => {
      alive = false;
    };
  }, []);

  return { ownerOptions, organizationOptions, loadError };
}
