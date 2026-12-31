# UI-V14-FULLSITE · 七中心全站回归与推广结论（Q4-D04）

> 状态：**DONE_WITH_CONCERNS** ｜ 责任：**Q4-D04**（U4，归档与裁决）｜ 日期：**2027-01-01**
> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/D线/D04_七中心全站回归与推广结论.md`
> 上游：C04（U1 / v34）、C05（U2 / v35）、C06（U3 / v36）、C01、C02、C03、D02（签认与路由基线）
> 下游：**D08**（联合验收/冻结/上线建议）、D09（NAV 裁决）
> 候选：基点 **`ffe8978f`**（= main，已含 C04 `f263f3dd` / C05 `ca2fcfe2` / C06 `ffe8978f` 三轮合并）；本包只改文档，不改产品
> 纪律：真实证据（三轮截图/读数 + D04 隔离栈补拍）；不改产品、不改 i18n、不写共享 5433（只读 `pg_dump` + SELECT）、不删分支/代码、不代签、不发布、不合并、不 push、不开 PR
> 姊妹文档：既有三轮分表保留在 `docs/nav/evidence/UI-V14.md`（§1–§11，**本文件不覆盖它**）；本文件为全站汇总与推广结论

---

## 1. 一句话结论

在候选 `ffe8978f` 上合并三轮分表与更早批次证据，逐行登记 **76 个场景 / 185 个「场景×视口」组合**：
**通过 146 ｜ 失败 1 ｜ 待验 38 ｜ 批准例外 2 项（不计行）**；185/185 行均有真实截图（三轮证据 + D04 隔离栈补拍 71 张）。
基准路由核对：相对基线 `b63c7a93` **新增静态根路由 2 条**（`/applications` V69、`/procurement` V70），**新增动态路由 0**；
3 条投影与 3 条下线墓碑已核实（`06_投影与停用项复核.csv` 结论已回填）。
**迁移范围（样式批次 v31–v36）已覆盖 76/76 场景路径与 `App.tsx` 全部业务路由**，但**页面模板对齐与逐视口证据仍有缺口**
（38 待验 + 1 失败 + 若干既有布局差异）⇒ 本包结论为「**可纳入版本清单 + 缺口单列**」，并**建议保留隔离范围与兼容开关**，本轮不物理删除临时样板专用分支/代码。

---

## 2. 合并矩阵与统计（03 / 10 表口径）

### 2.1 三轮批次合并（C04 / C05 / C06 + 更早批次）

| 轮次/批次 | 范围（场景） | 证据 | 本轮结论 |
|---|---|---|---|
| **v31**（G1 样板 + C02/C03/C04 复用） | V31 业务对象管理、V34 对象工作台、V69 应用目录、V02 首页 | `UI-V15.md`（68 判定行 67 PASS + 1 不修）、`UI-V15-G1-签认单.md`、`q4-c03`、`q4-c04` | 通过（**样板签认不替代整站验收**，见 §6） |
| **U1 · C04（v34）** `f263f3dd` | V03–V07、V08–V10（隐藏/存量）、V31/V32/V34/V36/V47、V69/V70/V73/V74/V76 | `UI-V14.md` §1–§9；`Harness/changes/2027-01-01-q4-c04-data-center-apps/`；`shots/q4-c04/`（52 张） | 核心 4 项 PASS；同批上下文与回归 PASS；concerns C1–C7 登记待下游 |
| **U2 · C05（v35）** `ca2fcfe2` | V01、V02、V17–V29、V71、V75 | `UI-V14.md` §10；`Harness/changes/2027-01-01-q4-c05-chat-knowledge/`；`shots/q4-c05/`（58 张） | 13 页面 + 2 上下文 PASS；隐藏项按存量口径 PASS；concerns C1–C6 |
| **U3 · C06（v36）** `ffe8978f` | V48–V68、V72（22 检查点） | `UI-V14.md` §11；`Harness/changes/2027-01-01-q4-c06-config-ops-security/`；`shots/q4-c06/`（改后 90 + 改前 82） | 22 检查点 PASS（含 V62 500 最小修复）；concerns C1–C8 |
| **D04 全站补证**（本包，隔离栈 8064/5214 → 5434 `qa_metadata_test_q4d04`，0235） | 66 个缺证「场景×视口」：A 组 20 场景 × 1440/1920；B 组 14 场景缺视口（V07/V34/V69/V70 补 1920/1280/1024/390；V08/V10/V25/V26/V27/V32/V36/V47/V73/V74 补 1920） | `Harness/changes/2027-01-01-q4-d04-full-site-regression/evidence/q4d04-capture.json`（71 读数）；`shots/q4-d04/`（71 张） | 38 行判待验、1 行判失败（V07 390）、27 行通过；见 §3 |

### 2.2 逐行统计（10 表 185 行，已回填）

来源：`Harness/changes/2027-01-01-q4-d04-full-site-regression/evidence/10_UI逐视口取证.filled.csv`（本地副本；已同步回填 `docs/1230/.../10_UI逐视口取证.csv`）。

| 结果 | 行数 | 说明 |
|---|---:|---|
| **通过** | **146** | 73 个「场景×视口」来自三轮证据 + D04 补拍中通过 27 行（146 = 119 三轮 + 27 D04） |
| **失败** | **1** | V07 `/procurement/chase` 390×844：workspace `scrollWidth 823 / clientWidth 390` 横向溢出（既有表格布局，详见 §7） |
| **待验** | **38** | 19 场景 × 2 视口（1440/1920）：V11–V16、V30、V33、V35、V37–V46 |
| **批准例外** | **2 项（不计行）** | ① D5：C01-g 分组首排 274px 暂时保持（用户 2026-12-30 决定不收紧，适用 V31 分组视图）；② DEV-17：英文态叶标签/数据域名保留中文（用户决定不修，适用含 `en` 取证的页面） |

> 行级和：146 + 1 + 38 = **185**（76×2 + 11×3 附加视口：1280/1024/390 共 33 = 185）。

### 2.3 按中心 / 视口分布

| 中心 | 行数 | 通过 | 失败 | 待验 |
|---|---:|---:|---:|---:|
| 智能问答 | 12 | 12 | 0 | 0 |
| 企业知识 | 31 | 31 | 0 | 0 |
| 应用 | 43 | 30 | 1 | 12 |
| 数据 | 46 | 20 | 0 | 26 |
| 配置运维 | 31 | 31 | 0 | 0 |
| 安全 | 5 | 5 | 0 | 0 |
| 系统管理 | 17 | 17 | 0 | 0 |

| 视口 | 行数 | 通过 | 失败 | 待验 |
|---|---:|---:|---:|---:|
| 1440×900 | 76 | 57 | 0 | 19 |
| 1920×1080 | 76 | 57 | 0 | 19 |
| 1280×800 | 11 | 11 | 0 | 0 |
| 1024×768 | 11 | 11 | 0 | 0 |
| 390×844 | 11 | 10 | 1 | 0 |

### 2.4 场景级结果（76 场景）

- **全通过 56 场景**：V01–V06、V08–V10、V17–V29、V31、V32、V34、V36、V47–V76。
- **待验 19 场景**（各 2 视口）：V11–V16（应用中心 6）、V30 / V33 / V35 / V37–V46（数据中心 13）。
- **部分失败 1 场景**：V07（1440/1920/1280/1024 通过；390 失败）。
- 逐行明细（结果 / 图证 / 差异与复测）：`evidence/10_UI逐视口取证.filled.csv`。

---

## 3. 缺口与补验条件（不代签）

### 3.1 待验 38 行（19 场景）

| 场景 | 路径 | 存量可见性 | 原因（为何待验） | 已补证据 | 补验条件 | 责任角色 |
|---|---|---|---|---|---|---|
| V11–V14 | `/agents`、`/agents/run`、`/agent-orchestrations`、`/agent-tasks` | 可见 | 三轮未对该组页面做模板迁移与交互实测（检查重点：应用入口唯一 / 局部导航不重复 / 返回保留状态） | D04 1440+1920 实拍（`shots/q4-d04/V1*`） | 补交互实测（入口唯一/局部导航/返回保留）+ 模板对齐 | 后续应用中心 UI 包 + D09 |
| V15、V16 | `/research`、`/research/compare` | **存量隐藏**（`visible=false`） | 同上；并核存量隐藏口径（导航不可见 + 直达渲染） | D04 1440+1920 直达实拍 | 同上（按存量口径） | 同上 |
| V30、V35 | `/data-domains`、`/local-import` | 可见 | 三轮未覆盖（检查重点：业务与技术字段分离、详情返回保留筛选） | D04 1440+1920 实拍 | 补交互实测（双视角/详情返回） | 后续数据中心 UI 包 + D09 |
| V33、V44、V45、V46 | `/kpi-governance`、`/data-quality/*` | **存量隐藏**（`visible=false`） | 同上；并核存量隐藏口径 | D04 1440+1920 直达实拍 | 同上 | 同上 |
| V37–V43 | `/ontology-properties`、`/discovery-review`、`/semantic-release`、`/features`、`/entity-mapping`、`/admin/feature-rules`、`/data-quality` | 可见（V40/V43/V37/V42 等） | 三轮未覆盖 | D04 1440+1920 实拍 | 补交互实测；并修既有横滚（见 §7） | 同上 |

> 口径说明：D04 已为 38 行各补 1440/1920 真实栈截图与读数（无虚构、无 mock）；但 10 表检查重点含交互语义（返回保留/字段分离），本包性质为归档裁决、不改产品，且未做逐页交互脚本 ⇒ 一律记「待验」，不按「有图=通过」代签。

### 3.2 失败 1 行：V07 390×844

- 实测：`scrollWidth 823 / clientWidth 390`（`q4d04-capture.json` → `V07_procurement_chase_390x844`），表格未设局部 `scroll.x`，右侧列被裁切需横向滚动；截图 `docs/nav/ui/shots/q4-d04/V07_procurement_chase_390x844.png`。
- 归因：C04 只对 V07 拍了 1440（5 档要求遗漏），D04 补齐 390 后暴露；`ProcurementChasePage.tsx` 表格自本轮前即未设局部滚动（三轮未改该表格）⇒ **既有页面布局**，非 v34 模板改动引入。
- 处置：**只登记不改产品**（本包性质）；不进「可纳入版本的无条件通过」清单，D08 可将其列作上线前修复项或 390 限制使用；若按批撤回，按 §7 的 v34 回退步骤（**不推荐**，因为路由功能本身正常）。

---

## 4. 路由基线、投影与下线核实

### 4.1 新增路由（相对基线 `b63c7a93`）

| 类型 | 路由 | 对应场景 | 证据 |
|---|---|---|---|
| 新增静态根路由 | `/applications` | V69 `state.directory`（应用目录） | `App.tsx` diff（`git diff b63c7a93 -- frontend/src/App.tsx`）；D02 `verification.md:69`；03/10 表已占位 |
| 新增静态根路由 | `/procurement` | V70 `state.workspace`（采购工作区入口，重定向到子页） | 同上；`V70_procurement_redirect_admin_1440x900.png`、`V70_procurement_1920x1080.png` |
| **新增动态路由** | **0 条** | — | 动态路由 6 条均为基线既有（见 §4.2） |

### 4.2 动态路由清单（单列，基线既有 6 条，无新增）

| 动态路由 | 是否在 76 场景内 | 覆盖情况 | 备注 |
|---|---|---|---|
| `/business-objects/:code` | **是（V73 上下文）** | C04 1440（`Q4C04LONG` 搜索→详情→后退保留 `q=`，`V73_object_detail_*`）+ D04 1920（`/business-objects/AR`） | 复核通过 |
| `/research/:id` | 否 | 无独立场景行 | 既有，不作为新导航入口（父级 `/research` 归 V15，待验） |
| `/research/:id/report` | 否 | 无独立场景行 | 同上 |
| `/data-quality/reports/:id` | 否 | 无独立场景行 | 既有子路由（V46 仅列表/重定向） |
| `/data-quality/reports/share/:token` | 否 | 无独立场景行 | 既有公开分享路由（后端鉴权另行） |
| `/documents/workbook-review/:catalogId` | 否 | 无独立场景行 | 既有（V17 文档管理范围邻接，不新增编号） |

> 口径：按 05「新装库/存量/投影/开关/权限会改变可见数。按实际路由补动态页，不开放隐藏菜单，不恢复下线菜单」——动态路由仅 `/business-objects/:code` 有矩阵场景 V73；其余 5 条属既有子路由，不新增 10 表行。

### 4.3 投影 3 条与下线 3 条（`06_投影与停用项复核.csv` 已回填结论）

| 类型 | 码 / 标识 | 路径 / 目标 | 核实结论 | 证据 |
|---|---|---|---|---|
| 投影 | `item.ontologyProperties#business-property` | `/ontology?tab=property` | 已核：menu-map 登记投影（canonical=false）；导航快照按 presentation 返回；复用 `item.ontologyProperties` / `item.ontology` 授权，不另增授权、不复制物理节点 | C01 `01-nav-snapshot.json`（presentation 节点）；D04 `00-env-snapshot.json`（admin 叶码含 `item.ontologyProperties`，unique 50） |
| 投影 | `item.ontology#business-semantics` | `/ontology?tab=class` | 已核：复用 `item.ontology` 授权；未复制物理节点 | 同上 |
| 投影 | `item.ontology#business-relation` | `/ontology?tab=semanticRelation` | 已核：复用 `item.ontology` 授权；复用 `SemanticRelationTab`，业务关系与技术 Join 区分；未复制物理节点 | 同上 |
| 下线 | `item.supplier360` → `/supplier-360` | — | 已核：`visible=false` 墓碑行未 DELETE（保授权）；不在 admin 导航（隐藏 20 码）；`App.tsx` 无路由（未回流） | C04 `run-q4-c04.json`（hiddenItemCodes）；`App.tsx` 检索 |
| 下线 | `item.supplierRisk` → `/supplier-risk` | — | 同上 | 同上 |
| 下线 | `item.reports` → `/reports` | — | 同上（`App.tsx` 仅有 `data-quality/reports*` 子路由，无顶层 `/reports`） | 同上 |

> 存量口径差（DRIFT-Q4D02-02）：03/10 表「静态隐藏」沿用基线 **7** 码（V08/V09/V10/V25/V26/V27/V68）；
> 5433/5434 存量有效隐藏 **17** 个 item 码（另加 2 个 section = `visible=false` 22 行）。
> 增量隐藏含 V15/V16/V33/V44/V45/V46（本轮 D04 已在 CSV「差异与复测」写明），以及 V18/V22/V24/V28/V61；
> `item.procurementBindings`（V09）反向可见（存量 `visible=true`）。按 05「按实际路由」与三轮先例：**按存量口径核验，未放开/未恢复隐藏菜单**。

---

## 5. 全站交互与共享组件核对

| 核对项 | 结论 | 证据 |
|---|---|---|
| **真实菜单** | admin 导航 200：7 中心 / 页节点 53 = **50 唯一叶码 + 3 投影**（`01-nav-snapshot` 口径一致）；加 `utilities.item.home` 1 = **51 可见入口**；**20 个隐藏 item 码**不出现在 admin 导航（含 3 个退役墓碑） | D04 `evidence/00-env-snapshot.json`；C04/C05/C06 `01-nav-snapshot.json`；C04 `run-q4-c04.json` |
| **首页与收藏跳转** | `/home` 为默认落地（V02 通过）；旧收藏 `GET /home/favorites → 200 ["item.home","item.chat","item.documents"]`；未知路由 `*` → `/home`；应用目录 → 工作区返回 `< 返回应用目录` → `/applications` | C06 `07-audit-favorites-redirect.json`；C03 首页/目录证据；C04 §3.2/§3.4 |
| **浏览器返回** | V73 搜索→详情→后退 URL 保留 `q=Q4C04LONG`；V04 场景视图返回卡片墙；V31 详情返回；V36/V74 `perspective` 保留 | C04 `flows`（`V73_back` 等）；`UI-V14.md` §3.1–3.2 |
| **角色切换 / 拒绝访问** | fail-closed：C04 `po_run/po_design/noauth` → 403 设计面（无入口/无弹窗）；C05 `know` 越权 403 / `noauth` 空态；C06 `ops/noauth` 管理 API 403、导航 0 叶；`q4c04_po_chase` 列表 403 既有闸门 | 拒绝证据：`shots/q4-c04/V03_run_designer_denied_1440x900.png`、`V04_noauth_1440x900.png`；`shots/q4-c05/role_know_wiki_links_403_1440x900.png`、`role_noauth_chat_1440x900.png`；`shots/q4-c06/role_ops_{audit,users,ops_dashboard}_403_1440x900.png`、`role_noauth_{datasource,audit,menus,users}_*.png`、`before_role_*` |
| **移动抽屉** | 390 菜单可展开（chips + 二级）；默认态无 rail/二级栏；四种核心路由默认+菜单均实拍 | `shots/q4-c04/V04_procurement_copilot_390x844[_menu].png`、`V03_ai_applications_390x844.png`；`shots/q4-c05/V01_chat_390x844_menu.png`；`shots/q4-c06/V51_datasource_390x844_menu.png`、`V62_..._menu.png`、`V66_..._menu.png`；`shots/q4-d04/V07/V34/V69/V70_*_390x844[_menu].png` |
| **旧壳回退** | `ENABLE_NAV_CENTERS` 默认 `false` → `GET /menu-config/navigation` 404 `NAV_CENTERS_DISABLED`，前端回退旧壳（`navigationContract.test.ts`）；样式批次按 id 移除即回 72/22/默认分隔线（未迁移路由零影响实测；现六批次启用，回退=移除对应 id） | D02 summary §3（引用原证据）；C04 `evidence/05-scope-isolation.json`；C02/C03/C04 rollback 段 |
| **跨中心共享组件** | 共享 `PageHeader`（唯一 h1 20px/600 `#161B22`）、`CardSurface`、`HelpDrawer`、`CenterSecondaryNav` / `navigationSlots`（R-02 去重：`placement=workspace` 叶不进二级侧栏）、`navSampleScope` 批次（v31–v36）跨中心复用；各轮均以既有测试 + 实拍复核，未报跨中心回归 | C04 R-02 + `navigationWorkspaceSlot.test.tsx`；C05/C06 页头对齐与测试；UI-01/UI-02/UI-03 证据；`navSampleScope.test.tsx`（v31–v36 登记/命中/不误命中） |

### 5.1 已登记但未阻断的三轮 concerns（合并索引）

| 来源 | 事项 | 定级 |
|---|---|---|
| C04 C1 | V32 `/kpi-catalog`（1440/1920 均横滚）、`/features`、`/data-quality` 既有横向溢出 | 既有布局（D04 续示：D04-C3） |
| C04 C2 | 数据中心多页（`/object-workbench`、`/data-domains`、`/semantic-release`、`/ontology-properties`、`/discovery-review`、`/admin/feature-rules` 等）仍双留白/无 PageHeader | 既有遗留（D04-C4） |
| C04 C3 | 开发模式 StrictMode 草稿页首轮中止 ⇒「网络异常 ×2」toast（接口 200 `[]`）；D04 1920 V74 复现 | 观察（D04-C6） |
| C04 C4 | 跨路由返回组件本地筛选状态不持久（URL 保留） | 既有行为，新需求 |
| C04 C5 | `po_design` 仅设计叶仍被服务端 403；`po_chase` 列表 403 | 既有权限缺口（B 线/D09） |
| C05 C1 | C05 相关 7 叶存量隐藏（V18/V22/V24/V28 等） | 存量口径（DRIFT-Q4D02-02） |
| C05 C2 | 隐藏页 V25/V26/V27 未模板对齐；`/admin/wiki-graph` 保留自身 24 | 本轮不做 |
| C05 C3/C4 | `/chat` 标题 `AIChatService` 与侧栏「SI智脑」文案差；antd 弃用告警 | 存量/既有 |
| C06 C1 | `item.opsDashboard` 存量隐藏（V61） | 存量口径 |
| C06 C2 | V62 审计 500 根因（`entity_id` 可空 + 必填 schema）→ 已最小修 | 已修（B 线复核） |
| C06 C3–C5 | dev SQL echo 日志、`ops` 菜单叶与 admin-only 空表、5 页分页白名单欠账 | 既有 |
| C06 C6–C8 | 本机 `.env` 修复、负面用例 console 归因、V57 空库等 | 环境/数据口径 |

---

## 6. 全站适用范围（独立声明，不用样板签认替代整站验收）

1. **样板签认 ≠ 整站验收**：G1（`UI-V15-G1-签认单.md`）只锁定 **V31 业务对象管理样板**的 68 行判定（67 PASS + 1 用户决定不修），逐视口推广账是 76 场景 / 185 组合，两本账口径不同（D02 §2.4 已明示）。
2. **本报告适用范围**：03/10 表 76 个场景（68 菜单码 + 8 上下文）与 185 个「场景×视口」组合、7 个中心、`App.tsx` 全部业务路由（动态路由单列见 §4.2），以及真实菜单/首页收藏/浏览器返回/角色拒绝/移动抽屉/旧壳回退/共享组件等全站行为；证据版本为候选 `ffe8978f` 与三轮各自候选 + D04 隔离栈（0235）。
3. **不在范围/未授权**：生产迁移与发布、真实业务数据验收（W4/W5）、真实联合验收（D05/D06/D08 范围）、生产账号与生产库 5433 写入、压测与性能（B07）、语义/规则/题库签认（A/B 线）。
4. **验收口径**：每个适用视口必须"有图或明确缺口"；无新增授权、无错壳、无伪状态；失败路由可单批撤回（§7）；待验不得转通过。

---

## 7. 可纳入版本的页面清单与回退

### 7.1 可纳入版本（通过 146 行覆盖的 56 个全通过场景 + V07 附条件）

| 中心 | 可纳入页面（场景） |
|---|---|
| 智能问答 | V01 智能问答、V02 首页、V71 答案与授权引用 |
| 企业知识 | V17 文档管理、V18 知识条目*、V19 知识问答、V20 知识分类管理、V21 知识链接管理、V22 知识图谱*、V23 文档关系复核、V24 检索评估*、V25 冲突检测（隐藏）、V26 结构化建议（隐藏）、V27 覆盖度看板（隐藏）、V28 知识导入*、V29 合同条款复核、V75 已授权文档预览（*存量隐藏口径） |
| 应用 | V03 应用设计中心、V04 采购 Copilot、V05 采购智能体目录、V06 待到货跟踪、V08 询价草稿（隐藏）、V09 采购源绑定（存量可见）、V10 采购知识检索（隐藏）、V69 应用目录、V70 采购工作区入口、V76 设计器打开态 |
| 数据 | V31 业务对象管理（含批准例外 D5 274px）、V32 指标目录（附既有横滚）、V34 对象工作台、V36 本体类/模型管理、V47 数据血缘、V73 对象详情与列表返回、V74 草稿页签 |
| 配置运维 | V48–V61（流程定义/实例/审批、数据源、字典、系统参数、模型、Embedding、工具、图库、向量库、服务状态、用量看板、运行看板*） |
| 安全 | V62 审计安全（含 500 修复） |
| 系统管理 | V63 组织管理、V64 用户管理、V65 角色管理、V66 菜单管理、V67 个人信息、V68 修改密码（隐藏）、V72 授权弹窗 |
| 应用（附条件） | **V07 催货管理**：1440/1920/1280/1024 通过；**390 布局失败**（§3.2）⇒ 建议纳入但把 390 横滚列为上线前修复项，或限定桌面使用；如 D08 判定须零失败，可单批撤回 v34（不推荐） |

> 待验 19 场景（§3.1）**不进入无条件可纳入清单**；补验通过后可增补。既有布局差异（§7.3）随版本登记为已知问题，不代签为通过页的阻塞项。

### 7.2 失败路由可单批撤回（按批次回退范围）

| 批 | 最小回退（保留兼容开关/其他批次） | 代码回退 | 回退后必重验 |
|---|---|---|---|
| v34（U1 数据中心与应用中心） | `frontend/src/theme/navSampleScope.ts`：从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v34-data-center-app-center"` | `git revert 4374ff62` + `git revert 2193b1f5` | 跨页入口（应用目录/采购工作区/业务对象）、旧壳（72/22/默认分隔线） |
| v35（U2 智能问答与企业知识） | 移除 `"v35-chat-knowledge"` | `git revert 2841de64` | `/home`(v33) 仍命中；`/chat` 等回旧壳 |
| v36（U3 配置运维/安全/系统管理） | 移除 `"v36-config-ops-security"` | `git revert ac20e838`；`git revert 54cb7511`（V62 后端可独立回退） | 旧收藏 / 重定向 / 旧壳 |
| D04（本包） | 仅文档，无产品改动 | `git revert <本包提交>` | 仅文档，无运行时影响 |

> 共同要求：数据/菜单零写入（未跑迁移、未写菜单表）；隔离库 `qa_metadata_test_q4d04` 可丢弃；回退后 `cd frontend && npx tsc -b` 0 + 对应 vitest 定向集（见各轮 rollback.md）。
> 跨页入口与旧壳复核：移除批次 id 后对应路由回到 72/22/默认分隔线（C04 `05-scope-isolation.json` 同机制）；已迁前批不受影响。

### 7.3 遗留缺口与责任方（交 D08/D09）

| # | 缺口 | 规模/证据 | 责任方 | 复验条件 |
|---|---|---|---|---|
| G1 | 待验 19 场景（V11–V16、V30、V33、V35、V37–V46）交互检查点未验 | 38 行（§3.1） | 应用中心/数据中心 UI 包 + D09 | 补交互实测（入口唯一/局部导航/返回保留；字段分离/详情返回保留） |
| G2 | V07 390 横向溢出（失败 1 行） | `scrollWidth 823/390` | 采购页/后续 UI 包 | 390 无横滚（表格局部 scroll.x） |
| G3 | 既有横向溢出（1440 及 V32 1920） | V32 1564/1116 & 1804/1596；V40 1326/1116；V43 1331/1116；V44 1502/1116；V46 1432/1116；V11 1185/1116 | 后续 UI 包（C04 C1 同族） | 1440/1920 无横滚 |
| G4 | 模板对齐未全覆盖（无 PageHeader/双留白） | 待验 19 场景 + V09 等（h1Count=0）；C04 C2 已登记 48 页遗留 | 后续 UI 批量包 / D09 | PageHeader 唯一 h1 20px/600 + 去双留白 |
| G5 | 存量隐藏口径差（DRIFT-Q4D02-02） | 基线 7 vs 存量 17 item 码（含 V15/V16/V33/V44/V45/V46） | D09 裁定 | 口径统一或明确豁免 |
| G6 | 既有权限/观察项 | C04 C5（`po_design`/`po_chase` 403）、C04 C3（StrictMode toast）、C06 C5 分页白名单欠账 5 页 | B 线 / 控制器 / 后续 UI 包 | 各自复验条件见 UI-V14.md 各轮 |
| G7 | 批准例外 2 项 | D5 274px；DEV-17 英文保留中文 | 用户已决定（不重开） | 不整改，仅登记 |

---

## 8. 迁移覆盖结论与临时样板隔离清理建议

- **覆盖实测**：按 `frontend/src/theme/navSampleScope.ts` 当前启用清单 `v31–v36` 核对
  —— 10 表 76/76 场景路径命中启用批次（无未覆盖路径）；`App.tsx` 全部业务路由（除 `/login` 与 `*`）命中启用批次；
  `navSampleScope.test.tsx` 覆盖 v31–v36 登记/命中/不误命中；无新路由遗留到旧壳。
- **结论**：**路由/样式批次维度 = 全覆盖** ⇒ 具备"清理临时样板专用分支"的讨论前提；
  但**页面模板对齐与逐视口证据仍有缺口**（38 待验 + 1 失败 + 既有布局差异），且保留 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES`（按批次 id 回退）与 `ENABLE_NAV_CENTERS`（旧壳回退）两个兼容开关是回退能力的基础。
- **本包建议（不执行删除，遵守"本轮不要真的删分支/删代码"）**：
  1. 保留隔离范围与兼容开关，待 D08/D09 处置 G1–G5 后再评估物理清理临时样板专用分支；
  2. 若后续决定清理，必须保留 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` + `NAV_SAMPLE_SCOPE_BATCHES` 与 `ENABLE_NAV_CENTERS` 兼容开关，以及 `useNavSampleScope` 的作用域能力（暗色不生效等行为已有测试锁定）；
  3. 本轮未删除任何分支、worktree、代码或批次登记。

---

## 9. 环境、身份与证据索引

| 项 | 值 |
|---|---|
| 隔离栈（D04 补证） | 后端 `127.0.0.1:8064`（uvicorn）；前端 `127.0.0.1:5214`（vite dev）；已停止 |
| 专用库 | `localhost:5434/qa_metadata_test_q4d04`（alembic **0235** / 187 表 / menu 125 / visible=false 22 / roles 7 / users 24=23 克隆+1 合成 admin）；由 5433 存量 **只读** `pg_dump --data-only` 克隆恢复（5433 零写入） |
| 共享 5433 | 仅 `pg_dump` + SELECT 只读；零写入 |
| 合成身份 | `q4d04_admin`（admin，口令仅本机临时文件，已删除，不落盘/不进产物；证据中只写「合成 admin」） |
| 复测证据（D04） | `Harness/changes/2027-01-01-q4-d04-full-site-regression/evidence/q4d04-capture.json`（71 读数）、`00-env-snapshot.json`、`04-shot-manifest.csv`、`10_UI逐视口取证.filled.csv`、`06_投影与停用项复核.filled.csv`；截图 `docs/nav/ui/shots/q4-d04/`（71 张，新目录，未改写既有截图） |
| 工具 | `.../tools/{q4d04_setup.py,q4d04_run_stack.sh,q4d04_snapshot.py,q4d04_capture.mjs,q4d04_fill_csv.py}` |
| 日志（脱敏） | `.../logs/{backend-8064-excerpt.log,frontend-5214.log,capture.log}` |
| 三轮分表 | `docs/nav/evidence/UI-V14.md`（§1–§9 C04 / §10 C05 / §11 C06）；`docs/nav/ui/run-q4-c0{4,5,6}.json`；`docs/nav/ui/shots/q4-c0{4,5,6}/` |
| 更早批次 | `UI-V15.md` / `UI-V15-G1-签认单.md`、`UI-06.md`、`UI-01.md`、`UI-02.md`、`UI-03.md`、`NAV-04.md`、`NAV-05.md`、`NAV-09.md`、`Harness/changes/2026-12-31-q4-c0{1,2,3}-*/`、`2026-12-31-q4-d02-signoff-baseline/` |
| 六件套 | `Harness/changes/2027-01-01-q4-d04-full-site-regression/{baseline,design,tasks,verification,rollback,summary}.md` |

---

## 10. Concerns（如实登记，不代签）

| # | 事项 | 性质 | 责任 / 复验条件 |
|---|---|---|---|
| D04-C1 | **38 行待验**（19 场景 × 2 视口） | 三轮未覆盖这些页的模板/交互；D04 已补 1440/1920 渲染图 | 应用中心/数据中心 UI 包 + D09；补交互实测 |
| D04-C2 | **V07 390 横向溢出（失败 1 行）**：823/390 | 既有表格未设局部 `scroll.x`（三轮未改该页表格）；C04 只测 1440 遗漏 5 档 | 采购页/后续 UI 包；复验 390 无横滚 |
| D04-C3 | **既有横向溢出**：V32 1440 1564/1116 与 1920 1804/1596、V40 1326、V43 1331、V44 1502、V46 1432、V11 1185（均 1440） | 既有页面布局（C04 C1 同族） | 后续 UI 包；1440/1920 无横滚 |
| D04-C4 | **模板对齐未全覆盖**：待验 19 场景与 V09 等 h1Count=0 / 部分双留白；v34 前缀已覆盖样式变量但页面未迁 PageHeader | 既有遗留（C04 C2 已登记 48 页） | 后续 UI 批量清理 / D09 |
| D04-C5 | **存量隐藏口径差**：03/10 表静态隐藏 7 码 vs 5433 存量 17 item 码（增量含 V15/V16/V33/V44/V45/V46 等；V09 反向可见） | 存量数据口径（DRIFT-Q4D02-02，同 C04/C05/C06 先例） | D09 裁定；未放开/未恢复隐藏菜单 |
| D04-C6 | V74 开发模式 StrictMode 首轮中止 →「网络异常 ×2」toast（接口 200 空列表，1920 复现） | 既有观察（C04 C3） | C05/控制器评估；不影响数据 |
| D04-C7 | 上一轮 concerns 未闭合项（C04 C4/C5/C6/C7、C05 C2–C4、C06 C3–C5/C7） | 既有/后续 | 各自见 `UI-V14.md` 分表 |
| D04-C8 | D04 未重跑 pytest/vitest（不改产品，引用各轮结果）；补拍仅合成 admin（角色拒绝证据引用三轮）；未做暗色/英文/键盘全站遍历（引用三轮抽样）；V73 1920 用对象 `AR`（1440 为 `Q4C04LONG`） | 证据边界 | 如需更强证据按 §3.1 补验条件 |
| D04-C9 | 本包**未删**临时样板专用分支/代码；路由/批次覆盖 100% 但模板对齐与证据有缺口 ⇒ 建议保留隔离范围与兼容开关至 D08/D09 决议 | 裁决建议 | D08/D09 |
| D04-C10 | 环境纪律：5433 仅只读 `pg_dump`/SELECT；5434 q4d04 克隆写入仅本包专用；临时口令文件与克隆 dump 已删除；本 worktree gitignore 的 `backend/.env` 仅去 NEO4J_URI 内嵌凭据（同 C06 C6 先例，不入库） | 纪律确认 | — |
