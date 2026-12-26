/**
 * ONT-07 画布 E2E（V1.5.2 增量）：真实 Chromium 下的多视图画布走查。
 *
 * 覆盖：
 * - 从菜单进入 /ontology 的「多视图画布」，直接链接、刷新、窄屏与键盘选中；
 * - 新增语义关系 → 撤销 / 重做 → 提交草稿（只落草稿，生效版不变）→ 重开草稿；
 * - 只读身份看不到写入口；
 * - 拖动节点只写本机布局偏好（按用户隔离）并可重置，不提交草稿。
 *
 * ⚠️ 浏览器层 mock（`mockApi` + 画布 / 草稿 / 鉴权路由）⇒ 不连真实后端 / DB；
 * 后端真实链路证据见 `backend/app/tests/integration/test_v152_ont_07_canvas.py`。
 * ⚠️ antd Button 对恰好两个汉字自动插空格（「撤 销」/「重 做」）⇒ 用正则。
 */
import { expect, test, type Page, type Route } from "@playwright/test";
import { mockApi } from "./support/mockApi";
import { fail, ok } from "./support/mockShared";

const FAKE_TOKEN = "fake-token-for-e2e-ont07";

const ADMIN_USER = {
  id: 1,
  username: "ont07.admin",
  displayName: "画布管理员",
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
  username: "ont07.viewer",
  displayName: "只读用户",
  roles: ["readonly"],
};

function canvasNodes() {
  return [
    {
      objectKey: "class:Supplier",
      kind: "CLASS",
      code: "Supplier",
      name: "同名对象",
      sourceTable: "T_SUPPLIER",
      objectType: "Master",
      parentCode: null,
      propertyCount: 1,
      referenceCount: 0,
      relationCount: 1,
      missingFields: [],
      pendingMaintenance: false,
      canWrite: true,
    },
    {
      objectKey: "class:Order",
      kind: "CLASS",
      code: "Order",
      name: "订单",
      sourceTable: "T_ORDER",
      objectType: "Transaction",
      parentCode: null,
      propertyCount: 1,
      referenceCount: 0,
      relationCount: 0,
      missingFields: ["user"],
      pendingMaintenance: true,
      canWrite: true,
    },
    {
      objectKey: "class:Other",
      kind: "CLASS",
      code: "Other",
      name: "同名对象",
      sourceTable: "T_OTHER",
      objectType: "Master",
      parentCode: null,
      propertyCount: 0,
      referenceCount: 0,
      relationCount: 0,
      missingFields: ["department"],
      pendingMaintenance: true,
      canWrite: true,
    },
  ];
}

const EDGES = [
  {
    objectKey: "relation:Supplier#SUPPLIES#Order",
    kind: "RELATION",
    sourceKey: "class:Supplier",
    targetKey: "class:Order",
    label: "SUPPLIES",
    relationType: "SUPPLIES",
  },
];

function graphBody(focus: string | null) {
  const nodes = canvasNodes();
  if (!focus) {
    return {
      dimension: "type",
      nodes,
      edges: EDGES,
      groups: [
        {
          kind: "type",
          key: "Master",
          label: null,
          count: 2,
          nodeKeys: ["class:Supplier", "class:Other"],
        },
      ],
      nodeCount: nodes.length,
      edgeCount: EDGES.length,
      totalNodeCount: nodes.length,
      totalEdgeCount: EDGES.length,
    };
  }
  return {
    dimension: "type",
    nodes: nodes.filter((node) => node.objectKey === focus),
    edges: [],
    groups: [],
    nodeCount: 1,
    edgeCount: 0,
    totalNodeCount: nodes.length,
    totalEdgeCount: EDGES.length,
  };
}

function detailBody(code: string) {
  const node = canvasNodes().find((item) => item.code === code);
  return {
    objectKey: `class:${code}`,
    code,
    alias: node?.name ?? code,
    sourceTable: node?.sourceTable ?? null,
    objectType: node?.objectType ?? null,
    parentCode: null,
    baseDigest: "d".repeat(64),
    properties: [
      {
        objectKey: `property:${code}.code`,
        code: "code",
        alias: "编码",
        dataType: "STRING",
        isPrimaryKey: true,
        isForeignKey: false,
        sourceColumn: "CODE",
        refClassCode: code === "Supplier" ? "Order" : null,
        description: null,
        baseDigest: null,
      },
    ],
    joins: [],
    knowledge: [],
  };
}

interface CanvasMockState {
  graphQueries: URLSearchParams[];
  drafts: Record<string, unknown>;
  draftPosts: { draftKey: string; edits: Record<string, unknown>[] }[];
  validatePosts: { edits: Record<string, unknown>[] }[];
}

async function loginAs(
  page: Page,
  user: typeof ADMIN_USER | typeof READONLY_USER,
): Promise<void> {
  await page.addInitScript(
    (data: { key: string; value: string }) => {
      window.localStorage.setItem(data.key, data.value);
    },
    {
      key: "qa-system-auth",
      value: JSON.stringify({
        state: {
          token: FAKE_TOKEN,
          user,
          mustChangePassword: false,
          rememberMe: false,
        },
        version: 0,
      }),
    },
  );
}

async function mockCanvas(
  page: Page,
  user: typeof ADMIN_USER | typeof READONLY_USER,
): Promise<CanvasMockState> {
  const state: CanvasMockState = {
    graphQueries: [],
    drafts: {},
    draftPosts: [],
    validatePosts: [],
  };
  await mockApi(page);
  // 菜单：补一个「本体管理」入口（mockApi 默认只有数据质量）。
  await page.route("**/api/v1/menu-config", (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(
        ok({
          version: "ont07-e2e",
          sections: [
            {
              code: "section.ontology",
              labelKey: "appLayout.menu.ontology",
              iconCode: "ontology",
              sortOrder: 10,
              permissionCode: null,
              roles: [],
              path: null,
              children: [
                {
                  code: "item.ontology",
                  labelKey: "appLayout.menu.ontology",
                  iconCode: "ontology",
                  sortOrder: 11,
                  permissionCode: null,
                  roles: [],
                  path: "/ontology",
                },
              ],
            },
          ],
        }),
      ),
    }),
  );
  await page.route("**/api/v1/auth/me", (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(ok(user)),
    }),
  );
  await page.route("**/api/v1/ontology/canvas**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    if (request.method() === "GET" && path === "/ontology/canvas") {
      state.graphQueries.push(url.searchParams);
      const focus = url.searchParams.get("focus");
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(ok(graphBody(focus))),
      });
    }
    if (request.method() === "GET" && path.startsWith("/ontology/canvas/classes/")) {
      const code = decodeURIComponent(path.split("/").pop() ?? "");
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(ok(detailBody(code))),
      });
    }
    if (request.method() === "GET" && path === "/ontology/canvas/cards") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(
          ok({
            dimension: url.searchParams.get("dimension") ?? "type",
            groups: [
              {
                kind: "type",
                key: "Master",
                label: null,
                count: 2,
                nodeKeys: ["class:Supplier", "class:Other"],
              },
            ],
            total: 3,
            pendingCount: 2,
          }),
        ),
      });
    }
    if (request.method() === "GET" && path === "/ontology/canvas/tree") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(
          ok({
            roots: [
              {
                objectKey: "class:Supplier",
                code: "Supplier",
                name: "同名对象",
                pendingMaintenance: false,
                children: [],
              },
            ],
            total: 3,
          }),
        ),
      });
    }
    if (request.method() === "POST" && path === "/ontology/canvas/validate") {
      const body = request.postDataJSON() as {
        edits: Record<string, unknown>[];
      };
      state.validatePosts.push(body);
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(
          ok({
            ok: true,
            issues: [],
            affectedClassCodes: ["Supplier", "Order"],
            affectedEdgeKeys: ["relation:Supplier#SUPPLIES#Order"],
          }),
        ),
      });
    }
    if (request.method() === "POST" && path === "/ontology/canvas/drafts") {
      const body = request.postDataJSON() as {
        draftKey: string;
        edits: Record<string, unknown>[];
      };
      state.draftPosts.push(body);
      const items = body.edits.map((edit, index) => ({
        id: index + 1,
        itemOrder: index + 1,
        kind:
          edit.kind === "CREATE_RELATION" || edit.kind === "DELETE_RELATION"
            ? "SEMANTIC_RELATION"
            : "CLASS",
        operation:
          edit.kind === "DELETE_RELATION"
            ? "DELETE"
            : edit.kind === "SET_PARENT"
              ? "UPDATE"
              : "CREATE",
        targetId: null,
        payload:
          edit.kind === "CREATE_RELATION"
            ? {
                sourceClassName: edit.sourceCode,
                targetClassName: edit.targetCode,
                relationType: edit.relationType,
              }
            : {},
        baseDigest: "e".repeat(64),
        baseReleaseId: null,
        candidateDigest: null,
        status: "DRAFT",
        createdBy: user.username,
        reviewedBy: null,
        publishedAt: null,
      }));
      const draft = {
        draftKey: body.draftKey,
        status: "DRAFT",
        baseReleaseId: null,
        createdBy: user.username,
        items,
      };
      state.drafts[body.draftKey] = draft;
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify(ok(draft)),
      });
    }
    return route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify(fail(`未模拟 ${request.method()} ${path}`)),
    });
  });
  await page.route("**/api/v1/knowledge-drafts/**", (route: Route) => {
    const url = new URL(route.request().url());
    const key = decodeURIComponent(
      url.pathname.replace(/^\/api\/v1\/knowledge-drafts\//, ""),
    );
    const draft = state.drafts[key];
    if (!draft) {
      return route.fulfill({
        status: 404,
        contentType: "application/json",
        body: JSON.stringify(fail("草稿不存在")),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(ok(draft)),
    });
  });
  return state;
}

async function openCanvasTab(page: Page): Promise<void> {
  await page.goto("/ontology");
  await page.getByRole("tab", { name: "多视图画布" }).click();
  await expect(page.getByText("Supplier").first()).toBeVisible();
}

test.describe("ONT-07 多视图画布（V1.5.2）", () => {
  test("从菜单进入、四视图、直接链接与刷新、窄屏与键盘", async ({ page }) => {
    await loginAs(page, ADMIN_USER);
    await mockCanvas(page, ADMIN_USER);

    await page.goto("/");
    await page.getByRole("button", { name: "本体管理" }).first().click();
    await page
      .getByRole("dialog", { name: "二级导航" })
      .getByRole("listitem")
      .getByRole("button", { name: "本体管理" })
      .click();
    await expect(page).toHaveURL(/\/ontology/);
    await page.getByRole("tab", { name: "多视图画布" }).click();
    await expect(page.getByText("Supplier").first()).toBeVisible();

    // 直接链接 + 刷新后仍可读。
    await page.goto("/ontology");
    await page.reload();
    await page.getByRole("tab", { name: "多视图画布" }).click();
    await expect(page.getByText("Supplier").first()).toBeVisible();

    // 四视图切换（范围限定在「多视图画布」页签内，避免与「类」页签的视图开关重名）。
    const panel = page.getByLabel("多视图画布");
    await panel.getByText("卡片", { exact: true }).click();
    await expect(panel.getByText("Supplier").first()).toBeVisible();
    await panel.getByText("层级树", { exact: true }).click();
    await expect(panel.getByText("Supplier").first()).toBeVisible();
    await panel.getByText("画布", { exact: true }).click();
    const canvasNode = panel.locator(
      'svg g[data-object-key="class:Supplier"]',
    );
    await expect(canvasNode).toBeVisible();

    // 键盘操作：聚焦 SVG 节点并按 Enter ⇒ 打开详情。
    await canvasNode.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText("对象详情：Supplier")).toBeVisible();

    // 窄屏（480px）：画布区域与详情仍可见。
    await page.setViewportSize({ width: 480, height: 900 });
    await expect(page.getByText("对象详情：Supplier")).toBeVisible();
    await expect(canvasNode).toBeVisible();
  });

  test("新增语义关系 → 撤销 / 重做 → 提交草稿 → 重开草稿", async ({ page }) => {
    await loginAs(page, ADMIN_USER);
    const state = await mockCanvas(page, ADMIN_USER);
    await openCanvasTab(page);
    await page.getByText("Supplier", { exact: true }).first().click();
    await expect(page.getByText("对象详情：Supplier")).toBeVisible();

    await page
      .getByTestId("canvas-relation-type-select")
      .locator(".ant-select-selector")
      .click();
    await page
      .locator(".ant-select-dropdown:not(.ant-slide-up-leave) .ant-select-item-option", {
        hasText: "供货 SUPPLIES",
      })
      .click();
    await page
      .getByTestId("canvas-relation-target-select")
      .locator(".ant-select-selector")
      .click();
    await page
      .locator(".ant-select-dropdown:not(.ant-slide-up-leave) .ant-select-item-option", {
        hasText: "Order",
      })
      .click();
    await page.getByRole("button", { name: "添加关系草稿" }).click();
    await expect(page.getByText("待保存编辑（1）")).toBeVisible();

    await page.getByRole("button", { name: /^撤\s*销$/ }).click();
    await expect(page.getByText("待保存编辑（0）")).toBeVisible();
    await page.getByRole("button", { name: /^重\s*做$/ }).click();
    await expect(page.getByText("待保存编辑（1）")).toBeVisible();

    await page.getByRole("button", { name: "提交草稿" }).click();
    await expect(page.getByText("草稿已保存")).toBeVisible();
    expect(state.draftPosts).toHaveLength(1);
    expect(state.draftPosts[0].edits[0]).toMatchObject({
      kind: "CREATE_RELATION",
      sourceCode: "Supplier",
      targetCode: "Order",
      relationType: "SUPPLIES",
    });

    // 重开草稿：从后端（mock）读回同一条结构。
    await page.getByRole("button", { name: "重新打开草稿" }).click();
    await expect(page.getByText("SEMANTIC_RELATION/CREATE")).toBeVisible();
    // 覆盖层全程未调用生效写接口（只落草稿）。
    expect(state.validatePosts).toHaveLength(0);
  });

  test("只读用户看不到写入口", async ({ page }) => {
    await loginAs(page, READONLY_USER);
    await mockCanvas(page, READONLY_USER);
    await openCanvasTab(page);
    await page.getByText("Supplier", { exact: true }).first().click();
    await expect(page.getByText("对象详情：Supplier")).toBeVisible();

    await expect(page.getByRole("button", { name: "提交草稿" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "添加关系草稿" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^撤\s*销$/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "撤销连线" })).toHaveCount(0);
  });

  test("拖动节点只写本机布局偏好；刷新保留、重置布局清空、不提交草稿", async ({
    page,
  }) => {
    await loginAs(page, ADMIN_USER);
    const state = await mockCanvas(page, ADMIN_USER);
    await openCanvasTab(page);
    await page.getByText("画布", { exact: true }).click();

    const node = page.locator('svg g[data-object-key="class:Supplier"]');
    await expect(node).toBeVisible();
    const before = await node.getAttribute("transform");

    const box = await node.boundingBox();
    expect(box).toBeTruthy();
    await page.mouse.move(box!.x + 10, box!.y + 10);
    await page.mouse.down();
    await page.mouse.move(box!.x + 90, box!.y + 60, { steps: 4 });
    await page.mouse.up();

    const after = await node.getAttribute("transform");
    expect(after).not.toBe(before);
    await expect
      .poll(async () =>
        page.evaluate(() => localStorage.getItem("ont07.canvas.layout.v1:1")),
      )
      .toBeTruthy();
    expect(state.draftPosts).toHaveLength(0);

    // 刷新后布局偏好仍在（坐标已恢复）。
    await page.reload();
    await page.getByRole("tab", { name: "多视图画布" }).click();
    await page.getByText("画布", { exact: true }).click();
    await expect(
      page.locator('svg g[data-object-key="class:Supplier"]'),
    ).toHaveAttribute("transform", after ?? "");

    // 重置布局 ⇒ 清空偏好、回到网格位置。
    await page.getByRole("button", { name: "重置布局" }).click();
    await expect
      .poll(async () =>
        page.evaluate(() => localStorage.getItem("ont07.canvas.layout.v1:1")),
      )
      .toBeNull();
    await expect(
      page.locator('svg g[data-object-key="class:Supplier"]'),
    ).toHaveAttribute("transform", before ?? "");
    expect(state.draftPosts).toHaveLength(0);
  });
});
