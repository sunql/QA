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
}

export function useOwnerScopeOptions(): OwnerScopeOptions {
  const [ownerOptions, setOwnerOptions] = useState<OwnerScopeOption[]>([]);
  const [organizationOptions, setOrganizationOptions] = useState<OwnerScopeOption[]>([]);

  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        const [users, organizations] = await Promise.all([
          listUsers(),
          listOrganizations(),
        ]);
        if (!alive) return;
        setOwnerOptions(
          users.map((user) => ({
            value: user.username,
            label: `${user.displayName} · ${user.username}`,
          })),
        );
        setOrganizationOptions(
          organizations.map((org) => ({
            value: org.code,
            label: `${org.name} · ${org.code}`,
          })),
        );
      } catch {
        // 展示层降级：候选取不到时保持空清单（不阻断页面其余功能）。
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  return { ownerOptions, organizationOptions };
}
