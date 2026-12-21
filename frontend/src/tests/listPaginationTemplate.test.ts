// 守卫：列表分页统一用仓库通用模板（useTablePagination）。
//
// 为什么需要它（2026-12-02）：
//   通用分页模板 `frontend/src/utils/useTablePagination.ts` 落地后，仓库里仍有
//   数十处 `pagination={{ pageSize: N }}` 硬编码 —— 缺 showSizeChanger /
//   showQuickJumper / showTotal，且各页 pageSize 口径不一（10/20/50 各行其是）。
//   若不设守卫，下一个新页面大概率继续照抄硬编码 ⇒ 模板口径名存实亡。
//
// 判定口径（源码级扫描，不是渲染断言）：
//   1) 本批目标文件必须出现 `useTablePagination` 且把分页接到 Table 上
//      （结构性判定，源码扫描一眼看全，不会因 mock 数据造假绿）；
//   2) 全仓 `pages/**` + `components/**` 的 `.tsx` 里，硬编码分页的
//      **命中文件集合 == 白名单键集合**，且每个文件的**命中处数 == 白名单记录值**
//      ⇒ **新写硬编码一律测试红**（含"白名单文件内新增一处"），白名单只减不增。
//
// 为什么白名单记「处数」而不是「文件名」（2026-12-02 审查修复轮 1）：
//   早期白名单是 `readonly string[]`（文件级）。文件级判据下，**白名单内**的文件
//   新加一处硬编码不被检出 —— dev 在已白名单的 `pages/DataQualityPage.tsx` 里再写
//   一张 `<Table pagination={{ pageSize: 10 }} />`，守卫仍全绿，新欠账静默堆积。
//   ⇒ 白名单改为 `Record<string, number>`（文件 → 该文件内硬编码处数），
//   守卫断言「文件集合相等」+「处数相等」，把"白名单内新增"也堵住。
//
// 扫描范围说明：
//   - 只扫 `pages/` 与 `components/`；**不含 `utils/`** —— hook 自己的 docstring 里
//     有字面量 `pagination={{ pageSize: N }}`，含进来会假红。
//   - 排除 `tests/` 与 `__tests__/` 目录（测试夹具不是产品列表页，不纳入违规集合）。
//   - `pagination={false}`（弹窗内小表，属"不翻页"的另一语义）显式豁免。
//   - 检测用正则 `/pagination=\{\s*\{/`：含空白变体，堵 `pagination={ { ... } }`
//     这类合法 JSX 写法的绕过（字面量 `includes("pagination={{")` 会被绕过）。

import { describe, it, expect } from "vitest";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { PAGINATION_BASELINE_ALLOWLIST } from "./paginationBaselineAllowlist";

/** 本文件位于 src/tests/ ⇒ 上一级就是 src/。用 import.meta.dirname 定位（不依赖 cwd）。 */
const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const SRC = existsSync(join(HERE, ".."))
  ? resolve(HERE, "..")
  : resolve(process.cwd(), "src");

/**
 * 本批必须接上通用分页模板的列表页。
 *
 * `wiredTables` = 该文件里应接到模板上的表格数量：
 *   - 1 = 单表页面；
 *   - 2 = 同一文件里两张独立表（各自要有自己的分页状态）。
 * 断言用「变量名式接线」计数：`pagination={pagination}` / `pagination={findingsPagination}`
 * 这类**标识符**形态才算接线；`pagination={false}`（豁免语义）与
 * `pagination={{ ... }}`（硬编码）都不算。
 */
const TEMPLATE_REQUIRED_FILES = [
  { rel: "pages/AdminSystemConfigPage.tsx", wiredTables: 1 },
  { rel: "pages/discovery/SourcesPanel.tsx", wiredTables: 1 },
  { rel: "pages/discovery/RunsPanel.tsx", wiredTables: 1 },
  { rel: "pages/DiscoveryReviewPage.tsx", wiredTables: 2 },
  // 2026-12-21：Milvus 向量列表迁入模板（后端返回全部匹配行 ⇒ 客户端分页）
  { rel: "pages/MilvusVectorsPage.tsx", wiredTables: 1 },
] as const;

/** 扫描的目录（相对 SRC）。`utils/` 有意不在其中，见文件头说明。 */
const SCAN_DIRS = ["pages", "components"] as const;

/** 测试目录：夹具不是产品列表页，不纳入违规集合。 */
const TEST_DIR_NAMES = new Set(["tests", "__tests__"]);

/**
 * 硬编码分页的检测正则。
 *
 * `pagination={{ ... }}` —— 字面对象字面量，即硬编码。
 * `pagination={ { ... } }` —— 空白变体，合法 JSX，同样是硬编码。
 * `pagination={false}` —— 豁免语义（弹窗内不翻页的小表），不匹配。
 * `pagination={pagination}` —— 模板接线，标识符形态，不匹配。
 */
const HARDCODED_PAGINATION = /pagination=\{\s*\{/g;

/**
 * 标识符形态的分页接线（如 `pagination={pagination}`）。
 *
 * 排除 `false` / `true` 两个布尔字面量 —— 它们匹配标识符形态，但语义是
 * `pagination={false}`（豁免：弹窗内小表不翻页），**不算**接上了模板。
 */
const WIRED_PAGINATION =
  /pagination=\{\s*(?!false\b|true\b)[A-Za-z_$][A-Za-z0-9_$]*\s*\}/g;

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

/** 扫出「文件 → 该文件内硬编码分页处数」的映射。 */
function scanHardcodedCounts(): Map<string, number> {
  const counts = new Map<string, number>();
  for (const dir of SCAN_DIRS) {
    for (const file of walk(resolve(SRC, dir))) {
      const hits = readFileSync(file, "utf-8").match(HARDCODED_PAGINATION);
      if (hits) counts.set(relative(SRC, file), hits.length);
    }
  }
  return counts;
}

describe("守卫：列表分页统一用通用模板", () => {
  it("扫描器本身有效（防空扫描假绿）", () => {
    const files = walk(resolve(SRC, "pages"));
    expect(files.length).toBeGreaterThan(20);
  });

  it.each(TEMPLATE_REQUIRED_FILES)("$rel 用了 useTablePagination 并把分页接到表格上", ({ rel, wiredTables }) => {
    const src = readFileSync(resolve(SRC, rel), "utf-8");
    expect(src, `${rel} 未引入 useTablePagination`).toContain("useTablePagination");
    // 该文件不得残留硬编码分页（模板接线后不应再有 `pagination={{`）。
    expect(src, `${rel} 仍残留硬编码分页`).not.toMatch(HARDCODED_PAGINATION);
    // 分页接线必须是「变量名」形态且数量达标（DiscoveryReviewPage 两张表各接一处）。
    const wired = src.match(WIRED_PAGINATION) ?? [];
    expect(wired.length, `${rel} 应有 ${wiredTables} 处变量名式分页接线`).toBe(wiredTables);
  });

  it("硬编码分页的文件集合 == 基线白名单键集合（既拦新增文件，也拦过期条目）", () => {
    const counts = scanHardcodedCounts();
    const hitFiles = [...counts.keys()].sort();
    const allowFiles = Object.keys(PAGINATION_BASELINE_ALLOWLIST).sort();

    const unexpected = hitFiles.filter((f) => !(f in PAGINATION_BASELINE_ALLOWLIST));
    expect(unexpected, "新增了硬编码分页，请改用 useTablePagination()").toEqual([]);

    const stale = allowFiles.filter((f) => !counts.has(f));
    expect(stale, "这些文件已不再硬编码分页，请从白名单移除").toEqual([]);
  });

  it("白名单文件内的硬编码处数 == 白名单记录值（拦白名单文件内新增处数）", () => {
    const counts = scanHardcodedCounts();
    const mismatched: string[] = [];
    for (const [file, recorded] of Object.entries(PAGINATION_BASELINE_ALLOWLIST)) {
      const actual = counts.get(file) ?? 0;
      if (actual !== recorded) {
        mismatched.push(`${file}: 白名单记 ${recorded} 处，实际 ${actual} 处`);
      }
    }
    expect(mismatched, "硬编码处数与白名单不符：迁移掉几处就减几处，新增几处就加几处").toEqual([]);
  });

  it("白名单条目都还在（防白名单被误删成空壳）", () => {
    const entries = Object.entries(PAGINATION_BASELINE_ALLOWLIST);
    expect(entries.length).toBeGreaterThan(0);
    for (const [file, count] of entries) {
      expect(file.startsWith("pages/") || file.startsWith("components/")).toBe(true);
      expect(existsSync(resolve(SRC, file)), `${file} 已不存在，应从白名单移除`).toBe(true);
      expect(count, `${file} 的记录处数必须为正整数`).toBeGreaterThan(0);
    }
  });
});
