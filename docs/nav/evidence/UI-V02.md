# UI-V02 · 通栏与外框（实拍 + 边距实测）

> 状态：**仅补验收证据（C01）** ｜ 候选 **`430080a7`** ｜ 环境：隔离栈 5191/8041 → 5434 `qa_metadata_test_q4c01`（0235）
> 日期：2026-12-31 ｜ 责任：Q4-C01 ｜ 上游：B02 ｜ 下游：C04 / D04

## 1. 实测口径

- 真实浏览器（Playwright，viewport 1440×900 / 1920×1080 / 390×844，DPR 1，浅色，zh-CN）；
- 只读 `getComputedStyle` / `getBoundingClientRect()`，不改 DOM、不 mock；
- 原始读数：`Harness/changes/2026-12-31-q4-c01-sample-integration-0235/evidence/02-admin-main.json` → `measurements.shell1440` / `shell1920` / `mobile`；
- 截图（新目录，不改写旧图）：`docs/nav/ui/shots/q4-c01-0235/`。

## 2. 实拍图

| 场景 | 视口 | 截图 |
|---|---|---|
| 外壳基线（数据中心 / 业务对象管理） | 1440×900 | `q4c01_admin_shell_1440x900.png` |
| 外壳基线 | 1920×1080 | `q4c01_admin_shell_1920x1080.png` |
| 移动端菜单展开（七个中心 chips + 二级栏） | 390×844 | `q4c01_admin_mobile_menu_390x844.png` + `…_full.png` |

## 3. 通栏与外框实测（1440×900）

| 元素 | 实测 | 判据 |
|---|---|---|
| 顶栏 `height` | **64px**（rect height 64，y=0，宽 1440） | 64±2 ✅ |
| 顶栏 `borderBottom` | **`1px solid rgba(0, 0, 0, 0)`**（透明 ⇒ 无可见灰缝） | DEV-02 闭合 ✅ |
| 顶栏背景 / 内边距 | `rgb(255,255,255)` / padding-left/right **20px** | — |
| 一级中心轨（rail） | **88px** 宽（x=0，y=64，高 836） | — |
| 二级导航（secondary） | **236px** 宽（x=88，y=64，高 836） | — |
| 工作区（workspace） | x=**324**（= 88 + 236），宽 **1116**（= 1440 − 324），高 836 | — |
| 页头 `page-header` | x=**348**（= 324 + 24 内容边距），宽 1068，y=139，高 84 | 内容边距 24px ✅ |
| 二级中心标题 | 「数据中心」 | — |
| 页标题 | 「业务对象管理」 | DEV-10 ✅ |

1920×1080 同口径：顶栏 64px；rail 88；secondary 236；workspace x=324、宽 **1596**；page-header x=348、宽 1548。

## 4. 移动端 390×844

| 状态 | 实测 |
|---|---|
| 收起态 | 顶栏 64px（padding-left/right 12px，borderBottom 透明）；无 rail / 无 secondary 列；内容区 x=0、宽 390 |
| 菜单展开（点击 `center-menu-button`） | 出现 `center-mobile-nav`：**七中心 chips**（智能问答 / 应用中心 / 企业知识 / 数据中心 / 配置运维 / 安全中心 / 系统管理）；二级栏抽屉 **324px** 宽（y=190，高 654），标题「数据中心」、业务/技术视角切换、搜索、叶项 |

## 5. 判据汇总

| 判据 | 结论 | 证据 |
|---|---|---|
| 通栏外框完整实拍（品牌 + 一级 + 二级 + 工作区） | **PASS** | 3 张截图（1440 / 1920 / 390 展开） |
| 通栏 64px、无灰缝 | **PASS** | §3 |
| 一级 88 / 二级 236 / 内容边距 24 实测 | **PASS** | §3 |
| 触控回退（390 菜单展开） | **PASS** | §4 + `q4c01_admin_mobile_menu_390x844.png` |
| 无 mock / 真实数据 | **PASS** | `evidence/03-network-log-admin.json`（真实 `/api/v1` 200） |

> 备注：G1 已记录的「分组标题 274px 暂时保持」为**已批准保留项**，本包不重复征询；本页只记录当前实际实测值（二级栏 236px）。
