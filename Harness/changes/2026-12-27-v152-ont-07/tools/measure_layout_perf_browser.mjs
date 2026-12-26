#!/usr/bin/env node
/**
 * V1.5.2 ONT-07 · 真实 Chromium 首屏 / 内存分档实测（Vite dev + 浏览器层 mock 数据）。
 *
 * 用法（先在 frontend 起 dev server，如 `npx vite --port 5273 --strictPort`）：
 *   node Harness/changes/2026-12-27-v152-ont-07/tools/measure_layout_perf_browser.mjs \
 *     --base-url http://localhost:5273 \
 *     --out Harness/changes/2026-12-27-v152-ont-07/layout-perf-browser.csv
 *
 * ⚠️ 数据与 API 在**浏览器层 mock**（不连后端 / DB）；本文件只测**真实浏览器**
 * 渲染首屏耗时与 JS 堆（`performance.memory`，Chromium 专有）。
 */
import { writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const FRONTEND = resolve(HERE, "../../../../frontend");
const { chromium } = await import(
  pathToFileURL(join(FRONTEND, "node_modules/@playwright/test/index.mjs")).href
);

function arg(name, fallback) {
  const idx = process.argv.indexOf(`--${name}`);
  return idx >= 0 && process.argv[idx + 1] ? process.argv[idx + 1] : fallback;
}

const BASE_URL = arg("base-url", "http://localhost:5273");
const OUT = arg("out", resolve(HERE, "../layout-perf-browser.csv"));
const TIERS = [200, 1000, 3000];

const ADMIN = {
  id: 1,
  username: "ont07.perf",
  displayName: "性能管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

function nodeOf(index, canWrite) {
  return {
    objectKey: `class:PERF_${String(index).padStart(5, "0")}`,
    kind: "CLASS",
    code: `PERF_${String(index).padStart(5, "0")}`,
    name: `性能类 ${index}`,
    sourceTable: `T_PERF_${index}`,
    objectType: index % 7 === 0 ? null : "Transaction",
    parentCode: null,
    propertyCount: 0,
    referenceCount: 0,
    relationCount: 1,
    missingFields: index % 7 === 0 ? ["objectType"] : [],
    pendingMaintenance: index % 7 === 0,
    canWrite,
  };
}

function buildGraph(count, focus) {
  const nodes = Array.from({ length: count }, (_, i) => nodeOf(i, true));
  const edges = [];
  for (let i = 0; i < count - 1; i += 1) {
    edges.push({
      objectKey: `relation:PERF_${String(i).padStart(5, "0")}#SUPPLIES#PERF_${String(i + 1).padStart(5, "0")}`,
      kind: "RELATION",
      sourceKey: `class:PERF_${String(i).padStart(5, "0")}`,
      targetKey: `class:PERF_${String(i + 1).padStart(5, "0")}`,
      label: "SUPPLIES",
      relationType: "SUPPLIES",
    });
  }
  if (focus) {
    const focused = nodes.filter((node) => node.objectKey === focus.objectKey);
    return {
      dimension: "type",
      nodes: focused,
      edges: [],
      groups: [],
      nodeCount: 1,
      edgeCount: 0,
      totalNodeCount: count,
      totalEdgeCount: edges.length,
    };
  }
  return {
    dimension: "type",
    nodes,
    edges,
    groups: [
      {
        kind: "type",
        key: "Transaction",
        label: null,
        count: Math.floor((count * 6) / 7),
        nodeKeys: nodes
          .filter((node) => node.objectType)
          .map((node) => node.objectKey),
      },
    ],
    nodeCount: nodes.length,
    edgeCount: edges.length,
    totalNodeCount: nodes.length,
    totalEdgeCount: edges.length,
  };
}

const envelope = (data) => ({
  success: true,
  data,
  error: null,
  timestamp: new Date().toISOString(),
});

async function runTier(browser, tier) {
  const state = { focus: null };
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();
  await page.addInitScript((user) => {
    window.localStorage.setItem(
      "qa-system-auth",
      JSON.stringify({
        state: { token: "perf-token", user, mustChangePassword: false, rememberMe: false },
        version: 0,
      }),
    );
  }, ADMIN);
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const json = (data) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(envelope(data)),
      });
    if (path === "/auth/me") return json(ADMIN);
    if (path === "/menu-config")
      return json({ version: "perf", sections: [] });
    if (path === "/home/favorites") return json({ codes: [] });
    if (path === "/messages/unread-count") return json({ unreadCount: 0 });
    if (path === "/ontology/classes") return json([]);
    if (path === "/ontology/canvas") {
      const focusKey = url.searchParams.get("focus");
      return json(buildGraph(tier, focusKey ? { objectKey: focusKey } : null));
    }
    if (path.startsWith("/ontology/canvas/classes/")) {
      const code = decodeURIComponent(path.split("/").pop());
      return json({
        objectKey: `class:${code}`,
        code,
        alias: code,
        sourceTable: `T_${code}`,
        objectType: "Transaction",
        parentCode: null,
        baseDigest: "d".repeat(64),
        properties: [],
        joins: [],
        knowledge: [],
      });
    }
    if (path === "/ontology/canvas/cards")
      return json({ dimension: "type", groups: [], total: tier, pendingCount: 0 });
    if (path === "/ontology/canvas/tree")
      return json({ roots: [], total: tier });
    return json({});
  });

  await page.goto(`${BASE_URL}/ontology`);
  await page.getByRole("tab", { name: "多视图画布" }).click();
  const panel = page.getByLabel("多视图画布");
  await panel.getByText("Supplier").first().waitFor({ state: "detached" }).catch(() => {});

  const heapBefore = await page.evaluate(() => performance.memory?.usedJSHeapSize ?? null);
  const startedList = Date.now();
  await panel.locator(".ant-table-row").first().waitFor({ timeout: 30000 });
  const listMs = Date.now() - startedList;
  const heapList = await page.evaluate(() => performance.memory?.usedJSHeapSize ?? null);

  const expectedNodes = tier;
  const startedCanvas = Date.now();
  await panel.getByText("画布", { exact: true }).click();
  await page.waitForFunction(
    (expected) => document.querySelectorAll("svg g[data-object-key]").length === expected,
    expectedNodes,
    { timeout: 60000 },
  );
  const canvasMs = Date.now() - startedCanvas;
  const heapCanvas = await page.evaluate(() => performance.memory?.usedJSHeapSize ?? null);

  // 局部展开：选中第一个节点 → 点击「局部展开」→ 只渲染 1 个节点 + 0 条边。
  const firstKey = `class:PERF_${String(0).padStart(5, "0")}`;
  await page.locator(`svg g[data-object-key="${firstKey}"]`).click();
  const startedFocus = Date.now();
  await panel.getByRole("button", { name: "局部展开" }).click();
  await page.waitForFunction(
    () => document.querySelectorAll("svg g[data-object-key]").length === 1,
    null,
    { timeout: 60000 },
  );
  const focusMs = Date.now() - startedFocus;
  const heapFocus = await page.evaluate(() => performance.memory?.usedJSHeapSize ?? null);

  await context.close();
  const mb = (bytes) => (bytes == null ? "" : (bytes / (1024 * 1024)).toFixed(1));
  return [
    {
      tier,
      nodes: tier,
      edges: tier - 1,
      mode: "list_first_screen",
      returned_nodes: Math.min(tier, 10),
      returned_edges: 0,
      render_ms: listMs,
      js_heap_mb: mb(heapList),
      js_heap_delta_mb:
        heapBefore == null || heapList == null ? "" : mb(heapList - heapBefore),
      status: 200,
      environment: "real Chromium headless + Vite dev + browser-level mock API",
      note: "多视图画布页签默认列表视图首屏（每页 10 行）",
    },
    {
      tier,
      nodes: tier,
      edges: tier - 1,
      mode: "canvas_full",
      returned_nodes: tier,
      returned_edges: tier - 1,
      render_ms: canvasMs,
      js_heap_mb: mb(heapCanvas),
      js_heap_delta_mb:
        heapBefore == null || heapCanvas == null ? "" : mb(heapCanvas - heapBefore),
      status: 200,
      environment: "real Chromium headless + Vite dev + browser-level mock API",
      note: "切到画布视图并渲染全部节点",
    },
    {
      tier,
      nodes: tier,
      edges: tier - 1,
      mode: "canvas_focus_depth1",
      returned_nodes: 1,
      returned_edges: 0,
      render_ms: focusMs,
      js_heap_mb: mb(heapFocus),
      js_heap_delta_mb:
        heapBefore == null || heapFocus == null ? "" : mb(heapFocus - heapBefore),
      status: 200,
      environment: "real Chromium headless + Vite dev + browser-level mock API",
      note: "选中节点后局部展开（focus + depth=1）；大图按需只渲染邻域",
    },
  ];
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const rows = [];
  try {
    for (const tier of TIERS) {
      rows.push(...(await runTier(browser, tier)));
      for (const row of rows.filter((item) => item.tier === tier)) {
        console.log(
          `tier=${row.tier} mode=${row.mode} nodes=${row.returned_nodes} ` +
            `edges=${row.returned_edges} render=${row.render_ms}ms heap=${row.js_heap_mb}MB`,
        );
      }
    }
  } finally {
    await browser.close();
  }
  const columns = [
    "tier",
    "nodes",
    "edges",
    "mode",
    "returned_nodes",
    "returned_edges",
    "render_ms",
    "js_heap_mb",
    "js_heap_delta_mb",
    "status",
    "environment",
    "note",
  ];
  const escape = (value) => {
    const text = String(value ?? "");
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const csv = [
    columns.join(","),
    ...rows.map((row) => columns.map((column) => escape(row[column])).join(",")),
  ].join("\n");
  writeFileSync(OUT, csv);
  console.log(`wrote ${OUT}`);
}

await main();
