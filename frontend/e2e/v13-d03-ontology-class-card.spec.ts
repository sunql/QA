/**
 * D03 · ONT-02 —— **补录前后脱敏截图**取证（V1.3 任务书 D03.03 / 交付要求「补录前后脱敏截图」）。
 *
 * ⚠️ **自包含**：不改动共享的 `e2e/support/mockApi.ts`（那条链目前仍要求真实登录态，
 * 见 summary.md 的「未执行/外部待验」），本文件自带一份最小 mock：
 * - 登录态：直接向 localStorage 写入 ``qa-system-auth`` 持久化态（admin）；
 * - 本体：类列表 / 分组 / 类详情 / 类属性 / 组织 / 用户 / 类更新（PUT）。
 *
 * 数据全部为**演示数据**（前缀「示例」/ ``demo.`` 标识），不含任何真实业务内容。
 *
 * 产出（写到 Harness/changes/2026-12-16-v13-d03-ont-02/evidence/）：
 * - 01-list.png        列表视图（读开放：五个类都在）
 * - 02-card-before.png 卡片视图（按责任分组 + 待维护标记 = **补录前**）
 * - 03-card-after.png  补录「示例到货通知」的责任人后（**补录后**）
 * - 04-detail-drawer.png 类详情抽屉（深链 ?classId=）
 * - 05-detail-closed.png 关闭抽屉后（URL 无陈旧 classId）
 */

import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

// =============================================================================
// 演示数据（脱敏：全部为虚构的「示例」数据）
// =============================================================================

interface DemoClass {
  id: number;
  className: string;
  classAlias: string | null;
  description: string | null;
  sourceTable: string | null;
  parentClassId: number | null;
  objectType: string | null;
  objectOwner: string | null;
  responsibleDepartment: string | null;
  responsibleUser: string | null;
  createdBy: string | null;
  createdTime: string;
  updatedTime: string;
  version: number;
  validFrom: string;
  validTo: string | null;
}

const ORGS = [
  { id: 1, code: "demo-purchase", name: "示例采购部", parentId: null, description: null, sortOrder: 1, createdTime: "2026-08-01T00:00:00", updatedTime: null },
];

const USERS = [
  { id: 1, username: "demo.zhangmin", displayName: "示例员甲", email: null, enabled: true, roleIds: [], roleCodes: [], organizationIds: [1], organizationCodes: ["demo-purchase"], createdTime: "2026-08-01T00:00:00", updatedTime: null },
  { id: 2, username: "demo.lihua", displayName: "示例员乙", email: null, enabled: true, roleIds: [], roleCodes: [], organizationIds: [1], organizationCodes: ["demo-purchase"], createdTime: "2026-08-01T00:00:00", updatedTime: null },
];

/** 任务书「类卡片回归夹具」的脱敏版（对象类型沿用仓内枚举 Transaction/…）。 */
function seedClasses(): DemoClass[] {
  const base = {
    classAlias: null,
    description: null,
    sourceTable: null,
    parentClassId: null,
    objectOwner: "demo-purchase",
    createdBy: "demo.admin",
    createdTime: "2026-08-01T00:00:00",
    updatedTime: "2026-08-01T00:00:00",
    version: 1,
    validFrom: "2026-08-01T00:00:00",
    validTo: null,
  };
  return [
    { ...base, id: 1, className: "示例采购订单", objectType: "Transaction", responsibleDepartment: "demo-purchase", responsibleUser: "demo.zhangmin" },
    { ...base, id: 2, className: "示例采购订单行", objectType: "Transaction", responsibleDepartment: "demo-purchase", responsibleUser: "demo.zhangmin" },
    { ...base, id: 3, className: "示例到货通知", objectType: "Transaction", responsibleDepartment: "demo-purchase", responsibleUser: null },
    { ...base, id: 4, className: "示例供应商", objectType: null, responsibleDepartment: "demo-purchase", responsibleUser: "demo.lihua" },
    { ...base, id: 5, className: "示例合同附件", objectType: null, responsibleDepartment: null, responsibleUser: null },
  ];
}

const PROPERTIES: Record<number, unknown[]> = {
  1: [
    { id: 11, classId: 1, propertyName: "demo_po_no", propertyAlias: "示例订单号", dataType: "STRING", isPrimaryKey: true, isForeignKey: false, refClassId: null, sourceColumn: "PO_NO", unit: null, allowedValues: null },
    { id: 12, classId: 1, propertyName: "demo_supplier_id", propertyAlias: "示例供应商", dataType: "STRING", isPrimaryKey: false, isForeignKey: true, refClassId: 4, sourceColumn: "SUP_ID", unit: null, allowedValues: null },
  ],
};

const MISSING_LABELS: Record<string, string> = {
  objectType: "objectType",
  department: "department",
  user: "user",
};

function missingFieldsOf(row: DemoClass): string[] {
  const missing: string[] = [];
  if (!row.objectType) missing.push(MISSING_LABELS.objectType);
  if (!row.responsibleDepartment) missing.push(MISSING_LABELS.department);
  if (!row.responsibleUser) missing.push(MISSING_LABELS.user);
  return missing;
}

function buildGrouping(rows: DemoClass[], dimension: string) {
  const cards = rows.map((row) => ({
    id: row.id,
    className: row.className,
    classAlias: row.classAlias,
    sourceTable: row.sourceTable,
    description: row.description,
    objectType: row.objectType,
    responsibleDepartment: row.responsibleDepartment,
    responsibleDepartmentName:
      ORGS.find((o) => o.code === row.responsibleDepartment)?.name ?? null,
    responsibleUser: row.responsibleUser,
    responsibleUserName:
      USERS.find((u) => u.username === row.responsibleUser)?.displayName ?? null,
    missingFields: missingFieldsOf(row),
  }));
  const groups = dimension === "owner"
    ? buildOwnerGroups(cards)
    : buildTypeGroups(cards);
  return {
    dimension,
    total: cards.length,
    pendingCount: cards.filter((c) => c.missingFields.length > 0).length,
    groups,
    classes: cards,
  };
}

function buildTypeGroups(cards: ReturnType<typeof buildGrouping>["classes"]) {
  const byType = new Map<string, number[]>();
  const pending: number[] = [];
  for (const card of cards) {
    if (card.objectType) {
      byType.set(card.objectType, [...(byType.get(card.objectType) ?? []), card.id]);
    } else {
      pending.push(card.id);
    }
  }
  const groups = [...byType.entries()].map(([key, classIds]) => ({
    kind: "type",
    key,
    label: null,
    count: classIds.length,
    classIds,
    subgroups: [],
  }));
  if (pending.length > 0) {
    groups.push({ kind: "pendingType", key: null, label: null, count: pending.length, classIds: pending, subgroups: [] });
  }
  return groups;
}

function buildOwnerGroups(cards: ReturnType<typeof buildGrouping>["classes"]) {
  const deptBuckets = new Map<string, { ids: number[]; users: Map<string, number[]>; label: string | null }>();
  const pendingIds: number[] = [];
  for (const card of cards) {
    const deptKey = card.responsibleDepartment ?? "";
    if (!deptKey) {
      pendingIds.push(card.id);
      continue;
    }
    const bucket = deptBuckets.get(deptKey) ?? { ids: [], users: new Map(), label: card.responsibleDepartmentName };
    bucket.ids.push(card.id);
    const userKey = card.responsibleUser ?? "";
    bucket.users.set(userKey, [...(bucket.users.get(userKey) ?? []), card.id]);
    deptBuckets.set(deptKey, bucket);
  }
  const groups = [...deptBuckets.entries()].map(([key, bucket]) => ({
    kind: "department",
    key,
    label: bucket.label,
    count: bucket.ids.length,
    classIds: bucket.ids,
    subgroups: [...bucket.users.entries()].map(([userKey, ids]) => ({
      kind: userKey ? "user" : "pendingUser",
      key: userKey || null,
      label:
        USERS.find((u) => u.username === userKey)?.displayName ?? null,
      count: ids.length,
      classIds: ids,
    })),
  }));
  if (pendingIds.length > 0) {
    groups.push({ kind: "pendingDepartment", key: null, label: null, count: pendingIds.length, classIds: pendingIds, subgroups: [] });
  }
  return groups;
}

// =============================================================================
// 最小 mock（自包含）
// =============================================================================

const AUTH_STATE = {
  state: {
    token: "d03-e2e-token",
    user: {
      id: 1,
      username: "demo.admin",
      displayName: "示例管理员",
      email: null,
      enabled: true,
      mustChangePassword: false,
      roles: ["admin"],
      organizations: [],
      tenantId: "default",
      lastLoginAt: null,
    },
    mustChangePassword: false,
    rememberMe: false,
  },
  version: 0,
};

async function seedAuth(page: Page): Promise<void> {
  await page.addInitScript((state) => {
    window.localStorage.setItem("qa-system-auth", JSON.stringify(state));
  }, AUTH_STATE);
}

async function mockBackend(page: Page): Promise<void> {
  const rows = seedClasses();
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = route.request().method();
    const send = (data: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify({ success: status < 400, data, error: null, timestamp: new Date().toISOString() }),
      });

    if (path === "/auth/me") return send(AUTH_STATE.state.user);
    if (path === "/branding") {
      return send({
        brandName: "示例平台",
        brandNameEn: "Demo Platform",
        brandShortName: "示例",
        brandTitle: "示例平台 · 脱敏取证环境",
      });
    }
    if (path === "/menu-config") {
      return send({
        version: "d03-e2e",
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
                code: "item.ontology",
                labelKey: "本体管理",
                iconCode: "partition",
                sortOrder: 3001,
                permissionCode: null,
                roles: [],
                path: "/ontology",
              },
            ],
          },
        ],
      });
    }
    if (path === "/home/favorites") return send({ codes: [] });
    if (path === "/messages/unread-count") return send({ unreadCount: 0 });
    if (path === "/organizations") return send(ORGS);
    if (path === "/users") return send(USERS);
    if (path === "/ontology/classes/grouping") {
      return send(buildGrouping(rows, url.searchParams.get("dimension") ?? "type"));
    }
    if (path === "/ontology/classes" && method === "GET") return send(rows);
    const propsMatch = path.match(/^\/ontology\/classes\/(\d+)\/properties$/);
    if (propsMatch) return send(PROPERTIES[Number(propsMatch[1])] ?? []);
    const idMatch = path.match(/^\/ontology\/classes\/(\d+)$/);
    if (idMatch) {
      const id = Number(idMatch[1]);
      const target = rows.find((r) => r.id === id);
      if (!target) return send(null, 404);
      if (method === "GET") return send(target);
      if (method === "PUT") {
        const body = (route.request().postDataJSON() ?? {}) as Partial<DemoClass>;
        Object.assign(target, {
          responsibleDepartment: body.responsibleDepartment ?? null,
          responsibleUser: body.responsibleUser ?? null,
          objectType: body.objectType ?? null,
          updatedTime: new Date().toISOString(),
        });
        return send(target);
      }
    }
    return send([]);
  });
}

// =============================================================================
// 截图取证
// =============================================================================

const EVIDENCE_DIR = resolve(
  // 以**本文件**的位置推仓库根（不依赖 cwd ⇒ 从任何目录调用都落对地方）
  dirname(fileURLToPath(import.meta.url)),
  "../../Harness/changes/2026-12-16-v13-d03-ont-02/evidence",
);

/**
 * 截图：**视口截图**（不 fullPage）—— 抽屉/弹窗是 fixed 定位，
 * fullPage 会把它们画在错误的位置（取证失真）。
 */
async function shoot(page: Page, name: string): Promise<void> {
  mkdirSync(dirname(resolve(EVIDENCE_DIR, name)), { recursive: true });
  await page.screenshot({ path: resolve(EVIDENCE_DIR, name), fullPage: false });
}

test.describe("D03 · ONT-02 类卡片（补录前后脱敏截图）", () => {
  // 宽视口：抽屉宽 720px，1280 宽的视口会把抽屉内容截到屏幕外
  test.use({ viewport: { width: 1600, height: 1000 } });

  test("补录前 → 补录后 + 类详情抽屉 + 关闭后无陈旧 classId", async ({ page }) => {
    await seedAuth(page);
    await mockBackend(page);
    await page.goto("/ontology");

    // ---- 1) 列表视图（读开放：五个类都在） ----
    await expect(page.getByRole("cell", { name: "示例采购订单", exact: true })).toBeVisible();
    await expect(page.getByRole("cell", { name: "示例合同附件", exact: true })).toBeVisible();
    await shoot(page, "01-list.png");

    // ---- 2) 卡片视图（补录前） ----
    await page.locator(".ant-segmented-item", { hasText: "卡片" }).click();
    await expect(page.getByTestId("ontology-class-card-view")).toBeVisible();
    // 待维护计数 = 3（到货通知缺责任人 / 供应商缺类型 / 合同附件缺三项）
    await expect(page.getByTestId("ontology-class-pending-count")).toContainText("3");
    await shoot(page, "02-card-before.png");

    // ---- 3) 补录「示例到货通知」的责任人 ⇒ 待维护降到 2 ----
    await page.getByTestId("ontology-class-card-maintain-3").click();
    await page.getByTestId("ontology-class-form-user").click();
    await page.locator(".ant-select-dropdown .ant-select-item-option", { hasText: "示例员甲" }).first().click();
    await page.getByRole("button", { name: /确\s*定/ }).click();
    // 弹窗与下拉都收起后再取证（否则截到的是动画中间态）
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(page.locator(".ant-select-dropdown")).toBeHidden();
    await expect(page.getByTestId("ontology-class-pending-count")).toContainText("2");
    await shoot(page, "03-card-after.png");

    // ---- 4) 类详情抽屉（深链 ?classId=） ----
    await page.getByTestId("ontology-class-card-open-1").click();
    await expect(page.getByTestId("ontology-class-detail-drawer")).toBeVisible();
    await expect(page).toHaveURL(/classId=1/);
    const drawer = page.getByTestId("ontology-class-detail-drawer");
    await expect(drawer.getByText("示例采购部")).toBeVisible();
    await expect(drawer.getByText("示例员甲")).toBeVisible();
    // 等抽屉滑入动画结束（否则截到的是动画中间态：抽屉还在屏幕外）
    await page.waitForFunction(() => {
      const el = document.querySelector('[data-testid="ontology-class-detail-drawer"]');
      if (!el) return false;
      const box = el.getBoundingClientRect();
      return box.width > 0 && box.left < window.innerWidth - 100 && box.right <= window.innerWidth + 1;
    });
    await shoot(page, "04-detail-drawer.png");

    // ---- 5) 关闭抽屉 ⇒ URL 无陈旧 classId ----
    await page.getByRole("button", { name: /Close|关闭/ }).first().click();
    await expect(page).not.toHaveURL(/classId=/);
    await expect(page.getByTestId("ontology-class-detail-drawer")).toBeHidden();
    await shoot(page, "05-detail-closed.png");
  });
});
