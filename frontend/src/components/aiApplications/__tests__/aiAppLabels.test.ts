/** AI 应用 · **中文解释**纯函数测试（规范 §1.1 / §1.2 / §1.3 / §1.4）。
 *
 * 覆盖要点：
 * - 枚举 ⇒ 中文标签；**未知值回退原值**（不能显示成 undefined / 空白）；
 * - 清单字段路径 ⇒ 中文解释（保留原键）；
 * - 原因码 / 业务错误码 ⇒ 中文解释。
 */
import { describe, expect, it } from "vitest";
import { i18n } from "../../../i18n";
import {
  appStatusLabel,
  auditActionLabel,
  auditEventLabel,
  errorCodeHint,
  isRuleSelectable,
  manifestPathLabel,
  modelCapabilityLabel,
  permissionLabel,
  reasonCodeLabel,
  releaseStatusLabel,
  ruleStateMarks,
  subjectTypeLabel,
  translatedOrRaw,
  validationStatusLabel,
  type Translate,
} from "../aiAppLabels";

const t: Translate = (key, vars) => i18n.t(key, vars ?? {}) as unknown as string;

describe("aiAppLabels · 枚举中文标签", () => {
  it("应用 / 版本状态走 i18n", () => {
    expect(appStatusLabel(t, "ACTIVE")).toBe("启用");
    expect(appStatusLabel(t, "DRAFT")).toBe("草稿");
    expect(appStatusLabel(t, "GRAY")).toBe("灰度");
    expect(appStatusLabel(t, "PUBLISHED")).toBe("已发布");
  });

  it("未知状态回退显示原值（不显示空白 / undefined）", () => {
    expect(appStatusLabel(t, "SOMETHING_NEW")).toBe("SOMETHING_NEW");
    expect(validationStatusLabel(t, "WEIRD")).toBe("WEIRD");
  });

  it("校验状态走 i18n", () => {
    expect(validationStatusLabel(t, "VALID")).toBe("通过");
    expect(validationStatusLabel(t, "INVALID")).toBe("未通过");
    expect(validationStatusLabel(t, "UNVALIDATED")).toBe("未校验");
  });

  it("审计动作与事件类型走 i18n（事件类型沿用动作后缀）", () => {
    expect(auditActionLabel(t, "published")).toBe("发布");
    expect(auditActionLabel(t, "gray")).toBe("灰度");
    expect(auditActionLabel(t, "version_retired")).toBe("退役版本");
    expect(auditActionLabel(t, "unknown_action")).toBe("unknown_action");
    expect(auditEventLabel(t, "ai_application_published")).toBe("发布");
    expect(auditEventLabel(t, "ai_application_unknown")).toBe("unknown");
  });

  it("授权主体类型与权限走 i18n", () => {
    expect(subjectTypeLabel(t, "ROLE")).toBe("角色");
    expect(subjectTypeLabel(t, "USER")).toBe("用户");
    expect(subjectTypeLabel(t, "ORG")).toBe("组织");
    expect(subjectTypeLabel(t, "WHATEVER")).toBe("WHATEVER");
    expect(permissionLabel(t, "READ")).toBe("只读");
  });

  it("目录里的枚举走 i18n", () => {
    expect(releaseStatusLabel(t, "ACTIVE")).toBe("生效中");
    expect(releaseStatusLabel(t, "ARCHIVED")).toBe("已归档");
    expect(modelCapabilityLabel(t, "chat")).toBe("对话");
    expect(modelCapabilityLabel(t, "vision")).toBe("看图");
  });

  it("translatedOrRaw 在缺 key 时回退原值", () => {
    expect(translatedOrRaw(t, "aiApplications.statusLabels.ACTIVE", "ACTIVE")).toBe("启用");
    expect(translatedOrRaw(t, "aiApplications.statusLabels.NOPE", "NOPE")).toBe("NOPE");
  });
});

describe("aiAppLabels · 决策表可选性与状态标记", () => {
  it("只有当前已发布且在有效期内的规则可选", () => {
    expect(isRuleSelectable({ status: "PUBLISHED" })).toBe(true);
    expect(isRuleSelectable({ status: "ARCHIVED", retired: true })).toBe(false);
    expect(isRuleSelectable({ status: "PUBLISHED", expired: true })).toBe(false);
    expect(isRuleSelectable({ status: "PUBLISHED", notYetEffective: true })).toBe(false);
    expect(isRuleSelectable({ status: "DRAFT" })).toBe(false);
  });

  it("状态标记给中文说明（退役优先，不叠加有效期）", () => {
    expect(ruleStateMarks(t, { status: "PUBLISHED" })).toEqual(["已发布"]);
    expect(ruleStateMarks(t, { status: "ARCHIVED", retired: true, expired: true })).toEqual([
      "已退役",
    ]);
    expect(ruleStateMarks(t, { status: "PUBLISHED", expired: true })).toEqual(["已过期"]);
    expect(ruleStateMarks(t, { status: "PUBLISHED", notYetEffective: true })).toEqual([
      "尚未生效",
    ]);
  });
});

describe("aiAppLabels · 清单字段路径与原因码", () => {
  it("叶子字段给字段级中文名", () => {
    expect(manifestPathLabel(t, "query.kind")).toBe("查询口径");
    expect(manifestPathLabel(t, "rolePolicy.allowedRoles")).toBe("可用角色");
  });

  it("未知叶子字段退到段级中文名", () => {
    expect(manifestPathLabel(t, "semanticRelease.items[0].releaseId")).toBe("语义发布");
    expect(manifestPathLabel(t, "tools.items[2]")).toBe("获准工具");
    expect(manifestPathLabel(t, "objects.items[0]")).toBe("业务对象");
  });

  it("完全未知的路径回退「其他配置项」", () => {
    expect(manifestPathLabel(t, "somethingElse")).toBe("其他配置项");
    expect(manifestPathLabel(t, "")).toBe("其他配置项");
  });

  it("原因码给中文解释，未知原因码回退原码", () => {
    expect(reasonCodeLabel(t, "SEMANTIC_RELEASE_NOT_FOUND")).toBe("找不到该语义发布");
    expect(reasonCodeLabel(t, "TOOL_DISABLED")).toBe("该工具已停用");
    expect(reasonCodeLabel(t, "WHATEVER_CODE")).toBe("WHATEVER_CODE");
  });

  it("业务错误码给可操作中文说明，未知错误码返回空串", () => {
    expect(errorCodeHint(t, "APP_NOT_ACTIVE")).toContain("启用");
    expect(errorCodeHint(t, "REVISION_CONFLICT")).toContain("刷新");
    expect(errorCodeHint(t, "NO_SUCH_CODE")).toBe("");
  });
});
