/** MenuTree 纯函数单测（feat-menu-tree）。镜像 organizationTree.test.ts 13 用例。
 *
 * 覆盖：buildMenuTree 字段映射 + children 递归 + 空 children；
 * findMenuNode 顶层/深层/不存在；
 * isDescendant 自身/后代/兄弟/不存在。
 */
import { describe, expect, it } from "vitest";
import type { MenuConfigTreeNode } from "../types/menuConfig";
import {
    buildMenuTree,
    findMenuNode,
    isDescendant,
    resolveMenuNodeKind,
    isLegacyRootNode,
    countTopLevelCenters,
    previewMenuMove,
    applyMenuMove,
    filterMenuTreeByRoot,
    collectMenuSubtreeCodes,
    isValidMenuPath,
    MAX_TOP_LEVEL_CENTERS,
    MAX_MENU_DEPTH,
} from "../components/rbac/menuTreeUtils";

const tree: MenuConfigTreeNode[] = [
    {
        code: "section.systemConfig",
        labelKey: "menu.section.systemConfig",
        iconCode: "setting",
        sortOrder: 500,
        path: null,
        permissionCode: null,
        visible: true,
        parentCode: null,
        children: [
            {
                code: "adminUsers",
                labelKey: "menu.admin.users",
                iconCode: "user",
                sortOrder: 540,
                path: "/admin/users",
                permissionCode: "admin.users.read",
                visible: true,
                parentCode: "section.systemConfig",
                children: [],
            },
            {
                code: "adminRoles",
                labelKey: "menu.admin.roles",
                iconCode: "team",
                sortOrder: 550,
                path: "/admin/users/roles",
                permissionCode: "admin.roles.read",
                visible: true,
                parentCode: "section.systemConfig",
                children: [],
            },
        ],
    },
    {
        code: "section.auditSecurity",
        labelKey: "menu.section.auditSecurity",
        iconCode: "safety",
        sortOrder: 600,
        path: null,
        permissionCode: null,
        visible: true,
        parentCode: null,
        children: [
            {
                code: "auditLog",
                labelKey: "menu.audit.log",
                iconCode: "file",
                sortOrder: 600,
                path: "/audit/log",
                permissionCode: "audit.log.read",
                visible: true,
                parentCode: "section.auditSecurity",
                children: [],
            },
        ],
    },
];

describe("buildMenuTree", () => {
    it("maps nested MenuConfigTreeNode to antd TreeDataNode", () => {
        const data = buildMenuTree(tree);
        expect(data).toHaveLength(2);
        expect(data[0]?.key).toBe("section.systemConfig");
        expect(data[0]?.title).toBe(
            "menu.section.systemConfig（section）",
        );
        // data[1] = section.auditSecurity → 1 child (auditLog)
        expect(data[1]?.children).toHaveLength(1);
        expect(data[1]?.children?.[0]?.key).toBe("auditLog");
    });

    it("preserves sortOrder + visible + path 透传字段", () => {
        const data = buildMenuTree(tree);
        const section = data[0] as unknown as {
            sortOrder?: number;
            visible?: boolean;
            path?: string | null;
        };
        expect(section.sortOrder).toBe(500);
        expect(section.visible).toBe(true);
        expect(section.path).toBeNull();
    });

    it("递归处理 children 数组（section → item 2 层）", () => {
        const data = buildMenuTree(tree);
        const section = data[0];
        expect(section?.children).toHaveLength(2);
        expect(section?.children?.[0]?.key).toBe("adminUsers");
        expect(section?.children?.[0]?.title).toBe(
            "menu.admin.users（/admin/users）",
        );
    });

    it("空 children 数组保留为 []（不渲染展开箭头）", () => {
        const data = buildMenuTree(tree);
        const item = data[0]?.children?.[0];
        expect(item?.children).toEqual([]);
    });

    it("空输入 → 空数组", () => {
        expect(buildMenuTree([])).toEqual([]);
    });
});

describe("findMenuNode", () => {
    it("顶层命中", () => {
        const hit = findMenuNode(tree, "section.systemConfig");
        expect(hit?.code).toBe("section.systemConfig");
    });

    it("深层命中（叶子项）", () => {
        const hit = findMenuNode(tree, "adminUsers");
        expect(hit?.path).toBe("/admin/users");
    });

    it("不存在 → null", () => {
        expect(findMenuNode(tree, "nonexistent")).toBeNull();
    });
});

describe("isDescendant", () => {
    it("同一 code 是自身（true，阻止 drop 到自身下）", () => {
        expect(
            isDescendant(tree, "section.systemConfig", "section.systemConfig"),
        ).toBe(true);
    });

    it("直接子节点是真后代", () => {
        expect(
            isDescendant(tree, "section.systemConfig", "adminUsers"),
        ).toBe(true);
    });

    it("另一根 section 下的子节点不是当前 section 的后代", () => {
        expect(
            isDescendant(tree, "section.systemConfig", "auditLog"),
        ).toBe(false);
    });

    it("另一根节点不是后代", () => {
        expect(
            isDescendant(tree, "section.systemConfig", "section.auditSecurity"),
        ).toBe(false);
    });

    it("根 code 不存在 → false", () => {
        expect(isDescendant(tree, "nonexistent", "adminUsers")).toBe(false);
    });
});

// ---------------------------------------------------------------------------
// NAV-04：中心/分组/页面 语义、中心预览、拖动预览与不可变树更新
// ---------------------------------------------------------------------------

function navNode(
    code: string,
    labelKey: string,
    path: string | null,
    parentCode: string | null,
    children: MenuConfigTreeNode[] = [],
    extra: Partial<MenuConfigTreeNode> = {},
): MenuConfigTreeNode {
    return {
        code,
        labelKey,
        iconCode: null,
        sortOrder: 1,
        path,
        permissionCode: null,
        visible: true,
        parentCode,
        children,
        ...extra,
    };
}

const navTree: MenuConfigTreeNode[] = [
    navNode("center.data", "数据中心", null, null, [
        navNode("group.d.g1", "数据分组", null, "center.data", [
            navNode("item.p1", "页面P1", "/p1", "group.d.g1"),
            navNode("item.p2", "页面P2", "/p2", "group.d.g1"),
        ]),
        navNode("item.direct", "直属页面", "/direct", "center.data"),
    ]),
    navNode("center.qa", "问答中心", null, null, [
        navNode("group.q.g1", "问答分组", null, "center.qa", [
            navNode("item.q1", "问答页", "/q1", "group.q.g1"),
        ]),
    ]),
    navNode("center.app", "应用中心", null, null, []),
    navNode("section.legacy", "旧根", null, null, [
        navNode("item.legacyPage", "旧页", "/legacy", "section.legacy"),
    ]),
];

describe("NAV-04 节点类型与旧根", () => {
    it("resolveMenuNodeKind 区分 center / group / page", () => {
        expect(resolveMenuNodeKind(navTree[0])).toBe("center");
        expect(resolveMenuNodeKind(navTree[0].children[0])).toBe("group");
        expect(resolveMenuNodeKind(navTree[0].children[0].children[0])).toBe("page");
    });

    it("isLegacyRootNode 标记非 center.* 顶层目录", () => {
        expect(isLegacyRootNode(navTree[0])).toBe(false);
        expect(isLegacyRootNode(navTree[3])).toBe(true);
        expect(isLegacyRootNode(navTree[0].children[0])).toBe(false);
    });

    it("countTopLevelCenters 只统计 center.* 顶层中心且上限为 7", () => {
        expect(countTopLevelCenters(navTree)).toBe(3);
        expect(MAX_TOP_LEVEL_CENTERS).toBe(7);
        const seven = Array.from({ length: 7 }, (_, i) =>
            navNode(`center.c${i}`, `C${i}`, null, null),
        );
        expect(countTopLevelCenters([...seven, navTree[3]])).toBe(7);
    });

    it("buildMenuTree 透传 kind / legacyRoot 字段", () => {
        const data = buildMenuTree(navTree) as unknown as Array<
            Record<string, unknown>
        >;
        expect(data[0]?.kind).toBe("center");
        expect(data[0]?.legacyRoot).toBe(false);
        expect(data[3]?.legacyRoot).toBe(true);
    });

    it("isValidMenuPath 校验 / 开头且无空白", () => {
        expect(isValidMenuPath("/a/b-c")).toBe(true);
        expect(isValidMenuPath("a/b")).toBe(false);
        expect(isValidMenuPath("/a b")).toBe(false);
        expect(isValidMenuPath("")).toBe(false);
    });
});

describe("NAV-04 previewMenuMove 拖动前目标层级与影响", () => {
    it("页面拖到中心：允许，目标层级=中心，移动后第 2 层", () => {
        const preview = previewMenuMove(navTree, "item.p1", "center.qa");
        expect(preview.allowed).toBe(true);
        expect(preview.reasonKey).toBe("");
        expect(preview.dragKind).toBe("page");
        expect(preview.dropKind).toBe("center");
        expect(preview.newDepth).toBe(2);
        expect(preview.subtreeSize).toBe(1);
        expect(preview.maxDepthAfterMove).toBe(2);
        expect(MAX_MENU_DEPTH).toBe(3);
    });

    it("分组拖到中心：允许，携带子树，最大层级 3", () => {
        const preview = previewMenuMove(navTree, "group.d.g1", "center.qa");
        expect(preview.allowed).toBe(true);
        expect(preview.dragKind).toBe("group");
        expect(preview.dropKind).toBe("center");
        expect(preview.newDepth).toBe(2);
        expect(preview.subtreeSize).toBe(3);
        expect(preview.maxDepthAfterMove).toBe(3);
    });

    it("页面拖到分组：允许，移动后第 3 层", () => {
        const preview = previewMenuMove(navTree, "item.direct", "group.d.g1");
        expect(preview.allowed).toBe(true);
        expect(preview.dropKind).toBe("group");
        expect(preview.newDepth).toBe(3);
        expect(preview.maxDepthAfterMove).toBe(3);
    });

    it("拒绝：页面拖到页面 / 分组拖到页面 / 分组拖到分组", () => {
        expect(previewMenuMove(navTree, "item.p1", "item.direct").reasonKey).toBe(
            "pageToPage",
        );
        expect(previewMenuMove(navTree, "group.d.g1", "item.direct").reasonKey).toBe(
            "pageParent",
        );
        expect(previewMenuMove(navTree, "group.d.g1", "group.q.g1").reasonKey).toBe(
            "tooDeep",
        );
    });

    it("拒绝：自身/后代成环、中心与旧根不可移动、同级/不存在", () => {
        expect(previewMenuMove(navTree, "group.d.g1", "item.p1").reasonKey).toBe(
            "cycle",
        );
        expect(previewMenuMove(navTree, "group.d.g1", "group.d.g1").reasonKey).toBe(
            "cycle",
        );
        expect(previewMenuMove(navTree, "center.data", "center.qa").reasonKey).toBe(
            "centerPinned",
        );
        expect(
            previewMenuMove(navTree, "section.legacy", "center.qa").reasonKey,
        ).toBe("legacyRootPinned");
        expect(
            previewMenuMove(navTree, "item.p1", "center.qa", true).reasonKey,
        ).toBe("sameLevel");
        expect(previewMenuMove(navTree, "missing", "center.qa").reasonKey).toBe(
            "notFound",
        );
    });

    it("拒绝：子树高度超限（畸形深层子树移动后 > 3 层）", () => {
        const malformed = [
            navNode("center.a", "A", null, null, [
                navNode("group.a1", "G1", null, "center.a", [
                    navNode("group.a2", "G2", null, "group.a1", [
                        navNode("item.deep", "深层页", "/deep", "group.a2"),
                    ]),
                ]),
            ]),
            navNode("center.b", "B", null, null),
        ];
        const preview = previewMenuMove(malformed, "group.a1", "center.b");
        expect(preview.allowed).toBe(false);
        expect(preview.reasonKey).toBe("tooDeep");
        expect(preview.maxDepthAfterMove).toBeGreaterThan(MAX_MENU_DEPTH);
    });
});

describe("NAV-04 applyMenuMove 不可变更新", () => {
    it("把页面从原分组移到目标中心，原树不被修改", () => {
        const beforeSnapshot = JSON.stringify(navTree);
        const moved = applyMenuMove(navTree, "item.p1", "center.qa");
        expect(JSON.stringify(navTree)).toBe(beforeSnapshot);

        const movedP1 = findMenuNode(moved, "item.p1");
        expect(movedP1?.parentCode).toBe("center.qa");
        expect(findMenuNode(moved, "group.d.g1")?.children.map((c) => c.code)).toEqual(
            ["item.p2"],
        );
        expect(findMenuNode(moved, "center.qa")?.children.map((c) => c.code)).toEqual([
            "group.q.g1",
            "item.p1",
        ]);
        // 原树仍是旧归属
        expect(findMenuNode(navTree, "group.d.g1")?.children.map((c) => c.code)).toEqual(
            ["item.p1", "item.p2"],
        );
    });

    it("移动分组携带其子树", () => {
        const moved = applyMenuMove(navTree, "group.d.g1", "center.qa");
        const group = findMenuNode(moved, "group.d.g1");
        expect(group?.parentCode).toBe("center.qa");
        expect(group?.children.map((c) => c.code)).toEqual(["item.p1", "item.p2"]);
        expect(findMenuNode(moved, "center.data")?.children.map((c) => c.code)).toEqual(
            ["item.direct"],
        );
    });
});

describe("NAV-04 中心预览过滤", () => {
    it("filterMenuTreeByRoot 按中心裁剪树", () => {
        expect(filterMenuTreeByRoot(navTree, null)).toBe(navTree);
        const filtered = filterMenuTreeByRoot(navTree, "center.qa");
        expect(filtered.map((n) => n.code)).toEqual(["center.qa"]);
        expect(filterMenuTreeByRoot(navTree, "missing")).toEqual([]);
    });

    it("collectMenuSubtreeCodes 收集根及全部后代", () => {
        const rows = [
            { code: "center.a", parentCode: null },
            { code: "group.a1", parentCode: "center.a" },
            { code: "item.a1", parentCode: "group.a1" },
            { code: "item.a2", parentCode: "center.a" },
            { code: "center.b", parentCode: null },
            { code: "item.b1", parentCode: "center.b" },
        ];
        expect([...collectMenuSubtreeCodes(rows, "center.a")].sort()).toEqual([
            "center.a",
            "group.a1",
            "item.a1",
            "item.a2",
        ]);
    });
});
