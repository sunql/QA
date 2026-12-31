# Q4-D04 · baseline（归档与裁决 · 七中心全站回归与推广结论）

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/D线/D04_七中心全站回归与推广结论.md`
> 窗口：U4（归档与裁决）｜ 日期：**2027-01-01**｜ 分支 `feat/q4-d04-full-site-regression`｜ worktree `.worktrees/q4-d04`
> 基点：**`ffe8978f`**（= main；已含 C04 `f263f3dd` / C05 `ca2fcfe2` / C06 `ffe8978f` 三轮合并）
> 性质：**归档与裁决（只登记，不改产品代码）**；不代签、不发布、不合并、不 push、不开 PR、不删分支/代码

---

## 1. 上游输入（直接引用，不重复核销）

| 输入 | 用途 |
|---|---|
| `00_总控与派单顺序.md` / `05_验收规则与证据模板.md` | 派单规则、统一验收口径、证据模板 |
| `03_七中心路由与验收矩阵.csv`（76 场景）/ `10_UI逐视口取证.csv`（185 行） | 场景范围与逐视口登记表（本轮逐行回填结果/图证/差异与复测） |
| `06_投影与停用项复核.csv`（3 投影 + 3 退役） | 投影/下线复核（本轮回填结论） |
| `docs/nav/evidence/UI-V14.md`（§1–§9 C04 / §10 C05 / §11 C06） | 三轮分表（**不覆盖，保留原文件**） |
| `Harness/changes/2027-01-01-q4-c04-data-center-apps/` | U1 六件套 + evidence + 52 张截图（`shots/q4-c04/`） |
| `Harness/changes/2027-01-01-q4-c05-chat-knowledge/` | U2 六件套 + evidence + 58 张截图（`shots/q4-c05/`） |
| `Harness/changes/2027-01-01-q4-c06-config-ops-security/` | U3 六件套 + evidence + 90 改后/82 改前截图（`shots/q4-c06/`） |
| `Harness/changes/2026-12-31-q4-c0{1,2,3}-*/` | C01（0235 样板集成）/ C02（样式批次机制）/ C03（应用目录/首页/帮助） |
| `Harness/changes/2026-12-31-q4-d02-signoff-baseline/` | D02 签认记录校正 + 路由基线四路核对（68 码 / 3 投影 / 3 退役 / 新增 2 路由） |
| `docs/nav/evidence/UI-V15.md` + `UI-V15-G1-签认单.md` | 样板 G1（68 判定行 67 PASS + 1 不修；D5 274px 例外；DEV-17） |
| `frontend/src/theme/navSampleScope.ts` | 样式批次机制（当前启用 v31–v36） |

## 2. 基线事实

| 项 | 事实 | 来源 |
|---|---|---|
| 分支基点 | `ffe8978f`（main），三轮 v34/v35/v36 已合入 | `git log -20` |
| 03 矩阵 | 76 场景（68 菜单码 + 8 上下文）/ 185 视口行 | `03`、`10` CSV |
| 视口分层 | F（5 档：V01/V07/V17/V31/V34/V51/V62/V66/V69/V70/V71 = 11 行×5=55）；D（2 档：65 行×2=130） | `10` CSV；`coverage.json` tiers |
| 样式批次 | 启用 `v31-business-objects`、`v32-object-workbench`、`v33-applications-home`、`v34-data-center-app-center`、`v35-chat-knowledge`、`v36-config-ops-security` | `frontend/src/theme/navSampleScope.ts` |
| 路由基线 | 68 码 / 7 中心 / 34 分组 / 3 投影 / 3 退役；相对基线 `b63c7a93` 新增 2 路由（`/applications`、`/procurement`） | D02 summary §3；`App.tsx` diff |
| 存量菜单 | 5433 存量 0235：`menu_config` 125 行 / `visible=false` 22（20 item + 2 section）/ users 23 / roles 7；admin 有效叶 50 + home 1 = 51 可见入口 | C04/C05/C06 `00-env-snapshot.json`、`01-nav-snapshot.json` |
| 隐藏口径差 | 03 表静态隐藏 7 码（基线）vs 5433 存量有效隐藏 17 item 码（DRIFT-Q4D02-02） | D02 summary §4 |
| 共享 5433 | 只读、零写入（本轮仅 `pg_dump --data-only` + SELECT） | 本包 `00-env-snapshot.json` |
| 专用库 | `5434/qa_metadata_test_q4d04`（alembic 0235 / 187 表；初始为空 schema，本轮由 5433 只读克隆恢复数据 + 1 合成 admin） | 本包 `00-env-snapshot.json` |

## 3. 基线缺口（D04 开工前，185 行逐行核对所得）

开工前 185 行全部为「待核对」。按三轮证据（`run-q4-c0{4,5,6}.json` 的 shots/measurements + 各轮 `03-capture.json`）逐行比对，缺口共 **66 行**：

| 缺口类型 | 覆盖行数 | 说明 |
|---|---:|---|
| A 组：20 场景 × 1440/1920 全无三轮证据 | 40 | V09、V11–V16（7）、V30、V33、V35、V37–V46（13） |
| B 组：已覆盖场景的缺视口 | 26 | V07/V34/V69/V70 缺 1920/1280/1024/390（16）；V08/V10/V25/V26/V27/V32/V36/V47/V73/V74 缺 1920（10） |
| 合计 | **66** | 其余 119 行有三轮实拍/读数可直接引用 |

另：`06_投影与停用项复核.csv` 6 行结论为「待核对」。

## 4. 本包环境（仅补证用；用完已停）

| 项 | 值 |
|---|---|
| 后端 | `127.0.0.1:8064`（uvicorn；`GET /api/v1/health` → 200） |
| 前端 | `127.0.0.1:5214`（vite dev；端口独占，避开共享 8000/5173 与 C04 8061/5211、C05 8062/5212、C06 8063/5213） |
| 数据库 | `localhost:5434/qa_metadata_test_q4d04`（alembic 0235 / 187 表 / menu 125 / hidden 22 / roles 7 / users 24） |
| 身份 | 合成 `q4d04_admin`（admin 超管旁路；口令仅 `/tmp/q4d04_pw` 临时文件，已删除；不进产物） |
| 开关 | 同 C06 `q4c06_run_stack.sh` 口径（`ENABLE_NAV_CENTERS=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、向量/文档嵌入关闭等；JWT 每次随机） |
| 数据来源 | 5433 `qa_metadata` **只读** `pg_dump --data-only`（排除 6 张历史备份表与 `alembic_version`）→ 5434 q4d04 恢复（`session_replication_role=replica`）；恢复后补 `alembic_version=0235` |
| 本机 `.env` | 仅将 `NEO4J_URI` 去内嵌凭据（`bolt://localhost:7688`，凭据留 `NEO4J_USER/NEO4J_PASSWORD`；同 C06 C6 先例；gitignore 不入库） |

## 5. 纪律

- 不改产品代码、不改 `frontend/src/i18n/*.ts`、不改 `App.tsx`、不改迁移/菜单种子；不写 5433。
- 不代签：待验/失败如实登记；批准例外只引用已批准决定（D5 274px、DEV-17）。
- 不删除任何分支/worktree/代码；本包只新增文档、证据、工具与截图目录 `docs/nav/ui/shots/q4-d04/`。
