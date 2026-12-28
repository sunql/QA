/** RBAC 菜单授权弹窗（feat-rbac-identity Phase E；NAV-04 三层授权树）。
 *
 * 把「当前主体（用户/角色/组织）已授权的叶子菜单 code」渲染成可勾选的分组树
 * （中心 → 分组 → 页面），整体替换保存（set-replace 语义）。支持 readOnly 查看模式
 * （需求 #4：查看任意角色/组织当前授权）。load 数据统一走 GET /menu-config/admin
 * 全量扁平行，避免与侧边栏可见性（按人过滤）耦合。
 *
 * NAV-04 规则：
 * - 只保存**页面级**授权叶码（勾选分组 = 全选其下页面）；
 * - 隐藏规则：自身或任意祖先 visible=false ⇒ 整棵子树不可见；隐藏项不进入可勾选
 *   树，也**不会被静默授权或撤权**——打开时已有的隐藏授权原样保留到保存结果；
 * - 别名（presentationId `code#perspective`）归一回主 `code` 并去重；
 * - 父节点全选 / 半选由 antd 树按叶码递归计算，并额外计算汇总（全选/半选分组数）。
 *
 * 树的 key = 菜单 code；授权粒度是叶子项（path 非空），父节点勾选 = 全选子叶子。
 */
import { useEffect, useMemo, useState } from "react";
import type { Key, ReactNode } from "react";
import { Alert, Modal, Tree, Empty, Spin } from "antd";
import type { TreeDataNode, TreeProps } from "antd";
import { useTranslation } from "react-i18next";
import { listMenuRows } from "../../api/menuConfig";
import type { MenuRow } from "../../types/menuConfig";

/** 从树里挑出「用户实际勾选的叶子 code」（去重，别名已归一）。
 *
 * antd 默认（非 checkStrictly）会在 onCheck 里返回全选父节点及其所有子叶子；
 * 授权只认叶子 code，故用 leafSet 过滤。
 */
export function pickLeafCodes(
    checked: readonly Key[],
    leafSet: ReadonlySet<string>,
): string[] {
    const seen = new Set<string>();
    const picked: string[] = [];
    for (const k of checked) {
        const code = String(k);
        if (leafSet.has(code) && !seen.has(code)) {
            seen.add(code);
            picked.push(code);
        }
    }
    return picked;
}

/** 归一授权码：去空白/空值、别名 `code#perspective` 回主 code、保序去重。 */
export function normalizeGrantCodes(codes: readonly string[]): string[] {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const raw of codes) {
        if (typeof raw !== "string") continue;
        const trimmed = raw.trim();
        if (!trimmed) continue;
        const hashIndex = trimmed.indexOf("#");
        const canonical = hashIndex >= 0 ? trimmed.slice(0, hashIndex) : trimmed;
        if (!canonical || seen.has(canonical)) continue;
        seen.add(canonical);
        out.push(canonical);
    }
    return out;
}

/** code → 展示标签 的扁平查找表（含一级类与叶子），供 Tag / 列表列渲染。 */
export function buildMenuLabelMap(
    rows: readonly MenuRow[],
    resolveLabel: (labelKey: string) => string,
): Map<string, string> {
    const map = new Map<string, string>();
    for (const row of rows) {
        map.set(row.code, resolveLabel(row.labelKey));
    }
    return map;
}

function sortRows(a: MenuRow, b: MenuRow): number {
    return a.sortOrder - b.sortOrder || a.code.localeCompare(b.code);
}

/** 把全量扁平行聚成「中心 → 分组 → 页面」任意层级的 antd TreeDataNode[]。
 *
 * isLeaf = path 非空（与后端 leaf_codes 判定一致：path 非空才可授权）。
 * 重复/别名 code 按首条去重；孤儿（parentCode 不在行集）兜底挂根。
 * label 用 resolveLabel(labelKey) 解析（i18n 缺失时返回 key 本身，渲染不炸）。
 */
export function buildMenuTree(
    rows: readonly MenuRow[],
    resolveLabel: (labelKey: string) => string,
): { treeData: TreeDataNode[]; leafSet: Set<string> } {
    const sorted = [...rows].sort(sortRows);
    const byCode = new Map<string, MenuRow>();
    for (const row of sorted) {
        if (!byCode.has(row.code)) {
            byCode.set(row.code, row);
        }
    }
    const ordered = [...byCode.values()];
    const childrenByParent = new Map<string, MenuRow[]>();
    for (const row of ordered) {
        const parent = row.parentCode ?? "";
        if (!parent) continue;
        const bucket = childrenByParent.get(parent);
        if (bucket) {
            bucket.push(row);
        } else {
            childrenByParent.set(parent, [row]);
        }
    }
    const leafSet = new Set<string>(
        ordered.filter((r) => r.path != null).map((r) => r.code),
    );
    const toNode = (row: MenuRow, trail: Set<string>): TreeDataNode => {
        const nextTrail = new Set(trail);
        nextTrail.add(row.code);
        const kids = (childrenByParent.get(row.code) ?? []).filter(
            (child) => !trail.has(child.code),
        );
        return {
            key: row.code,
            title: resolveLabel(row.labelKey),
            children: kids.map((child) => toNode(child, nextTrail)),
        };
    };
    const roots = ordered.filter((r) => !r.parentCode);
    const orphanLeaves = ordered.filter(
        (r) => r.parentCode != null && !byCode.has(r.parentCode),
    );
    const treeData = [
        ...roots.map((r) => toNode(r, new Set())),
        ...orphanLeaves.map((r) => toNode(r, new Set())),
    ];
    return { treeData, leafSet };
}

/** 有效隐藏节点：自身或任意深度祖先 visible=false（环防御）。 */
export function hiddenMenuCodes(rows: readonly MenuRow[]): Set<string> {
    const byCode = new Map<string, MenuRow>();
    for (const row of rows) {
        if (!byCode.has(row.code)) {
            byCode.set(row.code, row);
        }
    }
    const memo = new Map<string, boolean>();
    const isHidden = (code: string, trail: Set<string>): boolean => {
        const cached = memo.get(code);
        if (cached != null) return cached;
        const row = byCode.get(code);
        if (!row) return false;
        if (trail.has(code)) return false;
        let hidden = !row.visible;
        if (!hidden && row.parentCode) {
            const nextTrail = new Set(trail);
            nextTrail.add(code);
            hidden = isHidden(row.parentCode, nextTrail);
        }
        memo.set(code, hidden);
        return hidden;
    };
    const hidden = new Set<string>();
    for (const row of byCode.values()) {
        if (isHidden(row.code, new Set())) {
            hidden.add(row.code);
        }
    }
    return hidden;
}

/** 有效隐藏的叶子 code（整棵隐藏子树内的页面，自身或祖先不可见）。 */
export function hiddenLeafCodes(rows: readonly MenuRow[]): Set<string> {
    const hidden = hiddenMenuCodes(rows);
    return new Set(
        rows
            .filter((r) => r.path != null && hidden.has(r.code))
            .map((r) => r.code),
    );
}

export interface GrantSelection {
    /** 可见可编辑树内的叶子码集合。 */
    visibleLeafSet: Set<string>;
    /** 隐藏叶子码集合（不在可勾选树中）。 */
    hiddenLeafSet: Set<string>;
    /** 初始授权中属于可见叶子的部分（用于初始化勾选）。 */
    checkedVisible: string[];
    /** 初始授权中属于隐藏叶子的部分（本次未编辑，保存时原样保留）。 */
    hiddenPreserved: string[];
}

/** 拆分初始授权：可见叶码可编辑，隐藏叶码保持原样（不静默授权/撤权）。 */
export function splitGrantSelection(
    rows: readonly MenuRow[],
    value: readonly string[],
): GrantSelection {
    const hidden = hiddenMenuCodes(rows);
    const allLeaves = new Set(
        rows.filter((r) => r.path != null).map((r) => r.code),
    );
    const hiddenLeafSet = new Set(
        [...allLeaves].filter((code) => hidden.has(code)),
    );
    const visibleLeafSet = new Set(
        [...allLeaves].filter((code) => !hidden.has(code)),
    );
    const normalized = normalizeGrantCodes(value).filter((code) =>
        allLeaves.has(code),
    );
    return {
        visibleLeafSet,
        hiddenLeafSet,
        checkedVisible: normalized.filter((c) => visibleLeafSet.has(c)),
        hiddenPreserved: normalized.filter((c) => hiddenLeafSet.has(c)),
    };
}

/** 合并最终保存码：可见勾选 ∪ 未编辑的隐藏保留，去重保序。 */
export function mergeGrantCodes(
    checkedVisible: readonly string[],
    hiddenPreserved: readonly string[],
): string[] {
    return normalizeGrantCodes([...checkedVisible, ...hiddenPreserved]);
}

/** UI-05：判定授权勾选相对初始可见授权是否已变更（按归一集合比较）。 */
export function isGrantSelectionDirty(
    initialVisible: readonly string[],
    userChecked: readonly string[] | null,
): boolean {
    if (userChecked === null) return false;
    const initial = new Set(normalizeGrantCodes(initialVisible));
    const next = new Set(normalizeGrantCodes(userChecked));
    if (initial.size !== next.size) return true;
    for (const code of initial) {
        if (!next.has(code)) return true;
    }
    return false;
}

export interface ParentCheckState {
    code: string;
    state: "checked" | "indeterminate" | "unchecked";
    leafTotal: number;
    leafChecked: number;
}

/** 递归计算父节点（中心/分组）全选 / 半选状态（仅统计叶子）。 */
export function computeParentCheckStates(
    rows: readonly MenuRow[],
    checkedLeafCodes: readonly string[],
): ParentCheckState[] {
    const sorted = [...rows].sort(sortRows);
    const byCode = new Map<string, MenuRow>();
    for (const row of sorted) {
        if (!byCode.has(row.code)) byCode.set(row.code, row);
    }
    const checkedSet = new Set(normalizeGrantCodes(checkedLeafCodes));
    const childrenByParent = new Map<string, MenuRow[]>();
    for (const row of byCode.values()) {
        const parent = row.parentCode ?? "";
        if (!parent) continue;
        const bucket = childrenByParent.get(parent);
        if (bucket) {
            bucket.push(row);
        } else {
            childrenByParent.set(parent, [row]);
        }
    }
    const countLeaves = (
        row: MenuRow,
        trail: Set<string>,
    ): { total: number; checked: number } => {
        if (trail.has(row.code)) return { total: 0, checked: 0 };
        if (row.path != null) {
            return {
                total: 1,
                checked: checkedSet.has(row.code) ? 1 : 0,
            };
        }
        const nextTrail = new Set(trail);
        nextTrail.add(row.code);
        let total = 0;
        let checked = 0;
        for (const child of childrenByParent.get(row.code) ?? []) {
            const counts = countLeaves(child, nextTrail);
            total += counts.total;
            checked += counts.checked;
        }
        return { total, checked };
    };
    const states: ParentCheckState[] = [];
    for (const row of byCode.values()) {
        if (row.path != null) continue;
        const { total, checked } = countLeaves(row, new Set());
        let state: ParentCheckState["state"] = "unchecked";
        if (total > 0 && checked === total) {
            state = "checked";
        } else if (checked > 0) {
            state = "indeterminate";
        }
        states.push({
            code: row.code,
            state,
            leafTotal: total,
            leafChecked: checked,
        });
    }
    return states;
}

interface MenuGrantModalProps {
    open: boolean;
    /** Modal 标题（通常是「给 <名称> 授权」/「查看 <名称> 权限」）。 */
    title: ReactNode;
    /** 当前已授权的叶子 code（打开时作为初值；受控显示勾选）。 */
    value: string[];
    /** 编辑模式回调；readOnly 时不传则隐藏确定按钮。 */
    onSave?: (codes: string[]) => void;
    onCancel: () => void;
    /** 查看模式：禁止勾选，仅展示当前授权。 */
    readOnly?: boolean;
    /** 保存 / 打开期间的全局 loading 语义（外部刷新列表用）。 */
    saving?: boolean;
}

/** 单个弹窗状态：加载全量菜单行 → 勾选授权 / 只读展示。 */
export function MenuGrantModal({
    open,
    title,
    value,
    onSave,
    onCancel,
    readOnly = false,
    saving = false,
}: MenuGrantModalProps): JSX.Element {
    const { t } = useTranslation();
    const [rows, setRows] = useState<MenuRow[]>([]);
    const [loading, setLoading] = useState(false);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [userChecked, setUserChecked] = useState<string[] | null>(null);
    const [expandedKeys, setExpandedKeys] = useState<Key[]>([]);
    const [confirmCloseOpen, setConfirmCloseOpen] = useState(false);

    useEffect(() => {
        if (!open) {
            return;
        }
        setUserChecked(null);
        setConfirmCloseOpen(false);
        setLoadError(null);
        let alive = true;
        setLoading(true);
        listMenuRows()
            .then((data) => {
                if (alive) {
                    setRows(data);
                }
            })
            .catch((e: unknown) => {
                if (alive) {
                    const err = e as Error & { message?: string };
                    setLoadError(err.message ?? String(e));
                }
            })
            .finally(() => {
                if (alive) {
                    setLoading(false);
                }
            });
        return () => {
            alive = false;
        };
    }, [open, value]);

    const hidden = useMemo(() => hiddenMenuCodes(rows), [rows]);
    const visibleRows = useMemo(
        () => rows.filter((r) => !hidden.has(r.code)),
        [rows, hidden],
    );
    const { treeData, leafSet } = useMemo(
        () => buildMenuTree(visibleRows, (labelKey) => t(labelKey)),
        [visibleRows, t],
    );
    useEffect(() => {
        setExpandedKeys(visibleRows.map((r) => r.code));
    }, [visibleRows]);
    const selection = useMemo(
        () => splitGrantSelection(rows, value),
        [rows, value],
    );
    const checkedVisible = userChecked ?? selection.checkedVisible;
    const parentStates = useMemo(
        () => computeParentCheckStates(visibleRows, checkedVisible),
        [visibleRows, checkedVisible],
    );
    const fullCount = parentStates.filter((s) => s.state === "checked").length;
    const halfCount = parentStates.filter(
        (s) => s.state === "indeterminate",
    ).length;

    const onCheck: TreeProps["onCheck"] = (checkedKeys) => {
        const raw = Array.isArray(checkedKeys)
            ? checkedKeys
            : checkedKeys.checked;
        setUserChecked(pickLeafCodes(raw, leafSet));
    };

    const isDirty =
        !readOnly &&
        isGrantSelectionDirty(selection.checkedVisible, userChecked);

    const handleCancel = () => {
        if (isDirty) {
            setConfirmCloseOpen(true);
            return;
        }
        onCancel();
    };

    const ok = async () => {
        if (!onSave) {
            return;
        }
        await onSave(
            mergeGrantCodes(checkedVisible, selection.hiddenPreserved),
        );
    };

    return (
        <Modal
            open={open}
            title={title}
            onCancel={handleCancel}
            onOk={() => void ok()}
            okText={t("rbac.common.save")}
            cancelText={t("rbac.common.cancel")}
            okButtonProps={{ hidden: readOnly || !onSave }}
            confirmLoading={saving}
            width="min(560px, calc(100vw - 32px))"
        >
            <Spin spinning={loading}>
                {loadError ? (
                    <Empty description={loadError} />
                ) : treeData.length === 0 && !loading ? (
                    <Empty description={t("rbac.menu.noMenus")} />
                ) : (
                    <>
                        <div
                            style={{
                                marginBottom: 8,
                                color: "var(--color-text-secondary, #666)",
                            }}
                        >
                            {t("nav04.grant.treeHint")}
                        </div>
                        {selection.hiddenLeafSet.size > 0 && (
                            <Alert
                                type="info"
                                showIcon
                                style={{ marginBottom: 8 }}
                                message={t("nav04.grant.hiddenNotice", {
                                    count: selection.hiddenLeafSet.size,
                                })}
                                description={t("nav04.grant.hiddenPreservedHint", {
                                    count: selection.hiddenPreserved.length,
                                })}
                            />
                        )}
                        <div style={{ marginBottom: 8 }}>
                            {t("nav04.grant.selectionSummary", {
                                count: checkedVisible.length,
                                full: fullCount,
                                half: halfCount,
                            })}
                        </div>
                        <div style={{ maxHeight: "50vh", overflow: "auto" }}>
                            <Tree
                                checkable
                                disabled={readOnly}
                                expandedKeys={expandedKeys}
                                onExpand={(keys) => setExpandedKeys(keys)}
                                selectable={false}
                                checkedKeys={checkedVisible}
                                onCheck={onCheck}
                                treeData={treeData}
                            />
                        </div>
                    </>
                )}
            </Spin>
            <Modal
                open={confirmCloseOpen}
                destroyOnHidden
                title={t("ui05.grant.dirtyTitle")}
                okText={t("ui05.grant.dirtyOk")}
                cancelText={t("ui05.grant.dirtyCancel")}
                onOk={() => {
                    setConfirmCloseOpen(false);
                    onCancel();
                }}
                onCancel={() => setConfirmCloseOpen(false)}
            >
                {t("ui05.grant.dirtyContent")}
            </Modal>
        </Modal>
    );
}

export default MenuGrantModal;
