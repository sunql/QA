/**
 * ONT-04 · 对象实例与知识面板（V1.4）E2E 冒烟（浏览器层自包含 mock）。
 *
 * 覆盖：工作台页签注册 → 实例列表（汇总/异常行/行详情/键盘可达）→ 指标解释
 * （C4 未交付提示）→ 制度依据（正式/候选区分）→ 证据定位（PDF 页框，脱敏截图）。
 * 数据为脱敏演示夹具（D1/D2/异常行），不连真实后端/数据库。
 */
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const CODE = "PUR_ORDER_DETAIL";
const EVIDENCE_DIR = resolve(
  dirname(fileURLToPath(import.meta.url)),
  "../../Harness/changes/2026-12-20-v14-ont04/deliverables",
);

const INSTANCES = {
  code: CODE,
  state: "READY",
  reason: null,
  detail: null,
  total: 2,
  offset: 0,
  limit: 20,
  rows: [
    {
      rowKey: "A:PO01:10",
      orgCode: "A",
      poNo: "PO01",
      poLine: "10",
      materialCode: "M1",
      materialDesc: "示例物料",
      supplierCode: "JIA",
      supplierName: "示例甲供应商",
      orderedQty: 100,
      receivedQty: 70,
      openQty: 30,
      expectedDate: "2026-12-13",
      overdueDays: 1,
      isOverdue: true,
      dateMissing: false,
      lineStatus: "OPEN",
      amount: 1000,
      supplierHref: "/procurement/pending-delivery?supplierKeys=JIA",
    },
    {
      rowKey: "A:PO01:20",
      orgCode: "A",
      poNo: "PO01",
      poLine: "20",
      materialCode: "M1",
      materialDesc: "示例物料",
      supplierCode: "JIA",
      supplierName: "示例甲供应商",
      orderedQty: 50,
      receivedQty: 10,
      openQty: 40,
      expectedDate: "2026-12-14",
      overdueDays: 0,
      isOverdue: false,
      dateMissing: false,
      lineStatus: "OPEN",
      amount: 500,
      supplierHref: "/procurement/pending-delivery?supplierKeys=JIA",
    },
  ],
  summary: {
    openLines: 4,
    openQty: 120,
    normalOpenLines: 2,
    normalOpenQty: 60,
    overdueLines: 2,
    overdueQty: 60,
    missingDateLines: 1,
    excludedRows: 1,
  },
  excludedRows: [
    {
      rowKey: "A:PO06:10",
      orgCode: "A",
      poNo: "PO06",
      poLine: "10",
      orderedQty: 2000000,
      openQty: 2000000,
      reason: "OPEN_QTY_SANITY_MAX",
    },
  ],
  filters: null,
  resume: { offset: 0, limit: 20, nextOffset: null, total: 2 },
  warnings: [],
};

const KNOWLEDGE = {
  code: CODE,
  state: "READY",
  degraded: false,
  basisState: "VERIFIED",
  warnings: [],
  verifiableFacts: [{ kind: "OBJECT", label: "对象编码", value: CODE }],
  formal: [
    {
      relationId: 1,
      documentKey: "DOC-DEMO-001",
      documentName: "示例逾期口径制度",
      versionId: 7,
      versionLabel: "v1.0",
      effectiveAt: "2026-12-01",
      entityType: "ONTOLOGY_CLASS",
      entityKey: "DWD_PURCHASE_ORDER_DTL",
      relationType: "CONTRACT",
      appliesTo: [CODE],
      basisStatus: "VERIFIED",
      basisReason: null,
      policyVersion: "DOC-DEMO-001:v1.0",
      evidencePath: null,
    },
  ],
  candidates: [
    {
      candidateId: 9,
      documentKey: "DOC-DEMO-002",
      documentName: null,
      entityType: CODE,
      entityKey: "*",
      relationType: "AUDIT_REPORT",
      confidence: 0.8,
      status: "PENDING",
      reason: null,
      reviewHref: "/admin/document-relations-review?candidateId=9",
      blocksFormal: true,
    },
  ],
  conflicts: [],
  coverageNote: "正式依据 = 授权生效关联；候选仅在候选区展示。",
};

const METRIC = {
  code: CODE,
  metricCode: "OVERDUE_LINES",
  state: "READY",
  metric: {
    id: 1,
    kpiCode: "OVERDUE_LINES",
    kpiName: "逾期行数",
    businessDefinition: "承诺交期早于当天且未交大于 0 的行数",
    formula: "COUNT(OPEN_QTY > 0 AND EXP_RCV_DATE < TODAY)",
    numerator: "逾期未交行数",
    denominator: "有效未关闭行数",
    grain: "组织 / 供应商 / 订单行",
    unit: "件",
    dataSource: "THBI",
    status: "PUBLISHED",
    owner: "采购部",
  },
  c4: {
    available: false,
    provider: "P1-04",
    reason: "C4_NOT_DELIVERED",
    requiredContract: ["objectCode", "semanticVersion"],
  },
  source: "LEGACY_PENDING_DELIVERY_QUERY",
  semanticVersion: null,
  filters: null,
  time: { today: "2026-12-14", dateFrom: null, dateTo: null, monthsBack: 12 },
  summary: INSTANCES.summary,
  excludedRows: INSTANCES.excludedRows,
  drilldownPath: "/api/v1/object-knowledge/workbench/PUR_ORDER_DETAIL/instances?overdueOnly=true",
  reason: null,
  warnings: ["C4（P1-04 受控查询）尚未交付"],
};

const EVIDENCE = {
  evidenceId: 5,
  objectCode: CODE,
  sourceType: "DOCUMENT",
  status: "resolved",
  reason: "RESOLVED",
  documentKey: "DOC-DEMO-001",
  versionId: 7,
  segmentId: "b_1_0001",
  locator: {
    kind: "pdf",
    page: 3,
    bbox: [0.1, 0.2, 0.5, 0.4],
    coordSystem: "normalized-0-1-top-left",
    sectionName: "付款条件",
    paragraphNo: 2,
    sheet: null,
    cellRange: null,
    rowStart: null,
    rowEnd: null,
    colStart: null,
    colEnd: null,
    imageSha256: null,
    imageOrdinal: null,
    blockIds: ["b_1_0001"],
    graphics: [],
  },
  contentHash: "p".repeat(64),
  excerpt: null,
  sourcePath: "/api/v1/documents/DOC-DEMO-001/source?versionId=7",
  previewPath: "/api/v1/documents/DOC-DEMO-001/preview?versionId=7&html=1",
  requiresRecheck: true,
};

const WORKBENCH = {
  code: CODE,
  name: "示例采购订单明细",
  description: null,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: [],
  graphLabel: null,
  headerClassId: 1,
  bound: true,
  revision: "demo-rev",
  updatedTime: null,
  classes: [
    {
      id: 1,
      className: "DWD_PURCHASE_ORDER_DTL",
      classAlias: "采购订单明细",
      role: "HEADER",
      sourceTable: "THBI.DWD_PURCHASE_ORDER_DTL",
      objectType: "Transaction",
      objectOwner: "采购部",
      version: 1,
      updatedTime: null,
      sharedWithCount: 1,
      shared: false,
      impactObjectCodes: [],
    },
  ],
  fields: [],
  kpis: [
    {
      id: 1,
      kpiCode: "OVERDUE_LINES",
      kpiName: "逾期行数",
      businessDefinition: "承诺交期早于当天且未交大于 0 的行数",
      formula: "COUNT(OPEN_QTY > 0 AND EXP_RCV_DATE < TODAY)",
      numerator: "逾期未交行数",
      denominator: "有效未关闭行数",
      grain: "组织 / 供应商 / 订单行",
      unit: "件",
      dataSource: "THBI",
      status: "PUBLISHED",
      owner: "采购部",
    },
  ],
  joins: [],
  relations: [],
  siblings: [],
  capabilities: {
    canEditFields: false,
    canQueryInstances: true,
    canPublish: true,
    reasons: [],
  },
};

const USER = {
  id: 1,
  username: "demo.ont04.admin",
  displayName: "演示管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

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
    if (path === "/auth/me") return send(USER);
    if (path === "/branding") {
      return send({
        brandName: "示例平台",
        brandNameEn: "Demo Platform",
        brandShortName: "示例",
        brandTitle: "示例平台 · ONT-04 脱敏演示环境",
      });
    }
    if (path === "/menu-config") return send({ version: "ont04-e2e", sections: [] });
    if (path === "/home/favorites") return send({ codes: [] });
    if (path === "/messages/unread-count") return send({ unreadCount: 0 });
    if (path === "/business-objects") return send([]);
    if (path === "/data-domains") return send([]);
    if (path === "/ontology/classes") return send([]);
    if (path === "/ontology/properties") return send([]);
    if (path === "/object-workbench/modeling-check") {
      return send({ duplicateCodes: [], duplicateClassNames: [], suggestedCode: null });
    }
    if (path === `/object-workbench/${CODE}`) return send(WORKBENCH);
    if (path === `/object-knowledge/workbench/${CODE}/instances`) return send(INSTANCES);
    if (path === `/object-knowledge/workbench/${CODE}/knowledge`) return send(KNOWLEDGE);
    if (path === `/object-knowledge/workbench/${CODE}/metrics/OVERDUE_LINES`) {
      return send(METRIC);
    }
    if (path === `/object-knowledge/workbench/${CODE}/evidence/5`) return send(EVIDENCE);
    return send([]);
  });
}

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.evaluate((user) => {
    window.localStorage.setItem(
      "qa-system-auth",
      JSON.stringify({
        state: {
          token: "ont04-e2e-token",
          user,
          mustChangePassword: false,
          rememberMe: false,
        },
        version: 0,
      }),
    );
  }, USER);
}

test.describe("ONT-04 实例与知识面板", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("渐进查看实例 → 指标 → 制度依据 → 证据定位（脱敏截图）", async ({ page }) => {
    await mockBackend(page);
    await login(page);
    await page.goto(`/business-objects/${CODE}`);

    const tab = page.getByRole("button", { name: "实例与知识" });
    await expect(tab).toBeVisible();
    await tab.click();

    await expect(page.getByTestId("ont04-instance-summary")).toBeVisible();
    await expect(page.getByTestId("ont04-excluded-rows")).toContainText("PO06-10");
    await page.getByRole("button", { name: /查看行 A:PO01:10 的详情/ }).click();
    await expect(page.getByText("实例行详情")).toBeVisible();

    await page.getByRole("button", { name: "查看指标解释" }).click();
    await expect(page.getByTestId("ont04-c4-blocked")).toBeVisible();
    await expect(page.getByText("C4_NOT_DELIVERED", { exact: false })).toBeVisible();

    await page.getByRole("button", { name: "加载制度依据" }).click();
    await expect(page.getByText("示例逾期口径制度")).toBeVisible();
    await expect(page.getByText("AUDIT_REPORT")).toBeVisible();

    await page.getByLabel("证据 ID").fill("5");
    await page.getByRole("button", { name: "定位证据" }).click();
    await expect(page.getByText("normalized-0-1-top-left")).toBeVisible();

    mkdirSync(EVIDENCE_DIR, { recursive: true });
    await page.screenshot({
      path: resolve(EVIDENCE_DIR, "object-knowledge-panel.png"),
      fullPage: true,
    });
  });
});
