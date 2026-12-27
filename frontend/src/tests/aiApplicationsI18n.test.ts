/**
 * AI 应用管理 —— i18n 静态 key 存在性闸门。
 *
 * 为什么需要：`t()` 的签名是 `(key: string) => string`，**缺 key 时返回 key 本身**
 * ⇒ 拼错/放错命名空间的 key（如 `aiApplications.designer.createKeyInvalid`）在页面上
 * 只是显示原始 key，**不报错、不失败**（2026-12-27 实测：`createKeyInvalid` 曾放错
 * 命名空间 ⇒ 界面直接显示 `aiApplications.designer.createKeyInvalid` 原文）。
 *
 * 本文件扫描 AI 应用管理页与其组件的**静态** `t("aiApplications…")` 调用，
 * 断言中文与英文词典都存在 —— 缺哪个就红哪个。
 * （模板字面量 `t(`aiApplications.x.${v}`)` 无法静态检查，不在本守卫范围。）
 */
import { readFileSync, readdirSync } from "fs";
import { join } from "path";
import { describe, expect, it } from "vitest";
import { enUS, zhCN } from "../i18n";

const COMPONENT_DIR = join(__dirname, "..", "components", "aiApplications");
const FILES = [
  ...readdirSync(COMPONENT_DIR)
    .filter((file) => file.endsWith(".ts") || file.endsWith(".tsx"))
    .map((file) => join(COMPONENT_DIR, file)),
  join(__dirname, "..", "pages", "AiApplicationsPage.tsx"),
];

function collectKeys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.keys(value as Record<string, unknown>).flatMap((key) =>
    collectKeys(
      (value as Record<string, unknown>)[key],
      prefix ? `${prefix}.${key}` : key,
    ),
  );
}

const STATIC_KEY_PATTERN = /t\(\s*"(aiApplications[^"]*)"/g;

describe("aiApplications i18n keys", () => {
  for (const [locale, dict] of [
    ["zh-CN", zhCN],
    ["en-US", enUS],
  ] as const) {
    it(`所有 t("aiApplications…") 静态键在 ${locale} 词典里都存在`, () => {
      const known = new Set(collectKeys(dict));
      const missing: string[] = [];
      for (const file of FILES) {
        const source = readFileSync(file, "utf8");
        let match = STATIC_KEY_PATTERN.exec(source);
        while (match !== null) {
          if (!known.has(match[1])) missing.push(`${file}: ${match[1]}`);
          match = STATIC_KEY_PATTERN.exec(source);
        }
      }
      expect(missing).toEqual([]);
    });
  }
});
