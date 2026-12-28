/** 数据源「表权限」面板（数据表权限批 P5 前端）。
 *
 * 语义（后端已定稿）：
 * - 三主体（角色 / 用户 / 组织）对同一 (数据源, 表) 取**并集** —— 与菜单权限同构，
 *   因此本面板**按主体分组**展示；用户授权不会覆盖角色授权。
 * - `fullAccess` = 全表授权；`tables=[]` + `fullAccess=false` = 清空（≠ 全表）。
 * - 表名是**归一后**的大写裸名（`THBI.PO_HEADER` → `PO_HEADER`）。
 *
 * 纯逻辑（聚合 / 归一）在 `tableAclModel.ts`；本文件只做交互与展示。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Modal,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tag,
  message,
} from "antd";

import { useTranslation } from "../../i18n";
import { getDatasourceSchema } from "../../api/datasource";
import { listOrganizations } from "../../api/organizations";
import { listRoles } from "../../api/roles";
import { listUsers } from "../../api/users";
import type { DataSource } from "../../types/datasource";
import type { OrganizationRow, RoleRow, UserRow } from "../../types/rbac";
import {
  listGrants,
  replaceOrganizationGrants,
  replaceRoleGrants,
  replaceUserGrants,
  setTableAcl,
} from "../../api/dataPermission";
import type {
  DataPermissionGrantRead,
  PermissionSubjectType,
  TableAclPayload,
} from "../../api/dataPermission";
import {
  buildSubjectLabelMap,
  rowsBySubjectType,
  summarizeGrants,
} from "./tableAclModel";
import type { SubjectGrantSummary, SubjectOption } from "./tableAclModel";

/** 主体类型在面板里的呈现顺序（角色 / 用户 / 组织）。 */
const SUBJECT_TYPE_ORDER: readonly PermissionSubjectType[] = [
  "ROLE",
  "USER",
  "ORGANIZATION",
];

/** 单个主体类型的可选项加载 + set-replace 函数（静态配置）。 */
interface SubjectTypeConfig {
  subjectType: PermissionSubjectType;
  loadOptions: () => Promise<SubjectOption[]>;
  replace: (subjectId: number, payload: TableAclPayload) => Promise<void>;
}

const SUBJECT_CONFIGS: readonly SubjectTypeConfig[] = [
  {
    subjectType: "ROLE",
    loadOptions: async () => {
      const roles: RoleRow[] = await listRoles();
      return roles.map((role) => ({
        value: role.id,
        label: `${role.name} (${role.code})`,
      }));
    },
    replace: replaceRoleGrants,
  },
  {
    subjectType: "USER",
    loadOptions: async () => {
      const users: UserRow[] = await listUsers();
      return users.map((user) => ({
        value: user.id,
        label: `${user.displayName} (${user.username})`,
      }));
    },
    replace: replaceUserGrants,
  },
  {
    subjectType: "ORGANIZATION",
    loadOptions: async () => {
      const orgs: OrganizationRow[] = await listOrganizations();
      return orgs.map((org) => ({
        value: org.id,
        label: `${org.name} (${org.code})`,
      }));
    },
    replace: replaceOrganizationGrants,
  },
];

/** 新增授权的表单态（不可变更新；保存成功后整体复位）。 */
interface GrantDraft {
  subjectId: number | null;
  fullAccess: boolean;
  tables: string[];
}

const EMPTY_DRAFT: GrantDraft = { subjectId: null, fullAccess: false, tables: [] };

interface SubjectGroupProps {
  config: SubjectTypeConfig;
  datasourceId: number;
  grants: DataPermissionGrantRead[];
  tableOptions: { value: string; label: string }[];
  onChanged: () => void;
}

/** 一个主体类型的授权分组（既有授权表 + 新增/清空授权的表单）。 */
function SubjectGroup(props: SubjectGroupProps) {
  const { config, datasourceId, grants, tableOptions, onChanged } = props;
  const { t } = useTranslation();
  const [options, setOptions] = useState<SubjectOption[]>([]);
  const [draft, setDraft] = useState<GrantDraft>(EMPTY_DRAFT);
  const [saving, setSaving] = useState(false);
  const labelMap = useMemo(() => buildSubjectLabelMap(options), [options]);
  const summaries = useMemo(() => summarizeGrants(grants), [grants]);

  useEffect(() => {
    let cancelled = false;
    config
      .loadOptions()
      .then((loaded) => {
        if (!cancelled) setOptions(loaded);
      })
      .catch(() => {
        // 失败保留空选项（全局拦截器已提示）；既有授权仍可见。
      });
    return () => {
      cancelled = true;
    };
  }, [config]);

  const handleSave = async () => {
    if (draft.subjectId === null) return;
    setSaving(true);
    try {
      await config.replace(draft.subjectId, {
        datasourceId,
        fullAccess: draft.fullAccess,
        tables: draft.tables,
      });
      message.success(t("datasource.tableAcl.saveSuccess"));
      setDraft(EMPTY_DRAFT);
      onChanged();
    } finally {
      setSaving(false);
    }
  };

  const handleClear = async (record: SubjectGrantSummary) => {
    // 「清空」≠ 全表授权：fullAccess=false + tables=[] ⇒ 后端删掉该主体在该
    // 数据源上的全部表级授权行（set-replace 语义）。
    await config.replace(record.subjectId, {
      datasourceId,
      fullAccess: false,
      tables: [],
    });
    message.success(t("datasource.tableAcl.deleteSuccess"));
    onChanged();
  };

  return (
    <div data-testid={`table-acl-group-${config.subjectType}`}>
      <Table<SubjectGrantSummary>
        size="small"
        rowKey="subjectId"
        pagination={false}
        dataSource={summaries}
        columns={[
          {
            title: t("datasource.tableAcl.columns.subject"),
            dataIndex: "subjectId",
            render: (id: number) => labelMap.get(id) ?? `#${id}`,
          },
          {
            title: t("datasource.tableAcl.columns.scope"),
            dataIndex: "fullAccess",
            render: (full: boolean, record: SubjectGrantSummary) =>
              full ? (
                <Tag color="gold">{t("datasource.tableAcl.fullAccess")}</Tag>
              ) : (
                <span>{record.tables.join(", ") || "-"}</span>
              ),
          },
          {
            title: t("common.actions"),
            key: "actions",
            render: (_: unknown, record: SubjectGrantSummary) => (
              <Button size="small" danger onClick={() => void handleClear(record)}>
                {t("datasource.tableAcl.clearGrant")}
              </Button>
            ),
          },
        ]}
      />
      <Space wrap style={{ marginTop: 12 }}>
        <Select
          style={{ minWidth: 180 }}
          value={draft.subjectId}
          onChange={(value: number) => setDraft({ ...draft, subjectId: value })}
          options={options}
          placeholder={t("datasource.tableAcl.placeholders.subject")}
          data-testid={`table-acl-subject-${config.subjectType}`}
        />
        <Checkbox
          checked={draft.fullAccess}
          onChange={(event) =>
            setDraft({ ...draft, fullAccess: event.target.checked, tables: [] })
          }
        >
          {t("datasource.tableAcl.fullAccess")}
        </Checkbox>
        {!draft.fullAccess && (
          <Select
            mode="multiple"
            style={{ minWidth: 280 }}
            value={draft.tables}
            onChange={(value: string[]) => setDraft({ ...draft, tables: value })}
            options={tableOptions}
            placeholder={t("datasource.tableAcl.placeholders.tables")}
            data-testid={`table-acl-tables-${config.subjectType}`}
          />
        )}
        <Button
          type="primary"
          size="small"
          loading={saving}
          disabled={draft.subjectId === null}
          onClick={() => void handleSave()}
        >
          {t("common.save")}
        </Button>
      </Space>
    </div>
  );
}

interface TableAclPanelProps {
  /** 面板所属数据源（Modal 打开期间固定）。 */
  datasource: DataSource;
  open: boolean;
  onClose: () => void;
}

/** 表权限面板（Modal）：开关 + 三主体分组授权。 */
export default function TableAclPanel(props: TableAclPanelProps) {
  const { datasource, open, onClose } = props;
  const { t } = useTranslation();
  const [grants, setGrants] = useState<DataPermissionGrantRead[]>([]);
  const [aclEnabled, setAclEnabled] = useState<boolean>(datasource.tableAclEnabled ?? false);
  const [tableOptions, setTableOptions] = useState<{ value: string; label: string }[]>([]);
  const [loading, setLoading] = useState(false);
  const [switching, setSwitching] = useState(false);

  const reload = useCallback(async () => {
    if (!open) return;
    setLoading(true);
    try {
      const [rows, schema] = await Promise.all([
        listGrants(datasource.id),
        getDatasourceSchema(datasource.id).catch(() => null),
      ]);
      setGrants(rows);
      setTableOptions(
        (schema?.tables ?? []).map((table) => ({
          value: table.tableName.toUpperCase(),
          label: table.owner ? `${table.owner}.${table.tableName}` : table.tableName,
        })),
      );
    } finally {
      setLoading(false);
    }
  }, [datasource.id, open]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const handleSwitch = async (enabled: boolean) => {
    setSwitching(true);
    try {
      await setTableAcl(datasource.id, enabled);
      setAclEnabled(enabled);
      message.success(t("datasource.tableAcl.switchSuccess"));
    } finally {
      setSwitching(false);
    }
  };

  return (
    <Modal
      title={t("datasource.tableAcl.title", { name: datasource.name })}
      open={open}
      footer={null}
      onCancel={onClose}
      width="min(760px, calc(100vw - 32px))"
    >
      <Space direction="vertical" style={{ width: "100%" }} size={12}>
        <Alert
          type="info"
          showIcon
          message={t("datasource.tableAcl.unionHint")}
          data-testid="table-acl-union-hint"
        />
        <Space>
          <Switch
            checked={aclEnabled}
            loading={switching}
            onChange={(value) => void handleSwitch(value)}
            data-testid="table-acl-switch"
          />
          <span>{t("datasource.tableAcl.switchLabel")}</span>
        </Space>
        {SUBJECT_TYPE_ORDER.map((subjectType) => {
          const config = SUBJECT_CONFIGS.find((c) => c.subjectType === subjectType);
          if (!config) return null;
          return (
            <div key={subjectType}>
              <h4>{t(`datasource.tableAcl.groups.${subjectType.toLowerCase()}`)}</h4>
              <SubjectGroup
                config={config}
                datasourceId={datasource.id}
                grants={rowsBySubjectType(grants, subjectType)}
                tableOptions={tableOptions}
                onChanged={() => void reload()}
              />
            </div>
          );
        })}
        {loading && (
          <div style={{ textAlign: "center" }}>
            <Spin />
          </div>
        )}
      </Space>
    </Modal>
  );
}
