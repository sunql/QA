/**
 * V1.5.2 C5 · ONT-10 —— 本体草稿管理与审批发布闭环（浏览器层自包含 mock）。
 *
 * 覆盖：
 * 1) 管理员经深链 /ontology?tab=drafts&draftKey=ont08-7 打开草稿管理：
 *    查看分组变更 → 预检（只读）→ 批准（仍显示「已批准、待发布」）→
 *    显式发布（版本号校验、回执 releaseId/manifestHash）→ 投影分栏 →
 *    只重放指定目标 GRAPH 两次（请求体始终仅包含 GRAPH）→ 定位语义版本链接；
 * 2) 普通用户：可看详情与预检，但**不渲染**任何写按钮；
 * 3) 窄屏（390×844）：页面无横向溢出，可完成关键交互；并保存脱敏截图证据。
 *
 * ⚠️ 本 spec 在浏览器层拦截 /api/v1（不连真实后端/DB，不造生产数据）；
 * 真实 PG + 完整 API 链路证据见 backend/app/tests/integration/test_v152_int02_projection.py
 * 与 Harness/changes/2026-12-27-v152-ont-10/verification.md。真实环境浏览器联验
 * 因本地无启用了草稿开关的隔离后端，登记为「待验」。
 */
import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { mockApi } from "./support/mockApi";
import { ok } from "./support/mockShared";

const EVIDENCE_DIR = resolve(
  dirname(fileURLToPath(import.meta.url)),
  "../../Harness/changes/2026-12-27-v152-ont-10/evidence",
);

const FAKE_TOKEN = "fake-token-for-e2e-ont10";

const ADMIN_USER = {
  id: 1,
  username: "ont10.admin",
  displayName: "草稿管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: ["dept-a"],
  tenantId: "default",
  lastLoginAt: null,
};

const READONLY_USER = {
  ...ADMIN_USER,
  id: 2,
  username: "ont10.viewer",
  displayName: "只读用户",
  roles: ["analyst"],
};

interface DraftMockState {
  status: string;
  releaseId: number | null;
  replayBodies: { targets?: string[] }[];
  preflightBodies: Record<string, unknown>[];
  approveCalls: number;
  publishCalls: { version?: string }[];
  graphAttempts: number;
}

function draftItems(status: string) {
  return [
    {
      id: 1,
      itemOrder: 1,
      kind: "CLASS",
      operation: "CREATE",
      targetId: null,
      payload: { className: "C5NewClass" },
      baseDigest: "a".repeat(64),
      baseReleaseId: 3,
      candidateDigest: status === "DRAFT" ? null : "b".repeat(64),
      status,
      createdBy: "ont10.admin",
      reviewedBy: status === "DRAFT" ? null : "ont10.admin",
      publishedAt: status === "PUBLISHED" ? "2026-12-27T10:00:00Z" : null,
    },
    {
      id: 2,
      itemOrder: 2,
      kind: "PROPERTY",
      operation: "UPDATE",
      targetId: 11,
      payload: { propertyAlias: "约定交期" },
      baseDigest: "c".repeat(64),
      baseReleaseId: 3,
      candidateDigest: status === "DRAFT" ? null : "d".repeat(64),
      status,
      createdBy: "ont10.admin",
      reviewedBy: status === "DRAFT" ? null : "ont10.admin",
      publishedAt: status === "PUBLISHED" ? "2026-12-27T10:00:00Z" : null,
    },
    {
      id: 3,
      itemOrder: 3,
      kind: "SEMANTIC_RELATION",
      operation: "DELETE",
      targetId: 5,
      payload: { sourceClassName: "Supplier", targetClassName: "Order" },
      baseDigest: "e".repeat(64),
      baseReleaseId: 3,
      candidateDigest: status === "DRAFT" ? null : "f".repeat(64),
      status,
      createdBy: "ont10.admin",
      reviewedBy: status === "DRAFT" ? null : "ont10.admin",
      publishedAt: status === "PUBLISHED" ? "2026-12-27T10:00:00Z" : null,
    },
  ];
}

function draftBody(state: DraftMockState) {
  return {
    draftKey: "ont08-7",
    status: state.status,
    baseReleaseId: 3,
    createdBy: "ont10.admin",
    createdTime: "2026-12-27T09:00:00Z",
    items: draftItems(state.status),
    releaseId: state.releaseId,
    releaseIdConflict: false,
    sourceType: "AI_MODELING",
    sourceRef: "candidate:7",
  };
}

function projectionsBody(state: DraftMockState) {
  return [
    {
      target: "DOCUMENT_RELATION",
      status: "OK",
      attempts: 1,
      lastError: null,
      sourceDigest: "1".repeat(64),
      objectKeys: [],
    },
    {
      target: "SEMANTIC_RELATION",
      status: "OK",
      attempts: 1,
      lastError: null,
      sourceDigest: "2".repeat(64),
      objectKeys: [],
    },
    {
      target: "GRAPH",
      status: state.graphAttempts > 0 ? "OK" : "FAILED",
      attempts: state.graphAttempts,
      lastError: state.graphAttempts > 0 ? null : "RuntimeError: neo4j down password=***",
      sourceDigest: "3".repeat(64),
      objectKeys: ["class:C5NewClass"],
    },
    {
      target: "VECTOR",
      status: "PENDING",
      attempts: 0,
      lastError: null,
      sourceDigest: null,
      objectKeys: [],
    },
  ];
}

async function loginAs(page: Page, user: typeof ADMIN_USER | typeof READONLY_USER): Promise<void> {
  await page.addInitScript(
    (data: { key: string; value: string }) => {
      window.localStorage.setItem(data.key, data.value);
    },
    {
      key: "qa-system-auth",
      value: JSON.stringify({
        state: { token: FAKE_TOKEN, user, mustChangePassword: false, rememberMe: false },
        version: 0,
      }),
    },
  );
}

async function installMocks(
  page: Page,
  user: typeof ADMIN_USER | typeof READONLY_USER,
): Promise<DraftMockState> {
  const state: DraftMockState = {
    status: "DRAFT",
    releaseId: null,
    replayBodies: [],
    preflightBodies: [],
    approveCalls: 0,
    publishCalls: [],
    graphAttempts: 0,
  };
  await mockApi(page);
  await page.route("**/api/v1/menu-config", (route: Route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ok({ sections: [] })) }),
  );
  await page.route("**/api/v1/auth/me", (route: Route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ok(user)) }),
  );
  await page.route("**/api/v1/ontology/classes**", (route: Route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ok([])) }),
  );
  await page.route("**/api/v1/knowledge-drafts**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(ok(body)) });

    if (method === "GET" && path === "/knowledge-drafts") {
      return json([draftBody(state)]);
    }
    if (method === "GET" && path === "/knowledge-drafts/ont08-7") {
      return json(draftBody(state));
    }
    if (method === "POST" && path === "/knowledge-drafts/preflight") {
      state.preflightBodies.push(request.postDataJSON() as Record<string, unknown>);
      return json({
        protocolVersion: "v152-int02/1.0",
        ok: false,
        issues: [
          {
            code: "STALE_REVISION",
            message: "基线摘要与当前生效行不一致",
            severity: "error",
            field: "baseDigest",
            fixHint: "刷新后重新编辑",
            itemOrder: 1,
          },
        ],
      });
    }
    if (method === "POST" && path === "/knowledge-drafts/ont08-7/approve") {
      state.approveCalls += 1;
      state.status = "APPROVED";
      return json(draftBody(state));
    }
    if (method === "POST" && path === "/knowledge-drafts/ont08-7/publish") {
      const body = request.postDataJSON() as { version?: string };
      state.publishCalls.push(body);
      state.status = "PUBLISHED";
      state.releaseId = 9;
      return json({
        draftKey: "ont08-7",
        releaseId: 9,
        version: body.version ?? "",
        manifestHash: "9".repeat(64),
        previousReleaseId: 3,
        projections: [
          { target: "DOCUMENT_RELATION", status: "OK" },
          { target: "SEMANTIC_RELATION", status: "OK" },
          { target: "GRAPH", status: "FAILED" },
          { target: "VECTOR", status: "PENDING" },
        ],
      });
    }
    if (method === "GET" && path === "/knowledge-drafts/releases/9/projections") {
      return json(projectionsBody(state));
    }
    if (method === "POST" && path === "/knowledge-drafts/releases/9/projections/replay") {
      const body = request.postDataJSON() as { targets?: string[] };
      state.replayBodies.push(body);
      if ((body.targets ?? []).includes("GRAPH")) state.graphAttempts += 1;
      return json(projectionsBody(state));
    }
    return route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({ success: false, data: null, error: `unhandled ${method} ${path}` }),
    });
  });
  return state;
}

test("管理员：深链进入草稿管理 → 批准 → 显式发布 → 单目标重放两次", async ({ page }) => {
  await loginAs(page, ADMIN_USER);
  const state = await installMocks(page, ADMIN_USER);
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.goto("/ontology?tab=drafts&draftKey=ont08-7");
  await expect(page.getByTestId("draft-management-intro")).toBeVisible();
  await expect(page.getByTestId("draft-changes-panel")).toBeVisible();
  await expect(page.getByText("草稿·待审批").first()).toBeVisible();
  // 基线 ≠ 结果版本：分栏标签可见；发布前未记录
  await expect(page.getByText("创建时基线版本（baseReleaseId）").first()).toBeVisible();
  await expect(page.getByText("发布产生的版本（releaseId）")).toBeVisible();

  // 预检（只读）显示问题定位
  await page.getByTestId("draft-preflight-button").click();
  await expect(page.getByTestId("draft-preflight-issues")).toBeVisible();
  await expect(page.getByText("STALE_REVISION")).toBeVisible();
  expect(state.publishCalls).toHaveLength(0);

  // 批准：仍显示「已批准、待发布」，不会自动生效
  await page.getByTestId("draft-approve-button").click();
  await page.getByRole("button", { name: /确\s*定/ }).click();
  await expect(page.getByText("已批准、待发布").first()).toBeVisible();
  await expect(page.getByTestId("draft-publish-button")).toBeEnabled();
  expect(state.approveCalls).toBe(1);

  // 显式发布：版本号未填时禁用；填写后提交一次
  await page.getByTestId("draft-publish-button").click();
  await expect(page.getByTestId("draft-publish-submit")).toBeDisabled();
  await page.getByTestId("draft-publish-version").fill("ont-v2-e2e");
  await expect(page.getByTestId("draft-publish-submit")).toBeEnabled();
  await page.getByTestId("draft-publish-submit").click();
  const receipt = page.getByTestId("draft-publish-receipt");
  await expect(receipt).toBeVisible();
  await expect(receipt).toContainText("#9");
  await expect(receipt).toContainText("ont-v2-e2e");
  expect(state.publishCalls).toEqual([{ version: "ont-v2-e2e" }]);

  // 投影分栏 + 只重放指定目标两次
  await expect(page.getByTestId("draft-projections-panel")).toBeVisible();
  await expect(page.getByText("失败 FAILED")).toBeVisible();
  await expect(page.getByTestId("draft-replay-submit")).toBeDisabled();
  await page.getByTestId("draft-replay-target-GRAPH").check();
  await page.getByTestId("draft-replay-submit").click();
  await page.getByRole("button", { name: /确\s*定/ }).click();
  await expect.poll(() => state.replayBodies.length).toBe(1);
  await page.getByTestId("draft-replay-submit").click();
  await page.getByRole("button", { name: /确\s*定/ }).click();
  await expect.poll(() => state.replayBodies.length).toBe(2);
  for (const body of state.replayBodies) {
    expect(body.targets).toEqual(["GRAPH"]);
  }
  expect(state.graphAttempts).toBe(2);

  // 定位正式版本链接
  await expect(page.getByTestId("draft-locate-release")).toHaveAttribute(
    "href",
    "/semantic-release?releaseId=9",
  );

  // 脱敏截图证据（mock 数据，不含真实凭据）
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  await page.screenshot({ path: resolve(EVIDENCE_DIR, "e2e-ont10-detail.png"), fullPage: false });
});

test("普通用户：可看详情与预检，但不渲染写按钮", async ({ page }) => {
  await loginAs(page, READONLY_USER);
  await installMocks(page, READONLY_USER);
  await page.goto("/ontology?tab=drafts&draftKey=ont08-7");
  await expect(page.getByTestId("draft-changes-panel")).toBeVisible();
  await expect(page.getByTestId("draft-preflight-action")).toBeVisible();
  await expect(page.getByTestId("draft-approve-button")).toHaveCount(0);
  await expect(page.getByTestId("draft-reject-button")).toHaveCount(0);
  await expect(page.getByTestId("draft-revoke-button")).toHaveCount(0);
  await expect(page.getByTestId("draft-publish-button")).toHaveCount(0);
  await expect(page.getByTestId("draft-replay-submit")).toHaveCount(0);
});

test("窄屏 390×844：无页面横向溢出，关键操作可用", async ({ page }) => {
  await loginAs(page, ADMIN_USER);
  await installMocks(page, ADMIN_USER);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/ontology?tab=drafts&draftKey=ont08-7");
  await expect(page.getByTestId("draft-changes-panel")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(2);
  // 键盘可聚焦到关键按钮
  await page.getByTestId("draft-preflight-button").focus();
  await expect(page.getByTestId("draft-preflight-button")).toBeFocused();
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  await page.screenshot({ path: resolve(EVIDENCE_DIR, "e2e-ont10-narrow.png"), fullPage: false });
});
