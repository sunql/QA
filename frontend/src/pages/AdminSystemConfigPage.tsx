/** system_config 管理页（feat-system-config-admin）。
 *
 * 列出所有 system_config 行（key / value / description / updatedTime）：
 * - 编辑：仅可改 value（key/description 是元数据，创建后不可改）；
 * - 新增：可填 key / description / value（key 规则与服务端一致）。
 *
 * 后端：
 *   GET  /api/v1/admin/system-config                全量列表（按 key 升序）
 *   POST /api/v1/admin/system-config                新增一行（admin only；key 已存在 409）
 *   PUT  /api/v1/admin/system-config/{key}          更新 value（admin only）
 *
 * 错误处理：message.error 统一提示，复用 AdminToolsPage 的形态。
 */

import { useCallback, useEffect, useState } from "react";
import {
    Button,
    Form,
    Input,
    Modal,
    Space,
    Table,
    Tag,
    message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "react-i18next";

import {
    createSystemConfig,
    listSystemConfig,
    updateSystemConfig,
} from "../api/systemConfig";
import type {
    SystemConfig,
    SystemConfigCreate,
    SystemConfigUpdate,
} from "../api/systemConfig";
import { useBrandingStore } from "../stores/brandingStore";
import { useTablePagination } from "../utils/useTablePagination";
import PageHeader from "../components/layout/PageHeader";

/** 品牌相关键（改完要立刻刷新品牌 store，让页面当场生效）。 */
const BRAND_KEY_PREFIX = "BRAND_";

/** 与后端 SYSTEM_CONFIG_KEY_PATTERN 一致：字母开头，仅字母/数字/下划线/点/连字符。 */
const KEY_PATTERN = /^[A-Za-z][A-Za-z0-9_.-]*$/;
const KEY_MAX_LENGTH = 64;
const DESCRIPTION_MAX_LENGTH = 512;
const VALUE_MAX_LENGTH = 4096;

type ModalMode = "create" | "edit";

interface SystemConfigFormValues {
    key?: string;
    description?: string;
    value?: string;
}

/** 空串 → null（业务语义：未配置 / 清空）；其余原样透传。 */
function toNullableText(raw: string | undefined | null): string | null {
    if (raw === undefined || raw === null || raw === "") return null;
    return raw;
}

export default function AdminSystemConfigPage(): JSX.Element {
    const { t } = useTranslation();
    const [rows, setRows] = useState<SystemConfig[]>([]);
    const [loading, setLoading] = useState(false);
    const [saving, setSaving] = useState(false);
    const [modalOpen, setModalOpen] = useState(false);
    const [modalMode, setModalMode] = useState<ModalMode>("edit");
    const [editing, setEditing] = useState<SystemConfig | null>(null);
    const [form] = Form.useForm<SystemConfigFormValues>();
    /** 仓库通用分页模板（统一 pageSize 档位 / 每页条数选择 / 快速跳页 / 总条数）。 */
    const { pagination } = useTablePagination();

    const fetchList = useCallback(async () => {
        setLoading(true);
        try {
            setRows(await listSystemConfig());
        } catch (e) {
            const err = e as Error;
            message.error(
                t("systemConfig.errors.loadFailed") + ": " +
                    (err.message ?? String(e)),
            );
        } finally {
            setLoading(false);
        }
    }, [t]);

    useEffect(() => {
        void fetchList();
    }, [fetchList]);

    const onCreate = () => {
        setModalMode("create");
        setEditing(null);
        form.resetFields();
        setModalOpen(true);
    };

    const onEdit = (rec: SystemConfig) => {
        setModalMode("edit");
        setEditing(rec);
        form.resetFields();
        form.setFieldsValue({ value: rec.value ?? "" });
        setModalOpen(true);
    };

    const submitCreate = async (values: SystemConfigFormValues) => {
        const payload: SystemConfigCreate = {
            key: (values.key ?? "").trim(),
            value: toNullableText(values.value),
            description: toNullableText(values.description?.trim()),
        };
        await createSystemConfig(payload);
        message.success(t("systemConfig.messages.created"));
    };

    const submitEdit = async (values: SystemConfigFormValues) => {
        if (!editing) return;
        const payload: SystemConfigUpdate = {
            // 空串 → null（允许业务表达"未配置/清空"）
            value: toNullableText(values.value),
        };
        await updateSystemConfig(editing.key, payload);
        // 改的是品牌键 ⇒ 立刻重拉品牌配置，让侧边栏 / 标签页 / 登录页当场生效
        // （否则要等下一次刷新页面才看得见，admin 会以为没保存成功）。
        if (editing.key.startsWith(BRAND_KEY_PREFIX)) {
            void useBrandingStore.getState().loadBranding();
        }
        message.success(t("systemConfig.messages.updated"));
    };

    const onSubmit = async (values: SystemConfigFormValues) => {
        setSaving(true);
        try {
            if (modalMode === "create") {
                await submitCreate(values);
            } else {
                await submitEdit(values);
            }
            setModalOpen(false);
            void fetchList();
        } catch (e) {
            const err = e as Error;
            const errorKey =
                modalMode === "create"
                    ? "systemConfig.errors.createFailed"
                    : "systemConfig.errors.updateFailed";
            message.error(
                t(errorKey) + ": " + (err.message ?? String(e)),
            );
        } finally {
            setSaving(false);
        }
    };

    const columns: ColumnsType<SystemConfig> = [
        {
            title: t("systemConfig.columns.key"),
            dataIndex: "key",
            render: (k: string) => <Tag color="blue">{k}</Tag>,
        },
        {
            title: t("systemConfig.columns.value"),
            dataIndex: "value",
            ellipsis: true,
            render: (v: string | null) =>
                v === null ? (
                    <span style={{ color: "#999" }}>（{t("systemConfig.empty")}）</span>
                ) : (
                    v
                ),
        },
        {
            title: t("systemConfig.columns.description"),
            dataIndex: "description",
            ellipsis: true,
            render: (v: string | null) => v || "—",
        },
        {
            title: t("systemConfig.columns.updatedTime"),
            dataIndex: "updatedTime",
            render: (v: string | null) => v || "—",
        },
        {
            title: t("systemConfig.columns.actions"),
            key: "actions",
            render: (_, rec) => (
                <Button size="small" onClick={() => onEdit(rec)}>
                    {t("systemConfig.actions.edit")}
                </Button>
            ),
        },
    ];

    return (
        <div>
            <PageHeader
                title={t("systemConfig.title")}
                help={t("systemConfig.pageHelp")}
                actions={
                    <Space>
                        <Button type="primary" onClick={onCreate}>
                            {t("systemConfig.actions.create")}
                        </Button>
                        <Button onClick={() => void fetchList()}>
                            {t("systemConfig.actions.refresh")}
                        </Button>
                    </Space>
                }
            />
            <Table
                rowKey="key"
                loading={loading}
                dataSource={rows}
                columns={columns}
                pagination={pagination}
                scroll={{ x: "max-content" }}
            />
            <Modal
                title={
                    modalMode === "create"
                        ? t("systemConfig.modal.createTitle")
                        : editing
                          ? `${t("systemConfig.modal.editTitle")}: ${editing.key}`
                          : t("systemConfig.modal.editTitle")
                }
                open={modalOpen}
                confirmLoading={saving}
                onCancel={() => setModalOpen(false)}
                onOk={() => form.submit()}
                okText={t("systemConfig.actions.save")}
                cancelText={t("systemConfig.actions.cancel")}
                destroyOnHidden
            >
                <Form
                    form={form}
                    layout="vertical"
                    onFinish={onSubmit}
                    preserve={false}
                >
                    {modalMode === "create" ? (
                        <>
                            <Form.Item
                                name="key"
                                label={t("systemConfig.columns.key")}
                                extra={t("systemConfig.modal.keyCreateHelp")}
                                rules={[
                                    {
                                        required: true,
                                        message: t("systemConfig.errors.keyRequired"),
                                    },
                                    {
                                        pattern: KEY_PATTERN,
                                        message: t("systemConfig.errors.keyInvalid"),
                                    },
                                    {
                                        max: KEY_MAX_LENGTH,
                                        message: t("systemConfig.errors.keyTooLong"),
                                    },
                                ]}
                            >
                                <Input
                                    placeholder={t(
                                        "systemConfig.modal.keyPlaceholder",
                                    )}
                                />
                            </Form.Item>
                            <Form.Item
                                name="description"
                                label={t("systemConfig.columns.description")}
                                rules={[
                                    {
                                        max: DESCRIPTION_MAX_LENGTH,
                                        message: t(
                                            "systemConfig.errors.descriptionTooLong",
                                        ),
                                    },
                                ]}
                            >
                                <Input.TextArea
                                    autoSize={{ minRows: 1, maxRows: 3 }}
                                    placeholder={t(
                                        "systemConfig.modal.descriptionPlaceholder",
                                    )}
                                />
                            </Form.Item>
                        </>
                    ) : (
                        editing && (
                            <>
                                <Form.Item
                                    label={t("systemConfig.columns.key")}
                                    help={t("systemConfig.modal.keyReadonlyHelp")}
                                >
                                    <Input value={editing.key} disabled />
                                </Form.Item>
                                <Form.Item
                                    label={t("systemConfig.columns.description")}
                                >
                                    <Input.TextArea
                                        value={editing.description ?? ""}
                                        disabled
                                        autoSize={{ minRows: 1, maxRows: 3 }}
                                    />
                                </Form.Item>
                            </>
                        )
                    )}
                    <Form.Item
                        name="value"
                        label={t("systemConfig.columns.value")}
                        rules={[
                            {
                                max: VALUE_MAX_LENGTH,
                                message: t("systemConfig.errors.valueTooLong"),
                            },
                        ]}
                    >
                        <Input.TextArea
                            autoSize={{ minRows: 2, maxRows: 8 }}
                            placeholder={t("systemConfig.modal.valuePlaceholder")}
                        />
                    </Form.Item>
                </Form>
            </Modal>
        </div>
    );
}