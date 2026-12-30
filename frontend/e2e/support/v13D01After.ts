/**
 * UI-V15-B · V1.3「改后 V31」实拍的脚手架别名（非 spec，不被 vitest 收集）。
 *
 * 采集与实测口径与 UI-V15-A（改前）**完全同源**：直接复用
 * `v13D01Before.ts` 的实现，改后批次只通过环境变量切换阶段与落盘位置：
 * - `NAV_UI_SHOT_TOKEN=after`  ⇒ 文件名 `..._after_<sha>.png`；
 * - `NAV_UI_PHASE=after`        ⇒ 运行记录 `phase: "after"`；
 * - `NAV_UI_SHOTS_DIR=shots/v13-after`、`NAV_UI_RUN_FILE=run-v13-after.json`。
 *
 * ⚠️ 纪律不变：只访问真实前端与真实后端；禁止 page.route / mock / 静态 HTML /
 *    改 DOM 伪造状态；失败重试场景必须是真实断后端 + 真实点「重试」。
 */
export * from "./v13D01Before";
