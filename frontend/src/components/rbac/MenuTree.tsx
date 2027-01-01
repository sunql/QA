/** MenuTree 组件（feat-menu-tree；NAV-04 中心/分组/页面与拖动确认）。
 *
 * antd Tree 渲染菜单嵌套结构，支持：
 *  - 多根节点（中心 / 旧根存档）
 *  - 拖拽改父级（onDrop → 拖动前预览 → 确认 → updateMenu parentCode）
 *  - 拖动前显示目标层级与影响范围（previewMenuMove，与服务端统一校验同口径）
 *  - 失败恢复原树（乐观更新仅在确认后短暂生效，失败立即回退到当前 props 树）
 *  - 标题渲染节点类型标签（中心/分组/页面）、旧根（存档）、隐藏标记
 *
 * 与 OrganizationTree 的差异：菜单的「父子约束」更严（页面不能挂页面，
 * 分组只能挂中心/根目录，深度 ≤ 3），客户端预检 + 后端统一校验双层防御。
 *
 * 父组件负责把数据传入、save 后的刷新、toast 等副作用。
 */
import { useMemo, useState, useCallback, useEffect } from "react";
import type { ReactNode } from "react";
import { Tree, Empty, Spin, App, Modal, Tag, Space, message as staticMessage } from "antd";
import type { TreeDataNode, TreeProps } from "antd";
import { useTranslation } from "react-i18next";
import { updateMenu } from "../../api/menuConfig";
import type {
    MenuConfigTreeNode,
    MenuNodeKind,
} from "../../types/menuConfig";
import {
    MAX_MENU_DEPTH,
    applyMenuMove,
    buildMenuTree,
    menuKindLabelKey,
    previewMenuMove,
} from "./menuTreeUtils";

interface MenuTreeProps {
    tree: readonly MenuConfigTreeNode[];
    loading: boolean;
    /** 拖拽落位后回调：让父组件决定是 reload 还是乐观更新。 */
    onChanged: () => void;
}

function collectAllCodes(nodes: readonly MenuConfigTreeNode[]): string[] {
    const codes: string[] = [];
    for (const node of nodes) {
        codes.push(node.code);
        codes.push(...collectAllCodes(node.children ?? []));
    }
    return codes;
}

type DecoratedTreeNode = TreeDataNode & {
    path?: string | null;
    kind?: MenuNodeKind;
    legacyRoot?: boolean;
    visible?: boolean;
};

export function MenuTree({
    tree: treeProp,
    loading,
    onChanged,
}: MenuTreeProps): JSX.Element {
    const { t } = useTranslation();
    const app = App.useApp();
    const message =
        app.message && typeof app.message.error === "function"
            ? app.message
            : staticMessage;
    const [expanded, setExpanded] = useState<string[]>([]);
    const [override, setOverride] = useState<{
        base: readonly MenuConfigTreeNode[];
        current: readonly MenuConfigTreeNode[];
    } | null>(null);
    const displayTree =
        override && override.base === treeProp ? override.current : treeProp;
    const treeData = useMemo(
        () => buildMenuTree(displayTree) as DecoratedTreeNode[],
        [displayTree],
    );
    const allCodes = useMemo(() => collectAllCodes(displayTree), [displayTree]);

    useEffect(() => {
        setExpanded(allCodes);
    }, [allCodes]);

    const renderTitle = useCallback(
        (node: TreeDataNode): ReactNode => {
            const meta = node as DecoratedTreeNode;
            const kind =
                meta.kind ??
                (meta.path != null
                    ? "page"
                    : "center");
            const rawTitle = String(meta.title ?? "");
            const displayTitle = rawTitle.endsWith("（section）")
                ? rawTitle.slice(0, -"（section）".length)
                : rawTitle;
            return (
                <Space size={4}>
                    <span>{displayTitle}</span>
                    <Tag>{t(menuKindLabelKey(kind))}</Tag>
                    {meta.legacyRoot && (
                        <Tag color="default">{t("nav04.menus.legacyRoot")}</Tag>
                    )}
                    {meta.visible === false && (
                        <Tag color="default">{t("nav04.menus.hiddenTag")}</Tag>
                    )}
                </Space>
            );
        },
        [t],
    );

    const onDrop = useCallback<NonNullable<TreeProps["onDrop"]>>(
        (info) => {
            const dragKey = String(info.dragNode.key);
            const dropKey = String(info.node.key);
            const preview = previewMenuMove(
                displayTree,
                dragKey,
                dropKey,
                info.dropToGap,
            );
            if (!preview.allowed) {
                const reason = t(
                    `nav04.menus.moveReasons.${preview.reasonKey}`,
                );
                if (preview.reasonKey === "sameLevel") {
                    void message.info(reason);
                } else {
                    void message.error(reason);
                }
                return;
            }
            const dragKind = preview.dragKind;
            Modal.confirm({
                title: t("nav04.menus.confirmMoveTitle"),
                content: (
                    <div>
                        <div>
                            {t("nav04.menus.confirmMoveTargetLabel")}:{" "}
                            {t(menuKindLabelKey(preview.dropKind))} ·{" "}
                            {t("nav04.menus.levelN", {
                                n: preview.dropDepth,
                            })}
                        </div>
                        <div>
                            {t("nav04.menus.confirmMoveAfterLabel")}:{" "}
                            {t(menuKindLabelKey(dragKind))} ·{" "}
                            {t("nav04.menus.levelN", {
                                n: preview.newDepth,
                            })}
                        </div>
                        <div>
                            {t("nav04.menus.confirmMoveImpactLabel")}:{" "}
                            {t("nav04.menus.confirmMoveImpactValue", {
                                count: preview.subtreeSize,
                            })}
                        </div>
                        <div>
                            {t("nav04.menus.confirmMoveMaxDepth", {
                                depth: preview.maxDepthAfterMove,
                                max: MAX_MENU_DEPTH,
                            })}
                        </div>
                    </div>
                ),
                okText: t("nav04.menus.confirmMoveOk"),
                cancelText: t("rbac.common.cancel"),
                onOk: async () => {
                    const moved = applyMenuMove(
                        displayTree,
                        dragKey,
                        dropKey,
                    );
                    setOverride({ base: treeProp, current: moved });
                    try {
                        await updateMenu(dragKey, { parentCode: dropKey });
                        void message.success(t("rbac.menuPage.moved"));
                        onChanged();
                    } catch (e) {
                        const err = e as Error & { message?: string };
                        setOverride(null);
                        void message.error(
                            err.message ??
                                t("rbac.menuPage.moveFailed") ??
                                "调整失败",
                        );
                    }
                },
            });
        },
        [displayTree, treeProp, message, onChanged, t],
    );

    if (!loading && displayTree.length === 0) {
        return <Empty description={t("rbac.menuPage.empty")} />;
    }
    return (
        <Spin spinning={loading}>
            {treeData.length === 0 ? (
                <Empty description={t("rbac.menuPage.empty")} />
            ) : (
                <div style={{ maxHeight: "60vh", overflow: "auto" }}>
                    <Tree
                        treeData={treeData}
                        draggable
                        blockNode
                        defaultExpandAll
                        titleRender={renderTitle}
                        expandedKeys={expanded}
                        onExpand={(keys) => setExpanded(keys as string[])}
                        onDrop={onDrop}
                    />
                </div>
            )}
        </Spin>
    );
}

export default MenuTree;
