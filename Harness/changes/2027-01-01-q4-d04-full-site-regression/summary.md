# Q4-D04 · summary ｜ 七中心全站回归与推广结论

**状态：DONE_WITH_CONCERNS**
**候选**：基点 `ffe8978f`（= main，含 C04 `f263f3dd` / C05 `ca2fcfe2` / C06 `ffe8978f` 三轮合并）+ 本包文档提交（docs-only，见 §3）
**分支**：`feat/q4-d04-full-site-regression` ｜ **worktree**：`.worktrees/q4-d04`
**性质**：归档与裁决（**零产品代码改动**；只回填矩阵/报告/证据；不代签、不发布、不合并、不 push、不开 PR、不删分支/代码）

---

## 1. 一句话结论

合并三轮（C04/C05/C06）与更早批次证据、并把 185 个「场景×视口」逐行登记回填：
**通过 146 ｜ 失败 1 ｜ 待验 38 ｜ 批准例外 2 项（不计行）**；185/185 行均有真实截图（119 行引用三轮证据 + 66 行由本包隔离栈真实补拍，共新增 71 张 `shots/q4-d04/`）。
相对基线 `b63c7a93` 核实：新增静态根路由 2（`/applications` V69、`/procurement` V70）、**新增动态路由 0**（既有 6 条单列）；3 投影、3 退役墓碑已核并回填 `06` 表。
样式批次 v31–v36 已覆盖 76/76 场景路径与 `App.tsx` 全部业务路由（迁移路由维度全覆盖），但**模板对齐与逐视口证据仍有缺口**（38 待验 + 1 失败 + 既有布局差异）⇒ 交付 D08 的结论为「**可纳入版本清单 + 缺口单列 + 按批次可撤回**」，并建议**保留隔离范围/兼容开关**（本轮未删任何分支或代码）。

## 2. 核心交付物

```
docs/nav/evidence/UI-V14-FULLSITE.md                 ← 全站覆盖报告（交 D08/D09；未覆盖既有 UI-V14.md）
docs/nav/ui/shots/q4-d04/                            ← 本包补拍 71 张（新目录；未改既有截图）
docs/1230/.../10_UI逐视口取证.csv                     ← 已回填 185 行（本地；副本在 evidence/）
docs/1230/.../06_投影与停用项复核.csv                  ← 已回填 6 行结论（本地；副本在 evidence/）
Harness/changes/2027-01-01-q4-d04-full-site-regression/
├── baseline.md / design.md / tasks.md / verification.md / rollback.md / summary.md
├── tools/  q4d04_setup.py / q4d04_run_stack.sh / q4d04_snapshot.py / q4d04_capture.mjs / q4d04_fill_csv.py
├── evidence/  00-env-snapshot.json / q4d04-capture.json / 04-shot-manifest.csv
│              10_UI逐视口取证.filled.csv / 06_投影与停用项复核.filled.csv
└── logs/      backend-8064-excerpt.log（脱敏）/ frontend-5214.log / capture.log
```

## 3. 提交

| 项 | 值 |
|---|---|
| 基点 | `ffe8978f`（= main） |
| 本包提交 | 见本分支 HEAD（唯一 docs-only 提交；`git log -1 --oneline` 查得） |
| 未 push / 未开 PR / 未合并 / 未改 main | ✅ |

## 4. 关键数字

- 10 表 185 行：**通过 146 / 失败 1 / 待验 38**；**批准例外 2 项**（D5：C01-g 274px 保持；DEV-17：英文态叶标签/数据域名保留中文）。
- 场景 76：**56 全通过**；**19 待验**（V11–V16、V30、V33、V35、V37–V46）；**1 部分失败**（V07，390 视口）。
- 图证：185/185 行有图（路径校验缺失 0）；D04 新拍 71 张；三轮既有 `q4-c04` 52 / `q4-c05` 58 / `q4-c06` 172。
- 路由：新增静态根路由 2；新增动态路由 0；既有动态路由 6（仅 `/business-objects/:code` 在矩阵 V73）；投影 3；退役 3。
- 菜单/存量口径：admin 可见 50 唯一叶码+3 投影 + home 1 = 51 入口；隐藏 item 20 码 absent；存量隐藏 17 vs 基线 7（DRIFT-Q4D02-02）。
- 迁移覆盖：76/76 场景路径 + App 全部业务路由命中启用批次 v31–v36。

## 5. Concerns（如实登记，不代签；详见 `UI-V14-FULLSITE.md` §10）

| # | 事项 | 责任 / 复验条件 |
|---|---|---|
| D04-C1 | 38 行待验（19 场景×2 视口）：三轮未覆盖页面模板迁移/交互检查点；D04 已补 1440/1920 渲染图 | 应用中心/数据中心 UI 包 + D09；补交互实测 |
| D04-C2 | **失败 1 行**：V07 `/procurement/chase` 390×844 `scrollWidth 823/390` 横向溢出（既有表格无局部 scroll.x；三轮未改该页表格；C04 只测 1440 漏 5 档） | 采购页/后续 UI 包；复验 390 无横滚 |
| D04-C3 | 既有横向溢出：V32 1440 1564/1116 & 1920 1804/1596；V40 1326；V43 1331；V44 1502；V46 1432；V11 1185（1440） | 后续 UI 包；1440/1920 无横滚 |
| D04-C4 | 模板对齐未全覆盖：待验 19 场景 + V09 等无 PageHeader/双留白（C04 C2 已登记 48 页遗留） | 后续 UI 批量包 / D09 |
| D04-C5 | 存量隐藏口径差（DRIFT-Q4D02-02）：基线 7 vs 存量 17 item 码（增量含 V15/V16/V33/V44/V45/V46；V09 反向可见） | D09 裁定；未放开/未恢复隐藏菜单 |
| D04-C6 | V74 开发模式 StrictMode 首轮中止 ⇒「网络异常 ×2」toast（接口 200 空列表；C04 C3） | C05/控制器评估 |
| D04-C7 | 上一轮 concerns 未闭合项（C04 C4–C7、C05 C2–C4、C06 C3–C5/C7）引用原登记 | 见 `UI-V14.md` 分表 |
| D04-C8 | 证据边界：未重跑 pytest/vitest（零产品改动）；补拍仅合成 admin；未做暗色/英文/键盘全站遍历；V73 1920 用 `AR`（1440 为 `Q4C04LONG`）；console 含 2× 404 资源加载未定位 URL（页面正常渲染） | 按 `UI-V14-FULLSITE.md` §3.1 补验条件 |
| D04-C9 | 未删临时样板专用分支/代码；路由/批次覆盖 100% 但模板对齐与证据有缺口 ⇒ 建议保留隔离范围与兼容开关（`NAV_SAMPLE_SCOPE_ENABLED_BATCHES`、`ENABLE_NAV_CENTERS`）至 D08/D09 决议 | D08/D09 |
| D04-C10 | 环境纪律：5433 只读 `pg_dump`+SELECT 零写入；5434 专用库克隆写入；临时口令/dump 已删；本 worktree gitignore `backend/.env` 仅去 NEO4J_URI 内嵌凭据（同 C06 C6 先例，不入库） | — |

## 6. 交接

| 接收方 | 交接内容 |
|---|---|
| **D08（联合验收/冻结/上线建议）** | 全站覆盖报告 `docs/nav/evidence/UI-V14-FULLSITE.md`（适用范围 §6、可纳入版本页面清单 §7.1、按批次回退 §7.2、遗留缺口与责任方 §7.3、统计 §2）；提示：不得用样板签认替代整站验收；38 待验不可转通过；1 失败行（V07 390）需裁决修/限用/撤回。 |
| **D09（NAV 裁决）** | 投影/退役/新增路由核实（§4）；存量隐藏口径差 DRIFT-Q4D02-02（D04-C5，含新增识别 6 码）；迁移覆盖结论与隔离清理建议（§8，本轮未删）。 |
| **D10（归档与 Git 纳管）** | 归档本目录（六件套 + tools/evidence/logs）与 `docs/nav/evidence/UI-V14-FULLSITE.md`、`docs/nav/ui/shots/q4-d04/`（71 张）；副本 `evidence/10_UI逐视口取证.filled.csv`。 |

## 7. 纪律自检

| 硬规则 | 自检 |
|---|---|
| 不代签 | ✅ 待验 38 行/失败 1 行如实登记；批准例外只引用用户决定 |
| 不虚构证据 | ✅ 185/185 行图证路径存在；D04 补拍真实浏览器+真实后端+真实数据（禁 mock） |
| 不写 5433 | ✅ 仅 `pg_dump --data-only` 只读 + SELECT；5434 专用库克隆 |
| 不改产品/i18n/App/迁移/菜单 | ✅ 本包仅 docs/evidence/tools/截图 + 回填 10/06 CSV（本地未入 git） |
| 不删分支/代码 | ✅ 未删除任何分支、worktree 或代码 |
| 口令/凭据不落产物 | ✅ 临时口令文件已删；产物扫描 0 命中（JWT 每次随机、脚本无硬编码密钥） |
| 不 push / 不开 PR / 不合并 / 不改 main | ✅ 仅本地提交 |
| 如实记录失败与待验 | ✅ 见 §5 / `UI-V14-FULLSITE.md` §3 |
