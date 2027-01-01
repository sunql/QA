# Q4-D04 · design（方案与裁决口径）

> 任务书：`D线/D04_七中心全站回归与推广结论.md`（§1–§4）｜ 基点 `ffe8978f`｜ 日期 2027-01-01

## 1. 交付结构

| 交付 | 路径 |
|---|---|
| 全站覆盖报告（交 D08） | `docs/nav/evidence/UI-V14-FULLSITE.md`（新文件；**不覆盖**既有 `UI-V14.md`） |
| 逐视口回填表 | `evidence/10_UI逐视口取证.filled.csv`（副本；并已同步回填 `docs/1230/.../10_UI逐视口取证.csv`） |
| 投影/退役结论 | `evidence/06_投影与停用项复核.filled.csv`（副本；并已同步回填 `docs/1230/.../06_投影与停用项复核.csv`） |
| 六件套 | 本目录 `{baseline,design,tasks,verification,rollback,summary}.md` |
| 补证工具 | `tools/{q4d04_setup.py,q4d04_run_stack.sh,q4d04_snapshot.py,q4d04_capture.mjs,q4d04_fill_csv.py}` |
| 补证证据 | `evidence/{00-env-snapshot.json,q4d04-capture.json,04-shot-manifest.csv}` |
| 补证截图 | `docs/nav/ui/shots/q4-d04/`（71 张，新目录，未改写任何既有截图） |
| 日志（脱敏） | `logs/{backend-8064-excerpt.log,frontend-5214.log,capture.log}` |

## 2. 逐行判定规则（10 表）

1. **证据来源只有两类**：① 三轮已合入的证据（`shots/q4-c04|05|06/` + 各轮 `03-capture.json` / `run-q4-c0*.json`）；② 本包在隔离栈补拍的真实截图与读数（`shots/q4-d04/` + `q4d04-capture.json`）。禁止 mock、禁止虚构路径。
2. **结果枚举**：
   - `通过`：该「场景×视口」有真实图证/读数，且其检查重点已被对应轮次（或已有组件/接口证据）验证；已登记的既有布局差异只进「差异与复测」，不阻断（沿用 C04 对 V32 的「PASS（功能）/既有布局问题留档」先例）。
   - `失败`：该「场景×视口」实测存在明确布局/功能不达标（本轮仅 V07 390 横向溢出）。
   - `待验`：D04 补了该视口渲染图，但三轮未对页面做过模板迁移与检查重点的交互实测（19 场景 × 2 视口）；缺失项写「补验条件 + 责任角色」，不按"有图=通过"代签。
   - `批准例外`：只登记已有用户决定（D5：C01-g 274px 保持；DEV-17：英文叶标签/数据域名保留中文），**不计行**、不重复申请。
3. **静态隐藏/存量口径**：矩阵「静态隐藏」沿用基线 7 码；存量有效隐藏 17 item 码（DRIFT-Q4D02-02）在行内说明「存量隐藏 ⇒ 导航不可见 + 直达渲染」，未放开/未恢复隐藏菜单。
4. **动态路由单列**：相对基线 `b63c7a93` 新增动态路由 = 0；既有 6 条动态路由在报告中单列（仅 `/business-objects/:code` 对应 V73）。

## 3. 缺证补齐（D04 隔离栈自测）

- 目的：让 185/185 行都有真实「有图或明确缺口」，不以旧「before」图冒充改后证据。
- 做法：`5434 q4d04` 从 5433 只读克隆（`pg_dump --data-only`，排除备份表/alembic_version）→ 建合成 admin → 起隔离栈 8064/5214 → Playwright 真实浏览器（`playwright-core`，禁止 route mock）逐路由逐视口截图 + 采集读数 → 停栈、删临时口令与 dump。
- 采集对象（66 行缺证 + 1 张附加画布图 = 71 张）：
  - A 组 20 场景 × 1440/1920（40 张）：V09、V11–V16、V30、V33、V35、V37–V46；
  - B 组 1920 单视口（10 张）：V08、V10、V25、V26、V27、V32、V36、V47、V73（`/business-objects/AR`）、V74；
  - B 组 V07/V34/V69/V70 的 1920/1280/1024/390（16 张）+ 390 菜单展开（4 张）；
  - 附加：`V36_ontology_canvas_1920x1080.png`（1 张）。
- 读数项：落地 URL、h1 文案/样式/数量、pageHeader 数、workspace `scrollWidth/clientWidth`、`horizontalOverflow`、表行数/tabs/alerts/toasts、`outOfScope`/`centerEmpty`/`authDenied`、mobileNav/secondaryVisible、body 文本样本、console/page error。
- 限制（登记 D04-C8）：补拍身份仅合成 admin（角色拒绝引用三轮）；未重跑单测（无产品改动）；未做暗色/英文/键盘全站遍历（引用三轮抽样）。

## 4. 报告结论结构（`UI-V14-FULLSITE.md`）

1. 合并三轮矩阵与统计（行级/中心/视口/场景级）；
2. 缺口与补验条件（待验 38 行 + 失败 1 行）；
3. 路由基线：新增路由 / 动态路由单列 / 投影 / 下线；
4. 全站交互核对（菜单/首页收藏/返回/角色拒绝/移动抽屉/旧壳回退/共享组件）；
5. **独立"全站适用范围"声明**（样板签认不替代整站验收）；
6. 可纳入版本页面清单、按批次回退、遗留缺口与责任方；
7. 迁移覆盖结论与临时样板隔离清理建议（本轮不删分支/代码，保留兼容开关）。

## 5. 边界

- 本包不含任何产品代码/CI/i18n/迁移/菜单变更；也不修改 `docs/nav/evidence/UI-V14.md` 与既有截图目录。
- 唯一非仓库文件改动：`backend/.env`（gitignore）去 `NEO4J_URI` 内嵌凭据（同 C06 C6 先例，避免 Neo4j driver 报错）。
