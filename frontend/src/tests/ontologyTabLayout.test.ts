/**
 * 守卫：本体管理五个 Tab 的**表格布局口径**（2026-12-21）。
 *
 * 用户诉求（三条）：
 *   1. 操作列放到**最前面**；
 *   2. 列宽显式化 + 内容**换行**（换行时左对齐、上下居中）；
 *   3. 整个列表**尽可能不出横向滚动条**（除非内容特别长）。
 *
 * 为什么用源码级扫描而不是渲染断言：
 *   「操作列是不是第一列」「有没有用换行类」「scroll.x 是不是 max-content」
 *   都是**结构性**事实，源码扫描一眼看全；渲染断言则要逐个 tab 造数据、
 *   量 DOM 宽度（jsdom 无布局 ⇒ 量不出来），反而容易造假绿。
 *
 * 判定口径：
 *   - `columns` 数组的**第一个** title 必须是「操作/actions」列；
 *   - 表格必须挂 `cell-wrap`（换行 + 垂直居中，见 index.css）；
 *   - `scroll.x` 不得是 `max-content`（那会**永远**按内容撑宽 ⇒ 必然出横向滚动条）
 *     ——必须是**显式合计宽**（容器够宽时铺满容器、不出滚动条；不够宽时才滚）；
 *   - 不得再用 `ellipsis`（省略号截断与「换行展示」互斥）。
 *
 * ⚠️ 守卫是**纯文本**扫描：它管不住「宽度写得对不对」（那是设计问题，
 * 由 §列宽合计 注释与变更记录兜底），只管住三条口径不被改回去。
 */
import { describe, it, expect } from "vitest";
import { readFileSync, existsSync } from "node:fs";
import { join, resolve } from "node:path";

/** 本文件位于 src/tests/ ⇒ 上一级就是 src/。用 import.meta.dirname 定位（不依赖 cwd）。 */
const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const COMPONENT_DIR = existsSync(join(HERE, "..", "components", "ontology"))
  ? resolve(HERE, "..", "components", "ontology")
  : resolve(process.cwd(), "src", "components", "ontology");

/** 本体管理页的五个 Tab（顺序 = 页面上的标签页顺序）。 */
const TAB_COMPONENTS = [
  "ClassTab",
  "PropertyTab",
  "MetricTab",
  "JoinTab",
  "SemanticRelationTab",
] as const;

/** 取 `const columns = [` 到其结束的数组字面量片段（粗粒度但够用：遇到 `];` 即止）。 */
function columnsBlock(src: string): string {
  const start = src.indexOf("const columns = [");
  if (start < 0) return "";
  const end = src.indexOf("\n  ];", start);
  return src.slice(start, end > 0 ? end : src.length);
}

describe("守卫：本体管理五个 Tab 的表格布局口径", () => {
  it("五个 Tab 组件都在（防空扫描假绿）", () => {
    expect(TAB_COMPONENTS.length).toBe(5);
    for (const name of TAB_COMPONENTS) {
      expect(existsSync(resolve(COMPONENT_DIR, `${name}.tsx`))).toBe(true);
    }
  });

  it.each(TAB_COMPONENTS)("%s 的操作列在第一列", (name) => {
    const src = readFileSync(resolve(COMPONENT_DIR, `${name}.tsx`), "utf-8");
    const block = columnsBlock(src);
    expect(block, `${name} 未找到 columns 数组`).not.toBe("");

    // 第一个 title 必须是操作列（各 tab 的 i18n key 形如 xxxColumns.actions）
    const firstTitle = block.match(/title:\s*t\(\s*"([^"]+)"/)?.[1] ?? "";
    expect(
      firstTitle,
      `${name} 的第一列应是操作列（当前是 ${firstTitle || "未找到"}）`,
    ).toContain("Columns.actions");
  });

  it.each(TAB_COMPONENTS)("%s 挂了 cell-wrap（换行 + 上下居中）", (name) => {
    const src = readFileSync(resolve(COMPONENT_DIR, `${name}.tsx`), "utf-8");
    expect(src, `${name} 未挂 className="cell-wrap"`).toContain('className="cell-wrap"');
  });

  it.each(TAB_COMPONENTS)("%s 不用 max-content 撑宽（避免必然出横向滚动条）", (name) => {
    const src = readFileSync(resolve(COMPONENT_DIR, `${name}.tsx`), "utf-8");
    expect(
      src,
      `${name} 仍用 scroll.x=max-content ⇒ 表格按内容撑宽 ⇒ 必然出横向滚动条`,
    ).not.toMatch(/scroll=\{\{\s*x:\s*"max-content"/);
    // 必须有显式的 scroll.x（合计宽）：没有它则 antd 用 auto 布局，
    // 列宽会被内容带跑（长文本把表撑宽 ⇒ 同样出滚动条）。
    // ⚠️ x 可能是条件表达式（如 `includeExpired ? 1392 : 1312`）⇒ 判「含数字字面量」即可。
    expect(src, `${name} 缺少显式 scroll.x 合计宽`).toMatch(
      /scroll=\{\{[^}]*x:[^}]*\d+/,
    );
  });

  it.each(TAB_COMPONENTS)("%s 不再用 ellipsis 截断（与换行展示互斥）", (name) => {
    const src = readFileSync(resolve(COMPONENT_DIR, `${name}.tsx`), "utf-8");
    const block = columnsBlock(src);
    expect(
      block,
      `${name} 仍有 ellipsis ⇒ 内容被截断而非换行展示`,
    ).not.toContain("ellipsis");
  });
});
