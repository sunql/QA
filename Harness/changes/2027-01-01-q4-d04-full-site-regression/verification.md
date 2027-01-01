# Q4-D04 · verification（验证、命令与证据）

> 环境：隔离栈 前端 `127.0.0.1:5214` / 后端 `127.0.0.1:8064` → `5434/qa_metadata_test_q4d04`（alembic **0235** / 187 表）
> 候选：基点 `ffe8978f`（= main，含 C04/C05/C06 三轮）｜ 分支 `feat/q4-d04-full-site-regression`
> 性质：归档与裁决（**零产品代码改动**）｜ 日期 2027-01-01

## 1. 每包提交记录（05 模板）

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| T1 上游输入核对 | 基点 `ffe8978f`（main）+ 本包文档提交（见 summary §3） | 合成 admin `q4d04_admin`；DB 5434 q4d04 克隆自 5433 存量 0235；无规则版本变更 | 读取 00/05/03/10/06 + 三轮分表 + D02 + UI-V15-G1 | exit 0；76 场景/185 行/6 投影退役行 | `baseline.md` §1–§2；`UI-V14.md` §1–§11；`UI-V15-G1-签认单.md` | PASS |
| T2 合并统计 | 同上 | 同上 | 按 10 表 185 行统计 | exit 0；通过 146 / 失败 1 / 待验 38 / 批准例外 2 项（不计行） | `UI-V14-FULLSITE.md` §2–§3；`evidence/10_UI逐视口取证.filled.csv` | PASS |
| T3 逐行回填 10 表 | 同上 | 同上 | `python3 tools/q4d04_fill_csv.py --src <10表> --out evidence/10_UI逐视口取证.filled.csv`；预期 185 行全填且图证路径存在 | exit 0；`filled 185 rows`；校验：缺失图证 0、结果空 0、唯一图 185 | `evidence/10_UI逐视口取证.filled.csv`；`docs/1230/.../10_UI逐视口取证.csv`（已同步） | PASS；待验/失败项责任见 §4 |
| T4 路由/投影/退役核实 | 同上 | 同上 | 对照 `App.tsx`（及 `git show b63c7a93:frontend/src/App.tsx`）、`menu-map.json`、导航快照、`06` 表 | exit 0；新增静态根路由 2（`/applications`、`/procurement`）；新增动态路由 0（既有 6 条单列）；3 投影/3 退役已核并回填 | `UI-V14-FULLSITE.md` §4；`evidence/06_投影与停用项复核.filled.csv`；C01 `01-nav-snapshot.json`；C04 `run-q4-c04.json` | PASS；D09 裁定存量隐藏口径（D04-C5） |
| T5a 专用库准备（克隆） | 同上 | 5434 `qa_metadata_test_q4d04`；5433 **只读** | `pg_dump -p 5433 --data-only --exclude-table=6张备份/alembic_version` → `/tmp/q4d04_clone.sql`（156,765,789 B）→ 5434 truncate + `session_replication_role=replica` 恢复 → 补 `alembic_version=0235` | 全部 exit 0；恢复后 menu 125 / hidden 22 / users 23 / roles 7 / alembic 0235 | 本次命令日志；`evidence/00-env-snapshot.json` | 5433 零写入；专用库可丢弃 |
| T5b 合成身份 | 同上 | `q4d04_admin`（admin） | `Q4D04_PASSWORD="$(cat /tmp/q4d04_pw)" backend/.venv/bin/python tools/q4d04_setup.py` | exit 0；`ok q4d04_admin id=1003 menu=125 hidden=22 roles=7 alembic=0235` | `tools/q4d04_setup.py`；`evidence/00-env-snapshot.json` | 口令仅临时文件、已删、不进产物 |
| T5c 隔离栈 | 同上 | 8064 / 5214 | `bash tools/q4d04_run_stack.sh backend|frontend`；`GET /api/v1/health`；`GET :5214/` | health 200；frontend 200 | `logs/{backend-8064-excerpt.log,frontend-5214.log}` | PASS，用毕已停 |
| T5d 环境/导航快照 | 同上 | 合成 admin | `Q4D04_PASSWORD_FILE=/tmp/q4d04_pw ... tools/q4d04_snapshot.py` | exit 0；`health=200 login=200 nav=200 centers=7 leaves=53`（50 唯一叶码 + 3 投影；+home utility 1 = 51 可见入口） | `evidence/00-env-snapshot.json` | PASS |
| T5e 缺证 66 行补拍 | 同上 | 合成 admin；真实数据（5433 克隆） | `node tools/q4d04_capture.mjs`（Playwright 真实浏览器，禁 mock）预期 71 图 + 71 读数 | exit 0；`captured 71 shots, 71 measurements`；无 pageerror；console 7 条（3× antd Modal 弃用警告、2× 404 资源加载、2× `/knowledge-drafts` StrictMode 首轮中止 C04 C3） | `evidence/q4d04-capture.json`；`evidence/04-shot-manifest.csv`；`docs/nav/ui/shots/q4-d04/`（71 张）；`logs/capture.log` | 27 行补为通过；38 行待验；1 行失败（V07 390） |
| T6 全站交互核对 | 同上 | 三轮 + D04 证据 | 引用三轮菜单/收藏/返回/角色/抽屉/旧壳/共享组件证据 + D04 快照 | exit 0（见 §2 核对表） | `UI-V14-FULLSITE.md` §5 | PASS（拒绝证据引用三轮截图） |
| T7 适用范围/可纳入清单/回退/遗留 | 同上 | — | 生成 `UI-V14-FULLSITE.md` §6/§7 | exit 0 | `docs/nav/evidence/UI-V14-FULLSITE.md` | PASS；交 D08/D09 |
| T8 迁移覆盖确认 | 同上 | — | 脚本比对 76 场景路径 + `App.tsx` 全部路由 vs `navSampleScope` 启用批次 v31–v36 | exit 0；未覆盖 0（除 `/login`、`*`）；**未删除任何分支/代码** | `UI-V14-FULLSITE.md` §8 | 路由/批次 100% 覆盖；模板对齐缺口语义分开记（D04-C4） |
| T9 纪律与提交 | 同上 | — | `git diff --check`；本地提交（不 push/不合并） | exit 0（提交见 summary §3） | 本目录；`docs/nav/evidence/UI-V14-FULLSITE.md` | PASS |

## 2. 核对结果摘要

| 核对项 | 结果 | 证据 |
|---|---|---|
| 185/185 行有图或明确缺口 | ✅ 图证路径全部存在（缺失 0） | `10_UI逐视口取证.filled.csv` + `os.path.exists` 校验 |
| 真实菜单 | 7 中心 / 50 唯一叶码 + 3 投影 + home 1；20 隐藏 item 码不在 admin 导航 | `00-env-snapshot.json`；C04 `run-q4-c04.json` |
| 首页与收藏跳转 | `/home` 默认落地；`GET /home/favorites → 200 ["item.home","item.chat","item.documents"]`；`*` → `/home` | C06 `07-audit-favorites-redirect.json`；V02/V69 |
| 浏览器返回 | V73 后退保留 `q=`；V04 场景返回；V31 详情返回；V36/V74 `perspective` 保留 | C04 `flows`/证据；D04 1920 补图 |
| 角色切换/拒绝访问 | C04/C05/C06 fail-closed 403/空态；拒绝证据截图存在（见 `UI-V14-FULLSITE.md` §5） | 三轮 `shots/q4-c0*/role_*`、`*_denied*`、`*_noauth*` |
| 移动抽屉 | 390 默认+菜单展开覆盖 V04/V01/V51/V62/V66/V07/V34/V69/V70 | 三轮 + D04 4 张 `_menu` 截图 |
| 旧壳回退 | `ENABLE_NAV_CENTERS` 默认 false（404 NAV_CENTERS_DISABLED + 旧壳）；按批次移除 id 回退 72/22 | D02 summary §3；C04 `05-scope-isolation.json` |
| 跨中心共享组件 | PageHeader / CardSurface / HelpDrawer / CenterSecondaryNav / navSampleScope 批次（v31–v36） | C04/C05/C06 + UI-01/02/03 + `navSampleScope.test.tsx` |
| 新增路由/动态路由/投影/退役 | 静态 2 / 动态新增 0（既有 6 单列）/ 投影 3 / 退役 3 墓碑 | `UI-V14-FULLSITE.md` §4；`06_...filled.csv` |
| 迁移覆盖 | 76/76 场景路径 + App 业务路由命中 v31–v36 | `UI-V14-FULLSITE.md` §8 |

## 3. 补拍读数摘要（`q4d04-capture.json`）

- 71 张 / 71 读数；无 `pageerror`；console 7 条均归因（见 §1 T5e）。
- 横向溢出实测（`scrollWidth/clientWidth`）：
  - V07 390：**823 / 390**（失败，§3.2 报告）
  - V11 1440：1185 / 1116；V32 1440：1564 / 1116、1920：1804 / 1596；V40 1440：1326 / 1116；V43 1440：1331 / 1116；V44 1440：1502 / 1116；V46 1440：1432 / 1116（均既有页面，登记 D04-C3）
  - 其余采集视口 `horizontalOverflow=false`（含 V34/V69/V70 全视口、V09/V30/V33/V35/V37–V39/V41/V42/V45/V12–V16 等）。
- `h1Count=0`（无 PageHeader）出现在 V09、V11–V16、V30、V33、V35、V37–V46 等（既有遗留，C04 C2 已登记；D04-C4）。
- V07/V34/V69/V70 的 1280/1024/390 均无横滚（除 V07 390）。
- V73 1920 直开 `/business-objects/AR`；V74 1920 复现既有 StrictMode toast（接口 200 空列表，C04 C3）；V08/V10 1920 仍 `outOfScope`；V25/V26/V27 1920 隐藏直达渲染。

## 4. 未执行 / 边界（如实记录）

| 项 | 说明 |
|---|---|
| 单元/集成/Playwright 测试套件 | **未重跑**：本包零产品代码改动；各轮回归结果引用 C04/C05/C06 `verification.md`（如 C06 `tsc -b` 0 + 32 文件 289 用例、C04/C05 各自定向集） |
| 暗色/英文/键盘/长内容/失败重试全站遍历 | 未新增全站遍历；引用三轮抽样截图与读数（D04-C8） |
| 角色拒绝新拍 | 未新增；引用三轮拒绝证据截图（D04-C8） |
| 生产迁移/发布/真实业务数据 | 不在本批授权，未执行 |

## 5. 命令与退出码（原始记录摘要）

```
git log --oneline -20                              rc 0
pg_dump -p 5433 --data-only (6 exclusions)         rc 0  size 156765789
psql 5434 truncate + restore (replica role)        rc 0  menu 125 / hidden 22 / users 23 / roles 7
psql 5434 insert alembic_version 0235              rc 0
Q4D04_PASSWORD=... python tools/q4d04_setup.py     rc 0  ok q4d04_admin id=1003 ...
curl :8064/api/v1/health                            rc 0  HTTP 200
curl :5214/                                         rc 0  HTTP 200
python tools/q4d04_snapshot.py                      rc 0  health=200 login=200 nav=200 centers=7 leaves=53
node tools/q4d04_capture.mjs                        rc 0  captured 71 shots, 71 measurements
python tools/q4d04_fill_csv.py --src ... --out ...  rc 0  filled 185 rows
CSV validation (paths exist / counters)             rc 0  缺失 0；通过146/待验38/失败1
06 fill script (projections/retired)                rc 0  filled 6
secret scan (artifacts)                             rc 0  0 命中（临时口令/密码串未入产物）
stop stack 8064/5214 + rm /tmp/q4d04*               rc 0  端口已释放、临时文件已删
git diff --check                                    rc 0
```
