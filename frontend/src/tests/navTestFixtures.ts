/** NAV-03 测试夹具读取器：直接读取 NAV-01 冻结的合成 fixtures（不复制样本）。 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import type { NavigationConfig } from "../types/menuConfig";

const REPO_ROOT = resolve(__dirname, "..", "..", "..");

export type NavFixtureName = "business" | "technical" | "procurement" | "empty";

export function loadNavFixture(name: NavFixtureName): NavigationConfig {
  const raw = readFileSync(
    resolve(REPO_ROOT, "docs", "nav", "fixtures", `navigation.${name}.json`),
    "utf8",
  );
  return JSON.parse(raw) as NavigationConfig;
}

/** 读取任意 tests/fixtures 目录下的 JSON（保持测试数据本地化）。 */
export function loadTestFixture<T>(relativePath: string): T {
  const raw = readFileSync(resolve(__dirname, "fixtures", relativePath), "utf8");
  return JSON.parse(raw) as T;
}
