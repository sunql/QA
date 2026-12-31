/** NAV 视觉样板作用域（V1.3 · UI-V01 / UI-V05）契约测试。
 *
 * 覆盖三件事：
 * 1. **判定**：只有业务对象管理路由（/business-objects 及其详情）属于样板；
 * 2. **开关**：样板路由 + 浅色主题才挂作用域；普通路由 / 暗色模式不挂
 *    （总控「样板仅对隔离候选的 V31 路由启用」+ UI-V01「普通路由与暗色模式不受试验样式影响」）；
 * 3. **取值**：作用域内的 CSS 变量逐条等于《视觉验收标准》的标准值，且全局 token 未被改动
 *    （关闭样板后原有布局还原）。
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import {
  isNavSamplePath,
  NAV_SAMPLE_SCOPE_VARS,
  navSampleScopeStyle,
} from "../theme/navSampleScope";
import { LAYOUT_CSS_VARS } from "../theme/layoutTokens";

describe("样板路由判定", () => {
  it("业务对象管理列表与其详情属于样板", () => {
    expect(isNavSamplePath("/business-objects")).toBe(true);
    expect(isNavSamplePath("/business-objects/GR")).toBe(true);
  });

  it("其它路由与空值不属于样板", () => {
    expect(isNavSamplePath("/login")).toBe(false);
    expect(isNavSamplePath("/business")).toBe(false);
    expect(isNavSamplePath("/business-objects-other")).toBe(false);
    expect(isNavSamplePath("")).toBe(false);
    expect(isNavSamplePath(null)).toBe(false);
    expect(isNavSamplePath(undefined)).toBe(false);
  });
});

describe("样板作用域开关", () => {
  it("未启用时不产出任何覆写（走全局默认值）", () => {
    expect(navSampleScopeStyle(false)).toBeUndefined();
  });

  it("启用时产出全部标准值变量", () => {
    const style = navSampleScopeStyle(true);
    expect(style).toBeDefined();
    for (const key of Object.keys(NAV_SAMPLE_SCOPE_VARS)) {
      expect((style as Record<string, string>)[key]).toBe(
        NAV_SAMPLE_SCOPE_VARS[key],
      );
    }
  });
});

describe("标准值（docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md）", () => {
  it("通栏 64±2px", () => {
    expect(NAV_SAMPLE_SCOPE_VARS["--header-height"]).toBe("64px");
    expect(NAV_SAMPLE_SCOPE_VARS["--topbar-divider-color"]).toBe("transparent");
    expect(NAV_SAMPLE_SCOPE_VARS["--nav-panel-title-color"]).toBe("#161b22");
    expect(NAV_SAMPLE_SCOPE_VARS["--card-name-color"]).toBe("#161b22");
  });

  it("一级：普通文字 #B8CBE0（选中底 #3267A2 / 白字为全局值）", () => {
    expect(NAV_SAMPLE_SCOPE_VARS["--nav-rail-text"]).toBe("#b8cbe0");
  });

  it("二级：中心标题 18px、分组 16px、叶子选中文字 #2563C5", () => {
    expect(NAV_SAMPLE_SCOPE_VARS["--nav-panel-title-font-size"]).toBe("18px");
    expect(NAV_SAMPLE_SCOPE_VARS["--nav-group-font-size"]).toBe("16px");
    expect(NAV_SAMPLE_SCOPE_VARS["--nav-text-active"]).toBe("#2563c5");
  });

  it("工作区：标题 20px/600、标题色 #161B22", () => {
    expect(NAV_SAMPLE_SCOPE_VARS["--page-title-font-size"]).toBe("20px");
    expect(NAV_SAMPLE_SCOPE_VARS["--page-title-color"]).toBe("#161b22");
  });

  it("卡片：名称 16px 突出、真实已发布绿 #21966A", () => {
    expect(NAV_SAMPLE_SCOPE_VARS["--card-name-font-size"]).toBe("16px");
    expect(NAV_SAMPLE_SCOPE_VARS["--card-body-font-size"]).toBe("14px");
    expect(NAV_SAMPLE_SCOPE_VARS["--card-aux-font-size"]).toBe("13px");
    expect(NAV_SAMPLE_SCOPE_VARS["--nav-published-color"]).toBe("#21966a");
  });
});

describe("样板作用域取值必须落在**两个壳都用的** CSS module 上", () => {
  const centersCss = readFileSync(
    resolve(__dirname, "..", "components/layout/centers.module.css"),
    "utf8",
  );
  const layoutCss = readFileSync(
    resolve(__dirname, "..", "components/layout/layout.module.css"),
    "utf8",
  );
  const cardCss = readFileSync(
    resolve(__dirname, "..", "pages/business-object/BusinessObjectCardGrid.module.css"),
    "utf8",
  );

  it("通栏分隔线：旧壳（layout.module.css）与新壳（centers.module.css）都走同一变量", () => {
    // ⚠️ 两个 module 各自有一条 `.topBar`（CSS Modules 作用域独立）⇒ 只改一个 ⇒ 另一个壳不生效
    for (const css of [layoutCss, centersCss]) {
      expect(css).toMatch(
        /\.topBar\s*\{[^}]*border-bottom:\s*1px solid var\(--topbar-divider-color,\s*var\(--color-border\)\)/,
      );
    }
  });

  it("二级中心标题色走样板变量（全局默认仍是 --color-text）", () => {
    expect(centersCss).toMatch(
      /\.secondaryTitle\s*\{[^}]*color:\s*var\(--nav-panel-title-color,\s*var\(--color-text\)\)/,
    );
  });

  it("卡片名色走样板变量（全局默认仍是 inherit）", () => {
    expect(cardCss).toMatch(
      /\.name\s*\{[^}]*color:\s*var\(--card-name-color,\s*inherit\)/,
    );
  });
});

describe("DEV-02 · 通栏无灰缝（样板作用域内去掉分隔线）", () => {
  const layoutCss = readFileSync(
    resolve(__dirname, "..", "components/layout/layout.module.css"),
    "utf8",
  );

  it("通栏底部分隔线走样板变量（全局默认仍是原色）", () => {
    expect(layoutCss).toMatch(
      /\.topBar\s*\{[^}]*border-bottom:\s*1px solid var\(--topbar-divider-color,\s*var\(--color-border\)\)/,
    );
  });

  it("样板作用域把该变量置为 transparent ⇒ 通栏无灰缝，且不改全局", () => {
    expect(NAV_SAMPLE_SCOPE_VARS["--topbar-divider-color"]).toBe("transparent");
    // 该变量**不是全局 token** ⇒ 普通路由 / 暗色模式不受样板影响
    expect(LAYOUT_CSS_VARS["--topbar-divider-color"]).toBeUndefined();
  });
});

describe("全局 token 不被样板作用域改动（关闭样板即还原）", () => {
  it("通栏与标题字号全局仍是原值", () => {
    expect(LAYOUT_CSS_VARS["--header-height"]).toBe("72px");
    expect(LAYOUT_CSS_VARS["--page-title-font-size"]).toBe("22px");
  });
});

describe("Q4-C03 · 批次登记表与启用清单（应用目录 / 首页）", () => {
  it("批次登记表登记了 v33-applications-home（/applications、/home）并已启用", async () => {
    const scope = await import("../theme/navSampleScope");
    expect(scope.NAV_SAMPLE_SCOPE_BATCHES["v33-applications-home"]).toEqual([
      "/applications",
      "/home",
    ]);
    expect(scope.NAV_SAMPLE_SCOPE_ENABLED_BATCHES).toContain(
      "v33-applications-home",
    );
  });

  it("应用目录与首页命中批次；相邻/前缀相似路由不误命中", async () => {
    const scope = await import("../theme/navSampleScope");
    expect(scope.resolveNavSampleScopeBatch("/applications")).toBe(
      "v33-applications-home",
    );
    expect(scope.resolveNavSampleScopeBatch("/home")).toBe(
      "v33-applications-home",
    );
    expect(scope.resolveNavSampleScopeBatch("/home/anything")).toBe(
      "v33-applications-home",
    );
    expect(scope.resolveNavSampleScopeBatch("/applications-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/home-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/datasource-other")).toBeNull();
    // C04（UI-V14 第一轮）已启用数据中心与应用中心批次 ⇒ /procurement 命中 v34
    expect(scope.resolveNavSampleScopeBatch("/procurement")).toBe(
      "v34-data-center-app-center",
    );
  });
});

describe("Q4-C04 · 批次 v34-data-center-app-center（UI-V14 第一轮）", () => {
  it("已登记并启用；数据中心与应用中心路由命中 v34", async () => {
    const scope = await import("../theme/navSampleScope");
    const prefixes = scope.NAV_SAMPLE_SCOPE_BATCHES["v34-data-center-app-center"];
    expect(Array.isArray(prefixes)).toBe(true);
    expect(scope.NAV_SAMPLE_SCOPE_ENABLED_BATCHES).toContain(
      "v34-data-center-app-center",
    );
    for (const path of [
      "/admin/ai-applications",
      "/procurement",
      "/procurement/copilot",
      "/procurement/agents",
      "/procurement/pending-delivery",
      "/procurement/chase",
      "/agents",
      "/agents/run",
      "/agent-orchestrations",
      "/agent-tasks",
      "/research",
      "/research/compare",
      "/data-domains",
      "/kpi-catalog",
      "/kpi-governance",
      "/local-import",
      "/ontology",
      "/ontology-properties",
      "/discovery-review",
      "/semantic-release",
      "/features",
      "/entity-mapping",
      "/admin/feature-rules",
      "/data-quality",
      "/data-quality/rule-params",
      "/lineage",
    ]) {
      expect(scope.resolveNavSampleScopeBatch(path)).toBe(
        "v34-data-center-app-center",
      );
    }
  });

  it("既有批次仍命中（前批可用）；未纳入本轮的路由与相似前缀不误命中", async () => {
    const scope = await import("../theme/navSampleScope");
    expect(scope.resolveNavSampleScopeBatch("/business-objects")).toBe(
      "v31-business-objects",
    );
    expect(scope.resolveNavSampleScopeBatch("/object-workbench")).toBe(
      "v32-object-workbench",
    );
    expect(scope.resolveNavSampleScopeBatch("/applications")).toBe(
      "v33-applications-home",
    );
    expect(scope.resolveNavSampleScopeBatch("/home")).toBe(
      "v33-applications-home",
    );
    // 相似前缀不误命中（C06 已由 v36-config-ops-security 覆盖 ⇒ 不再 null）
    expect(scope.resolveNavSampleScopeBatch("/datasource-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/admin/audit-other")).toBeNull();
    // 相邻前缀不误命中
    expect(scope.resolveNavSampleScopeBatch("/procurement-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/agents-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/research-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/data-quality-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/ontology-other")).toBeNull();
  });
});

describe("Q4-C05 · 批次 v35-chat-knowledge（UI-V14 第二轮：智能问答与企业知识）", () => {
  it("已登记并启用；智能问答与企业知识路由命中 v35", async () => {
    const scope = await import("../theme/navSampleScope");
    const prefixes = scope.NAV_SAMPLE_SCOPE_BATCHES["v35-chat-knowledge"];
    expect(Array.isArray(prefixes)).toBe(true);
    expect(scope.NAV_SAMPLE_SCOPE_ENABLED_BATCHES).toContain(
      "v35-chat-knowledge",
    );
    for (const path of [
      "/chat",
      "/documents",
      "/wiki-chat",
      "/admin/wiki-pages",
      "/admin/wiki-categories",
      "/admin/wiki-links",
      "/admin/wiki-graph",
      "/admin/document-relations-review",
      "/retrieval-evals",
      "/admin/wiki-conflicts",
      "/admin/wiki-suggestions",
      "/admin/wiki-coverage",
      "/admin/wiki-import",
      "/contract-clauses",
      "/preview",
    ]) {
      expect(scope.resolveNavSampleScopeBatch(path)).toBe("v35-chat-knowledge");
    }
  });

  it("前批仍命中；/home 仍归 v33（不重复登记）；相似前缀不误命中", async () => {
    const scope = await import("../theme/navSampleScope");
    expect(scope.resolveNavSampleScopeBatch("/home")).toBe(
      "v33-applications-home",
    );
    expect(scope.resolveNavSampleScopeBatch("/business-objects")).toBe(
      "v31-business-objects",
    );
    expect(scope.resolveNavSampleScopeBatch("/object-workbench")).toBe(
      "v32-object-workbench",
    );
    expect(scope.resolveNavSampleScopeBatch("/procurement")).toBe(
      "v34-data-center-app-center",
    );
    expect(scope.resolveNavSampleScopeBatch("/chat-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/documents-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/preview-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/contract-clauses-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/wiki-chat-other")).toBeNull();
    // 曾属 C06 轮次，现由 v36-config-ops-security 覆盖 ⇒ 以相似前缀断言不误命中
    expect(scope.resolveNavSampleScopeBatch("/admin/audit-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/admin/menus-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/datasource-other")).toBeNull();
  });
});

describe("Q4-C06 · 批次 v36-config-ops-security（UI-V14 第三轮：配置运维、安全与系统管理）", () => {
  it("已登记并启用；配置运维/安全/系统管理路由命中 v36", async () => {
    const scope = await import("../theme/navSampleScope");
    const prefixes = scope.NAV_SAMPLE_SCOPE_BATCHES["v36-config-ops-security"];
    expect(Array.isArray(prefixes)).toBe(true);
    expect(scope.NAV_SAMPLE_SCOPE_ENABLED_BATCHES).toContain(
      "v36-config-ops-security",
    );
    for (const path of [
      "/workflow",
      "/workflow/definitions",
      "/workflow/approvals",
      "/datasource",
      "/dictionaries",
      "/admin/system-config",
      "/models",
      "/embeddings",
      "/admin/tools",
      "/graph",
      "/vectors",
      "/status",
      "/usage",
      "/ops-dashboard",
      "/admin/audit",
      "/admin/organizations",
      "/admin/users",
      "/admin/roles",
      "/admin/menus",
      "/profile",
      "/change-password",
    ]) {
      expect(scope.resolveNavSampleScopeBatch(path)).toBe(
        "v36-config-ops-security",
      );
    }
  });

  it("前批仍命中；相似前缀不误命中", async () => {
    const scope = await import("../theme/navSampleScope");
    expect(scope.resolveNavSampleScopeBatch("/chat")).toBe("v35-chat-knowledge");
    expect(scope.resolveNavSampleScopeBatch("/procurement")).toBe(
      "v34-data-center-app-center",
    );
    expect(scope.resolveNavSampleScopeBatch("/business-objects")).toBe(
      "v31-business-objects",
    );
    expect(scope.resolveNavSampleScopeBatch("/models-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/graph-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/status-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/profile-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/admin/roles-other")).toBeNull();
    expect(scope.resolveNavSampleScopeBatch("/change-password-other")).toBeNull();
  });
});
