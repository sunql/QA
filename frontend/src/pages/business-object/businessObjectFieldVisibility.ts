/**
 * DEV-20 · 业务视角 / 技术视角的**字段可见性**（纯函数，不依赖 React）。
 *
 * 口径来源：
 * - `docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md`「通用」行：
 *   业务视角不得出现**技术字段泄漏**；
 * - `docs/1227/QA_NAV_UI_Harness_V1.3/任务/UI-V08_业务卡片与列表.md` §3.2：
 *   **对象码、域码**属技术字段（业务视角只给中文名 + 业务语义）；
 * - `docs/nav/evidence/UI-V15-A-before.md` §5.7 第 55 行（DEV-20 实证项：
 *   业务视角的列表视图直接展示「对象代码」等技术字段）。
 *
 * ⚠️ **只收窄，不放宽**：未知视角 / 无视角（旧壳未挂导航）⇒ `technical`
 *    ⇒ 技术字段照旧可见；只有**明确的业务视角**才隐藏技术字段。
 *
 * ⚠️ **视角不是授权**（`docs/nav/contract.md` §11）：这里只决定「看不看得到」，
 *    写操作仍由服务端 `requireAdmin` / 维护范围裁决。
 */

/** 业务对象页的字段作用域（由当前视角投影出的展示口径）。 */
export type BusinessObjectFieldScope = "business" | "technical";

/**
 * 视角 ⇒ 字段作用域。
 *
 * @param perspective 当前视角（`business` / `technical` / null / 未知值）。
 */
export function resolveBusinessObjectFieldScope(
  perspective: string | null | undefined,
): BusinessObjectFieldScope {
  return perspective === "business" ? "business" : "technical";
}

/** 该作用域下是否展示**技术字段**（对象代码 / 域码）。 */
export function isTechnicalFieldVisible(
  scope: BusinessObjectFieldScope,
): boolean {
  return scope === "technical";
}
