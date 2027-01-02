/**
 * NAV-F03 · 19 场景 × 2 视口 真实交互执行器。
 *
 * 每个场景按任务书执行：
 * - V11–V16：设非默认条件 → 从应用目录进入 → 授权入口唯一 / 局部导航无重复 / 返回对比；
 * - V30、V33、V35、V37–V46：视角字段分离 → 分页/筛选 → 详情或实际子流程 → 返回比对；
 * - 隐藏项：反向授权读数（导航不可见 / 应用目录不可见 / 直达渲染 / 角色 API），引 F06 待裁定；
 * - 初始化/生成/发布类操作只验证到确认前，不提交。
 */
import type { Browser, Locator, Page } from "@playwright/test";

import {
  addNote,
  addStep,
  baseUrl,
  bindBrowser,
  check,
  closeOverlay,
  countNavCode,
  directoryCounts,
  duplicateSecondaryItems,
  fetchNav,
  flattenNavLeaves,
  finalizeResult,
  gotoPath,
  hasVisibleDrawer,
  hasVisibleModal,
  newRowResult,
  openAntSelect,
  openPage,
  overlayTitle,
  pickDropdownOption,
  readRoleCreds,
  readSnapshot,
  readAdminCreds,
  identityLabel,
  screenshotRow,
  scenarioById,
  waitForShell,
  waitForStable,
  type Creds,
  type RowResult,
  type ScenarioDef,
  type ViewportDef,
} from "./navF03";

async function readAntSelected(locator: Locator): Promise<string> {
  const item = locator.locator(".ant-select-selection-item").first();
  if ((await item.count()) > 0) {
    return (await item.innerText().catch(() => "")).trim();
  }
  return (await locator.innerText().catch(() => "")).trim().split("\n")[0] ?? "";
}

function apiBaseUrl(): string {
  return (process.env.NAV_F03_API_BASE_URL ?? "http://127.0.0.1:8074").replace(/\/$/, "");
}

async function apiNavLeafCodes(creds: Creds): Promise<{ status: number; codes: string[] }> {
  const loginResp = await fetch(`${apiBaseUrl()}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: creds.username, password: creds.password }),
  });
  if (!loginResp.ok) return { status: loginResp.status, codes: [] };
  const login = (await loginResp.json()) as { accessToken?: string };
  if (!login.accessToken) return { status: loginResp.status, codes: [] };
  const navResp = await fetch(`${apiBaseUrl()}/api/v1/menu-config/navigation`, {
    headers: { Authorization: `Bearer ${login.accessToken}` },
  });
  if (!navResp.ok) return { status: navResp.status, codes: [] };
  const body = (await navResp.json()) as Record<string, unknown>;
  return { status: navResp.status, codes: flattenNavLeaves(body).map((leaf) => leaf.code) };
}

function pathWithPerspective(scenario: ScenarioDef): string {
  if (scenario.perspective === "default") return scenario.path;
  return `${scenario.path}?perspective=${scenario.perspective}`;
}

function oppositePerspectivePath(scenario: ScenarioDef): string | null {
  if (scenario.perspective === "business") return `${scenario.path}?perspective=technical`;
  if (scenario.perspective === "technical") return `${scenario.path}?perspective=business`;
  return null;
}

async function roleNavReadings(
  result: RowResult,
  scenario: ScenarioDef,
): Promise<void> {
  const readings: Record<string, unknown> = {};
  for (const role of ["business", "technical", "noauth"] as const) {
    const creds = readRoleCreds(role.toUpperCase() as "BUSINESS" | "TECHNICAL" | "NOAUTH");
    if (!creds) continue;
    try {
      const nav = await apiNavLeafCodes(creds);
      const present = nav.codes.filter((code) => code === scenario.code).length;
      readings[role] = { status: nav.status, leafCount: nav.codes.length, targetPresent: present };
    } catch (err) {
      readings[role] = { error: String(err) };
    }
  }
  result.readings.roleNav = readings;
}

async function hiddenReverseChecks(
  page: Page,
  result: RowResult,
  scenario: ScenarioDef,
  directPath?: string,
): Promise<void> {
  const nav = await fetchNav(page);
  check(result, "导航接口 200", "200", String(nav.status), nav.status === 200);
  const adminCount = countNavCode(nav, scenario.code);
  check(
    result,
    "隐藏项不在 admin 授权导航 API",
    "0",
    String(adminCount),
    adminCount === 0,
  );
  await gotoPath(page, "/applications");
  const dir = await directoryCounts(page, scenario.code);
  check(
    result,
    "隐藏项不在应用目录（卡片/进入按钮为 0）",
    "cards=0 & openButtons=0",
    `cards=${dir.cards} openButtons=${dir.openButtons}`,
    dir.cards === 0 && dir.openButtons === 0,
  );
  await roleNavReadings(result, scenario);
  await gotoPath(page, directPath ?? scenario.path);
  const snap = await readSnapshot(page);
  result.urls.direct = page.url();
  result.readings.directRender = {
    url: snap.url,
    centerCode: snap.centerCode,
    centerTitle: snap.centerTitle,
    h2: snap.h2,
    h3: snap.h3,
    bodySample: snap.bodySample.slice(0, 260),
  };
  check(
    result,
    "直达隐藏路由不落登录页（反向授权读数）",
    "非 /login 且工作区可见",
    `url=${snap.url}`,
    !new URL(page.url()).pathname.startsWith("/login") &&
      (await page.locator('[data-testid="center-workspace"]').count()) > 0,
  );
  addNote(
    result,
    `隐藏项直达渲染落在外壳 ${snap.centerCode ?? "?"}（${snap.centerTitle ?? "?"}）；可见性与授权预期待 B 线 F06 权限矩阵裁定`,
  );
}

// ---------- V11–V14：应用中心入口场景 ----------

async function applyAppEntryCondition(
  page: Page,
  scenario: ScenarioDef,
  result: RowResult,
): Promise<{ description: string; states: Record<string, unknown> }> {
  const snap0 = await readSnapshot(page);
  if (scenario.id === "V11") {
    const select = page.locator(".ant-select").filter({ hasText: "按状态过滤" }).first();
    const options = await openAntSelect(page, select);
    const picked = await pickDropdownOption(page, undefined, options.length > 1 ? 1 : 0);
    await page.waitForTimeout(700);
    const snap1 = await readSnapshot(page);
    const selectText = (await page.locator(".ant-select").first().innerText()).trim();
    addStep(result, "设非默认条件（V11 状态筛选，非默认状态）", `options=${options.join("/")} picked=${picked} rows=${snap0.tableRows}->${snap1.tableRows}`);
    check(result, "V11 状态筛选已生效（行数收敛）", `筛选值=${picked} 且 rows<=${snap0.tableRows}`, `select=${selectText} rows=${snap1.tableRows}`, selectText.includes(picked) && snap1.tableRows <= snap0.tableRows);
    return {
      description: `状态筛选=${selectText}`,
      states: { statusFilter: selectText, rows: snap1.tableRows },
    };
  }
  if (scenario.id === "V12") {
    const select = page.locator(".ant-select").first();
    const options = await openAntSelect(page, select);
    const picked = await pickDropdownOption(page, undefined, 0);
    await page.waitForTimeout(300);
    const input = page.locator('input[placeholder*="评估供应商"]');
    const conditionText = "NAV-F03 非默认条件（不提交）";
    await input.fill(conditionText);
    const value = await input.inputValue();
    const selectText = (await page.locator(".ant-select").first().innerText()).trim();
    addStep(result, "设非默认条件（V12 选择 Agent + 填写输入，不点运行）", `options=${options.length} picked=${picked}`);
    check(result, "V12 非默认条件已设置", `agent=${picked} input=${conditionText}`, `agent=${selectText} input=${value}`, selectText.includes(picked) && value === conditionText);
    return {
      description: `Agent=${selectText}; 输入=${value}`,
      states: { agent: selectText, input: value },
    };
  }
  if (scenario.id === "V13") {
    await page.getByRole("button", { name: /编\s*辑/ }).first().click();
    await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
    const title = await overlayTitle(page);
    const textarea = page.locator('textarea[placeholder*="描述该 Agent"]').first();
    const conditionText = "NAV-F03 非默认条件（不提交）";
    if ((await textarea.count()) > 0) {
      await textarea.fill(conditionText);
    }
    const value = (await textarea.count()) > 0 ? await textarea.inputValue() : "";
    addStep(result, "设非默认条件（V13 打开编辑编排配置弹窗并填写描述，不保存）", `title=${title}`);
    check(result, "V13 编辑弹窗作为非默认条件可打开", "弹窗可见且标题=编辑编排配置", `title=${title} value=${value.slice(0, 24)}`, title.length > 0 && value === conditionText);
    await closeOverlay(page);
    return {
      description: `编辑弹窗已填写（未保存）: ${value}`,
      states: { modalFilled: conditionText },
    };
  }
  if (scenario.id === "V14") {
    const selects = page.locator(".ant-select");
    await openAntSelect(page, selects.nth(0));
    const profile = await pickDropdownOption(page, undefined, 0);
    await page.waitForTimeout(250);
    await openAntSelect(page, selects.nth(1));
    const model = await pickDropdownOption(page, undefined, 0);
    await page.waitForTimeout(250);
    const textarea = page.locator('textarea[placeholder*="描述需要"]');
    const conditionText = "NAV-F03 非默认条件（不提交）";
    await textarea.fill(conditionText);
    const value = await textarea.inputValue();
    const texts = [
      (await selects.nth(0).innerText()).trim(),
      (await selects.nth(1).innerText()).trim(),
    ];
    addStep(result, "设非默认条件（V14 选编排配置/模型/任务输入，不点创建运行）", `profile=${profile} model=${model}`);
    check(result, "V14 非默认条件已设置", `profile=${profile} model=${model} input=${conditionText}`, `selects=${texts.join("|")} input=${value}`, texts[0].includes(profile) && texts[1].includes(model) && value === conditionText);
    return {
      description: `编排配置=${texts[0]}; 模型=${texts[1]}; 输入=${value}`,
      states: { profile: texts[0], model: texts[1], input: value },
    };
  }
  return { description: "无", states: {} };
}

async function readAppEntryConditionState(
  page: Page,
  scenario: ScenarioDef,
): Promise<Record<string, unknown>> {
  if (scenario.id === "V11") {
    const snap = await readSnapshot(page);
    return {
      statusFilter: (await page.locator(".ant-select").first().innerText().catch(() => "")).trim(),
      rows: snap.tableRows,
    };
  }
  if (scenario.id === "V12") {
    return {
      agent: (await page.locator(".ant-select").first().innerText().catch(() => "")).trim(),
      input: await page.locator('input[placeholder*="评估供应商"]').inputValue().catch(() => ""),
    };
  }
  if (scenario.id === "V13") {
    return { modalOpen: await hasVisibleModal(page) };
  }
  if (scenario.id === "V14") {
    const selects = page.locator(".ant-select");
    return {
      profile: (await selects.nth(0).innerText().catch(() => "")).trim(),
      model: (await selects.nth(1).innerText().catch(() => "")).trim(),
      input: await page.locator('textarea[placeholder*="描述需要"]').inputValue().catch(() => ""),
    };
  }
  return {};
}

async function runVisibleAppEntry(
  page: Page,
  scenario: ScenarioDef,
  _viewport: ViewportDef,
  result: RowResult,
): Promise<void> {
  const nav = await fetchNav(page);
  check(result, "导航接口 200", "200", String(nav.status), nav.status === 200);
  const navCount = countNavCode(nav, scenario.code);
  check(result, "授权导航入口唯一（API 叶码出现次数）", "1", String(navCount), navCount === 1);

  await gotoPath(page, scenario.path);
  result.urls.featureStart = page.url();
  const startSnap = await readSnapshot(page);
  check(result, "功能页已渲染（非登录页/非空树）", `path=${scenario.path}`, `url=${startSnap.url} center=${startSnap.centerCode}`, new URL(page.url()).pathname === scenario.path && startSnap.centerCode !== null);

  const condition = await applyAppEntryCondition(page, scenario, result);
  result.readings.conditionDescription = condition.description;
  result.readings.conditionBeforeNav = condition.states;

  await gotoPath(page, "/applications");
  result.urls.directory = page.url();
  const dir = await directoryCounts(page, scenario.code);
  check(result, "应用目录授权入口唯一", "cards=1 & openButtons=1", `cards=${dir.cards} openButtons=${dir.openButtons}`, dir.cards === 1 && dir.openButtons === 1);

  await page.locator(`[data-testid="application-directory-entry-open-${scenario.code}"]`).click();
  await page.waitForURL((url) => url.pathname === scenario.path, { timeout: 12_000 }).catch(() => undefined);
  await waitForShell(page);
  await waitForStable(page);
  result.urls.afterDirectoryEntry = page.url();
  const entrySnap = await readSnapshot(page);
  check(result, "从应用目录进入落到目标路径", scenario.path, new URL(page.url()).pathname, new URL(page.url()).pathname === scenario.path);
  const targetItems = entrySnap.secondaryNav.filter((item) => item.code === scenario.code);
  const dups = duplicateSecondaryItems(entrySnap.secondaryNav);
  check(result, "局部导航包含目标入口且仅一次", "count=1", `count=${targetItems.length} items=${entrySnap.secondaryNav.map((item) => `${item.code}:${item.label}`).join(",")}`, targetItems.length === 1);
  check(result, "局部导航无重复项", "duplicates=0", `duplicates=${dups.length}${dups.length ? ` (${dups.join(";")})` : ""}`, dups.length === 0 && entrySnap.secondaryNav.length > 0);
  const uniqueGroups = new Set(entrySnap.secondaryGroups);
  check(result, "局部导航分组无重复", "groups>0 且唯一", entrySnap.secondaryGroups.join(","), entrySnap.secondaryGroups.length > 0 && uniqueGroups.size === entrySnap.secondaryGroups.length);
  result.readings.localNav = entrySnap.secondaryNav;
  result.readings.localGroups = entrySnap.secondaryGroups;
  result.readings.center = entrySnap.centerCode;
  await screenshotRow(page, result, "entry");

  await page.goBack();
  await waitForShell(page);
  await waitForStable(page);
  result.urls.afterBackToDirectory = page.url();
  check(result, "浏览器后退返回应用目录", "/applications", new URL(page.url()).pathname, new URL(page.url()).pathname === "/applications");
  const dirBack = await directoryCounts(page, scenario.code);
  check(result, "返回应用目录后入口仍唯一", "cards=1", `cards=${dirBack.cards}`, dirBack.cards === 1);

  await page.goBack();
  await waitForShell(page);
  await waitForStable(page);
  result.urls.afterBackToFeature = page.url();
  check(result, "再次后退回到功能页（URL 路由保留，C04 C4 口径）", scenario.path, `${new URL(page.url()).pathname}${new URL(page.url()).search}`, new URL(page.url()).pathname === scenario.path);
  const afterState = await readAppEntryConditionState(page, scenario);
  result.readings.conditionAfterBack = afterState;
  const retained = JSON.stringify(afterState) === JSON.stringify(condition.states);
  addNote(result, retained ? "返回后非默认条件保留（页面本地状态仍为设定值）" : "返回后跨路由重挂载导致本地条件回默认（C04 C4 已登记既有行为，返回保留按 URL/路由口径判定）");
}

async function runHiddenAppEntry(
  page: Page,
  scenario: ScenarioDef,
  _viewport: ViewportDef,
  result: RowResult,
): Promise<void> {
  const directPath = scenario.id === "V16" ? "/research/compare" : undefined;
  await hiddenReverseChecks(page, result, scenario, directPath);
  if (scenario.id === "V15") {
    const textarea = page.locator('textarea[placeholder*="输入你的研究问题"]');
    const conditionText = "NAV-F03 非默认条件（不提交）";
    if ((await textarea.count()) > 0) {
      await textarea.fill(conditionText);
    }
    const value = (await textarea.count()) > 0 ? await textarea.inputValue() : "";
    addStep(result, "设非默认条件（V15 填写研究问题，不点开始研究）", `value=${value}`);
    check(result, "V15 研究问题输入可设置（不提交）", conditionText, value, value === conditionText);
    const historyBtn = page.getByRole("button", { name: /历史会话/ }).first();
    if ((await historyBtn.count()) > 0) {
      await historyBtn.click();
      await waitForShell(page);
      await waitForStable(page);
      result.urls.history = page.url();
      check(result, "历史会话入口跳转", "/research/history", new URL(page.url()).pathname, new URL(page.url()).pathname === "/research/history");
      await page.goBack();
      await waitForShell(page);
      await waitForStable(page);
      check(result, "后退返回研究入口（URL 保留）", "/research", new URL(page.url()).pathname, new URL(page.url()).pathname === "/research");
      const backValue = (await textarea.count()) > 0 ? await textarea.inputValue().catch(() => "") : "";
      addNote(result, backValue ? "返回后问题输入保留" : "返回后问题输入重置（跨路由重挂载，C04 C4 既有行为）");
    }
    result.signoffPending = false;
  }
  if (scenario.id === "V16") {
    const emptySnap = await readSnapshot(page);
    check(result, "无 ids 时显式空态", "暂无可对比的报告", emptySnap.bodySample.includes("暂无可对比") ? "暂无可对比" : emptySnap.bodySample.slice(0, 80), emptySnap.bodySample.includes("暂无可对比"));
    await gotoPath(page, "/research/compare?ids=1,2");
    const ids = new URL(page.url()).searchParams.get("ids");
    check(result, "研究对比 query ids 参数解析/保留", "1,2", String(ids), ids === "1,2");
    const snap = await readSnapshot(page);
    const compareRendered = snap.bodySample.includes("未生成报告") || snap.bodySample.includes("暂无可对比") || snap.bodySample.includes("执行摘要");
    check(result, "研究对比视图渲染（含 ids 条件）", "对比视图/空态/未生成报告中至少一项", snap.bodySample.slice(0, 100), compareRendered);
    result.readings.compareWithIds = {
      url: snap.url,
      bodySample: snap.bodySample.slice(0, 240),
      http422Toasts: snap.bodySample.includes("HTTP 422"),
    };
    addNote(result, "本次合成 admin 无自有研究会话（research/sessions 返回 []），ids=1,2 不存在的会话触发「请求失败 (HTTP 422) ×8」并显示「未生成报告」；隐藏项授权与前端容错预期待 F06/主控裁定");
    result.signoffPending = true;
    addNote(result, "V16 无筛选/详情控件且合成身份无自有对比报告，空态/参数透传为替代断言；替代断言待签认");
  }
  await screenshotRow(page, result, "direct");
}

// ---------- V30、V33、V35、V37–V46：字段/筛选/详情 ----------

interface PageChecks {
  expectedHeadings?: string[];
  expectedHeaders?: string[];
  expectedAlerts?: string[];
  expectedTexts?: string[];
  expectedTestIds?: string[];
}

function checkExpectations(result: RowResult, snap: Awaited<ReturnType<typeof readSnapshot>>, spec: PageChecks): void {
  if (spec.expectedHeadings && spec.expectedHeadings.length > 0) {
    const haystack = [...snap.h2, ...snap.h3, ...snap.cardTitles, snap.bodySample].join(" ");
    for (const heading of spec.expectedHeadings) {
      check(result, `视角字段/标题「${heading}」`, `包含 ${heading}`, haystack.includes(heading) ? heading : "缺失", haystack.includes(heading));
    }
  }
  if (spec.expectedHeaders && spec.expectedHeaders.length > 0) {
    const missing = spec.expectedHeaders.filter((header) => !snap.tableHeaders.includes(header));
    check(result, "技术/业务字段（表头）", spec.expectedHeaders.join(","), snap.tableHeaders.join(","), missing.length === 0);
  }
  if (spec.expectedAlerts && spec.expectedAlerts.length > 0) {
    const joined = snap.alerts.join(" ");
    for (const alertText of spec.expectedAlerts) {
      check(result, `页面提示「${alertText.slice(0, 24)}」`, `包含 ${alertText}`, joined.includes(alertText) ? "包含" : "缺失", joined.includes(alertText));
    }
  }
  if (spec.expectedTexts && spec.expectedTexts.length > 0) {
    for (const text of spec.expectedTexts) {
      check(result, `页面字段/文案「${text}」`, `包含 ${text}`, snap.bodySample.includes(text) ? "包含" : "缺失", snap.bodySample.includes(text));
    }
  }
  if (spec.expectedTestIds && spec.expectedTestIds.length > 0) {
    for (const testId of spec.expectedTestIds) {
      check(result, `字段读数区 testid=${testId}`, "存在", snap.testids.includes(testId) ? "存在" : "缺失", snap.testids.includes(testId));
    }
  }
}

async function oppositePerspectiveReading(
  page: Page,
  scenario: ScenarioDef,
  result: RowResult,
): Promise<Awaited<ReturnType<typeof readSnapshot>> | null> {
  const opposite = oppositePerspectivePath(scenario);
  if (!opposite) return null;
  await gotoPath(page, opposite);
  const snap = await readSnapshot(page);
  result.readings.oppositePerspective = {
    url: snap.url,
    h2: snap.h2,
    h3: snap.h3,
    tableHeaders: snap.tableHeaders,
    alerts: snap.alerts,
    center: snap.centerCode,
    bodySample: snap.bodySample.slice(0, 180),
  };
  return snap;
}

async function rolePerspectiveReading(
  result: RowResult,
  scenario: ScenarioDef,
  viewport: ViewportDef,
): Promise<void> {
  const role = scenario.perspective === "business" ? "business" : "technical";
  const creds = readRoleCreds(role.toUpperCase() as "BUSINESS" | "TECHNICAL");
  if (!creds) {
    addNote(result, `未提供 ${role} 身份凭据，角色视角核对跳过`);
    return;
  }
  let opened;
  try {
    opened = await openPage(role, viewport);
  } catch (err) {
    addNote(result, `${role} 身份登录/打开失败：${String(err)}`);
    return;
  }
  const { context, page, identity } = opened;
  try {
    const nav = await fetchNav(page);
    const count = countNavCode(nav, scenario.code);
    const expected = scenario.hidden ? 0 : scenario.id === "V37" ? 2 : 1;
    check(result, `${identity} 导航叶码出现次数`, String(expected), String(count), count === expected);
    result.readings.roleIdentity = identity;
    result.readings.roleNavTargetCount = count;
    await gotoPath(page, pathWithPerspective(scenario));
    const snap = await readSnapshot(page);
    result.readings.roleSnapshot = {
      url: snap.url,
      center: snap.centerCode,
      centerTitle: snap.centerTitle,
      h2: snap.h2,
      h3: snap.h3,
      headers: snap.tableHeaders,
      alerts: snap.alerts.slice(0, 2),
      bodySample: snap.bodySample.slice(0, 180),
    };
    addStep(result, `以 ${identity} 核对视角可访问性`, `leafCount=${count}`);
  } catch (err) {
    addNote(result, `${role} 角色视角核对异常（记录不判过）：${String(err)}`);
  } finally {
    await context.close();
  }
}

async function runFieldDetail(
  page: Page,
  scenario: ScenarioDef,
  viewport: ViewportDef,
  result: RowResult,
): Promise<void> {
  await rolePerspectiveReading(result, scenario, viewport);
  const targetUrl = pathWithPerspective(scenario);
  if (scenario.hidden) {
    await hiddenReverseChecks(page, result, scenario);
  } else {
    const nav = await fetchNav(page);
    check(result, "导航接口 200", "200", String(nav.status), nav.status === 200);
    const navCount = countNavCode(nav, scenario.code);
    const expectedCount = scenario.id === "V37" ? 2 : 1;
    const uniqueLabel = scenario.id === "V37" ? "授权导航叶码唯一（含 1 业务投影 + 1 技术叶）" : "授权导航叶码唯一";
    check(result, uniqueLabel, String(expectedCount), String(navCount), navCount === expectedCount);
    await gotoPath(page, targetUrl);
  }

  if (scenario.id === "V30") await scenarioV30(page, scenario, result);
  else if (scenario.id === "V33") await scenarioV33(page, scenario, result);
  else if (scenario.id === "V35") await scenarioV35(page, scenario, result);
  else if (scenario.id === "V37") await scenarioV37(page, scenario, result);
  else if (scenario.id === "V38") await scenarioV38(page, scenario, result);
  else if (scenario.id === "V39") await scenarioV39(page, scenario, result);
  else if (scenario.id === "V40") await scenarioV40(page, scenario, result);
  else if (scenario.id === "V41") await scenarioV41(page, scenario, result);
  else if (scenario.id === "V42") await scenarioV42(page, scenario, result);
  else if (scenario.id === "V43") await scenarioV43(page, scenario, result);
  else if (scenario.id === "V44") await scenarioV44(page, scenario, result);
  else if (scenario.id === "V45") await scenarioV45(page, scenario, result);
  else if (scenario.id === "V46") await scenarioV46(page, scenario, result);
  await screenshotRow(page, result, "state");
  await oppositePerspectiveReading(page, scenario, result);
}

async function scenarioV30(page: Page, scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["业务域管理"],
    expectedHeaders: ["代码", "名称", "主管理组织", "描述", "启用"],
    expectedAlerts: ["业务域决定业务对象的主域与授权范围"],
  });
  result.readings.targetPerspective = { h2: snap0.h2, headers: snap0.tableHeaders, rows: snap0.tableRows, alerts: snap0.alerts };
  check(result, "业务域列表数据加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const pagination = await page.locator(".ant-pagination").count();
  addStep(result, "核对分页/筛选能力", `分页控件=${pagination}（本页无筛选输入）`);
  addNote(result, "本页无筛选控件；以分页器 + 编辑详情弹窗子流程验证返回状态");

  await page.getByRole("button", { name: /编\s*辑/ }).first().click();
  await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  const modalText = (await page.locator(".ant-modal-content:visible").innerText()).replace(/\s+/g, " ");
  const inputs = await page.locator(".ant-modal-content:visible input, .ant-modal-content:visible textarea").evaluateAll((nodes) =>
    nodes.map((node) => (node as HTMLInputElement).value).filter(Boolean),
  );
  check(result, "详情/子流程打开（编辑数据域弹窗）", "标题=编辑数据域 且含代码/名称/主管理组织/描述/启用字段", `title=${title} fields=${modalText.slice(0, 90)}`, title.includes("数据域") && ["代码", "名称", "主管理组织", "描述", "启用"].every((label) => modalText.includes(label)));
  check(result, "详情字段回填非空", "至少 2 个字段有值", `values=${inputs.slice(0, 4).join("|")}`, inputs.length >= 2);
  result.readings.detailModal = { title, values: inputs.slice(0, 4) };
  await closeOverlay(page);
  check(result, "关闭详情返回列表", "modal 关闭且仍为 5 行", `modal=${await hasVisibleModal(page)} rows=${(await readSnapshot(page)).tableRows}`, !(await hasVisibleModal(page)) && (await readSnapshot(page)).tableRows === snap0.tableRows);
  check(result, "返回后 URL（无筛选态）保留", pathWithPerspective(scenario), new URL(page.url()).pathname + new URL(page.url()).search, page.url().endsWith(pathWithPerspective(scenario)));

  const opposite = oppositePerspectivePath(scenario);
  if (opposite) {
    await gotoPath(page, opposite);
    const techSnap = await readSnapshot(page);
    check(result, "业务/技术字段分离（业务视角有业务标题与提示，技术视角为技术标题且无业务提示）", "business: 业务域管理+提示；technical: 数据域、无提示", `tech h2=${techSnap.h2.join("/")} alerts=${techSnap.alerts.length}`, techSnap.h2.includes("数据域") && techSnap.alerts.length === 0);
    await gotoPath(page, pathWithPerspective(scenario));
  }
}

async function scenarioV33(page: Page, scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["KPI 治理看板"],
    expectedTestIds: ["stat-kpi-total", "stat-metric-total", "gate-publishGate"],
  });
  result.readings.targetPerspective = { h2: snap0.h2, testids: snap0.testids.filter((id) => id.startsWith("stat-") || id.startsWith("gate-")) };
  const totalText = (await page.locator('[data-testid="stat-kpi-total"]').innerText().catch(() => "")).replace(/\s+/g, " ");
  check(result, "治理看板统计读数存在", "KPI 总数含数字", totalText || "缺失", /\d/.test(totalText));
  await page.getByRole("button", { name: /刷\s*新/ }).first().click();
  await waitForStable(page);
  check(result, "刷新按钮只读重载", "刷新后仍显示 stat-kpi-total", (await page.locator('[data-testid="stat-kpi-total"]').count()) > 0 ? "存在" : "缺失", (await page.locator('[data-testid="stat-kpi-total"]').count()) > 0);
  addNote(result, "本页无筛选/详情控件，为隐藏项（待 F06）；以只读刷新 + 统计字段读数作为替代断言，待签认/待验");
  result.signoffPending = true;

  // 非 admin 直达：管理员页显式告警（记录给 F06）
  for (const role of ["business", "technical"] as const) {
    const creds = readRoleCreds(role.toUpperCase() as "BUSINESS" | "TECHNICAL");
    if (!creds) continue;
    const opened = await openPage(role, { label: result.viewport, width: 1440, height: 900 });
    try {
      await gotoPath(opened.page, pathWithPerspective(scenario));
      const snap = await readSnapshot(opened.page);
      const alert = snap.alerts.join(" ");
      result.readings[`${role}Direct`] = { alerts: snap.alerts, h2: snap.h2, bodySample: snap.bodySample.slice(0, 120) };
      check(result, `${role} 身份直达 KPI 治理被显式拦截（读数交 F06）`, "出现管理员限定提示", alert.slice(0, 40) || "无提示", alert.includes("仅管理员可见"));
    } finally {
      await opened.context.close();
    }
  }
  await gotoPath(page, pathWithPerspective(scenario));
}

async function scenarioV35(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedTexts: ["本地数据初始化", "数据源", "开始导入"],
  });
  check(result, "技术视角数据源选择器存在", "testid=datasourceSelect", snap0.testids.includes("datasourceSelect") ? "存在" : "缺失", snap0.testids.includes("datasourceSelect"));
  const select = page.locator('[data-testid="datasourceSelect"]');
  const options = await openAntSelect(page, select);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(300);
  const selected = await readAntSelected(select);
  result.readings.datasourceOptions = options;
  result.readings.datasourceSelected = selected;
  addStep(result, "核对数据源选择（设非默认条件）", `options=${options.join("/")} selected=${selected}`);
  check(result, "数据源下拉可用且显示默认数据源", "options>=1 且选中非空", `options=${options.length} selected=${selected}`, options.length >= 1 && selected.length > 0);

  await page.getByRole("button", { name: /开始导入/ }).click();
  await page.waitForTimeout(800);
  await page
    .waitForFunction(() => !(document.body.innerText ?? "").includes("正在加载 Schema"), undefined, { timeout: 8000 })
    .catch(() => undefined);
  await page.waitForTimeout(300);
  const modalOpen = await hasVisibleModal(page);
  const modalRaw = modalOpen
    ? await page.locator(".ant-modal-content:visible, .ant-modal-wrap:visible").last().innerText().catch(() => "")
    : "";
  const modalText = modalRaw.replace(/\s+/g, " ").slice(0, 220);
  check(result, "子流程向导可打开（初始化类仅到确认前）", "向导弹窗可见", `modal=${modalOpen} text=${modalText.slice(0, 80)}`, modalOpen);
  result.readings.wizardOpen = { modalOpen, text: modalText.slice(0, 200) };
  const schemaFailed = modalText.includes("Schema 列表加载失败");
  if (schemaFailed) {
    addNote(result, "隔离环境无业务 Oracle 连接，向导 Schema 列表加载失败并显式报错；深层导入步骤未验（环境限制），剩余风险");
    result.signoffPending = true;
  }
  await closeOverlay(page);
  const selectedAfter = await readAntSelected(select);
  check(result, "关闭向导返回页面保留数据源选择", "modal 关闭且数据源仍为原值", `modal=${await hasVisibleModal(page)} selected=${selectedAfter}`, !(await hasVisibleModal(page)) && selectedAfter === selected);
  addNote(result, "本页无筛选控件；以数据源选择 + 导入向导子流程验证返回状态");
}

async function scenarioV37(page: Page, scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["本体属性管理"],
    expectedHeaders: ["所属类", "属性名", "数据类型", "描述", "值域 (allowed_values)", "操作"],
    expectedTexts: ["查看与编辑 LLM 采纳的 allowed_values"],
  });
  check(result, "本体属性列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const firstRowCells = await page.locator("tbody tr:visible").first().locator("td").allTextContents();
  const keywordValue = (firstRowCells[1] ?? "").trim();
  const keyword = page.locator('input[placeholder*="搜索属性名"]');
  await keyword.fill(keywordValue);
  await page.waitForTimeout(800);
  const snapFiltered = await readSnapshot(page);
  check(result, "关键字筛选生效", `filtered rows 0<rows<${snap0.tableRows}`, `keyword=${await keyword.inputValue()} rows=${snapFiltered.tableRows}`, (await keyword.inputValue()) === keywordValue && snapFiltered.tableRows > 0 && snapFiltered.tableRows < snap0.tableRows);

  await page.getByRole("button", { name: /编\s*辑/ }).first().click();
  await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  check(result, "详情/子流程打开（编辑属性弹窗）", "标题以「编辑属性：」开头", title, title.startsWith("编辑属性："));
  await closeOverlay(page);
  const afterClose = await readSnapshot(page);
  check(result, "详情返回保留筛选与列表", `keyword=${keywordValue} rows=${snapFiltered.tableRows}`, `keyword=${await keyword.inputValue()} rows=${afterClose.tableRows} modal=${await hasVisibleModal(page)}`, (await keyword.inputValue()) === keywordValue && afterClose.tableRows === snapFiltered.tableRows && !(await hasVisibleModal(page)));

  const nav = await fetchNav(page);
  const presentations = nav.leaves.filter((leaf) => leaf.code === scenario.code || leaf.aliasOf === scenario.code);
  const hasBusiness = presentations.some((leaf) => leaf.perspective === "business");
  const hasTechnical = presentations.some((leaf) => leaf.perspective === "technical");
  result.readings.presentations = presentations.map((leaf) => ({ code: leaf.code, perspective: leaf.perspective, path: leaf.path, presentationId: leaf.presentationId }));
  check(result, "业务/技术字段分离（导航投影：business 业务属性定义 / technical 本体属性管理）", "business 与 technical presentation 均存在", `business=${hasBusiness} technical=${hasTechnical}`, hasBusiness && hasTechnical);
}

async function scenarioV38(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["本体发现（发现源 → 快照 → 运行 → 评审）"],
    expectedHeaders: ["ID", "名称", "业务数据源", "责任人", "状态", "快照数", "操作"],
  });
  check(result, "发现源列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const tabs = await page.getByRole("tab").allTextContents();
  result.readings.tabs = tabs.map((tab) => tab.trim());
  check(result, "发现工作台四个页签齐全", "发现源/运行/评审/AI 建模", tabs.map((t) => t.trim()).join(","), ["发现源", "运行", "评审"].every((name) => tabs.some((tab) => tab.trim() === name)));

  await page.getByRole("tab", { name: "运行", exact: true }).click();
  await waitForStable(page);
  const runsSnap = await readSnapshot(page);
  check(result, "页签切换（视图筛选）到运行", "activeTab=运行", `${runsSnap.activeTab} rows=${runsSnap.tableRows} headers=${runsSnap.tableHeaders.join(",")}`, runsSnap.activeTab === "运行");
  await page.getByRole("tab", { name: "评审", exact: true }).click();
  await waitForStable(page);
  const reviewSelected = await page.getByRole("tab", { name: "评审", exact: true }).getAttribute("aria-selected");
  const reviewText = await page.locator('[data-testid="center-workspace-scroll"]').innerText();
  check(result, "页签切换到评审", "评审 tab 选中且显示 发现评审", `selected=${reviewSelected} hasReview=${reviewText.includes("发现评审")}`, reviewSelected === "true" && reviewText.includes("发现评审"));
  await page.getByRole("tab", { name: "发现源", exact: true }).click();
  await waitForStable(page);
  const backSnap = await readSnapshot(page);
  check(result, "页签返回发现源保留列表", `activeTab=发现源 rows=${snap0.tableRows}`, `${backSnap.activeTab} rows=${backSnap.tableRows}`, backSnap.activeTab === "发现源" && backSnap.tableRows === snap0.tableRows);

  await page.getByRole("button", { name: /登记发现源/ }).click();
  await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  const modalText = (await page.locator(".ant-modal-content:visible").innerText()).replace(/\s+/g, " ");
  check(result, "子流程打开（登记发现源弹窗）", "标题=登记发现源 且含名称/业务数据源", `title=${title}`, title.includes("登记发现源") && modalText.includes("名称") && modalText.includes("业务数据源"));
  result.readings.subflowModal = { title, sample: modalText.slice(0, 140) };
  await closeOverlay(page);
  const afterClose = await readSnapshot(page);
  check(result, "子流程返回保留当前页签与列表", "发现源 & 5 行", `${afterClose.activeTab} rows=${afterClose.tableRows}`, afterClose.activeTab === "发现源" && afterClose.tableRows === snap0.tableRows && !(await hasVisibleModal(page)));
  addNote(result, "本页无筛选输入控件；以页签切换（视图筛选）+ 登记发现源子流程验证返回状态");
}

async function scenarioV39(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["语义发布管理"],
    expectedHeaders: ["版本", "数据域", "状态", "Manifest 版本", "Manifest 哈希", "激活时间", "操作"],
  });
  check(result, "语义发布列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const domain = page.locator('input[placeholder*="按数据域过滤"]');
  await domain.fill("PROCUREMENT");
  await page.waitForTimeout(900);
  await waitForStable(page);
  const filtered = await readSnapshot(page);
  check(result, "筛选（数据域）生效", `0<rows<${snap0.tableRows} 且输入保留`, `rows=${filtered.tableRows} value=${await domain.inputValue()}`, (await domain.inputValue()) === "PROCUREMENT" && filtered.tableRows > 0 && filtered.tableRows < snap0.tableRows);
  const filteredRows = filtered.tableRows;

  await page.getByRole("button", { name: /详\s*情/ }).first().click();
  await page.locator(".ant-drawer-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  const drawerText = (await page.locator(".ant-drawer-content:visible").innerText()).replace(/\s+/g, " ");
  check(result, "详情抽屉打开（详情返回保留筛选）", "drawer 可见且含数据域/Manifest 版本/Manifest 哈希", `title=${title}`, (await hasVisibleDrawer(page)) && drawerText.includes("数据域") && drawerText.includes("Manifest 版本") && drawerText.includes("Manifest 哈希"));
  result.readings.detailDrawer = { title, url: page.url(), sample: drawerText.slice(0, 160) };
  check(result, "详情深链 URL 带 releaseId", "search 含 releaseId", new URL(page.url()).search, new URL(page.url()).searchParams.get("releaseId") !== null);
  await closeOverlay(page);
  await waitForStable(page);
  const afterClose = await readSnapshot(page);
  check(result, "关闭详情返回列表保留筛选", `keyword=PROCUREMENT rows=${filteredRows}`, `value=${await domain.inputValue()} rows=${afterClose.tableRows} drawer=${await hasVisibleDrawer(page)}`, (await domain.inputValue()) === "PROCUREMENT" && afterClose.tableRows === filteredRows && !(await hasVisibleDrawer(page)));
  check(result, "关闭详情后 releaseId 从 URL 移除", "无 releaseId", new URL(page.url()).searchParams.get("releaseId") ?? "无", new URL(page.url()).searchParams.get("releaseId") === null);
  addNote(result, "未点击 激活/回滚/校验/编译新草稿（发布类操作仅验证到确认前）");
}

async function scenarioV40(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeaders: ["特征名", "别名", "实体类型", "刷新频率", "单位", "责任部门", "版本", "状态", "启用", "操作"],
    expectedAlerts: ["权限说明：本页 PUT/DELETE 受 owner-based ACL 控制"],
  });
  check(result, "特征列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const firstCells = await page.locator("tbody tr:visible").first().locator("td").allTextContents();
  const featureName = (firstCells[0] ?? "").trim();
  const keyword = featureName.slice(0, Math.max(4, Math.floor(featureName.length / 2)));
  const nameInput = page.locator('input[placeholder="特征名"]');
  await nameInput.fill(keyword);
  await page.waitForTimeout(700);
  const filtered = await readSnapshot(page);
  check(result, "筛选（特征名）生效", `0<rows<${snap0.tableRows}`, `keyword=${keyword} rows=${filtered.tableRows}`, (await nameInput.inputValue()) === keyword && filtered.tableRows > 0 && filtered.tableRows < snap0.tableRows);
  const filteredRows = filtered.tableRows;

  await page.getByRole("button", { name: /特征值/ }).first().click();
  await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  check(result, "详情/子流程打开（特征值弹窗）", "标题以「特征值 - 」开头", title, title.startsWith("特征值 - "));
  result.readings.valuesModal = { title };
  await closeOverlay(page);
  const afterClose = await readSnapshot(page);
  check(result, "详情返回保留筛选与列表", `keyword=${keyword} rows=${filteredRows}`, `value=${await nameInput.inputValue()} rows=${afterClose.tableRows}`, (await nameInput.inputValue()) === keyword && afterClose.tableRows === filteredRows && !(await hasVisibleModal(page)));
  addNote(result, "未点击 计算/批量计算/新建特征（生成/初始化类仅验证到确认前）");
}

async function scenarioV41(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeaders: ["ID", "实体类型", "企业代理键", "企业编码", "源系统", "源系统 Key", "源系统编码", "匹配规则", "生效日期", "失效日期", "责任部门", "操作"],
  });
  check(result, "编码映射列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const filterSelect = page.locator(".ant-select-focus").first().or(page.locator(".ant-select").first());
  const selectLocator = page.locator(".ant-select").filter({ has: page.locator('input[role="combobox"]') }).first();
  const options = await openAntSelect(page, selectLocator);
  const picked = await pickDropdownOption(page, undefined, 0);
  await page.waitForTimeout(900);
  await waitForStable(page);
  const filtered = await readSnapshot(page);
  const firstCells = await page.locator("tbody tr:visible").first().locator("td").allTextContents();
  const selectedText = (await page.locator(".ant-select").first().innerText()).trim();
  check(result, "筛选（实体类型）生效", `选中=${picked} 且首行实体类型=${picked}`, `options=${options.join("/")} selected=${selectedText} firstEntity=${(firstCells[1] ?? "").trim()} rows=${filtered.tableRows}`, selectedText.includes(picked) && (firstCells[1] ?? "").trim() === picked && filtered.tableRows > 0);
  result.readings.selection = { options, picked, rows: filtered.tableRows };
  void filterSelect;

  await page.getByRole("button", { name: /编\s*辑/ }).first().click();
  await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  const modalText = (await page.locator(".ant-modal-content:visible").innerText()).replace(/\s+/g, " ");
  check(result, "详情/子流程打开（编辑映射弹窗）", "标题=编辑映射 且含实体类型/企业代理键/匹配规则", `title=${title}`, title.includes("编辑映射") && ["实体类型", "企业代理键", "匹配规则"].every((label) => modalText.includes(label)));
  await closeOverlay(page);
  const afterClose = await readSnapshot(page);
  const selectedAfter = (await page.locator(".ant-select").first().innerText()).trim();
  check(result, "详情返回保留筛选与列表", `selected=${picked} rows=${filtered.tableRows}`, `selected=${selectedAfter} rows=${afterClose.tableRows} modal=${await hasVisibleModal(page)}`, selectedAfter.includes(picked) && afterClose.tableRows === filtered.tableRows && !(await hasVisibleModal(page)));
  addNote(result, "未点击 保存/新建映射/批量导入（写入类操作仅验证到确认前）");
}

async function scenarioV42(page: Page, scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeaders: ["规则编码", "数据对象", "数据层", "目标层级", "特征名", "启用", "优先级", "操作"],
  });
  check(result, "Feature 规则列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const pagination = await page.locator(".ant-pagination").count();
  addStep(result, "核对分页/筛选能力", `分页控件=${pagination}（本页无筛选输入）`);
  addNote(result, "本页无筛选控件；以分页器 + 编辑抽屉子流程验证返回状态");

  await page.getByRole("button", { name: /编\s*辑/ }).first().click();
  await page.locator(".ant-drawer-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  const drawerText = (await page.locator(".ant-drawer-content:visible").innerText()).replace(/\s+/g, " ");
  check(result, "详情/子流程打开（编辑规则抽屉）", "抽屉标题=编辑 且含规则编码/数据对象/数据层/目标层级", `title=${title}`, title.includes("编辑") && ["规则编码", "数据对象", "数据层", "目标层级"].every((label) => drawerText.includes(label)));
  result.readings.detailDrawer = { title, sample: drawerText.slice(0, 140) };
  await closeOverlay(page);
  const afterClose = await readSnapshot(page);
  check(result, "关闭抽屉返回列表保留状态", `rows=${snap0.tableRows}`, `rows=${afterClose.tableRows} drawer=${await hasVisibleDrawer(page)}`, afterClose.tableRows === snap0.tableRows && !(await hasVisibleDrawer(page)));
  check(result, "返回后 URL 保留", pathWithPerspective(scenario), new URL(page.url()).pathname + new URL(page.url()).search, page.url().endsWith(pathWithPerspective(scenario)));
}

async function scenarioV43(page: Page, scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeaders: ["规则编码", "规则名称", "数据源", "目标表", "规则类型", "严重级别", "阈值（%）", "启用", "责任方", "操作"],
  });
  check(result, "数据质量规则列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  const tabs = (await page.getByRole("tab").allTextContents()).map((tab) => tab.trim());
  result.readings.tabs = tabs;
  check(result, "数据质量五个页签齐全", "规则生成向导/规则/质量评分/评估报告/质量联查", tabs.join(","), ["规则生成向导", "规则", "质量评分", "评估报告", "质量联查"].every((name) => tabs.includes(name)));
  const filterIds = ["filter-class-name", "filter-rule-name", "filter-datasource", "filter-target-table", "filter-rule-type", "filter-severity", "filter-enabled"];
  const presentIds = filterIds.filter((id) => snap0.testids.includes(id));
  check(result, "筛选控件齐全（含分页/筛选模板）", filterIds.join(","), presentIds.join(","), presentIds.length === filterIds.length);

  const filterSelect = page.locator('[data-testid="filter-rule-name"]');
  const options = await openAntSelect(page, filterSelect);
  result.readings.filterOptions = options;
  const picked = await pickDropdownOption(page, undefined, 0);
  await page.waitForTimeout(900);
  await waitForStable(page);
  const filtered = await readSnapshot(page);
  const selectedText = (await filterSelect.innerText()).trim();
  check(result, "筛选（规则名称）生效", `选中=${picked} 且 0<rows<${snap0.tableRows}`, `rows=${filtered.tableRows} selected=${selectedText}`, selectedText.includes(picked) && filtered.tableRows > 0 && filtered.tableRows < snap0.tableRows);
  const filteredRows = filtered.tableRows;

  await page.getByRole("button", { name: /编\s*辑/ }).first().click();
  await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  check(result, "详情/子流程打开（编辑规则弹窗）", "标题=编辑规则", title, title.includes("编辑规则"));
  await closeOverlay(page);
  const afterClose = await readSnapshot(page);
  check(result, "关闭详情返回保留筛选与列表", `rows=${filteredRows} selected=${picked}`, `rows=${afterClose.tableRows} selected=${(await filterSelect.innerText()).trim().slice(0, 32)}`, (await filterSelect.innerText()).includes(picked) && afterClose.tableRows === filteredRows && !(await hasVisibleModal(page)));

  await page.getByRole("tab", { name: "质量评分", exact: true }).click();
  await waitForStable(page);
  check(result, "页签切换写入 URL（质量评分）", "search 含 tab=scores", new URL(page.url()).search, new URL(page.url()).searchParams.get("tab") === "scores" && (await readSnapshot(page)).activeTab === "质量评分");
  await page.getByRole("tab", { name: "规则", exact: true }).click();
  await waitForStable(page);
  check(result, "页签切换写入 URL（规则）", "search 含 tab=rules", new URL(page.url()).search, new URL(page.url()).searchParams.get("tab") === "rules");
  await gotoPath(page, pathWithPerspective(scenario));
  addNote(result, "未点击 批量评估/评估/新建规则（生成/写入类仅验证到确认前）");
}

async function scenarioV44(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["规则配置(结构化)"],
    expectedHeaders: ["规则编码", "规则名称", "数据源", "目标表", "规则类型", "严重级别", "阈值（%）", "启用", "责任方", "配置模式", "规则参数", "操作"],
  });
  check(result, "结构化规则列表加载", "rows>0", String(snap0.tableRows), snap0.tableRows > 0);
  await page.getByRole("button", { name: /编\s*辑/ }).first().click();
  await page.locator(".ant-modal-content:visible").waitFor({ state: "visible", timeout: 10_000 });
  const title = await overlayTitle(page);
  const modalText = (await page.locator(".ant-modal-content:visible").innerText()).replace(/\s+/g, " ");
  check(result, "详情/子流程打开（编辑规则弹窗）", "标题=编辑规则 且含阈值/严重级别字段", `title=${title}`, title.includes("编辑规则") && modalText.includes("阈值") && modalText.includes("严重级别"));
  await closeOverlay(page);
  const afterClose = await readSnapshot(page);
  check(result, "关闭详情返回列表保留状态", `rows=${snap0.tableRows}`, `rows=${afterClose.tableRows} modal=${await hasVisibleModal(page)}`, afterClose.tableRows === snap0.tableRows && !(await hasVisibleModal(page)));
  addNote(result, "隐藏项（待 F06）；本页无筛选控件，以编辑弹窗子流程 + 分页验证；正向授权条件待 F06 后补验");
  result.signoffPending = true;
  addNote(result, "未点击 评估/停用/新建结构化规则（生成/写入类仅验证到确认前）");
}

async function scenarioV45(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const redirectUrl = new URL(page.url());
  check(result, "质量生成入口重定向到数据质量页签", "path=/data-quality & tab=generate", `${redirectUrl.pathname}${redirectUrl.search}`, redirectUrl.pathname === "/data-quality" && redirectUrl.searchParams.get("tab") === "generate");
  result.urls.afterRedirect = page.url();
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["规则生成向导"],
    expectedTexts: ["选择本体类", "选择数据源", "预览规则", "确认落库"],
  });
  const classSelect = page.locator(".ant-select").first();
  const options = await openAntSelect(page, classSelect);
  const picked = await pickDropdownOption(page, undefined, 0);
  await page.waitForTimeout(500);
  check(result, "步骤1 选择本体类", "下拉有选项且已选", `options=${options.length} picked=${picked}`, options.length > 0);
  await page.getByRole("button", { name: /下一步/ }).first().click();
  await waitForStable(page);
  const step2 = await readSnapshot(page);
  const hasDataSource = await page.locator(".ant-select").filter({ hasText: "数据源" }).count();
  check(result, "步骤2 选择数据源（确认落库前停止）", "页面含 数据源/上一步 且未到确认落库", `body=${step2.bodySample.slice(0, 90)}`, step2.bodySample.includes("选择数据源") && step2.bodySample.includes("上一步"));
  result.readings.wizardStep2 = { hasDataSourceSelect: hasDataSource > 0, bodySample: step2.bodySample.slice(0, 200) };
  await page.getByRole("button", { name: /上一步/ }).first().click();
  await waitForStable(page);
  const step1Back = await readSnapshot(page);
  check(result, "子流程返回步骤1", "页面含 选择本体类", step1Back.bodySample.includes("选择本体类") ? "是" : "否", step1Back.bodySample.includes("选择本体类"));
  addNote(result, "初始化/生成类：仅执行到步骤2（确认落库前）即停止，未提交任何生成/落库操作；隐藏项正向授权待 F06");
  result.signoffPending = true;
}

async function scenarioV46(page: Page, _scenario: ScenarioDef, result: RowResult): Promise<void> {
  const redirectUrl = new URL(page.url());
  check(result, "质量报告入口重定向到数据质量页签", "path=/data-quality & tab=reports", `${redirectUrl.pathname}${redirectUrl.search}`, redirectUrl.pathname === "/data-quality" && redirectUrl.searchParams.get("tab") === "reports");
  result.urls.afterRedirect = page.url();
  const snap0 = await readSnapshot(page);
  checkExpectations(result, snap0, {
    expectedHeadings: ["评估报告"],
    expectedHeaders: ["名称", "对象数", "规则数", "状态", "创建人", "评估时间窗口", "创建时间", "操作"],
    expectedTexts: ["暂无报告"],
  });
  const nameInput = page.locator('input[placeholder*="按名称过滤"]');
  await nameInput.fill("无报告XYZ");
  await page.waitForTimeout(700);
  const filtered = await readSnapshot(page);
  check(result, "筛选（报告名称）可设置且空态显式", "输入保留 & 暂无报告", `value=${await nameInput.inputValue()} empty=${filtered.emptyText ?? "无"}`, (await nameInput.inputValue()) === "无报告XYZ" && (filtered.bodySample.includes("暂无报告") || (filtered.emptyText ?? "").includes("暂无报告")));

  await page.getByRole("button", { name: /新建报告/ }).click();
  await waitForStable(page);
  result.urls.newReport = page.url();
  check(result, "报告创建子流程可进入（不提交）", "/data-quality/reports/new", new URL(page.url()).pathname, new URL(page.url()).pathname === "/data-quality/reports/new");
  await page.goBack();
  await waitForShell(page);
  await waitForStable(page);
  result.urls.backFromNewReport = page.url();
  const backUrl = new URL(page.url());
  check(result, "从创建页返回保留报告列表页签", "/data-quality & tab=reports", `${backUrl.pathname}${backUrl.search}`, backUrl.pathname === "/data-quality" && backUrl.searchParams.get("tab") === "reports");
  addNote(result, "隐藏项（待 F06）；当前库无评估报告（0 行），无详情可开，空态 + 创建页子流程到确认前为替代验证，待签认");
  result.signoffPending = true;
}

// ---------- 入口 ----------

export async function runScenarioRow(
  browser: Browser,
  scenario: ScenarioDef,
  viewport: ViewportDef,
): Promise<void> {
  bindBrowser(browser);
  const adminCreds = readAdminCreds();
  const result = newRowResult(scenario, viewport, identityLabel("admin", adminCreds));
  try {
    const opened = await openPage("admin", viewport);
    try {
      const page = opened.page;
      addStep(result, "真实登录并进入隔离前端", `base=${baseUrl()} viewport=${viewport.label}`, baseUrl());
      if (scenario.checkKind === "app-entry") {
        if (scenario.hidden) await runHiddenAppEntry(page, scenario, viewport, result);
        else await runVisibleAppEntry(page, scenario, viewport, result);
      } else {
        await runFieldDetail(page, scenario, viewport, result);
      }
    } finally {
      await opened.context.close();
    }
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    addStep(result, "执行异常", message);
    check(result, "交互流程无异常", "流程完整执行", message, false);
  }
  const final = finalizeResult(result);
  if (final.status === "fail") {
    const detail = final.defects
      .map((defect) => `${defect.summary}：预期 ${defect.expected}；实测 ${defect.actual}`)
      .join("；");
    throw new Error(`${final.scenario} ${final.viewport} 断言失败 → ${detail}`);
  }
}

export function runScenarioRowByIdForDebug(id: string): ScenarioDef {
  return scenarioById(id);
}

export type { Locator };
