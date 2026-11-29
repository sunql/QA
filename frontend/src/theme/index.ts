/** 主题模块统一入口。
 *
 * 外部 import 收敛到此文件，避免散落在多处引用 ./tokens / ./cssVariables 内部细节。
 * 例：import { DARK_TOKEN, LIGHT_TOKEN, applyCssVarsToRoot } from "@/theme";
 */
export type { ThemeToken, LayerPalette } from "./tokens";
export { DARK_TOKEN, LIGHT_TOKEN } from "./tokens";
export { LAYOUT_TOKENS, LAYOUT_CSS_VARS } from "./layoutTokens";
export type { LayoutTokens } from "./layoutTokens";
export { buildComponentTokens } from "./componentTokens";
export {
  buildCssVariableMap,
  tokensToCssVars,
  applyCssVarsToRoot,
  removeCssVarsFromRoot,
} from "./cssVariables";
