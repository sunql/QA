/** AI 应用 · **前端禁用条件**单测（规范 §2.4）。
 *
 * 断言：前端禁用条件 = 后端该动作的**全部拒绝前提**（状态 + 类型 + 摘要一致性）。
 * ⚠️ 只读动作（查看校验）不受该限制 ⇒ 不在此文件断言。
 */
import { describe, expect, it } from "vitest";
import {
  canDisableApp,
  isValidAppKey,
  canEnableApp,
  canGrayVersion,
  canPublishFromDesigner,
  canPublishVersion,
  canRetireApp,
  canRetireVersion,
  canRollbackTo,
  canValidateVersion,
  canWithdrawGray,
} from "../aiAppGuards";
import type { AiApplication, AiApplicationVersion } from "../../../types/aiApplications";

const DIGEST_A = "a".repeat(64);
const DIGEST_C = "c".repeat(64);

function makeVersion(overrides: Partial<AiApplicationVersion> = {}): AiApplicationVersion {
  return {
    id: 1,
    versionNo: 1,
    status: "VALIDATED",
    manifest: {},
    manifestDigest: DIGEST_C,
    validationStatus: "VALID",
    validatedDigest: DIGEST_C,
    changeReason: null,
    createdTime: "2026-12-20T00:00:00+00:00",
    revision: 1,
    ...overrides,
  };
}

function makeApp(overrides: Partial<AiApplication> = {}): AiApplication {
  return {
    appKey: "app01",
    name: "应用",
    status: "ACTIVE",
    revision: 3,
    activeVersionNo: null,
    grayVersionNo: null,
    latestVersionNo: 1,
    latestValidationStatus: "VALID",
    createdTime: "2026-12-20T00:00:00+00:00",
    versions: [],
    grants: [],
    ...overrides,
  };
}

describe("aiAppGuards · 应用稳定键格式（与后端同口径）", () => {
  it("只接受小写字母 / 数字 / 下划线 / 短横线，且首位是字母或数字、长度 2–64", () => {
    expect(isValidAppKey("proc-readonly")).toBe(true);
    expect(isValidAppKey("a1")).toBe(true);
    expect(isValidAppKey("Abc")).toBe(false);
    expect(isValidAppKey("-abc")).toBe(false);
    expect(isValidAppKey("a")).toBe(false);
    expect(isValidAppKey("a".repeat(65))).toBe(false);
    expect(isValidAppKey("中文键")).toBe(false);
  });
});

describe("aiAppGuards · 校验 / 灰度 / 发布", () => {
  it("校验：仅草稿与已校验版本可校验", () => {
    expect(canValidateVersion(makeVersion({ status: "DRAFT" })).allowed).toBe(true);
    expect(canValidateVersion(makeVersion({ status: "VALIDATED" })).allowed).toBe(true);
    const published = canValidateVersion(makeVersion({ status: "PUBLISHED" }));
    expect(published.allowed).toBe(false);
    expect(published.reasonKey).toBe("aiApplications.guardHints.versionImmutable");
  });

  it("灰度：应用非启用态 ⇒ 拒绝（APP_NOT_ACTIVE）", () => {
    const guard = canGrayVersion(
      makeApp({ status: "DISABLED" }),
      makeVersion(),
    );
    expect(guard.allowed).toBe(false);
    expect(guard.reasonKey).toBe("aiApplications.guardHints.appNotActive");
  });

  it("灰度：校验摘要与清单摘要不一致 ⇒ 拒绝（须重新校验）", () => {
    const guard = canGrayVersion(
      makeApp(),
      makeVersion({ validatedDigest: DIGEST_A }),
    );
    expect(guard.allowed).toBe(false);
    expect(guard.reasonKey).toBe("aiApplications.guardHints.versionRevalidateNeeded");
  });

  it("灰度：缺 validatedDigest（未校验）⇒ 拒绝", () => {
    const guard = canGrayVersion(
      makeApp(),
      makeVersion({ validatedDigest: null, validationStatus: "UNVALIDATED" }),
    );
    expect(guard.allowed).toBe(false);
  });

  it("灰度：已发布 / 已灰度版本不可再次灰度", () => {
    expect(
      canGrayVersion(makeApp(), makeVersion({ status: "PUBLISHED" })).reasonKey,
    ).toBe("aiApplications.guardHints.versionNotGrayable");
    expect(
      canGrayVersion(makeApp(), makeVersion({ status: "GRAY" })).reasonKey,
    ).toBe("aiApplications.guardHints.versionNotGrayable");
  });

  it("发布：已校验且摘要一致时可发布", () => {
    expect(canPublishVersion(makeApp(), makeVersion()).allowed).toBe(true);
    expect(
      canPublishVersion(makeApp(), makeVersion({ status: "GRAY" })).allowed,
    ).toBe(true);
  });

  it("发布：草稿（未校验）不可发布", () => {
    const guard = canPublishVersion(makeApp(), makeVersion({ status: "DRAFT" }));
    expect(guard.allowed).toBe(false);
    expect(guard.reasonKey).toBe("aiApplications.guardHints.versionNotValidated");
  });

  it("发布：已发布版本不必再发布", () => {
    expect(
      canPublishVersion(makeApp(), makeVersion({ status: "PUBLISHED" })).reasonKey,
    ).toBe("aiApplications.guardHints.versionAlreadyPublished");
  });
});

describe("aiAppGuards · 回退 / 退役 / 停用 / 恢复 / 撤灰", () => {
  it("回退：应用非启用态 ⇒ 拒绝", () => {
    const guard = canRollbackTo(
      makeApp({ status: "DISABLED" }),
      makeVersion({ status: "PUBLISHED" }),
    );
    expect(guard.allowed).toBe(false);
    expect(guard.reasonKey).toBe("aiApplications.guardHints.appNotActive");
  });

  it("回退：目标必须是已发布版本，且不是当前生效版本", () => {
    expect(
      canRollbackTo(
        makeApp({ activeVersionNo: 2 }),
        makeVersion({ status: "PUBLISHED", versionNo: 1 }),
      ).allowed,
    ).toBe(true);
    expect(
      canRollbackTo(
        makeApp({ activeVersionNo: 1 }),
        makeVersion({ status: "PUBLISHED", versionNo: 1 }),
      ).reasonKey,
    ).toBe("aiApplications.guardHints.versionIsActive");
    expect(
      canRollbackTo(
        makeApp({ activeVersionNo: 2 }),
        makeVersion({ status: "VALIDATED", versionNo: 1 }),
      ).reasonKey,
    ).toBe("aiApplications.guardHints.rollbackTargetInvalid");
  });

  it("退役版本：当前生效版本不可退役", () => {
    expect(
      canRetireVersion(
        makeApp({ activeVersionNo: 1 }),
        makeVersion({ versionNo: 1 }),
      ).reasonKey,
    ).toBe("aiApplications.guardHints.versionIsActive");
    expect(
      canRetireVersion(
        makeApp({ activeVersionNo: 2 }),
        makeVersion({ versionNo: 1 }),
      ).allowed,
    ).toBe(true);
    expect(
      canRetireVersion(
        makeApp({ activeVersionNo: 2 }),
        makeVersion({ versionNo: 1, status: "RETIRED" }),
      ).reasonKey,
    ).toBe("aiApplications.guardHints.versionRetired");
  });

  it("停用 / 恢复 / 退役应用：状态决定", () => {
    expect(canDisableApp(makeApp({ status: "ACTIVE" })).allowed).toBe(true);
    expect(canDisableApp(makeApp({ status: "DISABLED" })).reasonKey).toBe(
      "aiApplications.guardHints.appNotActive",
    );
    expect(canEnableApp(makeApp({ status: "DISABLED" })).allowed).toBe(true);
    expect(canEnableApp(makeApp({ status: "ACTIVE" })).reasonKey).toBe(
      "aiApplications.guardHints.appNotDisabled",
    );
    expect(canRetireApp(makeApp({ status: "ACTIVE" })).allowed).toBe(true);
    expect(canRetireApp(makeApp({ status: "RETIRED" })).reasonKey).toBe(
      "aiApplications.guardHints.appRetired",
    );
  });

  it("撤灰：没有灰度版本时不可撤灰", () => {
    expect(canWithdrawGray(makeApp({ grayVersionNo: 2 })).allowed).toBe(true);
    expect(canWithdrawGray(makeApp({ grayVersionNo: null })).reasonKey).toBe(
      "aiApplications.guardHints.noGrayVersion",
    );
  });

  it("设计器发布：应用记录未加载时不阻断（判不了就别禁）", () => {
    expect(canPublishFromDesigner(null).allowed).toBe(true);
    expect(canPublishFromDesigner(makeApp({ status: "ACTIVE" })).allowed).toBe(true);
    expect(canPublishFromDesigner(makeApp({ status: "DISABLED" })).reasonKey).toBe(
      "aiApplications.guardHints.appNotActive",
    );
  });
});
