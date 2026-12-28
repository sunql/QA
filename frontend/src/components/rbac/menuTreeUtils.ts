/** MenuTree 纯函数（feat-menu-tree；NAV-04 扩展中心/分组/页面与拖动预览）。
 *
 * buildMenuTree: 把后端嵌套的 MenuConfigTreeNode[] 转换为 antd Tree 所需的
 * TreeDataNode[]。后端已经按 (sort_order, id) 排序+嵌套，函数只是
 * 类型/字段映射，并透传 kind / legacyRoot（供标题标签与拖动校验）。
 *
 * isDescendant: 给定 rootCode 与 candidateCode，判断 candidateCode 是否是
 * rootCode 的后代（含自身）。拖拽时若 target 是 drag 的后代，需拒绝以免成环。
 *
 * NAV-04 新增纯函数（统一供 MenuTree 与 AdminMenusPage 使用，便于单测）：
 * - resolveMenuNodeKind / isLegacyRootNode / countTopLevelCenters
 * - previewMenuMove：拖动前计算目标层级、影响范围与拒绝原因
 * - applyMenuMove：不可变重建树（不修改入参，失败可直接回退）
 * - filterMenuTreeByRoot / collectMenuSubtreeCodes：按中心预览过滤
 * - isValidMenuPath：与后端一致的 path 格式校验
 *
 * 注意：菜单与组织树的差异——菜单的 id 在 schema 外不可见（API 用 code 作为
 * 路由键 + 权限授予键），所以这里 key/查找键都用 code（string），而不是 id。
 */
import type { TreeDataNode } from "antd";
import type {
    MenuConfigTreeNode,
    MenuNodeKind,
} from "../../types/menuConfig";

export const MAX_MENU_DEPTH = 3;
export const MAX_TOP_LEVEL_CENTERS = 7;

const CENTER_CODE_PREFIX = "center.";
const VALID_PATH_RE = /^\/[^\s]*$/;

export interface MenuNodeLike {
    code: string;
    path: string | null;
    parentCode?: string | null;
    kind?: MenuNodeKind;
}

export interface MenuMovePreview {
    allowed: boolean;
    /** 拒绝原因 key 后缀（nav04.menus.moveReasons.<key>）；允许时为空串。 */
    reasonKey: string;
    dragCode: string;
    dropCode: string;
    dragKind: MenuNodeKind;
    dropKind: MenuNodeKind;
    /** 目标节点当前层级（根=1）。 */
    dropDepth: number;
    /** 被拖节点移动后的新层级。 */
    newDepth: number;
    /** 被移动子树节点数（含自身）。 */
    subtreeSize: number;
    /** 移动后该子树最大层级。 */
    maxDepthAfterMove: number;
}

export function resolveMenuNodeKind(
    node: Pick<MenuConfigTreeNode, "path" | "parentCode" | "kind">,
): MenuNodeKind {
    if (node.kind) {
        return node.kind;
    }
    if (node.path != null) {
        return "page";
    }
    return node.parentCode == null ? "center" : "group";
}

export function isLegacyRootNode(node: MenuNodeLike): boolean {
    return (
        node.path == null &&
        node.parentCode == null &&
        !node.code.startsWith(CENTER_CODE_PREFIX)
    );
}

export function countTopLevelCenters(
    nodes: readonly MenuNodeLike[],
): number {
    return nodes.filter(
        (n) =>
            n.path == null &&
            n.parentCode == null &&
            n.code.startsWith(CENTER_CODE_PREFIX),
    ).length;
}

/** 新增中心前的本地预检（顶级中心上限 7；非 center.* 的旧根/自定义根不占额度）。 */
export function canCreateTopLevelCenter(
    nodes: readonly MenuNodeLike[],
    newCode: string,
): boolean {
    if (!newCode.startsWith(CENTER_CODE_PREFIX)) {
        return true;
    }
    return countTopLevelCenters(nodes) < MAX_TOP_LEVEL_CENTERS;
}

export function menuKindLabelKey(kind: MenuNodeKind): string {
    return `nav04.menus.kinds.${kind}`;
}

export function isValidMenuPath(path: string): boolean {
    return VALID_PATH_RE.test(path);
}

export function buildMenuTree(
    nodes: readonly MenuConfigTreeNode[],
): TreeDataNode[] {
    return nodes.map((n) => ({
        key: n.code,
        title: n.path ? `${n.labelKey}（${n.path}）` : `${n.labelKey}（section）`,
        code: n.code,
        sortOrder: n.sortOrder,
        path: n.path,
        visible: n.visible,
        kind: resolveMenuNodeKind(n),
        legacyRoot: isLegacyRootNode(n),
        children:
            n.children && n.children.length > 0 ? buildMenuTree(n.children) : [],
    }));
}

/** 树内查找：找 code === nodeCode 的 MenuConfigTreeNode（DFS）。 */
export function findMenuNode(
    roots: readonly MenuConfigTreeNode[],
    nodeCode: string,
): MenuConfigTreeNode | null {
    for (const n of roots) {
        if (n.code === nodeCode) return n;
        if (n.children && n.children.length > 0) {
            const hit = findMenuNode(n.children, nodeCode);
            if (hit) return hit;
        }
    }
    return null;
}

/** candidate 是否是 root 的后代（含自身）。
 *  拖拽场景：把 root 拖到 candidate 下 → 若 candidate 是 root 的后代，会成环。
 */
export function isDescendant(
    roots: readonly MenuConfigTreeNode[],
    rootCode: string,
    candidateCode: string,
): boolean {
    const root = findMenuNode(roots, rootCode);
    if (!root) return false;
    if (rootCode === candidateCode) return true;
    return findMenuNode([root], candidateCode) !== null;
}

function getNodeDepth(
    nodes: readonly MenuConfigTreeNode[],
    code: string,
    depth = 1,
): number | null {
    for (const node of nodes) {
        if (node.code === code) {
            return depth;
        }
        const hit = getNodeDepth(node.children ?? [], code, depth + 1);
        if (hit != null) {
            return hit;
        }
    }
    return null;
}

function subtreeSizeOf(node: MenuConfigTreeNode): number {
    return (
        1 +
        (node.children ?? []).reduce(
            (sum, child) => sum + subtreeSizeOf(child),
            0,
        )
    );
}

function subtreeHeightOf(node: MenuConfigTreeNode): number {
    const heights = (node.children ?? []).map((c) => 1 + subtreeHeightOf(c));
    return heights.length > 0 ? Math.max(...heights) : 0;
}

/** 拖动前预览：目标层级、影响范围与是否允许（与服务端统一校验口径一致）。 */
export function previewMenuMove(
    roots: readonly MenuConfigTreeNode[],
    dragCode: string,
    dropCode: string,
    dropToGap = false,
): MenuMovePreview {
    const drag = findMenuNode(roots, dragCode);
    const drop = findMenuNode(roots, dropCode);
    const emptyKinds: {
        dragKind: MenuNodeKind;
        dropKind: MenuNodeKind;
    } = {
        dragKind: drag ? resolveMenuNodeKind(drag) : "page",
        dropKind: drop ? resolveMenuNodeKind(drop) : "page",
    };
    const base: MenuMovePreview = {
        allowed: false,
        reasonKey: "notFound",
        dragCode,
        dropCode,
        dragKind: emptyKinds.dragKind,
        dropKind: emptyKinds.dropKind,
        dropDepth: 0,
        newDepth: 0,
        subtreeSize: 0,
        maxDepthAfterMove: 0,
    };
    if (!drag || !drop) {
        return base;
    }
    const dropDepth = getNodeDepth(roots, dropCode) ?? 1;
    const common: MenuMovePreview = {
        ...base,
        dragKind: emptyKinds.dragKind,
        dropKind: emptyKinds.dropKind,
        dropDepth,
        subtreeSize: subtreeSizeOf(drag),
    };
    const rejected = (reasonKey: string): MenuMovePreview => ({
        ...common,
        allowed: false,
        reasonKey,
    });

    if (dropToGap) return rejected("sameLevel");
    if (dragCode === dropCode || isDescendant(roots, dragCode, dropCode)) {
        return rejected("cycle");
    }
    if (isLegacyRootNode(drag)) return rejected("legacyRootPinned");
    if (common.dragKind === "center") return rejected("centerPinned");
    if (common.dragKind === "page" && common.dropKind === "page") {
        return rejected("pageToPage");
    }
    if (common.dragKind === "group" && common.dropKind === "page") {
        return rejected("pageParent");
    }
    if (common.dragKind === "group" && common.dropKind === "group") {
        return rejected("tooDeep");
    }
    const newDepth = dropDepth + 1;
    const maxDepthAfterMove = newDepth + subtreeHeightOf(drag);
    if (maxDepthAfterMove > MAX_MENU_DEPTH) {
        return {
            ...common,
            allowed: false,
            reasonKey: "tooDeep",
            newDepth,
            maxDepthAfterMove,
        };
    }
    return {
        ...common,
        allowed: true,
        reasonKey: "",
        newDepth,
        maxDepthAfterMove,
    };
}

function sortMenuNodes(
    nodes: readonly MenuConfigTreeNode[],
): MenuConfigTreeNode[] {
    return [...nodes].sort(
        (a, b) => a.sortOrder - b.sortOrder || a.code.localeCompare(b.code),
    );
}

function cloneSubtree(node: MenuConfigTreeNode): MenuConfigTreeNode {
    return {
        ...node,
        children: (node.children ?? []).map(cloneSubtree),
    };
}

/** 不可变重建树：把 dragCode 子树移动到 dropCode 下（不修改入参）。 */
export function applyMenuMove(
    roots: readonly MenuConfigTreeNode[],
    dragCode: string,
    dropCode: string,
): MenuConfigTreeNode[] {
    const removeNode = (
        nodes: readonly MenuConfigTreeNode[],
    ): {
        nodes: MenuConfigTreeNode[];
        removed: MenuConfigTreeNode | null;
    } => {
        let removed: MenuConfigTreeNode | null = null;
        const walk = (
            list: readonly MenuConfigTreeNode[],
        ): MenuConfigTreeNode[] => {
            const out: MenuConfigTreeNode[] = [];
            for (const n of list) {
                if (n.code === dragCode) {
                    removed = cloneSubtree(n);
                    continue;
                }
                out.push({
                    ...n,
                    children: walk(n.children ?? []),
                });
            }
            return out;
        };
        return { nodes: walk(nodes), removed };
    };
    const removal = removeNode(roots);
    if (removal.removed == null) {
        return [...roots];
    }
    const withoutDrag = removal.nodes;
    const movedNode: MenuConfigTreeNode = {
        ...removal.removed,
        parentCode: dropCode,
    };
    const insertNode = (
        nodes: readonly MenuConfigTreeNode[],
    ): MenuConfigTreeNode[] =>
        nodes.map((n) => {
            const children = n.children ?? [];
            if (n.code === dropCode) {
                return {
                    ...n,
                    children: sortMenuNodes([...children, movedNode]),
                };
            }
            return {
                ...n,
                children: insertNode(children),
            };
        });
    return insertNode(withoutDrag);
}

/** 按中心裁剪树：rootCode=null 返回原数组（全部中心）。 */
export function filterMenuTreeByRoot(
    roots: readonly MenuConfigTreeNode[],
    rootCode: string | null,
): readonly MenuConfigTreeNode[] {
    if (rootCode == null) {
        return roots;
    }
    const hit = findMenuNode(roots, rootCode);
    return hit ? [hit] : [];
}

/** 收集某个根/节点及其全部后代 code（用于列表视图按中心预览过滤）。 */
export function collectMenuSubtreeCodes(
    rows: readonly { code: string; parentCode?: string | null }[],
    rootCode: string,
): Set<string> {
    if (!rows.some((r) => r.code === rootCode)) {
        return new Set();
    }
    const childrenByParent = new Map<string, string[]>();
    for (const row of rows) {
        if (row.parentCode) {
            const bucket = childrenByParent.get(row.parentCode);
            if (bucket) {
                bucket.push(row.code);
            } else {
                childrenByParent.set(row.parentCode, [row.code]);
            }
        }
    }
    const result = new Set<string>();
    const stack = [rootCode];
    while (stack.length > 0) {
        const code = stack.pop() as string;
        if (result.has(code)) continue;
        result.add(code);
        stack.push(...(childrenByParent.get(code) ?? []));
    }
    return result;
}
