// 守卫：列表分页统一用仓库通用模板（useTablePagination）。
//
// 为什么需要它（2026-12-02）：
//   通用分页模板 `frontend/src/utils/useTablePagination.ts` 落地后，仓库里仍有
//   数十处 `pagination={{ pageSize: N }}` 硬编码 —— 缺 showSizeChanger /
//   showQuickJumper / showTotal，且各页 pageSize 口径不一（10/20/50 各行其是）。
//   若不设守卫，下一个新页面大概率继续照抄硬编码 ⇒ 模板口径名存实亡。
//
// 判定口径（源码级扫描，不是渲染断言）：
//   1) 本批目标文件必须出现 `useTablePagination` 且把 `pagination={pagination}`
//      接到 Table 上（结构性判定，源码扫描一眼看全，不会因 mock 数据造假绿）；
//   2) 全仓 `pages/**` + `components/**` 的 `.tsx` 里，`pagination={{` 的命中集合
//      必须 ⊆ 基线白名单 ⇒ **新写硬编码一律测试红**，白名单只减不增。
//
// 扫描范围说明：
//   - 只扫 `pages/` 与 `components/`；**不含 `utils/`** —— hook 自己的 docstring 里
//     有字面量 `pagination={{ pageSize: N }}`，含进来会假红。
//   - 排除 `__tests__/` 与 `tests/` 目录（测试夹具不是产品列表页，不纳入违规集合）。
//   - `pagination={false}`（弹窗内小表，属"不翻页"的另一语义）显式豁免。

import { describe, it, expect } from "vitest";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { PAGINATION_BASELINE_ALLOWLIST } from "./paginationBaselineAllowlist";

/** 本文件位于 src/tests/ ⇒ 上一级就是 src/。用 import.meta.dirname 定位（不依赖 cwd）。 */
const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const SRC = existsSync(join(HERE, ".."))
  ? resolve(HERE, "..")
  : resolve(process.cwd(), "src");

/** 本批必须接上通用分页模板的列表页。 */
const TEMPLATE_REQUIRED_FILES = [
  "pages/AdminSystemConfigPage.tsx",
  "pages/discovery/SourcesPanel.tsx",
  "pages/discovery/RunsPanel.tsx",
  "pages/DiscoveryReviewPage.tsx",
] as const;

/** 扫描的目录（相对 SRC）。`utils/` 有意不在其中，见文件头说明。 */
const SCAN_DIRS = ["pages", "components"] as const;

/** 测试目录：夹具不是产品列表页，不纳入违规集合。 */
const TEST_DIR_NAMES = new Set(["tests", "__tests__"]);

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (TEST_DIR_NAMES.has(entry.name)) continue;
      walk(join(dir, entry.name), out);
    } else if (entry.name.endsWith(".tsx")) {
      out.push(join(dir, entry.name));
    }
  }
  return out;
}

describe("守卫：列表分页统一用通用模板", () => {
  it("扫描器本身有效（防空扫描假绿）", () => {
    const files = walk(resolve(SRC, "pages"));
    expect(files.length).toBeGreaterThan(20);
  });

  it.each(TEMPLATE_REQUIRED_FILES)("%s 用了 useTablePagination 并接到表格上", (rel) => {
    const src = readFileSync(resolve(SRC, rel), "utf-8");
    expect(src, `${rel} 未引入 useTablePagination`).toContain("useTablePagination");
    expect(src, `${rel} 未把 pagination 传给 Table`).toMatch(/pagination=\{pagination\}/);
  });

  it("硬编码 pagination 只出现在基线白名单内（白名单只减不增）", () => {
    const hits: string[] = [];
    for (const dir of SCAN_DIRS) {
      for (const file of walk(resolve(SRC, dir))) {
        if (readFileSync(file, "utf-8").includes("pagination={{")) {
          hits.push(relative(SRC, file));
        }
      }
    }
    const unexpected = hits.filter((h) => !PAGINATION_BASELINE_ALLOWLIST.includes(h));
    expect(unexpected, "新增了硬编码分页，请改用 useTablePagination()").toEqual([]);
  });

  it("白名单条目都还在（防白名单被误删成空壳）", () => {
    expect(PAGINATION_BASELINE_ALLOWLIST.length).toBeGreaterThan(0);
    for (const entry of PAGINATION_BASELINE_ALLOWLIST) {
      expect(entry.startsWith("pages/") || entry.startsWith("components/")).toBe(true);
      expect(existsSync(resolve(SRC, entry)), `${entry} 已不存在，应从白名单移除`).toBe(true);
    }
  });

  it("白名单与实际命中完全一致（迁移完一处就必须从白名单删一行）", () => {
    const hits: string[] = [];
    for (const dir of SCAN_DIRS) {
      for (const file of walk(resolve(SRC, dir))) {
        if (readFileSync(file, "utf-8").includes("pagination={{")) {
          hits.push(relative(SRC, file));
        }
      }
    }
    const stale = PAGINATION_BASELINE_ALLOWLIST.filter((entry) => !hits.includes(entry));
    expect(stale, "这些文件已不再硬编码分页，请从白名单移除").toEqual([]);
  });
});
