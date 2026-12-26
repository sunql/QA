# OPS-02 结论（summary · V1.5.2）

- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批 · P1）
- **分支/worktree**：`feat/v152-d4`（`.worktrees/v152-d4`）；基线 `31f910ee`（`origin/main`）
- **提交（本地，未 push）**：
  - `b383aea2` `docs(ops02): 先交监控状态契约（probe-state.csv / alert-receipts.md / thresholds.md + 实际请求样例）`
  - `198788be` `feat(ops02): 停用名单统一由运行器裁决 + 快照过期详情明示，补监控可信度与恢复回归`
  - 本归档提交（`docs(ops02): …`）
- **契约版本**：`ops-health-state/v1`；运行号 `V152-D4-20261227-01`
- **状态**：**可合并**（代码仅两处最小修复 + 既有文件补测，无迁移/无新开关/无前端改动）；
  **可独立联调**（契约三件套 + 样例已产出）；**可验收（隔离）**；**不可签生产可启用**
  （缺外发回执、阈值签署、真实浏览器、独立回退演练与下游回执）

---

## 1. 一句话

在既有 13 探针 / 五态 / 告警去重与恢复监控（PR #299）之上，**先交状态契约三件套与
实际请求/拒绝样例**，核实当前主线（迁移单头 `0232`、`#303` 已动态迁移头断言不重复改），
通过 TDD 发现并**最小修复两处确认差异**（停用名单只对 4/13 探针生效；快照过期仍沿用旧
detail），补齐 C01–C09 缺失正反例，并给出隔离回退验证；不重写已有功能、不新增迁移/开关。

## 2. 复用 / 实际修改 / 补测 / 仍阻塞

**复用（零改动）**
- 13 探针（`catalog.py` / `probes*.py`）、五态 `vocabulary.py`、故障周期 `episodes.py`、
  外发闸门 `notifications.py`、脱敏 `sanitize.py`、三端点 `/api/v1/ops-health/*`、
  旧三态 `/api/v1/system/status`、运行看板、`ServiceHealthBoard` / `ServiceStatusPage`；
- 旧归档 `Harness/changes/2026-12-23-v15-ops02/`（六件套 + 探针清单/阈值来源/演练/运维手册）；
- `#303` 的 `_codeHeadRevision()` 动态迁移头（`test_v15_ops_02_health_api.py` 已动态，
  本包不重复调整）。

**实际修改（两处生产行为，最小 diff）**
1. `backend/app/services/ops_health/probes.py`：`OPS_HEALTH_DISABLED_PROBES` 改由运行器
   `_runOne` 在调用实现前统一裁决 ⇒ 13 探针一致返回 `disabled`
   （修复前仅 `neo4j`/`external_datasource`/`llm`/`embedding` 4 项生效，
   旧回退手册示例 `OPS_HEALTH_DISABLED_PROBES="milvus,neo4j"` 实际拦不住 milvus）。
2. `backend/app/services/ops_health/service.py`：快照过期分支的 `detail` 改为
   「采样已过期（无法判定，不显示正常）」，不再沿用上一次采样文本；
   新鲜 `not_configured` 仍原样显示（**过期与未配置分开**）。

**补测（既有文件，未新增测试文件）**
- unit +4 / integration +6（另强化 1 节点）；最终树定向组合 **55 passed**，退出码 0（跳过 0）；
- 相邻回归 **59 passed**（旧健康端点/看板/路由鉴权守卫/两态表），退出码 0；
- 前端复用复跑 3 文件 **13 passed**、`npm run build` 退出码 0；
- 隔离故障演练当前 HEAD 复跑 **7/7 `allPassed=true`**，退出码 0。

**仍阻塞 / 待验（不代签）**
| 阻塞 | 现状 | 责任人 | 复跑条件 |
|---|---|---|---|
| 外发渠道与真实告警回执 | `EXTERNAL_CHANNEL_NAMES=()`，外发恒 0；无真实外部回执 | 运维 + 安全 | 签署 + 凭据后实现通道并登记名字；复跑 C05 并补回执 |
| 阈值签署 | 全 `建议值（待确认）`；`thresholds.md` 附签署单 | B5 + 平台运维 + 发布负责人 | 签署后回填 `catalog.py` 并同步更新守卫 |
| 真实浏览器 E2E | 环境无浏览器；仅组件级测试 | 前端负责人 | 有浏览器环境跑 `npm run test:e2e -- e2e/v15_ops_02.spec.ts` |
| 生产/独立窗口回退演练（C08） | 仅隔离 API 级与 `rollback.md` | 发布负责人 | 独立窗口按 `rollback.md` 执行并记录前后版本/权限/业务/审计 |
| 生产故障演练 | 仅隔离（回环假端口 + 隔离库） | 发布负责人 | 授权演练窗口 |
| 下游回执（B4/B5/D1） | 交付物已产出，**回执未回** | B4 / B5 / D1 | 接收方反馈成功/拒绝回执后回填 `alert-receipts.md` §5 |

## 3. C01–C09 结论一览

| 编号 | 结论 | 关键证据（详见 `verification.md` §7） |
|---|---|---|
| C01 | 通过 | 复用五态/可选组件用例 + 真实 Neo4j 探针三态单测 + 停用名单集成 |
| C02 | 通过 | 复用阻断单项 + 无连接串断言 + 演练两场景（当前 HEAD） |
| C03 | 通过 | 复用积压/过期租约/活跃执行 + 作业行前后逐字相等 + 演练 |
| C04 | 通过 | 复用备份三例/迁移正例 + **新增版本偏差负例** |
| C05 | 通过（内部）/ 外发待验 | 复用 3 异常+2 正常去重恢复 + **并发重复上报**；外发 0 结构性 |
| C06 | 通过（后端+组件级）/ 浏览器待验 | 复用无采样/过期单测 + **新增过期快照与未配置区分集成** + 前端 13 passed |
| C07 | 通过 | 复用 403/路由鉴权守卫 + snapshot 403 强化 |
| C08 | 隔离补测通过 / 独立窗口待验 | **新增停新轮询保留旧端点/队列/审计 + 恢复后正反例** 集成 |
| C09 | 通过 | 复用 unknown/not_configured/disabled 不关周期 + **过期快照/恢复仅关对应周期/并发重复上报** |

> 本轮增量退出条件：「过期不误报健康」（C06/C09 快照过期⇒unknown+isStale+明示过期）、
> 「恢复不关闭其他实例」（恢复只关闭对应探针周期，其余仍 open）、
> 「缺告警回执不签生产可用」（外发恒 0、回执表全待验，summary 明确不可签可启用）。

## 4. 交付物清单（本归档）

| 文件 | 用途 |
|---|---|
| `baseline.md` | T01 差异表 + 基线/环境/迁移头/角色/开关 + Δ 核实 |
| `design.md` | 契约 `ops-health-state/v1`（字段/五态/告警协议/交接字段）+ 两处最小修复设计 |
| `tasks.md` | T01→Δ→T02–T08 与 C01–C09 对照 + 新增节点汇总 + 未决 |
| `verification.md` | 命令/环境/角色/开关/预期/实际/退出码 + 实际请求样例 + C01–C09 逐条 |
| `rollback.md` | L0–L3 回退 + 隔离验证 + 立即停止条件 |
| `summary.md` | 本文件（结论、阻塞、下游接收人、复跑条件） |
| `deliverables/probe-state.csv` | 13 探针状态契约（心跳时间/采样窗口/状态域/实例字段/停用开关，机器可读） |
| `deliverables/alert-receipts.md` | 告警/恢复回执契约、拒绝样例、外部回执待验、下游回执表 |
| `deliverables/thresholds.md` | 阈值建议值 + B5/运维签署单（全未签） |
| `deliverables/probe-state-samples.json` | 实际请求/响应样例（403 拒绝、过期/未配置、live 去重、外发 0、探针清单） |
| `deliverables/fault-drill-v152.json` | 隔离故障演练当前 HEAD 证据（7/7 passed） |

## 5. 下游接收人与事项

- **B4**：`probe-state.csv` + `probe-state-samples.json`（状态域/心跳时间/采样窗口/实例字段；
  回填其运行号 ↔ `V152-D4-20261227-01` 映射与接收回执）。
- **B5**：`thresholds.md`（签署单）+ 新增测试节点清单（unit +4 / integration +6；**无新增文件**，
  CI 分片文件面不变；`baseline.csv` 未改）。
- **D1**：`alert-receipts.md` + `rollback.md` + `verification.md`（G1 证据引用；回执未回）。

## 6. 未触碰（纪律自证）

- 未修改 A/B/C 线契约；未触碰生产（只连 5434 隔离库 `qa_metadata_test_v152_d4` / Neo4j 7688 /
  Milvus 逻辑库 `qa_v152_d4`，**未碰 5433 `qa_metadata`**，未停任何共享容器）；
- 未新增/修改 alembic 迁移（实际单头 `0232`）；未新增功能开关；未改前端与 `api/*.ts`；
- 未修改 `baseline.csv`；未合并/未 push/未开 PR；未代签 G1–G5 / 阈值 / 生产可用。
