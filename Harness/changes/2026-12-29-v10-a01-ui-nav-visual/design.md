# V1.0 A01 · design（方案与取舍）

## 1. 目标与边界

- 只做 A01 范围：七中心外壳/全局导航/业务对象样板页（V31）的**回归与最小整改**，
  以及导航/路由/权限/开关矩阵的真实环境实测。
- 不做 UI-V10 全站后续整改；不新建/改造页面；不改 i18n 字典（控制器独占）；
  不改历史证据文件；不 merge W0 分支；不写 5433/生产。

## 2. 方案候选与取舍

| 决策点 | 候选 | 采用 | 理由 |
|---|---|---|---|
| 基线 | A) main `d3d6731a`；B) W0 分支 `c931e8e0`（含 #381） | **A（main）** | 总控要求「以最新 main 为基线」；W0 分支含 B01/D01/A02/C03/B03 等无关内容，禁止整分支 merge |
| #381 修复处理 | A) 在 A01 分支重复实现；B) cherry-pick `cd3eb943`；C) 只读参照 + 登记外部依赖 | **C** | 控制器明确「当作已修复、勿重复造」；PR #393 在途；本包记录 main 上仍可见的 DEV-02/15 实测值与 #381 期望值，合并 #393 后自动闭合 |
| 隔离环境 | A) 继续用 D01 的 `5181/18001`；B) 自建独立 DB/端口 | **B** | 实测发现 D01 库被并发 pytest 清空（users=0），共享环境不可稳定复现；自建 `qa_metadata_test_a01` + `18002/5182`（及旧壳 `18003/5183`）不碰任何共享栈/他人环境 |
| 视觉测量 | A) 重拍 UI-V15-B 的 20 张；B) 复用既有证据 + 本包独立 1440×900 实测 | **B** | 控制器要求既有证据「不要重拍、不要覆盖」；本包独立采集 1440×900 整页原图 + 计算样式（只读 `getComputedStyle`/`getBoundingClientRect`）到本包 evidence |
| 菜单数量 | A) 硬编码 7/29/53；B) 以实际导航接口/已迁移入口为准 | **B** | 任务书要求「不硬编码导航数量」；本包按 A01 隔离库实际新装树记录 7/29/57（+1 utility）并说明与 5433 迁移库 53 的差异根因 |
| 真实浏览器采集 | A) 只跑 mock E2E；B) 真实浏览器 + 真实后端/DB（不拦截 API） | **B** | 验收要求禁止 mock 冒充；新增只读采集器 `tools/a01_verify_nav_visual.mjs`（Playwright Chromium，真实登录/真实接口） |
| 权限反例 | A) 只测 admin；B) 6 身份 API 矩阵 + buyer_proc/user_plain UI 反例 + 服务端 403 | **B** | 验收要求「普通用户不可越权」；写探针用空 body（鉴权先于校验，即使鉴权失效也不会落库） |
| 开关反例 | A) 只看代码；B) 起 `ENABLE_NAV_CENTERS=false` 旧壳栈实测 + 后端 pytest 开关守卫 | **B** | 验收要求「正常配置与缺省/关闭开关反例」 |

## 3. 交付物设计

1. **六件套**：`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`。
2. **工具**（均在本包目录，可复跑）：
   - `tools/a01_seed.sql`：合成 **2 张业务对象**（`A01PUB` 已发布指针、`A01LONG` 长名/附域/责任人），
     库名守卫仅 `qa_metadata_test_a01`；不含口令哈希。
   - `tools/a01_verify_nav_visual.mjs`：Playwright Chromium 1440×900 只读实测（82 项断言）：视觉计算样式、
     导航行为（折叠/展开/刷新/返回/深链/路由高亮/重复视角）、6 身份 API 权限矩阵、buyer/user_plain UI
     反例、建模入口可见性 + 服务端写面 403、`ENABLE_NAV_CENTERS=false` 旧壳回退、`ENABLE_ONTOLOGY_MODELING=true` 403。
   - 输出：`evidence/a01-nav-visual-metrics-d3d6731a.json`（82 项 checks + 计算样式 + 权限/开关结果）、
     `evidence/A01_*.png`（8 张 1440×900 原图）、`evidence/screenshot-manifest.json`（sha256）。
3. **既有套件复用**：`nav-centers.spec.ts`（15 例，逻辑回归）、`nav-ui-real.spec.ts`（真实后端 12 行 /
   42 张原图）、全量 vitest、`tsc -b`、后端导航/开关/门禁 pytest 守卫。

## 4. 修复可回退性

- 产品代码零改动 ⇒ 回退即撤销本包证据目录/分支；隔离库与临时进程清理见 `rollback.md`。
- 任何发现若构成真实权限越权，本包会阻断并做最小修复；本次实测**未发现越权**（写面全部 403）。
