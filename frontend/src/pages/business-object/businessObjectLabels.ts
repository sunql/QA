/** 业务对象页的**可读标签**与**可操作报错**（纯函数，不依赖 React）。
 *
 * 为什么单独成文件：
 * 《界面可用性与可理解性规范》要求「界面上不得出现未翻译的英文或裸标识」
 * 与「错误信息必须可操作」。这里把两件事做成**可单测的纯函数**：
 *  1. 契约标识符（对象代码 / 数据域 code / 本体类名）⇒ **保留原键 + 旁注中文**；
 *  2. 后端错误 ⇒ **中文小结 + 用户下一步该做什么**（原码原文一并保留供反查）。
 *
 * ⚠️ **未知值回退原值**（后端扩展了新枚举时，界面至少还能看出是什么），
 *    绝不显示成 undefined / 空白。
 */

export type Translate = (
  key: string,
  vars?: Record<string, string | number | boolean>,
) => string;

/** 契约标识符的**中文解释**（中文名 + 原始标识）。 */
export interface IdentifierExplanation {
  /** 给人看的中文说明。 */
  label: string;
  /** 原始标识（保留以便反查；与 label 相同时可省略展示）。 */
  raw: string;
}

/**
 * 数据域 code ⇒ 中文名 + 原始 code。
 *
 * @param code 数据域 code（如 `PROCUREMENT`）。
 * @param nameByCode 数据域 code → 中文名的查表。
 * @param t 翻译函数。
 */
export function explainDomain(
  code: string,
  nameByCode: ReadonlyMap<string, string>,
  t: Translate,
): IdentifierExplanation {
  const raw = code ?? "";
  const name = nameByCode.get(raw);
  if (!name) {
    // ⚠️ 未知数据域回退：中文说明里**已含原始 code**（不吞信息，也不重复展示）。
    return { label: t("businessObject.domain.unknown", { code: raw }), raw: "" };
  }
  return { label: name, raw };
}

/**
 * 图标签（本体类名）⇒ 中文解释。
 *
 * ⚠️ 图标签本身就是**契约标识**（图谱里的标签），必须保留 ⇒ 旁注中文类别。
 */
export function explainGraphLabel(
  graphLabel: string | null | undefined,
  t: Translate,
): IdentifierExplanation {
  const raw = typeof graphLabel === "string" ? graphLabel : "";
  if (!raw) return { label: t("businessObject.identifiers.graphLabel"), raw: "" };
  return { label: t("businessObject.identifiers.graphLabel"), raw };
}

/** 业务对象页的错误说明（中文小结 + 可操作的下一步）。 */
export interface BusinessObjectErrorInfo {
  /** 发生了什么（中文）。 */
  summary: string;
  /** 用户下一步该做什么（中文）。 */
  hint: string;
  /** 原始错误文本（后端原文 / 错误码，保留以便反查）。 */
  raw: string;
}

/** 从任意错误对象里读出 HTTP 状态与文案（axios 归一化后的 AppError 口径）。 */
interface ErrorShape {
  status?: number;
  code?: string;
  message?: string;
}

function readErrorShape(error: unknown): ErrorShape {
  if (typeof error !== "object" || error === null) return {};
  const shape = error as ErrorShape;
  return { status: shape.status, code: shape.code, message: shape.message };
}

/** 409 冲突的细分（后端文案里的稳定关键词 ⇒ 用户该做什么）。 */
type ConflictKind = "code" | "header" | "domain" | "inUse" | "missing" | "generic";

/**
 * 按后端文案判定 409 的**真实原因**。
 *
 * ⚠️ 依据是后端 `messages_zh.py` 里的**稳定措辞**（"已存在" / "占用" /
 *    "重复" / "引用" / "不存在"），不是 HTTP 状态码 —— 409 只是一大类。
 */
function classifyConflict(text: string): ConflictKind {
  if (text.includes("已存在")) return "code";
  if (text.includes("占用")) return "header";
  if (text.includes("重复")) return "domain";
  if (text.includes("引用")) return "inUse";
  if (text.includes("不存在")) return "missing";
  return "generic";
}

/** 冲突小类 ⇒ i18n 键（小结 / 下一步）。 */
const CONFLICT_KEYS: Record<
  ConflictKind,
  { summary: string; hint: string }
> = {
  code: {
    summary: "businessObject.errors.codeConflict",
    hint: "businessObject.errors.codeConflictHint",
  },
  header: {
    summary: "businessObject.errors.headerConflict",
    hint: "businessObject.errors.headerConflictHint",
  },
  domain: {
    summary: "businessObject.errors.domainConflict",
    hint: "businessObject.errors.domainConflictHint",
  },
  inUse: {
    summary: "businessObject.errors.inUse",
    hint: "businessObject.errors.inUseHint",
  },
  missing: {
    summary: "businessObject.errors.missingRef",
    hint: "businessObject.errors.missingRefHint",
  },
  generic: {
    summary: "businessObject.errors.conflict",
    hint: "businessObject.errors.conflictHint",
  },
};

/**
 * 把一次失败翻译成**中文 + 可操作**的说明。
 *
 * @param error 捕获到的错误（axios 归一化后的 AppError 最理想）。
 * @param t 翻译函数。
 */
export function describeBusinessObjectError(
  error: unknown,
  t: Translate,
): BusinessObjectErrorInfo {
  const { status, message } = readErrorShape(error);
  const raw =
    message ?? (typeof error === "string" ? error : String(error ?? ""));
  const text = raw ?? "";

  if (status === 403) {
    return {
      summary: t("businessObject.errors.denied"),
      hint: t("businessObject.errors.deniedHint"),
      raw: text,
    };
  }
  if (status === 404) {
    return {
      summary: t("businessObject.errors.notFound"),
      hint: t("businessObject.errors.notFoundHint"),
      raw: text,
    };
  }
  if (status === 409) {
    const kind = classifyConflict(text);
    const keys = CONFLICT_KEYS[kind];
    return {
      summary: t(keys.summary),
      hint: t(keys.hint),
      raw: text,
    };
  }
  if (status === 422 || status === 400) {
    // ⚠️ 「图标签与本体类不一致」是本模块最常见的 422 ⇒ 单独给一句可操作的说明。
    if (text.includes("graph_label") || text.includes("class_name")) {
      return {
        summary: t("businessObject.errors.graphLabelMismatch"),
        hint: t("businessObject.errors.graphLabelMismatchHint"),
        raw: text,
      };
    }
    return {
      summary: t("businessObject.errors.validation"),
      hint: t("businessObject.errors.validationHint"),
      raw: text,
    };
  }
  if (status === 0) {
    // 没拿到任何 HTTP 响应 ⇒ 网络/连接问题（与全局 toast 的口径一致）。
    return {
      summary: t("businessObject.errors.network"),
      hint: t("businessObject.errors.networkHint"),
      raw: text,
    };
  }
  // ⚠️ status 缺失（抛的不是归一化后的 AppError）⇒ 归到「未知」，**不误报网络问题**。
  return {
    summary: t("businessObject.errors.unknown"),
    hint: t("businessObject.errors.unknownHint"),
    raw: text,
  };
}
