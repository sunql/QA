/** 主题 token 定义（Deep Space Blue 设计体系 V1.0）。
 *
 * 设计原则：
 * - 单色源（single source of truth）：同一种语义颜色既喂给 antd theme.token，
 *   也喂给 cssVariables 模块，避免双轨不一致。
 * - 配色取自 docs/UI/Easy_AI_Plat_UI设计规范与前端改造方案_V1.0.md §3/§6：
 *   默认浅色工作区 + 深空蓝导航，暗色主题完整保留（两套变量都有值）。
 * - 形状：全局圆角 8 / 12（按钮、输入、卡片）；组件级细节见 componentTokens.ts。
 *
 * 用法：
 *   const token = isDark ? DARK_TOKEN : LIGHT_TOKEN;
 *   <ConfigProvider theme={{ token, components: buildComponentTokens(token) }} />
 *   applyCssVarsToRoot(token);
 */

/** 血缘层级色板（Phase D：ECharts token 化）。
 * 7 层 SOURCE_SYSTEM → AI 各自一色，与 LineageGraph.LAYER_COLORS 对齐。
 * 暗色下保持原 antd 调色板（高对比度），亮色下稍降饱和以避免太刺眼。
 */
export interface LayerPalette {
  layerSourceSystem: string;
  layerOds: string;
  layerDwd: string;
  layerDws: string;
  layerAds: string;
  layerKpi: string;
  layerAi: string;
}

/** 主题 token 数据契约。所有颜色用 HEX 字符串，圆角用 px 数字。 */
export interface ThemeToken {
  // 主色与品牌色
  colorPrimary: string;
  colorPrimaryHover: string;
  colorAccent: string;
  // 背景层级
  colorBgBase: string;       // 页面底色
  colorBgContainer: string;  // 卡片/容器色
  colorBgHover: string;      // 悬停底色
  // 聊天消息卡背景（语义 token：暗色下浅色底上白色轴文字不可读的修复点）
  colorChatAssistantBg: string;
  colorChatUserBg: string;
  // 边框
  colorBorder: string;
  // 语义色
  colorSuccess: string;
  colorWarning: string;
  colorError: string;
  colorInfo: string;
  // 文字三档
  colorText: string;             // 主文字
  colorTextSecondary: string;    // 次文字
  colorTextTertiary: string;     // 辅助文字
  // 七中心导航（NAV-03 设计 token §2.2）
  // 一级轨深蓝（#172C48 / 选中 #3267A2 / 文字 #B9C9DD）；二级栏浅蓝灰
  // （#F4F8FC / 叶子选中 #DCE9FA / 选中文字 #215BA4 / 正文 #526780）。
  colorNavRailBg: string;        // 一级图标轨底
  colorNavRailActive: string;    // 一级轨选中底（#3267A2）
  colorNavRailText: string;      // 一级轨未选中文字/图标（#B9C9DD）
  colorNavRailActiveText: string;// 一级轨选中文字
  colorNavPanelBg: string;       // 二级导航面板底（#F4F8FC）
  colorNavText: string;          // 二级导航正文（#526780）
  colorNavTextMuted: string;
  colorNavTextActive: string;    // 叶子选中文字（#215BA4）
  colorNavActiveBg: string;      // 叶子选中底（#DCE9FA）
  colorNavHoverBg: string;
  colorNavDivider: string;
  // 形状
  borderRadius: number;    // 全局基础圆角（按钮/输入）
  borderRadiusLG: number;  // 较大圆角（大卡片/容器）
  // 血缘层级色板（Phase D）
  layers: LayerPalette;
  // 图表分类系列色板（图表决策引擎：服务端只发结构，颜色一律由前端主题层补）。
  // 顺序即 ECharts `color` 数组的取色顺序：第一条系列取第 0 个，依此类推。
  chartPalette: string[];
}

/** 暗色 token（深空蓝工作区）。 */
export const DARK_TOKEN: ThemeToken = {
  colorPrimary: "#60a5fa",
  colorPrimaryHover: "#3b82f6",
  colorAccent: "#0ea5e9",
  colorBgBase: "#0f172a",
  colorBgContainer: "#17243a",
  colorBgHover: "#1e293b",
  colorChatAssistantBg: "#17243a",
  colorChatUserBg: "#1e3a5f",
  colorBorder: "#334155",
  colorSuccess: "#059669",
  colorWarning: "#d97706",
  colorError: "#f87171",
  colorInfo: "#38bdf8",
  colorText: "#f1f5f9",
  colorTextSecondary: "#cbd5e1",
  colorTextTertiary: "#94a3b8",
  colorNavRailBg: "#070f20",
  colorNavRailActive: "#2563eb",
  colorNavRailText: "#b6c4d9",
  colorNavRailActiveText: "#ffffff",
  colorNavPanelBg: "#142541",
  colorNavText: "#b6c4d9",
  colorNavTextMuted: "#94a3b8",
  colorNavTextActive: "#ffffff",
  colorNavActiveBg: "#2563eb",
  colorNavHoverBg: "rgba(255,255,255,.07)",
  colorNavDivider: "rgba(255,255,255,.10)",
  borderRadius: 8,
  borderRadiusLG: 12,
  layers: {
    layerSourceSystem: "#1677ff",
    layerOds: "#13c2c2",
    layerDwd: "#52c41a",
    layerDws: "#722ed1",
    layerAds: "#fa8c16",
    layerKpi: "#f5222d",
    layerAi: "#eb2f96",
  },
  // 暗色：主色打头，其余取暗底上对比度够的中高亮度档
  chartPalette: [
    "#60a5fa",
    "#22d3ee",
    "#34d399",
    "#fbbf24",
    "#f87171",
    "#a78bfa",
    "#38bdf8",
    "#f472b6",
  ],
};

/** 亮色 token（默认主题）：浅色工作区 + 深空蓝导航。 */
export const LIGHT_TOKEN: ThemeToken = {
  colorPrimary: "#316bba",
  colorPrimaryHover: "#2a5da3",
  colorAccent: "#0ea5e9",
  colorBgBase: "#f5f7fc",
  colorBgContainer: "#ffffff",
  colorBgHover: "#f1f5f9",
  colorChatAssistantBg: "#ffffff",
  colorChatUserBg: "#eaf2ff",
  colorBorder: "#e2e8f0",
  colorSuccess: "#059669",
  colorWarning: "#d97706",
  colorError: "#dc2626",
  colorInfo: "#0284c7",
  colorText: "#0f172a",
  colorTextSecondary: "#475569",
  colorTextTertiary: "#64748b",
  colorNavRailBg: "#172c48",
  colorNavRailActive: "#3267a2",
  colorNavRailText: "#b9c9dd",
  colorNavRailActiveText: "#ffffff",
  colorNavPanelBg: "#f4f8fc",
  colorNavText: "#526780",
  colorNavTextMuted: "#8a9bb0",
  colorNavTextActive: "#215ba4",
  colorNavActiveBg: "#dce9fa",
  colorNavHoverBg: "#e8f1fb",
  colorNavDivider: "#dfe6ef",
  borderRadius: 8,
  borderRadiusLG: 12,
  layers: {
    layerSourceSystem: "#1677ff",
    layerOds: "#13c2c2",
    layerDwd: "#52c41a",
    layerDws: "#722ed1",
    layerAds: "#fa8c16",
    layerKpi: "#f5222d",
    layerAi: "#eb2f96",
  },
  // 亮色：设计体系主色/辅助色打头，白底上保持足够对比度
  chartPalette: [
    "#316bba",
    "#0ea5e9",
    "#059669",
    "#d97706",
    "#dc2626",
    "#7c3aed",
    "#0284c7",
    "#db2777",
  ],
};
