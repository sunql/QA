/** NAV-03：七中心/分组/外壳文案双语键集对等 + 标签键解析（short 冲突处理）。 */
import { describe, expect, it } from "vitest";

import { zhCN } from "../i18n/zh-CN";
import { enUS } from "../i18n/en-US";
import {
  resolveNavLabelKey,
  translateNavLabel,
} from "../navigation/navigationI18n";
import { KNOWN_LEAF_ROUTES } from "../navigation/knownRoutes";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

function leafKeys(value: unknown, prefix = ""): string[] {
  if (typeof value === "string") return [prefix];
  if (typeof value !== "object" || value === null) return [];
  return Object.entries(value as Record<string, unknown>).flatMap(([k, v]) =>
    leafKeys(v, prefix ? `${prefix}.${k}` : k),
  );
}

const CENTER_CODES = [
  "qa",
  "app",
  "knowledge",
  "data",
  "ops",
  "security",
  "system",
];

const GROUP_CODES = [
  "qa.entry",
  "utility.brand",
  "app.design",
  "app.usage",
  "app.procurement",
  "app.agents",
  "app.research",
  "app.retired",
  "knowledge.asset",
  "knowledge.qa",
  "knowledge.category",
  "knowledge.governance",
  "knowledge.import",
  "data.business.architecture",
  "data.business.semantics",
  "data.business.metrics",
  "data.business.workbench",
  "data.business.governance",
  "data.tech.ingest",
  "data.tech.ontology",
  "data.tech.ontologyGov",
  "data.tech.semantics",
  "data.tech.quality",
  "data.tech.lineage",
  "ops.workflow",
  "ops.config",
  "ops.aiServices",
  "ops.storage",
  "ops.monitor",
  "security.audit",
  "system.org",
  "system.permission",
  "system.menu",
  "system.personal",
];

describe("nav i18n 文案", () => {
  it("zh-CN 与 en-US 的 nav 键集完全一致", () => {
    const zhNav = (zhCN as unknown as { nav: unknown }).nav;
    const enNav = (enUS as unknown as { nav: unknown }).nav;
    expect(zhNav).toBeTruthy();
    expect(enNav).toBeTruthy();
    expect(leafKeys(zhNav).sort()).toEqual(leafKeys(enNav).sort());
  });

  function readPath(dict: unknown, path: string[]): unknown {
    return path.reduce<unknown>(
      (acc, part) =>
        (acc as Record<string, unknown> | undefined)?.[part],
      dict,
    );
  }

  it.each(CENTER_CODES)("中心 %s 拥有完整名与短名（双语）", (code) => {
    for (const [label, dict] of [["zh", zhCN], ["en", enUS]] as const) {
      const full = readPath(dict, ["nav", "center", code]);
      const short = readPath(dict, ["nav", "centerShort", code]);
      expect(typeof full, `${label} 缺中心全名 ${code}`).toBe("string");
      expect(typeof short, `${label} 缺中心短名 ${code}`).toBe("string");
      expect(full).not.toBe(`nav.center.${code}`);
      expect(short).not.toBe(`nav.centerShort.${code}`);
    }
  });

  it.each(GROUP_CODES)("分组 %s 双语存在", (code) => {
    const path = ["nav", "group", ...code.split(".")];
    expect(typeof readPath(zhCN, path), `zh 缺 nav.group.${code}`).toBe("string");
    expect(typeof readPath(enUS, path), `en 缺 nav.group.${code}`).toBe("string");
  });

  it("short 标签键解析到 nav.centerShort（避开对象/字符串键冲突）", () => {
    expect(resolveNavLabelKey("nav.center.data.short")).toBe(
      "nav.centerShort.data",
    );
    expect(resolveNavLabelKey("nav.center.data")).toBe("nav.center.data");
    expect(resolveNavLabelKey("menu.item.chat")).toBe("menu.item.chat");
    const zhT = (key: string): string => {
      const dict = zhCN as unknown as Record<string, unknown>;
      const value = key
        .split(".")
        .reduce<unknown>(
          (acc, part) =>
            (acc as Record<string, unknown> | undefined)?.[part],
          dict,
        );
      return typeof value === "string" ? value : key;
    };
    expect(translateNavLabel(zhT, "nav.center.qa")).toBe("智能问答中心");
    expect(translateNavLabel(zhT, "nav.center.qa.short")).toBe("智能问答");
  });

  it("appLayout 新增导航文案双语齐全", () => {
    const keys = [
      "navSearchPlaceholder",
      "navSearchEmpty",
      "perspectiveSwitchLabel",
      "perspectiveBusiness",
      "perspectiveTechnical",
      "brandHome",
      "workspaceSlotPending",
      "unsavedTitle",
      "unsavedContent",
      "unsavedOk",
      "unsavedCancel",
      "loadingNavigation",
    ];
    const zh = (zhCN as unknown as { appLayout: Record<string, string> }).appLayout;
    const en = (enUS as unknown as { appLayout: Record<string, string> }).appLayout;
    for (const key of keys) {
      expect(typeof zh[key], `zh appLayout.${key}`).toBe("string");
      expect(typeof en[key], `en appLayout.${key}`).toBe("string");
      expect(zh[key]).not.toBe(key);
      expect(en[key]).not.toBe(key);
    }
  });
});

describe("KNOWN_LEAF_ROUTES 与 NAV-01 menu-map.json 同步守卫", () => {
  it("已知叶路径表与 menu-map 有效 item 完全一致", () => {
    const repoRoot = resolve(__dirname, "..", "..", "..");
    const map = JSON.parse(
      readFileSync(resolve(repoRoot, "docs", "nav", "menu-map.json"), "utf8"),
    ) as { items: { code: string; path: string; disposition: string }[] };
    const expected: Record<string, string> = {};
    for (const item of map.items) {
      if (item.disposition === "下线") continue;
      expected[item.path] = item.code;
    }
    expect(KNOWN_LEAF_ROUTES).toEqual(expected);
  });
});
