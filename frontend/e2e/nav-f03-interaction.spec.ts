/**
 * NAV-F03 · 19 场景 × 2 视口（1440×900 / 1920×1080）真实交互补验。
 *
 * 真实登录 + 真实隔离后端（禁止 page.route / mock / 静态 HTML / 改 DOM）。
 * 逐场景执行：非默认条件、应用目录入口唯一、局部导航无重复、视角字段、
 * 筛选/分页、详情或子流程、返回保留；隐藏项验反向授权并记「待 F06 权限矩阵」。
 *
 * 环境变量（凭据走安全渠道，不落仓库）：
 *   NAV_UI_USERNAME / NAV_UI_PASSWORD                 合成 admin（必填）
 *   NAV_UI_BASE_URL                                   真实隔离前端（默认 http://127.0.0.1:5224）
 *   NAV_UI_SHA                                        候选短 SHA（证据记录用）
 *   NAV_UI_BUSINESS_USERNAME / NAV_UI_BUSINESS_PASSWORD / NAV_UI_TECHNICAL_* / NAV_UI_NOAUTH_*
 *   NAV_F03_EVIDENCE_DIR                              证据目录（默认 ../../docs/nav/evidence/NAV-F03）
 */
import { test } from "@playwright/test";

import { SCENARIOS, VIEWPORTS } from "./support/navF03";

for (const scenario of SCENARIOS) {
  for (const viewport of VIEWPORTS) {
    test(`${scenario.id} ${scenario.name} ${viewport.label}`, async ({ browser }) => {
      const { runScenarioRow } = await import("./support/navF03Handlers");
      await runScenarioRow(browser, scenario, viewport);
    });
  }
}
