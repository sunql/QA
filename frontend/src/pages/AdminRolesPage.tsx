/** 角色管理页（feat-rbac-identity Phase E；UI-05 样板）。
 *
 * 能力（需求 #2/#3/#4）：
 *  - 角色 CRUD（code 创建后不可变；code=admin 为内置超管角色，服务端限制删除）
 *  - 角色菜单授权（MenuGrantModal set-replace）
 *  - 查看任意角色当前权限（readOnly，需求 #4）
 *  - 关键词/类型客户端筛选 + 通用分页模板（useTablePagination）
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
    Table,
    Button,
    Modal,
    Form,
    Input,
    Tag,
    message,
    Popconfirm,
    Space,
    Select,
    Tooltip,
} from "antd";
import { ReloadOutlined, PlusOutlined } from "@ant-design/icons";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "react-i18next";
import {
    listRoles,
    createRole,
    updateRole,
    deleteRole,
    setRolePermissions,
    getRolePermissions,
} from "../api/roles";
import { MenuGrantModal } from "../components/rbac/MenuGrantModal";
import PageHeader from "../components/layout/PageHeader";
import { useTablePagination } from "../utils/useTablePagination";
import { useUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import { ListEmptyState, ListErrorAlert } from "../components/common/ListState";
import type {
    RoleRow,
    RoleCreatePayload,
    RoleUpdatePayload,
} from "../types/rbac";

const { TextArea } = Input;
// 同步后端 app/schemas/rbac.py::_CODE_PATTERN（命名空间风格）
const CODE_RE = /^[a-z][a-zA-Z0-9_]*(?:\.[a-z][a-zA-Z0-9_]*)*$/;

const ROLE_COLUMN_WIDTHS = {
    code: 180,
    name: 180,
    description: 320,
    builtin: 110,
    actions: 300,
} as const;

const ROLES_SCROLL_X =
    ROLE_COLUMN_WIDTHS.code +
    ROLE_COLUMN_WIDTHS.name +
    ROLE_COLUMN_WIDTHS.description +
    ROLE_COLUMN_WIDTHS.builtin +
    ROLE_COLUMN_WIDTHS.actions;

interface PermSelection {
    role: RoleRow;
    codes: string[];
    readOnly: boolean;
}

export default function AdminRolesPage(): JSX.Element {
    const { t } = useTranslation();
    const [roles, setRoles] = useState<RoleRow[]>([]);
    const [loading, setLoading] = useState(false);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [saving, setSaving] = useState(false);
    const [modalOpen, setModalOpen] = useState(false);
    const [formDirty, setFormDirty] = useState(false);
    const [editing, setEditing] = useState<RoleRow | null>(null);
    const [perm, setPerm] = useState<PermSelection | null>(null);
    const [permSaving, setPermSaving] = useState(false);
    const [keyword, setKeyword] = useState("");
    const [typeFilter, setTypeFilter] = useState<"" | "builtin" | "custom">("");
    const fetchSeq = useRef(0);
    const [form] = Form.useForm();
    const { pagination, setPage } = useTablePagination();

    const fetchRoles = useCallback(async () => {
        const seq = ++fetchSeq.current;
        setLoading(true);
        setLoadError(null);
        try {
            const data = await listRoles();
            if (seq !== fetchSeq.current) return;
            setRoles(data);
        } catch (e) {
            if (seq !== fetchSeq.current) return;
            const err = e as Error & { message?: string; status?: number };
            const msg =
                err.status === 403
                    ? t("ui05.state.forbidden")
                    : err.message ?? String(e);
            setLoadError(msg);
            message.error(`${t("rbac.errors.loadFailed")}: ${msg}`);
        } finally {
            if (seq === fetchSeq.current) setLoading(false);
        }
    }, [t]);

    useEffect(() => {
        void fetchRoles();
    }, [fetchRoles]);

    const filteredRoles = useMemo(() => {
        const kw = keyword.trim().toLowerCase();
        return roles.filter((role) => {
            if (typeFilter === "builtin" && !role.isBuiltin) return false;
            if (typeFilter === "custom" && role.isBuiltin) return false;
            if (!kw) return true;
            return [role.code, role.name, role.description ?? ""].some((field) =>
                field.toLowerCase().includes(kw),
            );
        });
    }, [roles, keyword, typeFilter]);

    const hasFilters = keyword.trim() !== "" || typeFilter !== "";
    const resetFilters = useCallback(() => {
        setKeyword("");
        setTypeFilter("");
        setPage(1);
    }, [setPage]);

    useUnsavedChangesGuard(modalOpen && formDirty);

    const closeModal = useCallback(() => {
        setModalOpen(false);
        setFormDirty(false);
    }, []);

    const requestCloseModal = useCallback(() => {
        if (!formDirty) {
            closeModal();
            return;
        }
        Modal.confirm({
            title: t("ui05.roles.closeUnsavedTitle"),
            content: t("ui05.roles.closeUnsavedContent"),
            okText: t("ui05.roles.closeUnsavedOk"),
            cancelText: t("ui05.roles.closeUnsavedCancel"),
            onOk: closeModal,
        });
    }, [closeModal, formDirty, t]);

    const onCreate = () => {
        setEditing(null);
        form.resetFields();
        setFormDirty(false);
        setModalOpen(true);
    };

    const onEdit = (rec: RoleRow) => {
        setEditing(rec);
        form.setFieldsValue({
            code: rec.code,
            name: rec.name,
            description: rec.description ?? undefined,
        });
        setFormDirty(false);
        setModalOpen(true);
    };

    const onSubmit = async (values: Record<string, unknown>) => {
        setSaving(true);
        try {
            if (editing) {
                const payload: RoleUpdatePayload = {
                    name: values.name as string,
                    description: (values.description as string | undefined) || null,
                };
                await updateRole(editing.id, payload);
                message.success(t("rbac.messages.updated"));
            } else {
                const payload: RoleCreatePayload = {
                    code: values.code as string,
                    name: values.name as string,
                    description: (values.description as string | undefined) || null,
                };
                await createRole(payload);
                message.success(t("rbac.messages.created"));
            }
            closeModal();
            void fetchRoles();
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(`${t("rbac.errors.failed")}: ${err.message ?? String(e)}`);
        } finally {
            setSaving(false);
        }
    };

    const onDelete = async (rec: RoleRow) => {
        try {
            await deleteRole(rec.id);
            message.success(t("rbac.messages.deleted"));
            void fetchRoles();
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(`${t("rbac.errors.failed")}: ${err.message ?? String(e)}`);
        }
    };

    const openPerm = async (rec: RoleRow, readOnly: boolean) => {
        try {
            const perms = await getRolePermissions(rec.id);
            setPerm({ role: rec, codes: perms.menuCodes, readOnly });
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(`${t("rbac.errors.loadFailed")}: ${err.message ?? String(e)}`);
        }
    };

    const savePerm = async (codes: string[]) => {
        if (!perm) {
            return;
        }
        setPermSaving(true);
        try {
            await setRolePermissions(perm.role.id, { menuCodes: codes });
            message.success(t("rbac.messages.granted"));
            setPerm(null);
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(`${t("rbac.errors.failed")}: ${err.message ?? String(e)}`);
        } finally {
            setPermSaving(false);
        }
    };

    const columns: ColumnsType<RoleRow> = [
        {
            title: t("rbac.role.code"),
            dataIndex: "code",
            width: ROLE_COLUMN_WIDTHS.code,
            ellipsis: true,
        },
        {
            title: t("rbac.role.name"),
            dataIndex: "name",
            width: ROLE_COLUMN_WIDTHS.name,
            ellipsis: true,
        },
        {
            title: t("rbac.role.description"),
            dataIndex: "description",
            width: ROLE_COLUMN_WIDTHS.description,
            ellipsis: { showTitle: false },
            render: (v: string | null) =>
                v ? (
                    <Tooltip placement="topLeft" title={v}>
                        {v}
                    </Tooltip>
                ) : (
                    "—"
                ),
        },
        {
            title: t("rbac.role.builtin"),
            dataIndex: "isBuiltin",
            width: ROLE_COLUMN_WIDTHS.builtin,
            render: (v: boolean) =>
                v ? (
                    <Tag color="gold">{t("rbac.role.isBuiltin")}</Tag>
                ) : (
                    <Tag>{t("rbac.role.notBuiltin")}</Tag>
                ),
        },
        {
            title: t("rbac.common.actions"),
            key: "actions",
            width: ROLE_COLUMN_WIDTHS.actions,
            render: (_, rec) => (
                <Space size={4} wrap>
                    <Button size="small" onClick={() => onEdit(rec)}>
                        {t("rbac.common.edit")}
                    </Button>
                    <Button size="small" onClick={() => void openPerm(rec, false)}>
                        {t("rbac.common.grant")}
                    </Button>
                    <Button size="small" onClick={() => void openPerm(rec, true)}>
                        {t("rbac.common.view")}
                    </Button>
                    <Popconfirm
                        title={`${t("rbac.common.confirmDelete")} ${rec.name}?`}
                        onConfirm={() => void onDelete(rec)}
                    >
                        <Button size="small" danger disabled={rec.isBuiltin}>
                            {t("rbac.common.delete")}
                        </Button>
                    </Popconfirm>
                </Space>
            ),
        },
    ];

    const emptyText = (
        <ListEmptyState
            hasFilters={hasFilters}
            noMatchText={t("ui05.state.noMatch")}
            noDataText={t("ui05.state.noData")}
            clearText={t("ui05.state.clearFilters")}
            onClear={resetFilters}
            testIdPrefix="roles"
        />
    );

    return (
        <div>
            <PageHeader
                title={t("menu.item.adminRoles")}
                actions={
                    <Space wrap>
                        <Button
                            icon={<ReloadOutlined />}
                            onClick={() => void fetchRoles()}
                        >
                            {t("rbac.common.refresh")}
                        </Button>
                        <Button type="primary" icon={<PlusOutlined />} onClick={onCreate}>
                            {t("rbac.role.create")}
                        </Button>
                    </Space>
                }
                toolbar={
                    <Space wrap>
                        <Input
                            allowClear
                            aria-label={t("ui05.filter.keyword")}
                            placeholder={t("ui05.roles.searchPlaceholder")}
                            style={{ width: 260, maxWidth: "100%" }}
                            value={keyword}
                            onChange={(e) => {
                                setKeyword(e.target.value);
                                setPage(1);
                            }}
                        />
                        <Select
                            allowClear
                            data-testid="roles-type-filter"
                            aria-label={t("ui05.filter.roleType")}
                            placeholder={t("ui05.filter.roleType")}
                            style={{ width: 160, maxWidth: "100%" }}
                            options={[
                                { value: "builtin", label: t("ui05.roles.typeBuiltin") },
                                { value: "custom", label: t("ui05.roles.typeCustom") },
                            ]}
                            value={typeFilter || undefined}
                            onChange={(v) => {
                                setTypeFilter((v ?? "") as "" | "builtin" | "custom");
                                setPage(1);
                            }}
                        />
                        <Button disabled={!hasFilters} onClick={resetFilters}>
                            {t("ui05.filter.reset")}
                        </Button>
                    </Space>
                }
            />

            {loadError && (
                <ListErrorAlert
                    message={t("ui05.state.loadFailed")}
                    detail={loadError}
                    retryText={t("ui05.state.retry")}
                    onRetry={() => void fetchRoles()}
                />
            )}

            <Table
                rowKey="id"
                loading={loading}
                dataSource={filteredRoles}
                columns={columns}
                pagination={pagination}
                scroll={{ x: ROLES_SCROLL_X }}
                locale={{ emptyText }}
            />

            <Modal
                open={modalOpen}
                title={
                    editing ? t("rbac.role.edit") : t("rbac.role.create")
                }
                onCancel={requestCloseModal}
                onOk={() => form.submit()}
                confirmLoading={saving}
                width="min(520px, calc(100vw - 32px))"
                destroyOnHidden
            >
                <Form
                    form={form}
                    layout="vertical"
                    onFinish={(v) => void onSubmit(v)}
                    onValuesChange={() => setFormDirty(true)}
                >
                    <Form.Item
                        name="code"
                        label={t("rbac.role.code")}
                        rules={[{ required: true, pattern: CODE_RE }]}
                    >
                        <Input disabled={!!editing} />
                    </Form.Item>
                    <Form.Item
                        name="name"
                        label={t("rbac.role.name")}
                        rules={[{ required: true }]}
                    >
                        <Input />
                    </Form.Item>
                    <Form.Item
                        name="description"
                        label={t("rbac.role.description")}
                    >
                        <TextArea maxLength={1000} />
                    </Form.Item>
                </Form>
            </Modal>

            {perm && (
                <MenuGrantModal
                    open
                    title={
                        perm.readOnly
                            ? `${t("rbac.role.viewPerm")}: ${perm.role.name}`
                            : `${t("rbac.role.grantMenu")}: ${perm.role.name}`
                    }
                    value={perm.codes}
                    readOnly={perm.readOnly}
                    onSave={(codes) => void savePerm(codes)}
                    onCancel={() => setPerm(null)}
                    saving={permSaving}
                />
            )}
        </div>
    );
}
