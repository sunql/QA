/** 菜单管理页（feat-rbac-identity Phase E；NAV-04 中心/分组/页面 + 授权树支撑）。
 *
 * 管理后端 GET /menu-config/admin 全量扁平行；新建/编辑按节点类型区分：
 *  - center（中心）：顶层无 path 目录（顶层中心上限 7，旧根存档不计入）
 *  - group（分组）：挂在中心下的无 path 目录
 *  - page（页面）：挂在中心/分组下、带 path 路由的授权叶子
 * 代码 code 创建后不可变（权限授予以 code 为键）。
 * 删除守卫：含子项 / 有授权引用 / 有收藏引用 → 按钮禁用且后端 409 兜底
 * （禁止 FK 级联误删）。拖动前由 MenuTree 预览目标层级与影响并确认。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
    Alert,
    Table,
    Button,
    Modal,
    Form,
    Input,
    InputNumber,
    Radio,
    Select,
    Switch,
    Tabs,
    Tag,
    Tooltip,
    Typography,
    message,
    Popconfirm,
    Space,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "react-i18next";
import {
    listMenuRows,
    listMenuTree,
    createMenu,
    updateMenu,
    deleteMenu,
} from "../api/menuConfig";
import { buildMenuLabelMap } from "../components/rbac/MenuGrantModal";
import { ICON_REGISTRY, renderIcon } from "../components/common/menuIcons";
import HelpDrawer from "../components/common/HelpDrawer";
import PageHeader from "../components/layout/PageHeader";
import { MenuTree } from "../components/rbac/MenuTree";
import {
    MAX_TOP_LEVEL_CENTERS,
    canCreateTopLevelCenter,
    collectMenuSubtreeCodes,
    countTopLevelCenters,
    filterMenuTreeByRoot,
    isValidMenuPath,
    menuKindLabelKey,
    resolveMenuNodeKind,
} from "../components/rbac/menuTreeUtils";
import type {
    MenuConfigTreeNode,
    MenuCreatePayload,
    MenuNodeKind,
    MenuRow,
    MenuUpdatePayload,
} from "../types/menuConfig";

const { Text } = Typography;

// 命名空间风格：首段小写开头，后续段允许 camelCase（与现有 menu seed 一致）。
// 不接受大写开头、下划线/数字开头、空段或连续点。
// 同步至后端 app/schemas/rbac.py::_CODE_PATTERN。
const CODE_RE = /^[a-z][a-zA-Z0-9_]*(?:\.[a-z][a-zA-Z0-9_]*)*$/;
const ICON_OPTIONS = Object.keys(ICON_REGISTRY).map((v) => ({ value: v }));
const ALL_CENTERS = "all";

interface RowFormValues {
    nodeType: MenuNodeKind;
    code: string;
    labelKey: string;
    iconCode?: string | null;
    sortOrder?: number;
    path?: string | null;
    parentCode?: string | null;
    permissionCode?: string | null;
    visible?: boolean;
}

const sortRows = (a: MenuRow, b: MenuRow): number =>
    a.sortOrder - b.sortOrder || a.code.localeCompare(b.code);

const rowKind = (r: MenuRow): MenuNodeKind =>
    resolveMenuNodeKind({
        path: r.path,
        parentCode: r.parentCode ?? (r.parentId == null ? null : ""),
        kind: r.kind,
    });

const isLegacyRow = (r: MenuRow): boolean => {
    if (r.legacyRoot != null) return r.legacyRoot;
    return r.path == null && r.parentId == null && !r.code.startsWith("center.");
};

const kindColor = (kind: MenuNodeKind): string => {
    if (kind === "center") return "blue";
    if (kind === "group") return "purple";
    return "green";
};

export default function AdminMenusPage(): JSX.Element {
    const { t } = useTranslation();
    const [rows, setRows] = useState<MenuRow[]>([]);
    const [tree, setTree] = useState<MenuConfigTreeNode[]>([]);
    const [loading, setLoading] = useState(false);
    const [treeLoading, setTreeLoading] = useState(false);
    const [saving, setSaving] = useState(false);
    const [modalOpen, setModalOpen] = useState(false);
    const [editing, setEditing] = useState<MenuRow | null>(null);
    const [nodeType, setNodeType] = useState<MenuNodeKind>("center");
    const [activeTab, setActiveTab] = useState<"list" | "tree">("tree");
    const [centerFilter, setCenterFilter] = useState<string>(ALL_CENTERS);
    const [form] = Form.useForm();
    const watchedCode = Form.useWatch("code", form);

    const fetchRows = useCallback(async () => {
        setLoading(true);
        try {
            setRows(await listMenuRows());
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(
                `${t("rbac.errors.loadFailed")}: ${err.message ?? String(e)}`,
            );
        } finally {
            setLoading(false);
        }
    }, [t]);

    const fetchTree = useCallback(async () => {
        setTreeLoading(true);
        try {
            setTree(await listMenuTree());
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(
                `${t("rbac.errors.loadFailed")}: ${err.message ?? String(e)}`,
            );
        } finally {
            setTreeLoading(false);
        }
    }, [t]);

    const refreshAll = useCallback(() => {
        void fetchRows();
        void fetchTree();
    }, [fetchRows, fetchTree]);

    useEffect(() => {
        void fetchRows();
        void fetchTree();
    }, [fetchRows, fetchTree]);

    const labelMap = useMemo(
        () => buildMenuLabelMap(rows, (labelKey) => t(labelKey)),
        [rows, t],
    );

    const centerRoots = useMemo(
        () =>
            rows
                .filter((r) => r.path == null && r.parentId == null)
                .sort(sortRows),
        [rows],
    );

    const centerOptions = useMemo(
        () => [
            { value: ALL_CENTERS, label: t("nav04.menus.allCenters") },
            ...centerRoots.map((root) => ({
                value: root.code,
                label: `${labelMap.get(root.code) ?? root.code}${
                    isLegacyRow(root)
                        ? `（${t("nav04.menus.legacyRoot")}）`
                        : ""
                }`,
            })),
        ],
        [centerRoots, labelMap, t],
    );

    const subtreeCodes = useMemo(
        () =>
            centerFilter === ALL_CENTERS
                ? null
                : collectMenuSubtreeCodes(rows, centerFilter),
        [rows, centerFilter],
    );

    // 展示顺序：一级类按 sortOrder → 其下叶子按 sortOrder；孤儿叶子兜底。
    const displayRows = useMemo(() => {
        const sections = rows
            .filter((r) => r.path == null && r.parentId == null)
            .sort(sortRows);
        const others = rows
            .filter((r) => !(r.path == null && r.parentId == null))
            .sort(sortRows);
        const byParent = new Map<string, MenuRow[]>();
        for (const row of others) {
            const key = row.parentCode ?? "";
            const bucket = byParent.get(key);
            if (bucket) {
                bucket.push(row);
            } else {
                byParent.set(key, [row]);
            }
        }
        const ordered: MenuRow[] = [];
        const rootCodes = new Set(sections.map((s) => s.code));
        const visit = (section: MenuRow) => {
            ordered.push(section);
            for (const child of byParent.get(section.code) ?? []) {
                visit(child);
            }
        };
        for (const s of sections) {
            visit(s);
        }
        const emitted = new Set(ordered.map((r) => r.code));
        ordered.push(
            ...others.filter(
                (l) =>
                    !emitted.has(l.code) &&
                    !rootCodes.has(l.parentCode ?? "") &&
                    !byParent.has(l.parentCode ?? ""),
            ),
        );
        if (subtreeCodes) {
            return ordered.filter((r) => subtreeCodes.has(r.code));
        }
        return ordered;
    }, [rows, subtreeCodes]);

    const previewSummary = useMemo(() => {
        let centers = 0;
        let groups = 0;
        let pages = 0;
        for (const row of displayRows) {
            const kind = rowKind(row);
            if (kind === "center") centers += 1;
            else if (kind === "group") groups += 1;
            else pages += 1;
        }
        return { total: displayRows.length, centers, groups, pages };
    }, [displayRows]);

    const previewTree = useMemo(
        () =>
            filterMenuTreeByRoot(
                tree,
                centerFilter === ALL_CENTERS ? null : centerFilter,
            ),
        [tree, centerFilter],
    );

    const directoryRows = useMemo(
        () => rows.filter((r) => r.path == null).sort(sortRows),
        [rows],
    );

    const parentOptions = useMemo(() => {
        const source =
            nodeType === "group"
                ? directoryRows.filter((r) => r.parentId == null)
                : directoryRows;
        return source
            .filter((r) => !editing || r.code !== editing.code)
            .map((r) => ({
                value: r.code,
                label: `${labelMap.get(r.code) ?? r.code}${
                    isLegacyRow(r)
                        ? `（${t("nav04.menus.legacyRoot")}）`
                        : ""
                }`,
            }));
    }, [nodeType, directoryRows, editing, labelMap, t]);

    const topLevelCenterCount = useMemo(
        () => countTopLevelCenters(rows),
        [rows],
    );

    const centerLimitReached =
        !editing && nodeType === "center" && topLevelCenterCount >= MAX_TOP_LEVEL_CENTERS;
    const centerCreateBlocked =
        modalOpen &&
        !editing &&
        nodeType === "center" &&
        !canCreateTopLevelCenter(rows, String(watchedCode || "center."));

    const onCreate = () => {
        setEditing(null);
        setNodeType("center");
        form.resetFields();
        form.setFieldsValue({ nodeType: "center", sortOrder: 0, visible: true });
        setModalOpen(true);
    };

    const onEdit = (rec: MenuRow) => {
        const type = rowKind(rec);
        setEditing(rec);
        setNodeType(type);
        // 把列表视图同列看到的已解析文案（labelMap.get(code)）写回 labelKey 输入框，
        // 而不是原始 i18n key——所见即所编辑，用户修改后直接落库为新 labelKey。
        form.setFieldsValue({
            nodeType: type,
            code: rec.code,
            labelKey: labelMap.get(rec.code) ?? rec.labelKey,
            iconCode: rec.iconCode ?? undefined,
            sortOrder: rec.sortOrder,
            path: rec.path ?? undefined,
            parentCode: rec.parentCode ?? undefined,
            permissionCode: rec.permissionCode ?? undefined,
            visible: rec.visible,
        });
        setModalOpen(true);
    };

    const onSubmit = async (values: RowFormValues) => {
        if (
            !editing &&
            values.nodeType === "center" &&
            topLevelCenterCount >= MAX_TOP_LEVEL_CENTERS
        ) {
            message.error(t("nav04.menus.maxCentersReached"));
            return;
        }
        setSaving(true);
        try {
            const base = {
                labelKey: values.labelKey,
                iconCode: values.iconCode ?? null,
                sortOrder: values.sortOrder ?? 0,
                permissionCode: values.permissionCode ?? null,
                visible: values.visible ?? true,
            };
            if (values.nodeType === "page") {
                if (!values.path) {
                    message.error(t("rbac.menuPage.pathRequired"));
                    return;
                }
                if (!isValidMenuPath(values.path)) {
                    message.error(t("nav04.menus.pathInvalid"));
                    return;
                }
                if (!values.parentCode) {
                    message.error(t("rbac.menuPage.parentRequired"));
                    return;
                }
                if (editing) {
                    const payload: MenuUpdatePayload = {
                        ...base,
                        path: values.path,
                        parentCode: values.parentCode,
                    };
                    await updateMenu(editing.code, payload);
                    message.success(t("rbac.messages.updated"));
                } else {
                    const payload: MenuCreatePayload = {
                        code: values.code,
                        ...base,
                        path: values.path,
                        parentCode: values.parentCode,
                    };
                    await createMenu(payload);
                    message.success(t("rbac.messages.created"));
                }
            } else if (values.nodeType === "group") {
                if (!values.parentCode) {
                    message.error(t("nav04.menus.groupParentRequired"));
                    return;
                }
                if (editing) {
                    const payload: MenuUpdatePayload = {
                        ...base,
                        parentCode: values.parentCode,
                    };
                    await updateMenu(editing.code, payload);
                    message.success(t("rbac.messages.updated"));
                } else {
                    const payload: MenuCreatePayload = {
                        code: values.code,
                        ...base,
                        parentCode: values.parentCode,
                    };
                    await createMenu(payload);
                    message.success(t("rbac.messages.created"));
                }
            } else if (editing) {
                const payload: MenuUpdatePayload = { ...base };
                await updateMenu(editing.code, payload);
                message.success(t("rbac.messages.updated"));
            } else {
                const payload: MenuCreatePayload = {
                    code: values.code,
                    ...base,
                };
                await createMenu(payload);
                message.success(t("rbac.messages.created"));
            }
            setModalOpen(false);
            refreshAll();
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(`${t("rbac.errors.failed")}: ${err.message ?? String(e)}`);
        } finally {
            setSaving(false);
        }
    };

    const onDelete = async (rec: MenuRow) => {
        try {
            await deleteMenu(rec.code);
            message.success(t("rbac.messages.deleted"));
            refreshAll();
        } catch (e) {
            const err = e as Error & { message?: string };
            message.error(`${t("rbac.errors.failed")}: ${err.message ?? String(e)}`);
        }
    };

    const deleteBlockReasons = (rec: MenuRow): string[] => {
        const reasons: string[] = [];
        if (rec.hasChildren) {
            reasons.push(t("nav04.menus.deleteBlockedChildren"));
        }
        if (rec.hasGrants) {
            reasons.push(t("nav04.menus.deleteBlockedGrants"));
        }
        if ((rec.favoriteCount ?? 0) > 0) {
            reasons.push(
                t("nav04.menus.deleteBlockedFavorites", {
                    count: rec.favoriteCount,
                }),
            );
        }
        return reasons;
    };

    const colTitle = (labelKey: string, hintKey: string) => (
        <Tooltip title={t(hintKey)}>
            <span>{t(labelKey)}</span>
        </Tooltip>
    );

    const columns: ColumnsType<MenuRow> = [
        {
            title: colTitle("rbac.menuPage.code", "nav04.menus.colHint.code"),
            dataIndex: "code",
        },
        {
            title: colTitle("rbac.menuPage.label", "nav04.menus.colHint.label"),
            dataIndex: "labelKey",
            render: (_: string, rec: MenuRow) => (
                <span>{labelMap.get(rec.code) ?? rec.code}</span>
            ),
        },
        {
            title: colTitle("nav04.menus.columnKind", "nav04.menus.colHint.kind"),
            key: "kind",
            render: (_: unknown, rec: MenuRow) => {
                const kind = rowKind(rec);
                return (
                    <Space size={4}>
                        <Tag color={kindColor(kind)}>
                            {t(menuKindLabelKey(kind))}
                        </Tag>
                        {isLegacyRow(rec) && (
                            <Tag color="default">
                                {t("nav04.menus.legacyRoot")}
                            </Tag>
                        )}
                    </Space>
                );
            },
        },
        {
            title: colTitle("rbac.menuPage.icon", "nav04.menus.colHint.icon"),
            dataIndex: "iconCode",
            render: (v: string | null) => renderIcon(v ?? undefined),
        },
        {
            title: colTitle("rbac.menuPage.parent", "nav04.menus.colHint.parent"),
            dataIndex: "parentCode",
            render: (v: string | null) => (v ? labelMap.get(v) ?? v : "—"),
        },
        {
            title: colTitle("rbac.menuPage.path", "nav04.menus.colHint.path"),
            dataIndex: "path",
            render: (v: string | null) => v || "—",
        },
        {
            title: colTitle(
                "rbac.menuPage.sortOrder",
                "nav04.menus.colHint.sortOrder",
            ),
            dataIndex: "sortOrder",
            width: 90,
        },
        {
            title: colTitle("rbac.menuPage.visible", "nav04.menus.colHint.visible"),
            dataIndex: "visible",
            render: (v: boolean) =>
                v ? (
                    <Tag color="green">{t("rbac.common.enabled")}</Tag>
                ) : (
                    <Tag color="default">{t("rbac.common.disabled")}</Tag>
                ),
        },
        {
            title: colTitle(
                "rbac.menuPage.hasChildren",
                "nav04.menus.colHint.hasChildren",
            ),
            dataIndex: "hasChildren",
            render: (v: boolean) => (v ? <Tag color="orange">✓</Tag> : "—"),
        },
        {
            title: colTitle("rbac.common.actions", "nav04.menus.colHint.actions"),
            key: "actions",
            render: (_, rec) => {
                const reasons = deleteBlockReasons(rec);
                const deleteButton = (
                    <Button
                        size="small"
                        danger
                        disabled={reasons.length > 0}
                        title={
                            reasons.length > 0
                                ? reasons.join("；")
                                : t("nav04.menus.deleteHint")
                        }
                    >
                        {t("rbac.common.delete")}
                    </Button>
                );
                return (
                    <Space>
                        <Button
                            size="small"
                            onClick={() => onEdit(rec)}
                            title={t("nav04.menus.editHint")}
                        >
                            {t("rbac.common.edit")}
                        </Button>
                        {reasons.length > 0 ? (
                            <Tooltip title={reasons.join("；")}>
                                <span>{deleteButton}</span>
                            </Tooltip>
                        ) : (
                            <Popconfirm
                                title={`${t("rbac.common.confirmDelete")} ${rec.code}?`}
                                onConfirm={() => void onDelete(rec)}
                            >
                                {deleteButton}
                            </Popconfirm>
                        )}
                    </Space>
                );
            },
        },
    ];

    return (
        <div>
            <PageHeader
                title={t("menu.item.adminMenus")}
                actions={
                    <Space>
                        <Button
                            type="primary"
                            onClick={onCreate}
                            title={t("nav04.menus.createHint")}
                        >
                            {t("rbac.menuPage.create")}
                        </Button>
                        <Button
                            onClick={() => refreshAll()}
                            title={t("nav04.menus.refreshHint")}
                        >
                            {t("rbac.common.refresh")}
                        </Button>
                    </Space>
                }
                help={
                    <HelpDrawer
                        title={t("ui02.help.title", {
                            page: t("menu.item.adminMenus"),
                        })}
                        triggerAriaLabel={t("ui02.help.triggerLabel", {
                            page: t("menu.item.adminMenus"),
                        })}
                        triggerTestId="ui02-admin-menus-help-trigger"
                        drawerTestId="ui02-admin-menus-help-content"
                    >
                        <Space direction="vertical" size={4} style={{ width: "100%" }}>
                            <Text strong>{t("nav04.menus.guideTitle")}</Text>
                            <Text>{t("ui02B.adminMenus.intro")}</Text>
                            <Text>{t("ui02B.adminMenus.step1")}</Text>
                            <Text>{t("ui02B.adminMenus.step2")}</Text>
                            <Text>{t("ui02B.adminMenus.step3")}</Text>
                            <Text type="secondary">
                                {t("ui02B.adminMenus.legacyNote")}
                            </Text>
                        </Space>
                    </HelpDrawer>
                }
                toolbar={
                    <>
                        <div>
                            <span style={{ marginRight: 8 }}>
                                {t("nav04.menus.centerPreview")}:
                            </span>
                            <Radio.Group
                                value={centerFilter}
                                onChange={(e) => setCenterFilter(String(e.target.value))}
                                options={centerOptions}
                                aria-label={t("nav04.menus.centerPreview")}
                                style={{ display: "flex", flexWrap: "wrap", gap: 8 }}
                            />
                        </div>
                        <div style={{ color: "var(--color-text-secondary)" }}>
                            {t("nav04.menus.previewSummary", {
                                total: previewSummary.total,
                                centers: previewSummary.centers,
                                groups: previewSummary.groups,
                                pages: previewSummary.pages,
                            })}
                        </div>
                    </>
                }
            />
            <Alert
                type="info"
                showIcon
                data-testid="admin-menus-keep-notice"
                message={t("ui02B.adminMenus.keepNotice")}
                style={{ marginBottom: 12 }}
            />
            <Tabs
                activeKey={activeTab}
                onChange={(k) => setActiveTab(k as "list" | "tree")}
                items={[
                    {
                        key: "tree",
                        label: t("rbac.menuPage.treeView"),
                        children: (
                            <MenuTree
                                tree={previewTree}
                                loading={treeLoading}
                                onChanged={refreshAll}
                            />
                        ),
                    },
                    {
                        key: "list",
                        label: t("rbac.menuPage.listView"),
                        children: (
                            <Table
                                rowKey="code"
                                loading={loading}
                                dataSource={displayRows}
                                columns={columns}
                                pagination={false}
                            />
                        ),
                    },
                ]}
            />

            <Modal
                open={modalOpen}
                title={
                    editing
                        ? t("rbac.menuPage.edit")
                        : t("rbac.menuPage.create")
                }
                onCancel={() => setModalOpen(false)}
                onOk={() => form.submit()}
                confirmLoading={saving}
                okButtonProps={{ disabled: centerCreateBlocked }}
                destroyOnHidden
            >
                <Form
                    form={form}
                    layout="vertical"
                    onFinish={(v) => void onSubmit(v)}
                >
                    {modalOpen &&
                        !editing &&
                        nodeType === "center" &&
                        centerLimitReached && (
                            <Alert
                                type="warning"
                                showIcon
                                style={{ marginBottom: 12 }}
                                message={t("nav04.menus.maxCentersReached")}
                            />
                        )}
                    <Form.Item
                        name="nodeType"
                        label={t("rbac.menuPage.nodeType")}
                        extra={t("nav04.menus.nodeTypeHint")}
                        rules={[{ required: true }]}
                    >
                        <Radio.Group
                            disabled={!!editing}
                            onChange={(e) => setNodeType(e.target.value)}
                            options={[
                                {
                                    label: t("nav04.menus.kinds.center"),
                                    value: "center",
                                },
                                {
                                    label: t("nav04.menus.kinds.group"),
                                    value: "group",
                                },
                                {
                                    label: t("nav04.menus.kinds.page"),
                                    value: "page",
                                },
                            ]}
                        />
                    </Form.Item>
                    <div style={{ marginBottom: 12, color: "#666" }}>
                        {t("nav04.menus.parentHint")}
                    </div>
                    <Form.Item
                        name="code"
                        label={t("rbac.menuPage.code")}
                        extra={t("nav04.menus.codeHint")}
                        rules={[{ required: true, pattern: CODE_RE }]}
                    >
                        <Input
                            disabled={!!editing}
                            placeholder={t("nav04.menus.codePlaceholder")}
                        />
                    </Form.Item>
                    <Form.Item
                        name="labelKey"
                        label={t("rbac.menuPage.labelKey")}
                        extra={t("rbac.menuPage.labelKeyHint")}
                        rules={[{ required: true }]}
                    >
                        <Input />
                    </Form.Item>
                    {nodeType !== "center" && (
                        <Form.Item
                            name="parentCode"
                            label={
                                nodeType === "group"
                                    ? t("nav04.menus.parentGroup")
                                    : t("nav04.menus.parentPage")
                            }
                            rules={[
                                {
                                    required: true,
                                    message:
                                        nodeType === "group"
                                            ? t("nav04.menus.groupParentRequired")
                                            : t("rbac.menuPage.parentRequired"),
                                },
                            ]}
                        >
                            <Select options={parentOptions} />
                        </Form.Item>
                    )}
                    {nodeType === "page" && (
                        <Form.Item
                            name="path"
                            label={t("rbac.menuPage.path")}
                            extra={t("nav04.menus.pathHint")}
                            rules={[
                                { required: true },
                                {
                                    pattern: /^\/[^\s]*$/,
                                    message: t("nav04.menus.pathInvalid"),
                                },
                            ]}
                        >
                            <Input placeholder="/xxx" />
                        </Form.Item>
                    )}
                    <Form.Item name="iconCode" label={t("rbac.menuPage.icon")}>
                        <Select
                            allowClear
                            options={ICON_OPTIONS}
                            placeholder={t("rbac.common.selectPlaceholder")}
                        />
                    </Form.Item>
                    <Form.Item
                        name="permissionCode"
                        label={t("rbac.menuPage.permissionCode")}
                    >
                        <Input />
                    </Form.Item>
                    <Form.Item
                        name="sortOrder"
                        label={t("rbac.menuPage.sortOrder")}
                        initialValue={0}
                    >
                        <InputNumber min={0} style={{ width: "100%" }} />
                    </Form.Item>
                    <Form.Item
                        name="visible"
                        label={t("rbac.menuPage.visible")}
                        valuePropName="checked"
                        initialValue
                    >
                        <Switch />
                    </Form.Item>
                </Form>
            </Modal>
        </div>
    );
}
