/** AI 应用管理 · **前端禁用条件**（= 后端该动作的拒绝前提全集）。
 *
 * 依据（后端 `ai_application_transition_service.py` / `ai_application_service.py`）：
 *
 * | 动作 | 后端拒绝前提 |
 * |---|---|
 * | 校验 | 版本状态不在 `DRAFT`/`VALIDATED` ⇒ `VERSION_IMMUTABLE` |
 * | 灰度 | 应用非 `ACTIVE` ⇒ `APP_NOT_ACTIVE`；版本非 `VALIDATED` 或校验非 `VALID` 或**已校验摘要与当前清单摘要不一致** ⇒ `VERSION_NOT_VALIDATED` |
 * | 发布 | 应用非 `ACTIVE` ⇒ `APP_NOT_ACTIVE`；版本非 `VALIDATED`/`GRAY`、校验非 `VALID`、摘要不一致 ⇒ `VERSION_NOT_VALIDATED` |
 * | 回退 | 应用非 `ACTIVE` ⇒ `APP_NOT_ACTIVE`；目标版本非 `PUBLISHED` 或清单失效 ⇒ `ROLLBACK_TARGET_INVALID` |
 * | 退役版本 | 目标是当前活动版本 ⇒ `VERSION_IS_ACTIVE` |
 * | 撤灰 | 无灰度版本 ⇒ `NO_GRAY_VERSION` |
 * | 停用 | 应用非 `ACTIVE` ⇒ `APP_NOT_ACTIVE` |
 * | 恢复 | 应用非 `DISABLED` ⇒ `APP_NOT_DISABLED` |
 * | 退役应用 | 应用已 `RETIRED` ⇒ `APP_RETIRED` |
 *
 * ⚠️ **只记事件 / 不落库的动作不受此限制**（本模块 = 「查看校验」「比较版本」
 * 「操作历史」这类只读查看）⇒ **不许一刀切全禁**。
 *
 * ⚠️ **权限维度（管理员）前端无法判定**（前端无角色状态）⇒ 由后端
 * `requireApplicationAdmin` 兜底，前端把 403 翻成中文可操作提示。
 *
 * 纯函数（不依赖 React）⇒ 可直接单测。
 */

import type { AiApplication, AiApplicationVersion } from "../../types/aiApplications";

/**
 * 应用稳定键的**取值规则**（与后端 `APP_KEY_PATTERN` 同口径）。
 *
 * ⚠️ 后端 `^[a-z0-9][a-z0-9_-]{1,63}$` ⇒ 2–64 位，首位必须是字母 / 数字。
 * 前端**先校验**（规范 §2.4：别让用户点完创建才吃一个 422）。
 */
export const APP_KEY_PATTERN = /^[a-z0-9][a-z0-9_-]{1,63}$/;

/** 应用稳定键是否合法。 */
export function isValidAppKey(appKey: string): boolean {
  return APP_KEY_PATTERN.test(appKey.trim());
}

/** 禁用判定结果：`reasonKey` 为空 ⇒ 允许执行。 */
export interface ActionGuard {
  allowed: boolean;
  /** 不允许时的原因（i18n key，形如 `aiApplications.guardHints.appNotActive`）。 */
  reasonKey: string | null;
}

const ALLOWED: ActionGuard = { allowed: true, reasonKey: null };

function blocked(reasonKey: string): ActionGuard {
  return { allowed: false, reasonKey };
}

/**
 * 版本「已校验且摘要未漂移」判定。
 *
 * ⚠️ 后端要求 `validated_digest == manifest_digest` ⇒ 清单改过但没重新校验的版本
 * **不可灰度 / 不可发布**（后端会回 `VERSION_NOT_VALIDATED`）。
 * ⚠️ 拿不到 `validatedDigest`（字段缺失）时**按不一致处理**（保守：宁可禁用）。
 */
function isValidatedAndFresh(version: AiApplicationVersion): boolean {
  if (version.validationStatus !== "VALID") return false;
  if (!version.validatedDigest) return false;
  return version.validatedDigest === version.manifestDigest;
}

/** 校验：版本状态必须是 `DRAFT` / `VALIDATED`。 */
export function canValidateVersion(version: AiApplicationVersion): ActionGuard {
  if (version.status === "DRAFT" || version.status === "VALIDATED") return ALLOWED;
  return blocked("aiApplications.guardHints.versionImmutable");
}

/** 灰度：应用启用 + 版本已校验且摘要一致。 */
export function canGrayVersion(
  app: AiApplication,
  version: AiApplicationVersion,
): ActionGuard {
  if (app.status !== "ACTIVE") return blocked("aiApplications.guardHints.appNotActive");
  if (version.status === "GRAY" || version.status === "PUBLISHED") {
    return blocked("aiApplications.guardHints.versionNotGrayable");
  }
  if (version.status !== "VALIDATED") {
    return blocked("aiApplications.guardHints.versionNotValidated");
  }
  if (!isValidatedAndFresh(version)) {
    return blocked("aiApplications.guardHints.versionRevalidateNeeded");
  }
  return ALLOWED;
}

/** 发布：应用启用 + 版本已校验（或灰度中）且摘要一致。 */
export function canPublishVersion(
  app: AiApplication,
  version: AiApplicationVersion,
): ActionGuard {
  if (app.status !== "ACTIVE") return blocked("aiApplications.guardHints.appNotActive");
  if (version.status === "PUBLISHED") {
    return blocked("aiApplications.guardHints.versionAlreadyPublished");
  }
  if (version.status !== "VALIDATED" && version.status !== "GRAY") {
    return blocked("aiApplications.guardHints.versionNotValidated");
  }
  if (!isValidatedAndFresh(version)) {
    return blocked("aiApplications.guardHints.versionRevalidateNeeded");
  }
  return ALLOWED;
}

/** 回退：应用启用 + 目标是已发布的历史版本（非当前活动版本）。 */
export function canRollbackTo(
  app: AiApplication,
  version: AiApplicationVersion,
): ActionGuard {
  if (app.status !== "ACTIVE") return blocked("aiApplications.guardHints.appNotActive");
  if (version.status !== "PUBLISHED") {
    return blocked("aiApplications.guardHints.rollbackTargetInvalid");
  }
  if (app.activeVersionNo === version.versionNo) {
    return blocked("aiApplications.guardHints.versionIsActive");
  }
  return ALLOWED;
}

/** 退役版本：不能退役当前活动版本（已退役的版本也不必再退役）。 */
export function canRetireVersion(
  app: AiApplication,
  version: AiApplicationVersion,
): ActionGuard {
  if (app.activeVersionNo === version.versionNo) {
    return blocked("aiApplications.guardHints.versionIsActive");
  }
  if (version.status === "RETIRED") {
    return blocked("aiApplications.guardHints.versionRetired");
  }
  return ALLOWED;
}

/** 撤灰：必须存在灰度版本。 */
export function canWithdrawGray(app: AiApplication): ActionGuard {
  if (app.grayVersionNo === null || app.grayVersionNo === undefined) {
    return blocked("aiApplications.guardHints.noGrayVersion");
  }
  return ALLOWED;
}

/** 停用：应用必须是启用状态。 */
export function canDisableApp(app: AiApplication): ActionGuard {
  if (app.status !== "ACTIVE") return blocked("aiApplications.guardHints.appNotActive");
  return ALLOWED;
}

/** 恢复：应用必须是停用状态。 */
export function canEnableApp(app: AiApplication): ActionGuard {
  if (app.status !== "DISABLED") {
    return blocked("aiApplications.guardHints.appNotDisabled");
  }
  return ALLOWED;
}

/** 退役应用：已退役的应用不能再退役。 */
export function canRetireApp(app: AiApplication): ActionGuard {
  if (app.status === "RETIRED") return blocked("aiApplications.guardHints.appRetired");
  return ALLOWED;
}

/**
 * 设计器「发布」按钮的禁用判定。
 *
 * ⚠️ **应用记录尚未加载**（`app === null`）⇒ 前端**判不了** ⇒ **不禁用**
 * （让后端 409/409 提示兜底；一刀切禁用会让「新建后立刻发布」走不通）。
 */
export function canPublishFromDesigner(app: AiApplication | null): ActionGuard {
  if (app === null) return ALLOWED;
  if (app.status !== "ACTIVE") return blocked("aiApplications.guardHints.appNotActive");
  return ALLOWED;
}
