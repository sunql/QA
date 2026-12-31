/**
 * Q4-B09 七中心菜单管理 / 授权写路径 **UI 真实 E2E**（2026-12-31 接手者新增）。
 *
 * 与同目录 `menu_admin_ui_q4b09.spec.ts` 的关系：**不改动**那份已落盘 spec
 * 与它的全失败结果（7/7 failed）。本文件是补证用例，差别只有一处关键点：
 *   **先走真实登录表单**（POST /api/v1/auth/login → 真实 JWT → Bearer），
 *   再进 /admin/menus。前一份 spec 未登录 ⇒ RequireAuth 弹到 /login ⇒
 *   首个 `.ant-tabs-tab 树形视图` 断言必然失败（详见 verification.md）。
 *
 * 目标栈：vite dev 5179 → uvicorn 127.0.0.1:8019 → 5434 `qa_metadata_test_q4b09`
 *   （5433 dev/prod 同体库**只读**；本包不写 5433）
 *
 * 覆盖（NAV-04 / NAV-R06 口径）：
 *  U1 真实登录 → 默认树形视图 → 7 个产品中心 + 预览摘要（存量口径）
 *  U2 列表视图渲染管理列（代码/显示/节点类型/所属一级类/排序/可见）
 *  U3 UI 新建分组（挂中心）→ 树出现 → 刷新回读仍在 + 服务端读回一致
 *  U4 UI 新建页面（挂分组 + 合法 path）→ 刷新回读仍在 + 服务端读回一致
 *  U5 UI 跨中心移动（编辑弹窗改父级）→ 服务端读回一致 → 刷新回读一致
 *  U6 **非法变更被拒**（path 不以 / 开头）→ 无 POST 发出 → **拒绝后状态未变**
 *  U7 授权写路径（用户授权弹窗 set-replace）：勾选 → 读回含；取消 → 读回不含
 *  U8 清理探针 → 预览摘要回到初始 125 节点（菜单行集合恢复）
 *
 * 凭据纪律：用户名/口令**只经环境变量**传入（Q4B09_UI_USERNAME / Q4B09_UI_PASSWORD），
 * 不落盘、不进截图、不进报告；本文件内无任何凭据常量。
 */
import { expect, test, type Page } from "@playwright/test";

const BASE = process.env.Q4B09_BASE_URL ?? "http://localhost:5179";
const USERNAME = process.env.Q4B09_UI_USERNAME ?? "";
const PASSWORD = process.env.Q4B09_UI_PASSWORD ?? "";

const PROBE_GROUP = "group.q4b09uiauth";
const PROBE_GROUP_LABEL = "Q4-B09 UI 探针分组";
const PROBE_PAGE = "item.q4b09uiauth";
const PROBE_PAGE_LABEL = "Q4-B09 UI 探针页面";
const PROBE_PATH = "/q4b09-ui-auth-probe";
const BAD_PAGE = "item.q4b09uibadpath";

/** 存量口径的预览摘要（5433 克隆现场；中心数含 13 个旧根存档）。 */
const INITIAL_SUMMARY = "当前预览：125 个节点（中心 20 · 分组 34 · 页面 71）";

let token = "";
let probeUserId = 0;

function authHeaders(): Record<string, string> {
    return { Authorization: `Bearer ${token}` };
}

/** 真实后端读接口（Bearer 真实 JWT，非 mock、非 X-User-Id stub）。 */
async function apiGet(page: Page, path: string): Promise<any> {
    const r = await page.request.get(`${BASE}/api/v1${path}`, { headers: authHeaders() });
    expect(r.status(), `GET ${path}`).toBe(200);
    return await r.json();
}

async function apiDelete(page: Page, path: string): Promise<number> {
    const r = await page.request.delete(`${BASE}/api/v1${path}`, { headers: authHeaders() });
    return r.status();
}

/** 管理树某 code 的服务端读回（/menu-config/admin 是扁平行列表）。 */
async function adminRow(page: Page, code: string): Promise<any | undefined> {
    const rows = await apiGet(page, "/menu-config/admin");
    const list = Array.isArray(rows) ? rows : rows?.items ?? rows?.data ?? [];
    return list.find((r: any) => r.code === code);
}

/** 走真实登录表单（不是塞 localStorage 假 token）。 */
async function login(page: Page): Promise<void> {
    await page.goto("/login");
    await page.getByRole("textbox", { name: "用户名" }).fill(USERNAME);
    await page.getByRole("textbox", { name: "密码" }).fill(PASSWORD);
    await page.getByRole("button", { name: /登\s*录/ }).click();
    await page.waitForURL((u) => !u.pathname.endsWith("/login"), { timeout: 30_000 });
}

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

/** 打开「新建菜单」弹窗并选节点类型。 */
async function openCreateModal(page: Page, nodeType: "中心" | "分组" | "页面") {
    await page.getByRole("button", { name: "新建菜单" }).first().click();
    const modal = page.locator(".ant-modal-content").last();
    await expect(modal).toBeVisible();
    await modal.locator(".ant-radio-wrapper", { hasText: nodeType }).first().click();
    return modal;
}

/** 在弹窗的 parentCode 下拉里按显示文案选父级。 */
async function pickParent(page: Page, modal: any, optionText: string): Promise<void> {
    // 编辑态下拉已有选中项，`.ant-select-selection-item` 会挡住 #parentCode 输入框，
    // 因此点祖先 `.ant-select-selector`（创建态同样适用）。
    await modal
        .locator("#parentCode")
        .locator("xpath=ancestor::div[contains(@class,'ant-select-selector')]")
        .first()
        .click();
    const option = page.locator(".ant-select-item-option", { hasText: optionText }).first();
    await expect(option).toBeVisible();
    await option.click();
}

async function submitModal(modal: any): Promise<void> {
    await modal.locator(".ant-modal-footer button.ant-btn-primary").first().click();
}

test.describe.serial("Q4-B09 七中心菜单管理 / 授权写路径 UI（真实登录 + 真实后端）", () => {
    test.beforeAll(async ({ playwright }) => {
        if (!USERNAME || !PASSWORD) {
            throw new Error(
                "缺少 Q4B09_UI_USERNAME / Q4B09_UI_PASSWORD（凭据只经环境变量传入，不落盘）",
            );
        }
        const ctx = await playwright.request.newContext({ baseURL: BASE });
        const res = await ctx.post("/api/v1/auth/login", {
            data: { username: USERNAME, password: PASSWORD },
        });
        expect(res.status(), "POST /auth/login").toBe(200);
        const body = await res.json();
        token = body.accessToken;
        const users = await ctx.get("/api/v1/users", { headers: authHeaders() });
        const list = await users.json();
        const arr = Array.isArray(list) ? list : list?.items ?? list?.data ?? [];
        const me = arr.find((u: any) => u.username === USERNAME);
        probeUserId = me?.id ?? 0;
        expect(probeUserId, "探针账号 id").toBeGreaterThan(0);

        // 幂等前置：清掉上一轮可能残留的探针节点（先叶子后分组），
        // 让重跑不依赖人工清理。删除是本包专用库内的写，5433 不受影响。
        for (const code of [BAD_PAGE, PROBE_PAGE, PROBE_GROUP]) {
            const del = await ctx.delete(`/api/v1/menu-config/${code}`, {
                headers: authHeaders(),
            });
            // 404 = 本来就不存在（首次运行）；其它状态留给用例自己暴露
            expect([204, 404], `前置清理 ${code}`).toContain(del.status());
        }
        await ctx.dispose();
    });

    test.beforeEach(async ({ page }) => {
        await login(page);
    });

    test("U1 真实登录后默认树形视图：7 个产品中心 + 存量预览摘要", async ({ page }) => {
        await openMenus(page);
        const tree = page.locator(".ant-tree");
        await expect(tree).toBeVisible();

        // 树标题 = labelKey（目录节点去掉「（section）」后缀）
        for (const center of [
            "nav.center.qa",
            "nav.center.app",
            "nav.center.knowledge",
            "nav.center.data",
            "nav.center.ops",
            "nav.center.security",
            "nav.center.system",
        ]) {
            await expect(tree.getByText(center, { exact: true })).toBeVisible();
        }
        await expect(page.getByText(INITIAL_SUMMARY)).toBeVisible();

        // 服务端读回：导航 7 中心（口径与 UI 树一致）
        const nav = await apiGet(page, "/menu-config/navigation");
        expect((nav.centers ?? []).length).toBe(7);
    });

    test("U2 列表视图渲染管理列并显示父级归属", async ({ page }) => {
        await openMenus(page);
        await switchToList(page);
        const table = page.locator(".ant-table");
        for (const header of ["代码", "显示", "节点类型", "所属一级类", "排序", "可见"]) {
            await expect(table.getByText(new RegExp(`^${header}$`)).first()).toBeVisible();
        }
        const row = page.locator(".ant-table tbody tr", { hasText: "item.chat" }).first();
        await expect(row).toBeVisible();
        const parentCell = (await row.locator("td").nth(4).innerText()).trim();
        expect(parentCell.length).toBeGreaterThan(0);
    });

    test("U3 UI 新建分组（挂中心）→ 树出现 → 刷新回读仍在 + 服务端读回一致", async ({ page }) => {
        await openMenus(page);
        const modal = await openCreateModal(page, "分组");
        await modal.locator("#code").fill(PROBE_GROUP);
        await modal.locator("#labelKey").fill(PROBE_GROUP_LABEL);
        await pickParent(page, modal, "配置及运维中心");
        await submitModal(modal);
        await expect(page.locator(".ant-modal-content").last()).toBeHidden({ timeout: 20_000 });

        const tree = page.locator(".ant-tree");
        await expect(tree.getByText(PROBE_GROUP_LABEL, { exact: true })).toBeVisible();

        await page.reload();
        await expect(page.locator(".ant-tree").getByText(PROBE_GROUP_LABEL, { exact: true })).toBeVisible();

        const row = await adminRow(page, PROBE_GROUP);
        expect(row?.parentCode).toBe("center.ops");
        expect(row?.path ?? null).toBeNull();
    });

    test("U4 UI 新建页面（挂分组 + 合法 path）→ 刷新回读仍在 + 服务端读回一致", async ({ page }) => {
        await openMenus(page);
        const modal = await openCreateModal(page, "页面");
        await modal.locator("#code").fill(PROBE_PAGE);
        await modal.locator("#labelKey").fill(PROBE_PAGE_LABEL);
        await modal.locator("#path").fill(PROBE_PATH);
        await pickParent(page, modal, PROBE_GROUP_LABEL);
        await submitModal(modal);
        await expect(page.locator(".ant-modal-content").last()).toBeHidden({ timeout: 20_000 });

        await expect(
            page.locator(".ant-tree").getByText(`${PROBE_PAGE_LABEL}（${PROBE_PATH}）`, { exact: true }),
        ).toBeVisible();

        await page.reload();
        await expect(
            page.locator(".ant-tree").getByText(`${PROBE_PAGE_LABEL}（${PROBE_PATH}）`, { exact: true }),
        ).toBeVisible();

        const row = await adminRow(page, PROBE_PAGE);
        expect(row?.parentCode).toBe(PROBE_GROUP);
        expect(row?.path).toBe(PROBE_PATH);
    });

    test("U5 UI 跨中心移动（编辑弹窗改父级）→ 服务端读回一致 → 刷新回读一致", async ({ page }) => {
        await openMenus(page);
        await switchToList(page);
        const row = page.locator(".ant-table tbody tr", { hasText: PROBE_GROUP }).first();
        await expect(row).toBeVisible();
        await row.getByRole("button", { name: /编\s*辑/ }).first().click();

        const modal = page.locator(".ant-modal-content").last();
        await expect(modal).toBeVisible();
        await pickParent(page, modal, "智能问答中心");
        await submitModal(modal);
        await expect(page.locator(".ant-modal-content").last()).toBeHidden({ timeout: 20_000 });

        const moved = await adminRow(page, PROBE_GROUP);
        expect(moved?.parentCode).toBe("center.qa");

        await page.reload();
        await switchToList(page);
        const row2 = page.locator(".ant-table tbody tr", { hasText: PROBE_GROUP }).first();
        await expect(row2).toBeVisible();
        const parentCell = (await row2.locator("td").nth(4).innerText()).trim();
        expect(parentCell).toContain("智能问答");
    });

    test("U6 非法 path 被前端同口径拦截：无 POST 发出 + 拒绝后服务端状态未变", async ({ page }) => {
        await openMenus(page);
        const before = await adminRow(page, BAD_PAGE);
        expect(before, "非法用例靶子事前不存在").toBeUndefined();

        const posted: string[] = [];
        page.on("request", (r) => {
            if (r.method() === "POST" && r.url().includes("/api/v1/menu-config")) {
                posted.push(r.url());
            }
        });

        const modal = await openCreateModal(page, "页面");
        await modal.locator("#code").fill(BAD_PAGE);
        await modal.locator("#labelKey").fill("Q4-B09 非法 path 探针");
        await modal.locator("#path").fill("q4b09-bad-path");
        await pickParent(page, modal, PROBE_GROUP_LABEL);
        await submitModal(modal);

        // 表单校验拦截 ⇒ 弹窗不关、出现同口径错误文案、没有任何写请求
        await expect(modal).toBeVisible();
        await expect(
            page.getByText("路由 path 必须以 / 开头且不能含空白字符").first(),
        ).toBeVisible();
        expect(posted, "不应发出任何 POST /menu-config").toEqual([]);

        // 拒绝后读回：服务端状态未变
        const after = await adminRow(page, BAD_PAGE);
        expect(after, "拒绝后不得出现该节点").toBeUndefined();
        const group = await adminRow(page, PROBE_GROUP);
        expect(group?.parentCode).toBe("center.qa");
    });

    test("U7 用户授权弹窗 set-replace：勾选 → 读回含；取消 → 读回不含", async ({ page }) => {
        await page.goto("/admin/users");
        const row = page.locator(".ant-table tbody tr", { hasText: USERNAME }).first();
        await expect(row).toBeVisible();
        await row.getByRole("button", { name: /授\s*权/ }).first().click();

        const modal = page.locator(".ant-modal-content").last();
        await expect(modal).toBeVisible();
        const node = modal.locator(".ant-tree-treenode", { hasText: PROBE_PAGE_LABEL }).first();
        await expect(node).toBeVisible();
        await node.locator(".ant-tree-checkbox").first().click();
        await modal.locator(".ant-modal-footer button.ant-btn-primary").first().click();
        await expect(page.locator(".ant-modal-content").last()).toBeHidden({ timeout: 20_000 });

        const granted = await apiGet(page, `/users/${probeUserId}/permissions`);
        expect(granted.directGrants ?? []).toContain(PROBE_PAGE);

        // 再打开一次取消勾选 ⇒ set-replace 后读回不含
        const row2 = page.locator(".ant-table tbody tr", { hasText: USERNAME }).first();
        await row2.getByRole("button", { name: /授\s*权/ }).first().click();
        const modal2 = page.locator(".ant-modal-content").last();
        await expect(modal2).toBeVisible();
        const node2 = modal2.locator(".ant-tree-treenode", { hasText: PROBE_PAGE_LABEL }).first();
        await node2.locator(".ant-tree-checkbox").first().click();
        await modal2.locator(".ant-modal-footer button.ant-btn-primary").first().click();
        await expect(page.locator(".ant-modal-content").last()).toBeHidden({ timeout: 20_000 });

        const revoked = await apiGet(page, `/users/${probeUserId}/permissions`);
        expect(revoked.directGrants ?? []).not.toContain(PROBE_PAGE);
    });

    test("U8 清理探针节点 → 菜单行集合恢复（预览摘要回到 125 节点）", async ({ page }) => {
        // 先删叶子再删分组（服务端占用删除守卫：含子项禁止删除）
        expect(await apiDelete(page, `/menu-config/${PROBE_PAGE}`)).toBe(204);
        expect(await apiDelete(page, `/menu-config/${PROBE_GROUP}`)).toBe(204);

        await openMenus(page);
        await expect(page.getByText(INITIAL_SUMMARY)).toBeVisible();
        expect(await adminRow(page, PROBE_PAGE)).toBeUndefined();
        expect(await adminRow(page, PROBE_GROUP)).toBeUndefined();
    });
});
