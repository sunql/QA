/**
 * D02 · ONT-01 —— 三角色业务对象目录的脱敏界面截图（V1.3 交付要求）。
 *
 * 自包含浏览器层 mock（不改共享 e2e/support/mockApi.ts）：
 * - 数据为冻结六对象夹具的脱敏演示版（名称加「示例」前缀，无真实业务内容）；
 * - 三角色通过 /business-objects 的 mock 响应模拟服务端授权后的可见集合：
 *   admin = 6，analyst（仅授权 PO / PO_LINE）= 2，readonly = 0；
 * - 截图落盘到 Harness/changes/2026-12-16-v13-d02-ont-01/evidence/。
 */

import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

type Role = "admin" | "analyst" | "readonly";

interface DemoObject {
  code: string;
  name: string;
  description: string | null;
  primaryDomainId: string;
  attachedDomainIds: string[];
  headerClassId: number | null;
  graphLabel: string | null;
  createdTime: string;
  updatedTime: string;
}

const ALL_ROWS: DemoObject[] = [
  ["GR", "示例到货", "PROCUREMENT", [], 4, "Receipt"],
  ["MATERIAL", "示例物料", "PROCUREMENT", [], 3, "ItemMaster"],
  ["NCR", "示例质量异常", "QUALITY", [], null, null],
  ["PO", "示例采购订单", "PROCUREMENT", [], 1, "PurchaseOrder"],
  ["PO_LINE", "示例采购订单明细", "PROCUREMENT", [], 2, "PurchaseOrderLine"],
  ["SUPPLIER", "示例供应商", "PROCUREMENT", ["QUALITY"], 5, "Supplier"],
].map(([code, name, primaryDomainId, attachedDomainIds, headerClassId, graphLabel]) => ({
  code: code as string,
  name: name as string,
  description: null,
  primaryDomainId: primaryDomainId as string,
  attachedDomainIds: attachedDomainIds as string[],
  headerClassId: headerClassId as number | null,
  graphLabel: graphLabel as string | null,
  createdTime: "2026-12-16T00:00:00Z",
  updatedTime: "2026-12-16T00:00:00Z",
}));

const ROLE_ROWS: Record<Role, DemoObject[]> = {
  admin: ALL_ROWS,
  analyst: ALL_ROWS.filter((r) => ["PO", "PO_LINE"].includes(r.code)),
  readonly: [],
};

const ROLE_USER: Record<Role, string> = {
  admin: "demo.d02.admin",
  analyst: "demo.d02.analyst",
  readonly: "demo.d02.readonly",
};

function authState(role: Role) {
  return {
    state: {
      token: `d02-e2e-token-${role}`,
      user: {
        id: role === "admin" ? 1 : role === "analyst" ? 2 : 3,
        username: ROLE_USER[role],
        displayName: `${role} 示例账号`,
        email: null,
        enabled: true,
        mustChangePassword: false,
        roles: role === "admin" ? ["admin"] : ["user"],
        organizations: [],
        tenantId: "default",
        lastLoginAt: null,
      },
      mustChangePassword: false,
      rememberMe: false,
    },
    version: 0,
  };
}

const DOMAINS = [
  {
    code: "PROCUREMENT",
    name: "示例采购域",
    primaryOrgId: null,
    primaryOrgName: null,
    description: null,
    enabled: true,
    createdTime: "2026-12-16T00:00:00Z",
    updatedTime: "2026-12-16T00:00:00Z",
  },
  {
    code: "QUALITY",
    name: "示例质量域",
    primaryOrgId: null,
    primaryOrgName: null,
    description: null,
    enabled: true,
    createdTime: "2026-12-16T00:00:00Z",
    updatedTime: "2026-12-16T00:00:00Z",
  },
];

const EVIDENCE_DIR = resolve(
  dirname(fileURLToPath(import.meta.url)),
  "../../Harness/changes/2026-12-16-v13-d02-ont-01/evidence",
);

async function shoot(page: Page, name: string): Promise<void> {
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  await page.screenshot({ path: resolve(EVIDENCE_DIR, name), fullPage: false });
}

let currentRole: Role = "admin";

async function mockBackend(page: Page): Promise<void> {
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const send = (data: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify({
          success: status < 400,
          data,
          error: null,
          timestamp: new Date().toISOString(),
        }),
      });

    if (path === "/auth/me") {
      return send(authState(currentRole).state.user);
    }
    if (path === "/branding") {
      return send({
        brandName: "示例平台",
        brandNameEn: "Demo Platform",
        brandShortName: "示例",
        brandTitle: "示例平台 · D02 脱敏取证环境",
      });
    }
    if (path === "/menu-config") {
      return send({
        version: "d02-e2e",
        sections: [
          {
            code: "ontologycon",
            labelKey: "本体治理",
            iconCode: "cluster",
            sortOrder: 372,
            permissionCode: null,
            roles: [],
            path: null,
            children: [
              {
                code: "item.businessObjects",
                labelKey: "业务对象",
                iconCode: "partition",
                sortOrder: 3002,
                permissionCode: null,
                roles: [],
                path: "/business-objects",
              },
            ],
          },
        ],
      });
    }
    if (path === "/home/favorites") return send({ codes: [] });
    if (path === "/messages/unread-count") return send({ unreadCount: 0 });
    if (path === "/data-domains") return send(DOMAINS);
    if (path === "/ontology/classes") return send([]);
    if (path === "/business-objects") return send(ROLE_ROWS[currentRole]);
    return send([]);
  });
}

async function setRole(page: Page, role: Role): Promise<void> {
  currentRole = role;
  await page.evaluate((state) => {
    window.localStorage.setItem("qa-system-auth", JSON.stringify(state));
  }, authState(role));
  await page.goto("/business-objects");
}

test.describe("D02 · ONT-01 三角色业务对象目录截图", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("admin / analyst / readonly 目录可见范围", async ({ page }) => {
    await mockBackend(page);
    await page.goto("/login");
    await page.evaluate((state) => {
      window.localStorage.setItem("qa-system-auth", JSON.stringify(state));
    }, authState("admin"));

    // 1) admin：6 个对象（含跨两域供应商、未绑类 NCR 待完善）
    await setRole(page, "admin");
    await expect(page.getByTestId("ont01-total")).toContainText("共 6 个");
    await expect(page.getByTestId("ont01-link-SUPPLIER")).toBeVisible();
    await shoot(page, "01-admin-list.png");

    await page.locator(".ant-segmented-item", { hasText: "卡片" }).click();
    await expect(page.getByTestId("ont01-card-grid")).toBeVisible();
    await expect(page.locator('[data-testid^="ont01-card-item-"]')).toHaveCount(6);
    await shoot(page, "02-admin-card.png");

    // 2) analyst（仅授权 PO / PO_LINE）：目录 2，搜索供应商为空
    await setRole(page, "analyst");
    await expect(page.getByTestId("ont01-total")).toContainText("共 2 个");
    await expect(page.getByTestId("ont01-link-PO")).toBeVisible();
    await expect(page.getByTestId("ont01-link-SUPPLIER")).toHaveCount(0);
    await expect(page.getByText("示例供应商")).toHaveCount(0);
    await shoot(page, "03-analyst-list.png");

    await page.getByPlaceholder(/搜索业务对象/).fill("供应商");
    await expect(page).toHaveURL(/q=/);
    await expect(page.getByText("暂无匹配对象")).toBeVisible();
    await expect(page.getByText("示例供应商")).toHaveCount(0);
    await shoot(page, "04-analyst-search-supplier-empty.png");

    // 3) readonly（无权）：空目录，不泄露受限对象与计数
    await setRole(page, "readonly");
    await expect(page.getByTestId("ont01-total")).toContainText("共 0 个");
    await expect(page.getByText("暂无匹配对象")).toBeVisible();
    await expect(page.getByText("示例采购订单")).toHaveCount(0);
    await expect(page.getByText("示例供应商")).toHaveCount(0);
    await shoot(page, "05-readonly-list.png");
  });
});
