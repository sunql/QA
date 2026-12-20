/**
 * P1-08 AI 应用管理 E2E 冒烟（浏览器层自包含 mock，不连真实后端/DB）。
 *
 * 覆盖：卡片列表 → 详情 → 校验结果 → 灰度受众 → 发布 409 冲突提示 → 版本差异 →
 * 操作历史 → 窄屏；留脱敏截图与 mock 网络响应证据。
 */
import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const DELIVERABLES_DIR = resolve(
  dirname(fileURLToPath(import.meta.url)),
  "../../Harness/changes/2026-12-20-v14-p108/deliverables",
);

const USER = {
  id: 1,
  username: "p108.admin",
  displayName: "应用管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: ["A"],
  tenantId: "default",
  lastLoginAt: null,
};

const SUMMARY = {
  appKey: "procurement-readonly",
  name: "采购只读问答",
  description: "采购只读演示应用",
  organizationScope: null,
  owner: "p108-admin",
  status: "ACTIVE",
  revision: 3,
  activeVersionNo: 1,
  grayVersionNo: null,
  latestVersionNo: 2,
  latestValidationStatus: "VALID",
  createdTime: "2026-12-20T00:00:00+00:00",
};

const VALIDATION_OK = {
  valid: true,
  manifestDigest: "a".repeat(64),
  candidateDigest: "b".repeat(64),
  checkedAt: "2026-12-20T00:00:00+00:00",
  errors: [],
  warnings: [],
};

const DETAIL = {
  ...SUMMARY,
  versions: [
    {
      id: 1,
      versionNo: 1,
      parentVersionId: null,
      status: "PUBLISHED",
      manifest: {},
      manifestDigest: "a".repeat(64),
      validationStatus: "VALID",
      validatedDigest: "a".repeat(64),
      validationResult: VALIDATION_OK,
      changeReason: "初始版本",
      createdBy: "p108-admin",
      createdTime: "2026-12-20T00:00:00+00:00",
      publishedBy: "p108-admin",
      publishedTime: "2026-12-20T00:10:00+00:00",
      retiredBy: null,
      retiredTime: null,
      revision: 1,
    },
    {
      id: 2,
      versionNo: 2,
      parentVersionId: 1,
      status: "VALIDATED",
      manifest: {},
      manifestDigest: "c".repeat(64),
      validationStatus: "VALID",
      validatedDigest: "c".repeat(64),
      validationResult: { ...VALIDATION_OK, manifestDigest: "c".repeat(64) },
      changeReason: "灰度候选",
      createdBy: "p108-admin",
      createdTime: "2026-12-20T00:20:00+00:00",
      publishedBy: null,
      publishedTime: null,
      retiredBy: null,
      retiredTime: null,
      revision: 1,
    },
  ],
  grants: [
    {
      id: 1,
      subjectType: "ROLE",
      subjectKey: "P108_PROC_VIEWER",
      permission: "READ",
      createdBy: "p108-admin",
      createdTime: "2026-12-20T00:00:00+00:00",
    },
  ],
};

const INVALID_DETAIL = {
  ...DETAIL,
  versions: [
    DETAIL.versions[0],
    {
      ...DETAIL.versions[1],
      status: "DRAFT",
      validationStatus: "INVALID",
      validatedDigest: null,
      validationResult: {
        valid: false,
        manifestDigest: "c".repeat(64),
        candidateDigest: "d".repeat(64),
        checkedAt: "2026-12-20T00:00:00+00:00",
        errors: [
          {
            field: "semanticRelease.items[0].releaseId",
            reason: "SEMANTIC_RELEASE_NOT_FOUND",
            message: "语义发布 99999999 不存在",
            fixEntry: "选择已存在且已发布的语义发布版本",
          },
        ],
        warnings: [],
      },
    },
  ],
};

interface MockState {
  detail: typeof DETAIL;
  requests: Array<{ method: string; path: string; status: number; body: unknown }>;
  list: typeof SUMMARY[];
}

function envelope(data: unknown): Record<string, unknown> {
  return { success: true, data, error: null, timestamp: new Date().toISOString() };
}

async function mockBackend(page: Page, state: MockState): Promise<void> {
  await page.route("**/api/v1/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = request.method();
    const send = async (status: number, payload: unknown) => {
      state.requests.push({
        method,
        path,
        status,
        body: status < 400 ? payload : payload,
      });
      await route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(payload),
      });
    };
    if (path === "/auth/me") return send(200, envelope(USER));
    if (path === "/branding") {
      return send(
        200,
        envelope({
          brandName: "示例平台",
          brandNameEn: "Demo Platform",
          brandShortName: "示例",
          brandTitle: "示例平台 · P1-08 脱敏演示",
        }),
      );
    }
    if (path === "/menu-config") return send(200, envelope({ version: "p108-e2e", sections: [] }));
    if (path === "/home/favorites") return send(200, envelope({ codes: [] }));
    if (path === "/messages/unread-count") return send(200, envelope({ unreadCount: 0 }));
    if (method === "GET" && path === "/ai-applications") {
      return send(200, envelope(state.list));
    }
    if (method === "GET" && path === "/ai-applications/procurement-readonly") {
      return send(200, envelope(state.detail));
    }
    if (method === "GET" && path === "/ai-applications/procurement-readonly/diff") {
      return send(
        200,
        envelope({
          fromVersionNo: 1,
          toVersionNo: 2,
          fromDigest: "a".repeat(64),
          toDigest: "c".repeat(64),
          changes: [
            { path: "promptTemplates.items", before: [{ version: 1 }], after: [{ version: 2 }] },
          ],
        }),
      );
    }
    if (method === "GET" && path === "/ai-applications/procurement-readonly/history") {
      return send(
        200,
        envelope([
          {
            id: 12,
            eventType: "ai_application_updated",
            action: "published",
            actor: "p108-admin",
            createdAt: "2026-12-20T00:10:00+00:00",
            payload: {},
          },
        ]),
      );
    }
    if (
      method === "POST" &&
      path === "/ai-applications/procurement-readonly/versions/2/gray"
    ) {
      state.detail = {
        ...state.detail,
        revision: 4,
        grayVersionNo: 2,
        grayAudience: { roles: [], userIds: ["p108-proc"], organizations: [] },
      };
      state.list = [{ ...state.list[0], revision: 4, grayVersionNo: 2 }];
      return send(200, envelope(state.detail));
    }
    if (
      method === "POST" &&
      path === "/ai-applications/procurement-readonly/versions/2/publish"
    ) {
      return send(409, {
        success: false,
        data: null,
        error: "修订号冲突，请刷新后重试",
        detail: null,
        details: { code: "REVISION_CONFLICT", currentRevision: 4 },
      });
    }
    return send(200, envelope([]));
  });
}

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.evaluate((user) => {
    window.localStorage.setItem(
      "qa-system-auth",
      JSON.stringify({
        state: {
          token: "p108-e2e-token",
          user,
          mustChangePassword: false,
          rememberMe: false,
        },
        version: 0,
      }),
    );
  }, USER);
}

test.describe("P1-08 AI 应用管理", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("卡片 → 详情 → 校验 → 差异 → 历史（脱敏截图与网络响应）", async ({ page }) => {
    const state: MockState = {
      detail: DETAIL as typeof DETAIL,
      requests: [],
      list: [SUMMARY],
    };
    await mockBackend(page, state);
    await login(page);
    await page.goto("/admin/ai-applications");

    await expect(page.getByRole("heading", { name: "AI 应用管理" })).toBeVisible();
    await expect(page.getByTestId("ai-app-card-procurement-readonly")).toBeVisible();
    await expect(page.getByText("采购只读问答")).toBeVisible();

    await page.getByRole("button", { name: "查看详情" }).click();
    await expect(page.getByTestId("ai-app-detail")).toBeVisible();
    await expect(page.getByTestId("ai-validation-result")).toContainText("校验通过");

    await page.getByTestId("ai-app-diff-open").click();
    await expect(page.getByRole("dialog")).toContainText("promptTemplates.items");
    await page.getByRole("dialog").locator(".ant-modal-close").click();
    await expect(page.getByRole("dialog")).toHaveCount(0);

    await page.getByTestId("ai-app-history-open").click();
    await expect(page.getByRole("dialog")).toContainText("published");
    await page.getByRole("dialog").locator(".ant-modal-close").click();
    await expect(page.getByRole("dialog")).toHaveCount(0);

    mkdirSync(DELIVERABLES_DIR, { recursive: true });
    await page.screenshot({
      path: resolve(DELIVERABLES_DIR, "p1-08-ai-applications.png"),
      fullPage: true,
    });
    writeFileSync(
      resolve(DELIVERABLES_DIR, "p1-08-e2e-evidence.json"),
      JSON.stringify(
        {
          note: "浏览器层 mock 响应（非真实后端执行）；真实后端证据见 verification.md 集成测试",
          capturedAt: new Date().toISOString(),
          requests: state.requests,
        },
        null,
        2,
      ),
    );
  });

  test("灰度受众 → 发布 409 冲突提示并刷新", async ({ page }) => {
    const state: MockState = {
      detail: DETAIL as typeof DETAIL,
      requests: [],
      list: [SUMMARY],
    };
    await mockBackend(page, state);
    await login(page);
    await page.goto("/admin/ai-applications");
    await page.getByRole("button", { name: "查看详情" }).click();

    const detail = page.getByTestId("ai-app-detail");
    const v2Row = detail.locator("tr", { hasText: "v2" });
    await v2Row.getByRole("button", { name: /灰\s*度/ }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByPlaceholder("用户（逗号分隔）").fill("p108-proc");
    await dialog.getByRole("button", { name: "确认灰度" }).click();
    await expect(detail).toContainText(/灰度版本\s*2/);

    const publishRow = detail.locator("tr", { hasText: "v2" });
    await publishRow.getByRole("button", { name: /发\s*布/ }).click();
    await expect(page.getByRole("alert").filter({ hasText: "修订号冲突" })).toBeVisible();
  });

  test("校验失败定位与窄屏布局（脱敏截图）", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const state: MockState = {
      detail: INVALID_DETAIL as unknown as typeof DETAIL,
      requests: [],
      list: [{ ...SUMMARY, latestValidationStatus: "INVALID" }],
    };
    await mockBackend(page, state);
    await login(page);
    await page.goto("/admin/ai-applications");

    await page.getByRole("button", { name: "查看详情" }).click();
    await expect(page.getByTestId("ai-app-detail")).toBeVisible();
    await page.getByTestId("ai-action-view-2").click();
    await expect(page.getByTestId("ai-validation-result")).toContainText(
      "semanticRelease.items[0].releaseId",
    );
    await expect(page.getByTestId("ai-validation-result")).toContainText(
      "SEMANTIC_RELEASE_NOT_FOUND",
    );
    mkdirSync(DELIVERABLES_DIR, { recursive: true });
    await page.screenshot({
      path: resolve(DELIVERABLES_DIR, "p1-08-ai-applications-narrow.png"),
      fullPage: true,
    });
  });
});
