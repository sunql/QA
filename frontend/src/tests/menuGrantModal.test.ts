/** MenuGrantModal 纯函数单测（feat-rbac-identity Phase E）。
 *
 * 只测无 DOM 依赖的纯逻辑：菜单行 → antd 树 / 叶子集 / 标签表 / 勾选过滤。
 * 树结构契约与后端 leaf_codes 判定一致：path 为空 = 一级类，path 非空 = 可授权叶子。
 */
import { describe, expect, it } from "vitest";
import {
    buildMenuLabelMap,
    buildMenuTree,
    computeParentCheckStates,
    hiddenLeafCodes,
    hiddenMenuCodes,
    mergeGrantCodes,
    normalizeGrantCodes,
    pickLeafCodes,
    splitGrantSelection,
} from "../components/rbac/MenuGrantModal";
import type { MenuRow } from "../types/menuConfig";

function row(partial: Partial<MenuRow> & { code: string }): MenuRow {
    const code = partial.code;
    const isSection = partial.path == null;
    return {
        id: partial.id ?? 0,
        code,
        path: isSection ? null : (partial.path ?? null),
        parentId: partial.parentId ?? (isSection ? null : 1),
        parentCode: partial.parentCode ?? null,
        labelKey: partial.labelKey ?? code + ".label",
        iconCode: partial.iconCode ?? null,
        sortOrder: partial.sortOrder ?? 0,
        permissionCode: partial.permissionCode ?? null,
        visible: partial.visible ?? true,
        hasChildren: partial.hasChildren ?? false,
    };
}

const SECTIONS: MenuRow[] = [
    row({ code: "section.a", labelKey: "menu.section.a", sortOrder: 200 }),
    row({ code: "section.b", labelKey: "menu.section.b", sortOrder: 100 }),
];
const LEAVES: MenuRow[] = [
    row({
        code: "item.a1",
        path: "/a1",
        parentCode: "section.a",
        sortOrder: 20,
    }),
    row({
        code: "item.a0",
        path: "/a0",
        parentCode: "section.a",
        sortOrder: 10,
    }),
    row({ code: "item.orphan", path: "/orphan", parentCode: "gone" }),
];

describe("buildMenuTree", () => {
    it("groups leaf rows under their section and sorts by sortOrder", () => {
        const { treeData } = buildMenuTree(
            [...LEAVES, ...SECTIONS],
            (key) => key,
        );
        // 一级类按 sortOrder 升序 → section.b 在前
        expect(treeData[0].key).toBe("section.b");
        expect(treeData[1].key).toBe("section.a");
        // 每个一级类下的叶子按 sortOrder
        const sectionA = treeData.find((n) => n.key === "section.a");
        expect(sectionA?.children?.map((c) => c.key)).toEqual(["item.a0", "item.a1"]);
        expect(treeData).toHaveLength(3);
    });

    it("keeps only leaf codes in leafSet and appends orphan leaves at root", () => {
        const { treeData, leafSet } = buildMenuTree(
            [...SECTIONS, ...LEAVES],
            (key) => key,
        );
        expect(leafSet.has("item.a1")).toBe(true);
        expect(leafSet.has("section.a")).toBe(false);
        const orphan = treeData.find((n) => n.key === "item.orphan");
        expect(orphan).toBeDefined();
    });
});

describe("pickLeafCodes", () => {
    const leafSet = new Set(["item.a1", "item.a0"]);

    it("drops section codes and only keeps leaf codes", () => {
        const picked = pickLeafCodes(
            ["section.a", "item.a1", "section.b", "item.a0"],
            leafSet,
        );
        expect(picked).toEqual(["item.a1", "item.a0"]);
    });
});

describe("buildMenuLabelMap", () => {
    it("maps every code to resolved label", () => {
        const map = buildMenuLabelMap([...SECTIONS, ...LEAVES], (key) => `L:${key}`);
        expect(map.get("section.a")).toBe("L:menu.section.a");
        expect(map.get("item.a1")).toBe("L:item.a1.label");
    });
});


// ---------------------------------------------------------------------------
// NAV-04：三层授权树、隐藏项保留、别名去重、父节点全选/半选
// ---------------------------------------------------------------------------

const NAV_ROWS: MenuRow[] = [
    row({ code: "center.c1", labelKey: "中心一", sortOrder: 1 }),
    row({ code: "group.g1", labelKey: "分组一", parentCode: "center.c1", sortOrder: 10 }),
    row({ code: "item.p1", labelKey: "页面一", path: "/p1", parentCode: "group.g1", sortOrder: 10 }),
    row({ code: "item.p2", labelKey: "页面二", path: "/p2", parentCode: "group.g1", sortOrder: 20 }),
    row({ code: "center.c2", labelKey: "中心二", sortOrder: 2 }),
    row({ code: "group.g2", labelKey: "隐藏分组", parentCode: "center.c2", sortOrder: 10, visible: false }),
    row({ code: "item.hiddenChild", labelKey: "隐藏子树页面", path: "/h-child", parentCode: "group.g2", sortOrder: 10 }),
    row({ code: "item.hiddenSelf", labelKey: "自身隐藏", path: "/h-self", parentCode: "center.c2", sortOrder: 20, visible: false }),
];

describe("NAV-04 buildMenuTree 三层递归", () => {
    it("中心 → 分组 → 页面 递归组装并只把页面计入 leafSet", () => {
        const { treeData, leafSet } = buildMenuTree(NAV_ROWS, (k) => k);
        expect(treeData.map((n) => n.key)).toEqual(["center.c1", "center.c2"]);
        const center1 = treeData.find((n) => n.key === "center.c1");
        expect(center1?.children?.map((c) => c.key)).toEqual(["group.g1"]);
        const group1 = center1?.children?.[0];
        expect(group1?.children?.map((c) => c.key)).toEqual(["item.p1", "item.p2"]);
        expect(leafSet.has("item.p1")).toBe(true);
        expect(leafSet.has("group.g1")).toBe(false);
        expect(leafSet.has("center.c1")).toBe(false);
    });
});

describe("NAV-04 隐藏规则（祖先 hidden ⇒ 后代不可见）", () => {
    it("hiddenMenuCodes 包含隐藏节点与隐藏祖先的后代", () => {
        const hidden = hiddenMenuCodes(NAV_ROWS);
        expect(hidden.has("group.g2")).toBe(true);
        expect(hidden.has("item.hiddenChild")).toBe(true);
        expect(hidden.has("item.hiddenSelf")).toBe(true);
        expect(hidden.has("item.p1")).toBe(false);
    });

    it("hiddenLeafCodes 只列叶子层，并排除整棵隐藏子树", () => {
        const hiddenLeaves = hiddenLeafCodes(NAV_ROWS);
        expect(hiddenLeaves.has("group.g2")).toBe(false);
        expect(hiddenLeaves.has("item.hiddenChild")).toBe(true);
        expect(hiddenLeaves.has("item.hiddenSelf")).toBe(true);
        expect(hiddenLeaves.has("item.p1")).toBe(false);
    });
});

describe("NAV-04 仅保存叶码 + 保留未编辑的隐藏授权 + 别名去重", () => {
    it("splitGrantSelection 分离可见勾选与隐藏保留，去重并丢弃目录码", () => {
        const split = splitGrantSelection(NAV_ROWS, [
            "group.g1",
            "item.p1",
            "item.hiddenChild",
            "item.hiddenChild",
            "item.hiddenSelf",
            "item.p1",
        ]);
        expect(split.checkedVisible).toEqual(["item.p1"]);
        expect(split.hiddenPreserved).toEqual(["item.hiddenChild", "item.hiddenSelf"]);
        expect(split.visibleLeafSet.has("group.g1")).toBe(false);
        expect(split.visibleLeafSet.has("item.hiddenChild")).toBe(false);
        expect(split.visibleLeafSet.has("item.p1")).toBe(true);
    });

    it("mergeGrantCodes 合并后去重且不新增隐藏授权", () => {
        expect(
            mergeGrantCodes(
                ["item.p1", "item.p2", "item.p1"],
                ["item.hiddenChild", "item.p2"],
            ),
        ).toEqual(["item.p1", "item.p2", "item.hiddenChild"]);
        expect(mergeGrantCodes([], [])).toEqual([]);
    });

    it("normalizeGrantCodes 别名映射回主 code、去重并忽略空值", () => {
        expect(
            normalizeGrantCodes(["item.p1", "", "item.p1", "item.p1#alias", "item.p1#alias"]),
        ).toEqual(["item.p1"]);
    });

    it("pickLeafCodes 去重且不包含隐藏叶子", () => {
        const hidden = hiddenLeafCodes(NAV_ROWS);
        const { leafSet } = buildMenuTree(
            NAV_ROWS.filter((r) => !hidden.has(r.code)),
            (k) => k,
        );
        const picked = pickLeafCodes(
            ["group.g1", "item.p1", "item.p1", "item.hiddenChild", "item.p2"],
            leafSet,
        );
        expect(picked).toEqual(["item.p1", "item.p2"]);
    });
});

describe("NAV-04 computeParentCheckStates 递归全选/半选", () => {
    const visibleRows = NAV_ROWS.filter(
        (r) => !hiddenMenuCodes(NAV_ROWS).has(r.code),
    );

    it("勾选部分子叶 → 分组与中心均为半选", () => {
        const states = computeParentCheckStates(visibleRows, ["item.p1"]);
        const group = states.find((s) => s.code === "group.g1");
        const center = states.find((s) => s.code === "center.c1");
        expect(group).toEqual({
            code: "group.g1",
            state: "indeterminate",
            leafTotal: 2,
            leafChecked: 1,
        });
        expect(center?.state).toBe("indeterminate");
        expect(center?.leafTotal).toBe(2);
        expect(center?.leafChecked).toBe(1);
    });

    it("全部子叶勾选 → 分组与中心均全选", () => {
        const states = computeParentCheckStates(visibleRows, [
            "item.p1",
            "item.p2",
        ]);
        expect(states.find((s) => s.code === "group.g1")?.state).toBe("checked");
        expect(states.find((s) => s.code === "center.c1")).toEqual({
            code: "center.c1",
            state: "checked",
            leafTotal: 2,
            leafChecked: 2,
        });
    });

    it("未勾选 → unchecked", () => {
        const states = computeParentCheckStates(visibleRows, []);
        expect(states.every((s) => s.state === "unchecked")).toBe(true);
    });
});
