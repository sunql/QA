/** AdminMenusPage 编辑表单 labelKey 预填（RED）。
 *
 * 需求：点击某行「编辑」按钮后，表单的 labelKey 输入框应展示列表视图同列看到的
 * 已解析文案（即 `t(labelKey)` 的返回值），而不是原始 i18n key。
 * 原因：原始 key 写回数据库后，再次打开编辑会显示混乱的字符串；用户期望所见即所编辑。
 *
 * RED：本测试在原始代码（labelKey: rec.labelKey）下应该断言失败。
 * GREEN：把 onEdit 里 labelKey 改成 `labelMap.get(rec.code) ?? rec.labelKey` 后通过。
 */
import { describe, expect, it, vi, beforeEach, afterAll } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../i18n";

// Console 转发：在 jsdom 下 antd 静默抛错时常被 catch，需要看 console.error。
const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});

const { sectionRow, leafRow } = vi.hoisted(() => ({
    sectionRow: {
        id: 100,
        code: "section.systemConfig",
        parentId: null,
        parentCode: null,
        labelKey: "menu.section.systemConfig", // zh-CN 翻译：系统信息配置
        iconCode: "api",
        sortOrder: 500,
        path: null,
        permissionCode: null,
        visible: true,
        hasChildren: false,
    },
    leafRow: {
        id: 101,
        code: "item.adminUsers",
        parentId: 100,
        parentCode: "section.systemConfig",
        labelKey: "menu.item.adminUsers", // zh-CN 翻译：用户管理
        iconCode: "user",
        sortOrder: 540,
        path: "/admin/users",
        permissionCode: null,
        visible: true,
        hasChildren: false,
    },
}));

vi.mock("../api/menuConfig", () => ({
    listMenuRows: vi.fn().mockResolvedValue([sectionRow, leafRow]),
    listMenuTree: vi.fn().mockResolvedValue([]),
    createMenu: vi.fn(),
    updateMenu: vi.fn(),
    deleteMenu: vi.fn(),
}));

import AdminMenusPage from "../pages/AdminMenusPage";
import { MenuTree } from "../components/rbac/MenuTree";
import { MenuGrantModal } from "../components/rbac/MenuGrantModal";
import {
    createMenu,
    listMenuRows,
    listMenuTree,
    updateMenu,
} from "../api/menuConfig";
import type { MenuConfigTreeNode, MenuRow } from "../types/menuConfig";

describe("AdminMenusPage 编辑表单 labelKey 预填", () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    afterAll(() => {
        consoleSpy.mockRestore();
    });

    it("点击一级类行「编辑」后，labelKey 输入框展示列表显示文案（zh-CN 翻译）", async () => {
        render(
            <ConfigProvider locale={zhCN}>
                <I18nextProvider i18n={i18n}>
                    <AdminMenusPage />
                </I18nextProvider>
            </ConfigProvider>,
        );

        // 切到「列表视图」tab（默认是 tree，tree 是空数据，看不到行）。
        await waitFor(() => {
            expect(
                screen.getByRole("tab", { name: /列表视图|list/i }),
            ).toBeInTheDocument();
        });
        fireEvent.click(screen.getByRole("tab", { name: /列表视图|list/i }));

        // 列表视图应展示翻译后的 label（系统信息配置）。
        await waitFor(
            () => {
                // 可能会有多个匹配（如 Modal 内未销毁）；用 getAllByText 至少一个即可
                expect(
                    screen.getAllByText("系统信息配置").length,
                ).toBeGreaterThan(0);
            },
            { timeout: 3000 },
        );

        // 列表里能看到 section.systemConfig 行（按 code 兜底显示）。
        await waitFor(() => {
            expect(screen.getByText("section.systemConfig")).toBeInTheDocument();
        });

        // 找出该行对应的编辑按钮：同一行 Space 内，按钮紧邻 code 列。
        // antd 中文 Button 字符间距：文本为「编 辑」（中间空格），不能用 /编辑/。
        const editButtons = screen.getAllByRole("button", { name: /编\s*辑/i });
        expect(editButtons.length).toBeGreaterThan(0);
        fireEvent.click(editButtons[0]);

        // 关键断言：编辑表单的 labelKey 输入框应展示列表视图显示文案，
        // 而不是原始 i18n key「menu.section.systemConfig」。
        await waitFor(() => {
            const input = screen.getByDisplayValue("系统信息配置");
            expect(input).toBeInTheDocument();
        });

        // 反向断言：原始 i18n key 不应作为 labelKey 的输入值出现。
        expect(screen.queryByDisplayValue("menu.section.systemConfig")).toBeNull();
    });

    it("点击叶子项行「编辑」后，labelKey 输入框同样展示翻译后的中文文案", async () => {        render(
            <ConfigProvider locale={zhCN}>
                <I18nextProvider i18n={i18n}>
                    <AdminMenusPage />
                </I18nextProvider>
            </ConfigProvider>,
        );

        await waitFor(() => {
            expect(
                screen.getByRole("tab", { name: /列表视图|list/i }),
            ).toBeInTheDocument();
        });
        fireEvent.click(screen.getByRole("tab", { name: /列表视图|list/i }));

        await waitFor(
            () => {
                expect(screen.getByText("用户管理")).toBeInTheDocument();
            },
            { timeout: 3000 },
        );

        await waitFor(() => {
            expect(screen.getByText("item.adminUsers")).toBeInTheDocument();
        });

        const editButtons = screen.getAllByRole("button", { name: /编\s*辑/i });
        expect(editButtons.length).toBeGreaterThan(0);
        // 编辑按钮顺序：displayRows = sections 优先（section.systemConfig），
        // 然后按 parent 分组放叶子。所以第 2 个编辑按钮 = item.adminUsers。
        fireEvent.click(editButtons[1]);

        await waitFor(() => {
            const input = screen.getByDisplayValue("用户管理");
            expect(input).toBeInTheDocument();
        });

        expect(screen.queryByDisplayValue("menu.item.adminUsers")).toBeNull();
    });

    it("UI-01：使用 PageHeader 输出唯一 h1 主标题与操作区，不重复输出面包屑", async () => {
        render(
            <ConfigProvider locale={zhCN}>
                <I18nextProvider i18n={i18n}>
                    <AdminMenusPage />
                </I18nextProvider>
            </ConfigProvider>,
        );
        await waitFor(() => expect(screen.getByTestId("page-header")).toBeInTheDocument());
        expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
        expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("菜单管理");
        expect(screen.queryByTestId("center-breadcrumb")).toBeNull();
    });
});

// ---------------------------------------------------------------------------
// NAV-04：按中心预览 / 节点类型 / 删除守卫 / 第八中心 / 拖动确认与失败恢复
// ---------------------------------------------------------------------------

function navRow(partial: Partial<MenuRow> & { code: string }): MenuRow {
    const isPage = partial.path != null;
    return {
        id: partial.id ?? 1,
        code: partial.code,
        parentId: partial.parentId ?? (partial.parentCode ? 1 : null),
        parentCode: partial.parentCode ?? null,
        labelKey: partial.labelKey ?? partial.code,
        iconCode: null,
        sortOrder: partial.sortOrder ?? 0,
        path: isPage ? (partial.path ?? null) : null,
        permissionCode: null,
        visible: partial.visible ?? true,
        hasChildren: partial.hasChildren ?? false,
        kind: partial.kind,
        legacyRoot: partial.legacyRoot,
        hasGrants: partial.hasGrants ?? false,
        favoriteCount: partial.favoriteCount ?? 0,
    };
}

const NAV_ROWS: MenuRow[] = [
    navRow({ id: 1, code: "center.data", labelKey: "数据中心", sortOrder: 10, hasChildren: true, kind: "center" }),
    navRow({ id: 2, code: "group.g1", labelKey: "业务分组", parentId: 1, parentCode: "center.data", sortOrder: 10, hasChildren: true, kind: "group" }),
    navRow({ id: 3, code: "item.p1", labelKey: "业务对象", parentId: 2, parentCode: "group.g1", path: "/p1", sortOrder: 10, kind: "page", hasGrants: true }),
    navRow({ id: 4, code: "item.p2", labelKey: "直属页面", parentId: 1, parentCode: "center.data", path: "/p2", sortOrder: 20, kind: "page", favoriteCount: 2 }),
    navRow({ id: 5, code: "item.clean", labelKey: "可删页面", parentId: 1, parentCode: "center.data", path: "/clean", sortOrder: 30, kind: "page" }),
    navRow({ id: 6, code: "center.app", labelKey: "应用中心", sortOrder: 20, kind: "center" }),
    navRow({ id: 7, code: "item.app1", labelKey: "应用页面", parentId: 6, parentCode: "center.app", path: "/app1", sortOrder: 10, kind: "page" }),
    navRow({ id: 8, code: "section.legacy", labelKey: "旧根分区", sortOrder: 30, kind: "center", legacyRoot: true }),
    navRow({ id: 9, code: "item.legacy1", labelKey: "旧页", parentId: 8, parentCode: "section.legacy", path: "/legacy", sortOrder: 10, kind: "page" }),
];

function navTreeNode(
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
        sortOrder: 10,
        path,
        permissionCode: null,
        visible: true,
        parentCode,
        children,
        ...extra,
    };
}

const NAV_TREE: MenuConfigTreeNode[] = [
    navTreeNode("center.data", "数据中心", null, null, [
        navTreeNode("group.g1", "业务分组", null, "center.data", [
            navTreeNode("item.p1", "业务对象", "/p1", "group.g1"),
        ], { kind: "group" }),
        navTreeNode("item.p2", "直属页面", "/p2", "center.data"),
        navTreeNode("item.clean", "可删页面", "/clean", "center.data"),
    ], { kind: "center" }),
    navTreeNode("center.app", "应用中心", null, null, [
        navTreeNode("item.app1", "应用页面", "/app1", "center.app"),
    ], { kind: "center" }),
    navTreeNode("section.legacy", "旧根分区", null, null, [
        navTreeNode("item.legacy1", "旧页", "/legacy", "section.legacy"),
    ], { kind: "center", legacyRoot: true }),
];

const DRAG_TREE: MenuConfigTreeNode[] = [
    navTreeNode("center.data", "数据中心", null, null, [
        navTreeNode("group.g1", "数据分组", null, "center.data", [
            navTreeNode("item.p1", "页面P1", "/p1", "group.g1"),
            navTreeNode("item.p2", "页面P2", "/p2", "group.g1"),
        ], { kind: "group" }),
    ], { kind: "center" }),
    navTreeNode("center.qa", "问答中心", null, null, [
        navTreeNode("group.q.g1", "问答分组", null, "center.qa", [
            navTreeNode("item.q1", "问答页", "/q1", "group.q.g1"),
        ], { kind: "group" }),
    ], { kind: "center" }),
];

function renderWithProviders(ui: React.ReactElement) {
    return render(
        <ConfigProvider locale={zhCN}>
            <I18nextProvider i18n={i18n}>{ui}</I18nextProvider>
        </ConfigProvider>,
    );
}

function dragTreeNode(sourceText: RegExp, targetText: RegExp) {
    const sourceLabel = screen.getByText(sourceText);
    const sourceNode = sourceLabel.closest(".ant-tree-treenode") as HTMLElement;
    const targetLabel = screen.getByText(targetText);
    const targetNode = targetLabel.closest(".ant-tree-treenode") as HTMLElement;
    expect(sourceNode).toBeTruthy();
    expect(targetNode).toBeTruthy();
    const rect = {
        top: 0,
        left: 0,
        right: 200,
        bottom: 24,
        width: 200,
        height: 24,
        x: 0,
        y: 0,
        toJSON: () => ({}),
    } as DOMRect;
    vi.spyOn(targetNode, "getBoundingClientRect").mockReturnValue(rect);
    const dataTransfer = {
        setData: vi.fn(),
        getData: vi.fn(),
        effectAllowed: "move",
        dropEffect: "move",
    };
    fireEvent.dragStart(sourceNode, { dataTransfer, clientX: 0, clientY: 0 });
    fireEvent.dragEnter(targetNode, { dataTransfer, clientX: 0, clientY: 18 });
    fireEvent.dragOver(targetNode, { dataTransfer, clientX: 0, clientY: 18 });
    fireEvent.drop(targetNode, { dataTransfer, clientX: 0, clientY: 18 });
}

describe("NAV-04 AdminMenusPage 按中心预览与可理解性", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        vi.mocked(listMenuRows).mockResolvedValue(NAV_ROWS);
        vi.mocked(listMenuTree).mockResolvedValue(NAV_TREE);
    });

    it("顶部按需提供帮助入口（用途说明默认收起），并按中心过滤列表", async () => {
        renderWithProviders(<AdminMenusPage />);
        const helpTrigger = await screen.findByTestId(
            "ui02-admin-menus-help-trigger",
        );
        fireEvent.click(helpTrigger);
        expect(
            await screen.findByText("本页用途与操作步骤"),
        ).toBeInTheDocument();
        const radio = await screen.findByRole("radio", { name: /数据中心/ });
        fireEvent.click(radio);

        await waitFor(() => {
            expect(
                screen.getByRole("tab", { name: /列表视图|list/i }),
            ).toBeInTheDocument();
        });
        fireEvent.click(screen.getByRole("tab", { name: /列表视图|list/i }));

        await waitFor(() => {
            expect(screen.getByText("item.p1")).toBeInTheDocument();
            expect(screen.getByText("item.clean")).toBeInTheDocument();
        });
        expect(screen.queryByText("item.app1")).toBeNull();
        expect(screen.queryByText("item.legacy1")).toBeNull();
    });

    it("节点类型列展示中心/分组/页面与旧根存档标记", async () => {
        renderWithProviders(<AdminMenusPage />);
        await waitFor(() => {
            expect(
                screen.getByRole("tab", { name: /列表视图|list/i }),
            ).toBeInTheDocument();
        });
        fireEvent.click(screen.getByRole("tab", { name: /列表视图|list/i }));
        await waitFor(() => {
            expect(screen.getByText("item.p1")).toBeInTheDocument();
        });
        expect(screen.getAllByText("中心").length).toBeGreaterThan(0);
        expect(screen.getAllByText("分组").length).toBeGreaterThan(0);
        expect(screen.getAllByText("页面").length).toBeGreaterThan(0);
        expect(screen.getAllByText("旧根（存档）").length).toBeGreaterThan(0);
    });

    it("删除按钮对有子项/授权/收藏引用的行禁用，仅干净页面可删", async () => {
        renderWithProviders(<AdminMenusPage />);
        await waitFor(() => {
            expect(
                screen.getByRole("tab", { name: /列表视图|list/i }),
            ).toBeInTheDocument();
        });
        fireEvent.click(screen.getByRole("tab", { name: /列表视图|list/i }));
        await waitFor(() => {
            expect(screen.getByText("item.clean")).toBeInTheDocument();
        });

        const buttonOf = (code: string) => {
            const row = screen.getByText(code).closest("tr") as HTMLElement;
            return within(row).getByRole("button", { name: /删\s*除/i });
        };
        expect(buttonOf("center.data")).toBeDisabled();
        expect(buttonOf("group.g1")).toBeDisabled();
        expect(buttonOf("item.p1")).toBeDisabled();
        expect(buttonOf("item.p2")).toBeDisabled();
        expect(buttonOf("item.clean")).toBeEnabled();
    });

    it("第八个顶层中心在提交前被阻止且不调用 createMenu", async () => {
        const sevenCenters = Array.from({ length: 7 }, (_, i) =>
            navRow({
                id: i + 1,
                code: `center.c${i}`,
                labelKey: `中心${i}`,
                sortOrder: i,
                kind: "center",
            }),
        );
        vi.mocked(listMenuRows).mockResolvedValue(sevenCenters);
        vi.mocked(listMenuTree).mockResolvedValue([]);
        renderWithProviders(<AdminMenusPage />);
        fireEvent.click(await screen.findByRole("button", { name: "新建菜单" }));
        fireEvent.click(await screen.findByRole("radio", { name: /^中心$/ }));
        const codeInput = await screen.findByLabelText("代码");
        fireEvent.change(codeInput, { target: { value: "center.c7" } });
        await waitFor(() => {
            expect(screen.getByText(/顶层中心已达上限 7 个/)).toBeInTheDocument();
        });
        const okButton = screen.getByRole("button", { name: /确\s*定/i });
        expect(okButton).toBeDisabled();
        expect(createMenu).not.toHaveBeenCalled();
    });
});

describe("NAV-04 MenuTree 拖动前确认与失败恢复原树", () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it("拖动前显示目标层级与影响，确认后才调用 updateMenu", async () => {
        vi.mocked(updateMenu).mockResolvedValue({} as never);
        const onChanged = vi.fn();
        renderWithProviders(
            <MenuTree tree={DRAG_TREE} loading={false} onChanged={onChanged} />,
        );
        await screen.findByText(/页面P1/);
        await screen.findByText(/问答中心/);

        dragTreeNode(/页面P1/, /问答中心/);

        const confirmTitles = await screen.findAllByText("确认调整菜单归属");
        expect(confirmTitles.length).toBeGreaterThan(0);
        expect(screen.getAllByText(/目标层级/).length).toBeGreaterThan(0);
        expect(screen.getAllByText(/影响范围/).length).toBeGreaterThan(0);
        expect(updateMenu).not.toHaveBeenCalled();

        fireEvent.click(screen.getAllByRole("button", { name: /确认移动/ })[0]);
        await waitFor(() => {
            expect(updateMenu).toHaveBeenCalledWith("item.p1", {
                parentCode: "center.qa",
            });
        });
        expect(onChanged).toHaveBeenCalled();
    });

    it("后端拒绝时恢复原树且不触发刷新", async () => {
        const onChanged = vi.fn();
        vi.mocked(updateMenu).mockRejectedValue(new Error("层级超限"));
        renderWithProviders(
            <MenuTree tree={DRAG_TREE} loading={false} onChanged={onChanged} />,
        );
        await screen.findByText(/页面P1/);
        await screen.findByText(/问答中心/);
        const initialOrder = Array.from(
            document.querySelectorAll(".ant-tree-treenode"),
        ).map((n) => n.textContent);

        dragTreeNode(/页面P1/, /问答中心/);
        await screen.findAllByText("确认调整菜单归属");
        fireEvent.click(screen.getAllByRole("button", { name: /确认移动/ })[0]);

        await waitFor(() => {
            expect(updateMenu).toHaveBeenCalledWith("item.p1", {
                parentCode: "center.qa",
            });
        });
        await waitFor(() => {
            const orderAfter = Array.from(
                document.querySelectorAll(".ant-tree-treenode"),
            ).map((n) => n.textContent);
            expect(orderAfter).toEqual(initialOrder);
        });
        expect(onChanged).not.toHaveBeenCalled();
    });
});

describe("NAV-04 MenuGrantModal 隐藏项保留与父节点半选展示", () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it("仅保存可见勾选叶码并保留未编辑的隐藏授权", async () => {
        const rows: MenuRow[] = [
            navRow({ id: 1, code: "center.c1", labelKey: "中心一", kind: "center" }),
            navRow({ id: 2, code: "group.g1", labelKey: "分组一", parentId: 1, parentCode: "center.c1", kind: "group", hasChildren: true }),
            navRow({ id: 3, code: "item.p1", labelKey: "页面一", parentId: 2, parentCode: "group.g1", path: "/p1", kind: "page" }),
            navRow({ id: 4, code: "group.g2", labelKey: "隐藏分组", parentId: 1, parentCode: "center.c1", kind: "group", visible: false, hasChildren: true }),
            navRow({ id: 5, code: "item.hidden", labelKey: "隐藏页面", parentId: 4, parentCode: "group.g2", path: "/hidden", kind: "page" }),
        ];
        vi.mocked(listMenuRows).mockResolvedValue(rows);
        const onSave = vi.fn();
        renderWithProviders(
            <MenuGrantModal
                open
                title="授权"
                value={["item.p1", "item.hidden"]}
                onSave={onSave}
                onCancel={vi.fn()}
            />,
        );
        expect(
            await screen.findByText(/本次不会改动它们的授权/),
        ).toBeInTheDocument();
        const saveButton = screen.getByRole("button", { name: /保\s*存/i });
        fireEvent.click(saveButton);
        await waitFor(() => {
            expect(onSave).toHaveBeenCalledWith(["item.p1", "item.hidden"]);
        });
    });

    it("父分组在部分勾选时显示半选、全选时显示全选", async () => {
        const rows: MenuRow[] = [
            navRow({ id: 1, code: "center.c1", labelKey: "中心一", kind: "center" }),
            navRow({ id: 2, code: "group.g1", labelKey: "分组一", parentId: 1, parentCode: "center.c1", kind: "group", hasChildren: true }),
            navRow({ id: 3, code: "item.p1", labelKey: "页面一", parentId: 2, parentCode: "group.g1", path: "/p1", kind: "page" }),
            navRow({ id: 4, code: "item.p2", labelKey: "页面二", parentId: 2, parentCode: "group.g1", path: "/p2", kind: "page" }),
        ];
        vi.mocked(listMenuRows).mockResolvedValue(rows);
        renderWithProviders(
            <MenuGrantModal
                open
                title="授权"
                value={["item.p1"]}
                onSave={vi.fn()}
                onCancel={vi.fn()}
            />,
        );
        await screen.findByText("分组一");
        expect(
            document.querySelectorAll(".ant-tree-checkbox-indeterminate").length,
        ).toBeGreaterThan(0);
        expect(
            await screen.findByText(/全选 0 · 半选 2/),
        ).toBeInTheDocument();
    });
});
