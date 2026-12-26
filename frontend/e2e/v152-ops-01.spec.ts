/**
 * V1.5.2 · D3 OPS-01 —— 跨组织运营视图 / 导出 / 反馈追踪（浏览器层自包含 mock）。
 *
 * 覆盖：
 * 1) 管理员打开 /ops-dashboard：看得到全部执行、降级状态未知单列、导出 CSV 发出请求；
 * 2) 受限运营账号（analyst）打开 /ops-dashboard：只看得到本人执行；导出内容只含本人
 *    （跨组织执行不出现）——对应任务书「补跨组织浏览器用例」；
 * 3) 管理员在 /retrieval-evals 打开「追溯」弹窗：展示反馈 → 问题 → 原题的标识与链接，
 *    直接链接 / 刷新后仍可复现（无需从菜单点击）。
 *
 * ⚠️ 本 spec 使用浏览器层 mock（不连真实后端/DB）；真实 PG 权限与撤权证据见
 * `Harness/changes/2026-12-27-v152-ops-01/verification.md` 的集成用例。
 */
import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const DELIVERABLES_DIR = resolve(
  dirname(fileURLToPath(import.meta.url)),
  "../../Harness/changes/2026-12-27-v152-ops-01/deliverables",
);

interface Identity {
  username: string;
  displayName: string;
  roles: string[];
}

const ADMIN: Identity = {
  username: "ops-admin",
  displayName: "运营管理员",
  roles: ["admin"],
};

const ANALYST: Identity = {
  username: "ops-analyst",
  displayName: "受限运营",
  roles: ["analyst"],
};

function authUser(identity: Identity) {
  return {
    id: 1,
    username: identity.username,
    displayName: identity.displayName,
    email: null,
    enabled: true,
    mustChangePassword: false,
    roles: identity.roles,
    organizations: ["IT"],
    tenantId: "default",
    lastLoginAt: null,
  };
}

const EXEC_OWN = {
  executionId: "exec-own",
  sessionId: "s-own",
  userId: "ops-analyst",
  occurredAt: "2026-12-27T01:00:00Z",
  classification: "ANSWERED",
  latencyMs: 120,
  hasSql: true,
  hasCitations: false,
  routingLayer: "L2",
  semanticReleaseId: null,
  applicationId: 1,
  appKey: "proc",
  versionNo: 1,
  runStatus: "SUCCEEDED",
  errorCode: null,
  modelCallCount: 1,
  primaryModel: "m-1",
  totalTokens: 100,
  totalCost: "0.010000",
  degraded: null,
  degradationKnown: false,
  degradationReasons: [],
};

const EXEC_OTHER = {
  ...EXEC_OWN,
  executionId: "exec-other",
  sessionId: "s-other",
  userId: "ops-other",
  classification: "DEGRADED",
  degraded: true,
  degradationKnown: true,
  degradationReasons: ["UNIFIED_QUERY_NOT_BOUND"],
};

function metric(key: string, value: number | null, unit: string | null = null) {
  return {
    key,
    label: key,
    numerator: null,
    denominator: null,
    value,
    unit,
    state: value === null ? "NO_DATA" : "OK",
  };
}

const METRICS = [
  metric("questionCount", 2),
  metric("activeUsers", 2),
  metric("noAnswerCount", 0),
  metric("cancelledCount", 0),
  metric("degradedCount", 1),
  metric("degradationKnownCount", 1),
  metric("degradationUnknownCount", 1),
  metric("retrievalHitRate", 0, "%"),
  metric("sqlSuccessRate", null, "%"),
  metric("responseTimeP95Ms", null, "ms"),
  metric("totalTokens", 200),
  metric("totalCost", 0.02, "USD"),
];

const SUMMARY = {
  generatedAt: "2026-12-27T02:00:00Z",
  window: {
    hours: 24,
    since: "2026-12-26T02:00:00Z",
    until: "2026-12-27T02:00:00Z",
  },
  severity: { queue: "ok", failure: "ok", recall: "ok" },
  queue: {
    active: 1,
    byState: { QUEUED: 1 },
    oldestQueuedSeconds: 5,
    byStage: [
      {
        stage: "parse",
        kind: "document",
        queued: 1,
        leased: 0,
        running: 0,
        active: 1,
        oldestQueuedSeconds: 5,
      },
    ],
    waitByStageKind: [],
  },
  timing: {
    queueWait: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
    parse: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
    index: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
    jobTotal: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
    endToEnd: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
  },
  failures: { byStage: [], byErrorCode: [], runLevel: { parse: [], index: [] } },
  review: {
    blocks: { reviewed: 0, total: 0, rate: null, byStatus: {} },
    clauseCandidates: {
      reviewed: 0,
      total: 0,
      rate: null,
      accepted: 0,
      acceptanceRate: null,
      byStatus: {},
    },
    workInstruction: {
      graphicRelations: { reviewed: 0, total: 0, rate: null },
      graphicEvidence: { reviewed: 0, total: 0, rate: null },
      workbookIssues: { reviewed: 0, total: 0, rate: null },
    },
  },
  evidence: {
    documents: { applicable: 0, withAccepted: 0, aiReady: 0, rate: null },
    clauses: { accepted: 0, reviewed: 0, rate: null },
  },
  recall: null,
  dataNotes: [],
};

interface MockState {
  identity: Identity;
  requests: Array<{ method: string; path: string; status: number }>;
  exportBodies: string[];
}

function envelope(data: unknown) {
  return { success: true, data, error: null, timestamp: "2026-12-27T02:00:00Z" };
}

async function mockBackend(page: Page, state: MockState): Promise<void> {
  await page.route("**/api/v1/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = request.method();
    const send = async (status: number, payload: unknown) => {
      state.requests.push({ method, path, status });
      await route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(payload),
      });
    };
    const isAdmin = state.identity.roles.includes("admin");
    const rows = isAdmin ? [EXEC_OWN, EXEC_OTHER] : [EXEC_OWN];

    if (path === "/auth/me") return send(200, envelope(authUser(state.identity)));
    if (path === "/branding") {
      return send(
        200,
        envelope({
          brandName: "示例平台",
          brandNameEn: "Demo Platform",
          brandShortName: "示例",
          brandTitle: "示例平台 · V1.5.2 OPS-01",
        }),
      );
    }
    if (path === "/menu-config") return send(200, envelope({ version: "e2e", sections: [] }));
    if (path === "/home/favorites") return send(200, envelope({ codes: [] }));
    if (path === "/messages/unread-count") {
      return send(200, envelope({ unreadCount: 0 }));
    }
    if (method === "GET" && path.startsWith("/ops-dashboard/summary")) {
      return send(200, envelope(SUMMARY));
    }
    if (method === "GET" && path === "/ops-metrics/summary") {
      return send(
        200,
        envelope({
          dimension: "none",
          generatedAt: "2026-12-27T02:00:00Z",
          state: "OK",
          reason: null,
          executionCount: rows.length,
          groups: [
            {
              dimension: "none",
              dimensionValue: null,
              executionCount: rows.length,
              metrics: METRICS,
            },
          ],
          metricDictionary: [],
        }),
      );
    }
    if (method === "GET" && path === "/ops-metrics/executions") {
      return send(
        200,
        envelope({
          generatedAt: "2026-12-27T02:00:00Z",
          state: "OK",
          reason: null,
          total: rows.length,
          offset: 0,
          limit: 50,
          rows,
        }),
      );
    }
    if (method === "GET" && path === "/ops-metrics/export") {
      const csv = [
        `scope,${isAdmin ? "admin" : "self"}`,
        "executionId,userId,classification,degraded,degradationKnown",
        ...rows.map(
          (row) =>
            `${row.executionId},${row.userId},${row.classification},${row.degraded},${row.degradationKnown}`,
        ),
      ].join("\n");
      state.requests.push({ method, path, status: 200 });
      state.exportBodies.push(csv);
      await route.fulfill({
        status: 200,
        contentType: "text/csv; charset=utf-8",
        headers: { "Cache-Control": "no-store" },
        body: csv,
      });
      return;
    }
    if (method === "GET" && path === "/retrieval-evals") {
      return send(200, envelope([]));
    }
    if (method === "GET" && path === "/ops-feedback/official-samples") {
      return send(
        200,
        envelope({ approvedCaseCount: 1, officialSampleCount: 1, pendingCaseCount: 0 }),
      );
    }
    if (method === "GET" && path === "/ops-feedback/cases") {
      return send(
        200,
        envelope({
          total: 1,
          offset: 0,
          limit: 50,
          rows: [
            {
              id: 11,
              sampleKey: "exec-own",
              executionId: "exec-own",
              sessionId: "s-own",
              feedbackId: 5,
              rating: "down",
              reasonCode: "WRONG_METRIC",
              state: "ATTRIBUTED",
              attribution: "DATA_QUALITY",
              attributionNote: null,
              arbitration: null,
              arbitrationNote: null,
              ownerPackage: "B-数据线",
              firstFailureNote: "首个失败：逾期口径错算",
              replayOfCaseId: null,
              replayExecutionId: null,
              approvedAt: null,
              closedAt: null,
              actor: "ops-admin",
              createdAt: "2026-12-27T01:10:00Z",
              updatedAt: "2026-12-27T01:20:00Z",
            },
          ],
        }),
      );
    }
    if (method === "GET" && path === "/ops-feedback/cases/11/trace") {
      return send(
        200,
        envelope({
          protocolVersion: "ops01-feedback-trace/v1",
          caseId: 11,
          state: "ATTRIBUTED",
          identifiers: {
            sampleKey: "exec-own",
            questionKey: "exec-own",
            feedbackId: 5,
            executionId: "exec-own",
            sessionId: "s-own",
            runId: "run-own",
            answerObjectKey: "answer:exec-own",
            replayExecutionId: null,
          },
          attribution: {
            attribution: "DATA_QUALITY",
            ownerPackage: "B-数据线",
            firstFailureNote: "首个失败：逾期口径错算",
          },
          degradation: { known: false, degraded: null, reasons: [] },
          linkedIssues: [
            {
              id: 42,
              ruleKey: "ANSWER_EVIDENCE_MISSING",
              status: "OPEN",
              title: "回答结论缺少证据绑定",
              versionKey: "v1",
              owner: "IT",
            },
          ],
          navigation: {
            feedbackPath: "/retrieval-evals",
            qualityPath: "/data-quality?tab=governanceQuality",
            originalExecutionId: "exec-own",
          },
        }),
      );
    }
    return send(200, envelope([]));
  });
}

async function login(page: Page, identity: Identity): Promise<void> {
  await page.goto("/login");
  await page.evaluate((user) => {
    window.localStorage.setItem(
      "qa-system-auth",
      JSON.stringify({
        state: {
          token: "v152-ops01-e2e-token",
          user,
          mustChangePassword: false,
          rememberMe: false,
        },
        version: 0,
      }),
    );
  }, authUser(identity));
}

test.describe("V1.5.2 · OPS-01 跨组织运营视图与导出", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("管理员看到全量执行、降级未知单列与导出请求", async ({ page }) => {
    const state: MockState = { identity: ADMIN, requests: [], exportBodies: [] };
    await mockBackend(page, state);
    await login(page, ADMIN);
    await page.goto("/ops-dashboard");

    await expect(page.getByText("AI 运营指标")).toBeVisible();
    await expect(page.getByText("exec-own")).toBeVisible();
    await expect(page.getByText("exec-other")).toBeVisible();
    await expect(page.getByText("降级状态未知")).toBeVisible();

    await page.getByRole("button", { name: "导出 CSV" }).click();
    await expect
      .poll(() => state.requests.some((item) => item.path === "/ops-metrics/export"))
      .toBe(true);
    expect(state.exportBodies[0]).toContain("scope,admin");
    expect(state.exportBodies[0]).toContain("exec-other");
  });

  test("受限运营账号只看本人执行且导出不含跨组织执行", async ({ page }) => {
    const state: MockState = { identity: ANALYST, requests: [], exportBodies: [] };
    await mockBackend(page, state);
    await login(page, ANALYST);
    await page.goto("/ops-dashboard");

    await expect(page.getByText("exec-own")).toBeVisible();
    await expect(page.getByText("exec-other")).toHaveCount(0);

    await page.getByRole("button", { name: "导出 CSV" }).click();
    await expect
      .poll(() => state.requests.some((item) => item.path === "/ops-metrics/export"))
      .toBe(true);
    expect(state.exportBodies[0]).toContain("scope,self");
    expect(state.exportBodies[0]).toContain("exec-own");
    expect(state.exportBodies[0]).not.toContain("exec-other");
  });

  test("反馈追溯弹窗展示反馈→问题→原题并可刷新复现", async ({ page }) => {
    const state: MockState = { identity: ADMIN, requests: [], exportBodies: [] };
    await mockBackend(page, state);
    await login(page, ADMIN);
    await page.goto("/retrieval-evals");

    await expect(page.getByText("反馈闭环")).toBeVisible();
    await page.getByRole("button", { name: "追溯" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toContainText("answer:exec-own");
    await expect(dialog).toContainText("#42");
    await expect(dialog.getByText("打开质量问题台账")).toHaveAttribute(
      "href",
      "/data-quality?tab=governanceQuality",
    );
    await expect(dialog.getByText("回到原题（评测页）")).toHaveAttribute(
      "href",
      "/retrieval-evals",
    );

    // 直接链接刷新后重新打开仍可复现（不依赖内存状态）。
    await page.reload();
    await expect(page.getByText("反馈闭环")).toBeVisible();
    await page.getByRole("button", { name: "追溯" }).click();
    await expect(page.getByRole("dialog")).toContainText("answer:exec-own");

    mkdirSync(DELIVERABLES_DIR, { recursive: true });
    await page.screenshot({
      path: resolve(DELIVERABLES_DIR, "v152-ops-01-trace.png"),
      fullPage: true,
    });
    writeFileSync(
      resolve(DELIVERABLES_DIR, "v152-ops-01-e2e-evidence.json"),
      JSON.stringify(
        {
          note: "浏览器层 mock（非真实后端/DB）；真实 PG 权限/撤权证据见 verification.md",
          protocolVersion: "ops01-feedback-trace/v1",
          requests: state.requests,
          exportBodies: state.exportBodies,
        },
        null,
        2,
      ),
    );
  });
});
