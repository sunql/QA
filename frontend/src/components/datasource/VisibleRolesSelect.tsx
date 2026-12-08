/** 数据源「可见角色」多选（批 6 T9）。
 *
 * 语义（后端已定稿）：
 * - `visibleRoles` 为 null / 空数组 = **全员可见**；
 * - 表单值保持 `string[]`（antd 多选自然形态），提交层把空数组转成 `null`；
 * - 管理员恒可见全部数据源，但该字段对管理员仍可编辑（对其他角色生效）。
 */
import { useEffect, useState } from "react";
import { Form, Select } from "antd";

import { listRoles } from "../../api/roles";
import { useTranslation } from "../../i18n";

interface VisibleRoleOption {
  value: string;
  label: string;
}

export default function VisibleRolesSelect(): JSX.Element {
  const { t } = useTranslation();
  const [options, setOptions] = useState<VisibleRoleOption[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);

    listRoles()
      .then((roles) => {
        if (cancelled) return;
        setOptions(
          roles.map((role) => ({
            value: role.code,
            label: `${role.name} (${role.code})`,
          })),
        );
      })
      .catch(() => {
        // 失败：保留空选项（全局拦截器已提示）；用户仍可提交空 = 全员可见。
        if (!cancelled) setOptions([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Form.Item
      name="visibleRoles"
      label={t("forms.datasource.labels.visibleRoles")}
      extra={t("forms.datasource.visibleRolesHint")}
    >
      <Select
        mode="multiple"
        allowClear
        loading={loading}
        options={options}
        placeholder={t("forms.datasource.placeholders.visibleRoles")}
        data-testid="visible-roles-select"
      />
    </Form.Item>
  );
}
