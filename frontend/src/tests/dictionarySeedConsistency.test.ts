/** 守卫：文档类型字典种子与前端类型常量一致性（2026-12-02 Task 7）。
 *
 * 三条断言：
 *   1) 前端降级兜底常量恰 12 项且 code 唯一 —— 兜底本身不许脏；
 *   2) 后端种子 SSOT（`backend/app/domain/dictionary_seed.py` 的
 *      `DOCUMENT_TYPE_ITEMS`）与前端常量**集合相等** —— 两边各写一份，
 *      新增一项只改一边 ⇒ 下拉与写入校验对不上，必须靠守卫堵死。
 *      为什么读 seed 模块而不是迁移 0187：种子行已抽到 SSOT 模块，
 *      迁移只是 `from app.domain.dictionary_seed import DOCUMENT_TYPE_ITEMS`，
 *      文件里没有字面元组；迁移 ↔ SSOT ↔ 前端逐字一致性由后端
 *      `test_dictionary_migration.py` 的防漂移用例覆盖，本测试与其互补不重复。
 *   3) 知识问答输入不再有私有 4 种类型死开关（POLICY/GUIDE 后端枚举里
 *      根本不存在，选了就是发一个后端不认的过滤值）。
 */

import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";

/** 本文件位于 src/tests/ ⇒ 上一级是 src/，再上一级是 frontend/，再上是仓库根。 */
const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const FRONTEND = resolve(HERE, "..", "..");
const REPO = resolve(FRONTEND, "..");

import { DOCUMENT_TYPE_FALLBACK_OPTIONS } from "../types/document";

/** 从 seed SSOT 源码里抽 `("CODE", "名称", 排序)` 三元组的第一列。 */
function parseSeedCodes(seedSource: string): string[] {
  const anchor = seedSource.indexOf("DOCUMENT_TYPE_ITEMS");
  if (anchor < 0) throw new Error("dictionary_seed.py 缺少 DOCUMENT_TYPE_ITEMS");
  // 只扫该常量赋值段（到下一个模块级 `# ---` 分隔线或文件尾），避免误吞别处元组
  const section = seedSource.slice(anchor, seedSource.indexOf("# ---", anchor) + 1 || seedSource.length);
  return [...section.matchAll(/\("([A-Z_0-9]+)",\s*"[^"]*",\s*\d+\)/g)].map((m) => m[1] as string);
}

describe("守卫：字典种子与前端类型常量一致", () => {
  it("前端兜底常量恰 12 项且 code 唯一", () => {
    expect(DOCUMENT_TYPE_FALLBACK_OPTIONS).toHaveLength(12);
    const codes = DOCUMENT_TYPE_FALLBACK_OPTIONS.map((o) => o.value);
    expect(new Set(codes).size).toBe(12);
  });

  it("后端种子 SSOT code 集合与前端常量一致", () => {
    const seedSource = readFileSync(
      join(REPO, "backend", "app", "domain", "dictionary_seed.py"),
      "utf-8",
    );
    const seeded = parseSeedCodes(seedSource);
    expect(seeded).toHaveLength(12);
    expect(new Set(seeded)).toEqual(
      new Set(DOCUMENT_TYPE_FALLBACK_OPTIONS.map((o) => o.value)),
    );
  });

  it("知识问答不再有私有的 4 种类型死开关", () => {
    const src = readFileSync(
      join(FRONTEND, "src", "components", "documents", "DocumentQaInput.tsx"),
      "utf-8",
    );
    expect(src).not.toContain("POLICY");
    expect(src).not.toContain("GUIDE");
  });
});
