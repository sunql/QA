/**
 * Q4-B09 七中心菜单管理 UI 真实 E2E（NAV-04 / NAV-R06 补证据）。
 *
 * 目标后端：隔离栈（vite dev 5179 → uvicorn 8019 → 5434/qa_metadata_test_q4b09）。
 * 本 spec **不调用 mockApi**，所有 /api/v1 请求穿透到真实后端。
 *
 * 覆盖：
 *  1. 菜单管理页默认树形视图；树渲染 7 个中心（nav.center.*）+ 分组 + 页面。
 *  2. 列表视图渲染管理列（代码 / 排序 / 可见 / 所属一级类）。
 *  3. **UI 新建分组**（节点类型=分组，父级=中心）→ 树出现 → 刷新回读仍在。
 *  4. **UI 新建页面**（节点类型=页面，父级=分组，path 合法）→ 刷新回读仍在。
 *  5. **UI 跨级移动**（编辑弹窗改父级）→ 服务端读回一致 → 刷新回读一致。
 *  6. **非法输入被拒**：path 不以 / 开头 → 前端同口径校验拦截 → 树归属不变（读回）。
 *  7. **授权再撤权**：角色授权弹窗勾选叶子 → 服务端读回含该码；再取消 → 读回不含。
 *
 * 运行：
 *   cd frontend && Q4B09_BASE_URL=http://localhost:5179 \
 *     npx playwright test -c playwright.q4b09.config.ts \
 *       <archive>/tools/menu_admin_ui_q4b09.spec.ts
 */
import { expect, test, type Page } from "@playwright/test";

const BASE = process.env.Q4B09_BASE_URL ?? "http://localhost:5179";
const ADMIN_HEADERS = { "X-User-Id": "admin" };

const PROBE_GROUP = "group.q4b09ui";
const PROBE_GROUP_LABEL = "Q4-B09 UI 探针分组";
const PROBE_PAGE = "item.q4b09ui";
const PROBE_PAGE_LABEL = "Q4-B09 UI 探针页面";
const PROBE_PATH = "/q4b09-ui-probe";

/** 走真实后端的读接口（不经 mock）。 */
async function apiGet(page: Page, path: string): Promise<any> {
    const r = await page.request.get(`${BASE}/api/v1${path}`, { headers: ADMIN_HEADERS });
    expect(r.status()).toBe(200);
    return await r.json();
}

async function apiPut(page: Page, path: string, body: Record<string, unknown>): Promise<number> {
    const r = await page.request.put(`${BASE}/api/v1${path}`, {
        headers: { ...ADMIN_HEADERS, "Content-Type": "application/json" },
        data: body,
    });
    return r.status();
}

/** 菜单管理页（树形视图默认）。 */
async function openMenus(page: Page): Promise<void> {
    await page.goto("/admin/menus");
    await expect(page.locator(".ant-tabs-tab", { hasText: "树形视图" }).first()).toBeVisible();
}

async function switchToList(page: Page): Promise<void> {
    await page.locator(".ant-tabs-tab", { hasText: "列表视图" }).first().click();
    await expect(page.locator(".ant-table")).toBeVisible();
}

async function switchToTree(page: Page): Promise<void> {
    await page.locator(".ant-tabs-tab", { hasText: "树形视图" }).first().click();
    await expect(page.locator(".ant-tree")).toBeVisible();
}

/** 列表视图中某 code 所在行的「文案」单元格文本（= 父级下拉里显示的 label）。 */
async function rowLabel(page: Page, code: string): Promise<string> {
    const row = page.locator(".ant-table tbody tr", { hasText: code }).first();
    await expect(row).toBeVisible();
    return (await row.locator("td").nth(1).innerText()).trim();
}

/** 打开「新建菜单」弹窗并按节点类型填写。 */
async function openCreateModal(page: Page, nodeType: "分组" | "页面") {
    await page.getByRole("button", { name: "新建菜单" }).first().click();
    const modal = page.locator(".ant-modal-content").last();
    await expect(modal).toBeVisible();
    await modal.locator(".ant-radio-wrapper", { hasText: nodeType }).first().click();
    return modal;
}

async function pickParent(page: Page, modal: any, label: string): Promise<void> {
    await modal.getByLabel(/所属中心/).first().click();
    const option = page.locator(".ant-select-item-option", { hasText: label }).first();
    await expect(option).toBeVisible();
    await option.click();
}

test.describe("Q4-B09 七中心菜单管理 UI（真实后端）", () => {
    test("T1 默认进入树形视图且渲染 7 个中心 + 分组 + 页面", async ({ page }) => {
        await openMenus(page);

        const tree = page.locator(".ant-tree");
        await expect(tree).toBeVisible();
        // 中心节点：labelKey 形如 nav.center.xxx（树标题 = labelKey + 「（section）」）
        for (const center of ["center.qa", "center.app", "center.knowledge",
            "center.data", "center.ops", "center.security", "center.system"]) {
            await expect(tree.getByText(new RegExp(center.replace(".", "\\.")))).toBeVisible();
        }
        // 分组与页面同在树内
        await expect(tree.getByText(/group\.qa\.entry/)).toBeVisible();
        await expect(tree.getByText(/menu\.item\.chat/)).toBeVisible();

        // 切列表视图能看到叶子（证明 /tree 确实带叶子）
        await switchToList(page);
        await expect(page.locator(".ant-table tbody tr", { hasText: "item.chat" }).first()).toBeVisible();
    });

    test("T2 列表视图渲染管理列并显示父级归属", async ({ page }) => {
        await openMenus(page);
        await switchToList(page);
        const table = page.locator(".ant-table");
        for (const header of ["代码", "排序", "可见", "所属一级类"]) {
            await expect(table.getByText(new RegExp(`^${header}$`))).toBeVisible();
        }
        // item.chat 的父级归属非空（存量树：挂在分组下）
        const row = page.locator(".ant-table tbody tr", { hasText: "item.chat" }).first();
        await expect(row).toBeVisible();
        const parentCell = (await row.locator("td").nth(4).innerText()).trim();
        expect(parentCell.length).toBeGreaterThan(0);
    });

    test("T3 UI 新建分组 → 树出现 → 刷新回读仍在", async ({ page }) => {
        await openMenus(page);
        await switchToList(page);
        const centerLabel = await rowLabel(page, "center.ops");

        const modal = await openCreateModal(page, "分组");
        await modal.getByLabel(/^代码$/).fill(PROBE_GROUP);
        await modal.getByLabel(/显示文案/).fill(PROBE_GROUP_LABEL);
        await pickParent(page, modal, centerLabel);
        await modal.locator(".ant-modal-footer .ant-btn-primary").click();
        await expect(page.locator(".ant-message-success")).toBeVisible();

        // 树里出现新分组
        await switchToTree(page);
        await expect(page.locator(".ant-tree").getByText(PROBE_GROUP_LABEL)).toBeVisible();

        // 刷新回读（重新拉取整棵树）
        await page.reload();
        await expect(page.locator(".ant-tree").getByText(PROBE_GROUP_LABEL)).toBeVisible();

        // 服务端读回一致
        const rows = await apiGet(page, "/menu-config/admin");
        const row = rows.find((r: any) => r.code === PROBE_GROUP);
        expect(row).toBeTruthy();
        expect(row.parentCode).toBe("center.ops");
    });

    test("T4 UI 新建页面（挂分组）→ 刷新回读仍在", async ({ page }) => {
        await openMenus(page);
        await switchToList(page);
        const groupLabel = await rowLabel(page, PROBE_GROUP);

        const modal = await openCreateModal(page, "页面");
        await modal.getByLabel(/^代码$/).fill(PROBE_PAGE);
        await modal.getByLabel(/显示文案/).fill(PROBE_PAGE_LABEL);
        await modal.getByLabel(/路由|path|路径/i).first().fill(PROBE_PATH);
        await pickParent(page, modal, groupLabel);
        await modal.locator(".ant-modal-footer .ant-btn-primary").click();
        await expect(page.locator(".ant-message-success")).toBeVisible();

        await page.reload();
        await expect(page.locator(".ant-tree").getByText(PROBE_PAGE_LABEL)).toBeVisible();

        const rows = await apiGet(page, "/menu-config/admin");
        const row = rows.find((r: any) => r.code === PROBE_PAGE);
        expect(row).toBeTruthy();
        expect(row.path).toBe(PROBE_PATH);
        expect(row.parentCode).toBe(PROBE_GROUP);
    });

    test("T5 UI 跨级移动（编辑弹窗改父级）→ 服务端读回一致 → 刷新回读一致", async ({ page }) => {
        await openMenus(page);
        await switchToList(page);
        const targetLabel = await rowLabel(page, "center.qa");

        const row = page.locator(".ant-table tbody tr", { hasText: PROBE_GROUP }).first();
        await row.getByRole("button", { name: "编辑" }).click();
        const modal = page.locator(".ant-modal-content").last();
        await expect(modal).toBeVisible();
        await pickParent(page, modal, targetLabel);
        await modal.locator(".ant-modal-footer .ant-btn-primary").click();
        await expect(page.locator(".ant-message-success")).toBeVisible();

        // 服务端读回
        const rows = await apiGet(page, "/menu-config/admin");
        const moved = rows.find((r: any) => r.code === PROBE_GROUP);
        expect(moved.parentCode).toBe("center.qa");

        // 刷新回读（列表视图父级列）
        await page.reload();
        await switchToList(page);
        const row2 = page.locator(".ant-table tbody tr", { hasText: PROBE_GROUP }).first();
        const parentCell = (await row2.locator("td").nth(4).innerText()).trim();
        expect(parentCell).toBe(targetLabel);
    });

    test("T6 非法输入被拒（path 非法）→ 无请求发出 → 归属读回不变", async ({ page }) => {
        await openMenus(page);
        await switchToList(page);
        const groupLabel = await rowLabel(page, PROBE_GROUP);

        const before = await apiGet(page, "/menu-config/admin");
        const beforeRow = before.find((r: any) => r.code === PROBE_PAGE);

        const modal = await openCreateModal(page, "页面");
        await modal.getByLabel(/^代码$/).fill("item.q4b09uibad");
        await modal.getByLabel(/显示文案/).fill("Q4-B09 UI 非法路径");
        await modal.getByLabel(/路由|path|路径/i).first().fill("q4b09-bad-path");
        await pickParent(page, modal, groupLabel);
        await modal.locator(".ant-modal-footer .ant-btn-primary").click();

        // 表单校验拦截：出现错误提示且弹窗不关闭
        await expect(modal.getByText(/非法|invalid/i).first()).toBeVisible();
        await expect(modal).toBeVisible();

        // 读回：非法节点不存在，原节点归属不变
        const after = await apiGet(page, "/menu-config/admin");
        expect(after.find((r: any) => r.code === "item.q4b09uibad")).toBeFalsy();
        const afterRow = after.find((r: any) => r.code === PROBE_PAGE);
        expect(afterRow.parentCode).toBe(beforeRow.parentCode);
        expect(afterRow.path).toBe(beforeRow.path);
    });

    test("T7 授权再撤权（角色授权弹窗）：勾选叶子→读回含；取消→读回不含", async ({ page }) => {
        await page.goto("/admin/roles");
        await expect(page.locator(".ant-table")).toBeVisible();

        // 目标叶子：选一个当前未被角色 'user' 授权的可见叶子（item.agentRuntime）
        const roleRow = page.locator(".ant-table tbody tr", { hasText: "user" }).first();
        await expect(roleRow).toBeVisible();
        const before = await apiGet(page, "/api/v1/roles/36/permissions".replace("/api/v1", ""));
        const target = "item.agentRuntime";
        expect(before.menuCodes).not.toContain(target);

        // 打开授权弹窗
        await roleRow.getByRole("button", { name: "授权" }).click();
        const modal = page.locator(".ant-modal-content").last();
        await expect(modal).toBeVisible();
        await expect(modal.locator(".ant-tree")).toBeVisible();

        // 找到目标叶子节点（按文案定位）与它的勾选框
        const leafLabel = await (async () => {
            await page.goto("/admin/menus");
            await switchToList(page);
            return rowLabel(page, target);
        })();
        await page.goto("/admin/roles");
        const roleRow2 = page.locator(".ant-table tbody tr", { hasText: "user" }).first();
        await roleRow2.getByRole("button", { name: "授权" }).click();
        const modal2 = page.locator(".ant-modal-content").last();
        await expect(modal2.locator(".ant-tree")).toBeVisible();

        const node = modal2.locator(".ant-tree-treenode", { hasText: leafLabel }).first();
        await expect(node).toBeVisible();
        const checkbox = node.locator(".ant-tree-checkbox").first();
        await checkbox.click();
        await modal2.locator(".ant-modal-footer .ant-btn-primary").click();
        await expect(page.locator(".ant-message-success")).toBeVisible();

        // 读回：授权已生效
        const afterGrant = await apiGet(page, "/api/v1/roles/36/permissions".replace("/api/v1", ""));
        expect(afterGrant.menuCodes).toContain(target);

        // 再打开授权弹窗并取消勾选 → 撤权
        const roleRow3 = page.locator(".ant-table tbody tr", { hasText: "user" }).first();
        await roleRow3.getByRole("button", { name: "授权" }).click();
        const modal3 = page.locator(".ant-modal-content").last();
        await expect(modal3.locator(".ant-tree")).toBeVisible();
        const node3 = modal3.locator(".ant-tree-treenode", { hasText: leafLabel }).first();
        await node3.locator(".ant-tree-checkbox").first().click();
        await modal3.locator(".ant-modal-footer .ant-btn-primary").click();
        await expect(page.locator(".ant-message-success")).toBeVisible();

        const afterRevoke = await apiGet(page, "/api/v1/roles/36/permissions".replace("/api/v1", ""));
        expect(afterRevoke.menuCodes).not.toContain(target);
    });
});
