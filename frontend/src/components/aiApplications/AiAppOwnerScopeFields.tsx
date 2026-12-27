/** APP-01 需求 1 ·「负责人 / 组织范围」维护位。
 *
 * - 候选来自 `GET /api/v1/users` 与 `GET /api/v1/organizations`（**不是自由文本**）；
 * - 负责人取值 = 用户名（与 `ai_application.owner` 口径一致）；
 * - 组织范围取值 = 组织编码（与 `ai_application.organization_scope` 口径一致）；
 * - 候选取不到时降级为空清单（不阻断页面 / 向导其余功能）。
 *
 * 可用性（规范 §3.3）：**「留空的含义」写在字段旁**（留空 = 没人负责 / 全部组织）。
 */
import { Select, Space, Typography } from "antd";
import { useTranslation } from "../../i18n";
import { useOwnerScopeOptions } from "../../hooks/useOwnerScopeOptions";

export interface AiAppOwnerScopeFieldsProps {
  owner: string | null;
  organizationScope: string | null;
  onOwnerChange: (owner: string | null) => void;
  onOrganizationScopeChange: (organizationScope: string | null) => void;
  /** data-testid 前缀（向导与新建对话框同时在场时避免 testid 重复）。 */
  testIdPrefix?: string;
  /** 请求进行中 ⇒ 禁用（避免连发两次写请求）。 */
  disabled?: boolean;
}

export default function AiAppOwnerScopeFields({
  owner,
  organizationScope,
  onOwnerChange,
  onOrganizationScopeChange,
  testIdPrefix = "ai-designer",
  disabled = false,
}: AiAppOwnerScopeFieldsProps) {
  const { t } = useTranslation();
  const { ownerOptions, organizationOptions, loadError } = useOwnerScopeOptions();

  return (
    <Space direction="vertical" size={4} style={{ width: "100%" }}>
      <Typography.Text strong>
        {t("aiApplications.designer.ownerScopeHint")}
      </Typography.Text>
      {loadError !== null ? (
        <Typography.Text type="danger" data-testid={`${testIdPrefix}-load-error`}>
          {t("aiApplications.designer.ownerScopeLoadFailed")}
        </Typography.Text>
      ) : null}
      <div>
        <Select
          data-testid={`${testIdPrefix}-owner`}
          aria-label={t("aiApplications.owner")}
          allowClear
          showSearch
          disabled={disabled}
          optionFilterProp="label"
          placeholder={t("aiApplications.owner")}
          style={{ width: "100%" }}
          options={ownerOptions}
          value={owner ?? undefined}
          onChange={(value: string | undefined) => onOwnerChange(value ?? null)}
        />
        <Typography.Text
          type="secondary"
          style={{ display: "block" }}
          data-testid={`${testIdPrefix}-owner-hint`}
        >
          {t("aiApplications.fieldGuide.ownerHint")}
        </Typography.Text>
      </div>
      <div>
        <Select
          data-testid={`${testIdPrefix}-org-scope`}
          aria-label={t("aiApplications.orgScope")}
          allowClear
          showSearch
          disabled={disabled}
          optionFilterProp="label"
          // 未设组织范围 = 全部组织（与既有展示口径一致）
          placeholder={
            organizationScope === null
              ? t("aiApplications.orgScopeAll")
              : t("aiApplications.orgScope")
          }
          style={{ width: "100%" }}
          options={organizationOptions}
          value={organizationScope ?? undefined}
          onChange={(value: string | undefined) =>
            onOrganizationScopeChange(value ?? null)
          }
        />
        <Typography.Text
          type="secondary"
          style={{ display: "block" }}
          data-testid={`${testIdPrefix}-org-scope-hint`}
        >
          {t("aiApplications.fieldGuide.orgScopeHint")}
        </Typography.Text>
      </div>
    </Space>
  );
}
