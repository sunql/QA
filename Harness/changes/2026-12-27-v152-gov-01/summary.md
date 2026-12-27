# B4 · GOV-01（V1.5.2 第 3 批）· 结论 Summary

- **包**：B4 · GOV-01｜质量问题与反馈、运行状态联查（V1.5.2 第 3 批 · P1）
- **分支 / worktree**：`feat/v152-b4` / `.worktrees/baseline-13/.worktrees/v152-b4`
- **基线 HEAD**：`e3729816`（`origin/main`）
- **提交（本地，未 push / 未开 PR / 未合并）**：
  - `7aaf5be5` `feat(gov01): V1.5.2 B4 — 质量台账受权回链、问题详情与复检口径修正`
  - 本归档提交（`docs(gov01): V1.5.2 B4 — 归档、回链契约与交接件`）
- **状态**：**可合并（本地）· 可联调（回链契约与样例已交）· 可验收（隔离）· 不可签生产启用**
  （缺真实部署 / 浏览器走查、D3 反馈页消费、A5 回放、J07/J08 裁定、外部告警回执、独立恢复窗口）

## 1. 一句话

在 #303 既有七类质量联查之上，**核对并修正了 #327 反馈 trace 的同对象关联口径**，交付
`gov01-quality-link/v1` 共享回链契约、问题详情（获准原运行 / 版本 / 责任人 / 原因 / 复检结果）、
回链参数过滤与前端详情抽屉；修掉「已整改待复检后复检仍命中却停在待复检」与「认领责任人
camelCase 参数被静默忽略」两处实缺陷；补真实栈用例并分栏回填 C01–C09 与 L3 六步。

## 2. 已复用 / 实际修改 / 补测

**已复用（零改动，仅回归 / 引用）**
- 七类规则、扫描编排、去重键 `(object_key, rule_key, version_key)`、复检关闭证据 / 复发重开、四态 `categoryStates`、owner-based 可见性（#303）；
- 扫描开关 `ENABLE_GOV_QUALITY_SCAN`（默认关；停扫保留历史）；
- OPS-01 #327 反馈闭环 / trace / 导出 / 显式降级（实际合入 `a5ec2506`，**非候选 `fb8d0723`**）、OPS-02 #316 五态 / 快照过期；
- 前端通用分页 `useTablePagination`、既有 `api/governanceQuality.ts` 导出集合（未新增函数）。

**实际修改（最小 diff，详见 `design.md`）**
1. 新增 `services/gov_quality/linkage.py`（`gov01-quality-link/v1`）：`CONFIRMED`（显式证据执行号/案件号）vs `POSSIBLE`（仅同对象键）；`versionMatch` 区分同对象不同版本；禁止按标题/数字匹配；无新持久化 / 无迁移。
2. 新增 `services/gov_quality/context.py`：问题详情上下文 `sourceRun`（不猜、查不到为 `None`）、`lastRecheck`（`NOT_HIT/STILL_HIT/NOT_RUN/ERROR`）、`feedbackLinks`（**仅 admin**）。
3. `gov_quality.py` / schemas：`GET /issues` 支持 `objectKey/versionKey` 精确过滤（同一条 SQL 先过可见性）；`GET /issues/{id}` 填详情上下文；`acknowledge` 同时接受 `responsibleUser`（修后台忽略）并兼容 `responsible_user`。
4. `scanner.recheckIssue`：`RESOLVED` 复检仍命中 ⇒ 退回 `IN_PROGRESS`（仍错保持开放）。
5. `trace.py`：`linkedIssues[]` 追加 `relation / versionMatch / matchedBy`；`navigation.backLink` 追加回链参数（旧字段全部保留）。
6. 前端：`GovernanceQualityIssueDetail.tsx` 详情抽屉 + `GovernanceQualityPanel.tsx` 读回链参数 / admin 回链横幅 / 操作列「详情」；i18n 双语键；**未改 D3 反馈页**。

**补测（全部落在既有测试文件，无新增测试文件）**
- 后端 integration `test_v15_gov_01_quality_linkage.py`：14 → **19 passed**（退出码 0）；新增 5 节点（trace 映射与同对象异版本、问题详情上下文、回链过滤不误挂、扫描/复检超时、真实会话撤权）。
- 前端：`GovernanceQualityPanel.test.tsx` 6 → 11、`governanceQualityApi.test.ts` 12 → 13；定向 3 文件 **29 passed**（退出码 0）；全量 `--coverage` **363 files / 3640 tests passed**，`All files` Funcs **82.43%**，无 `Errors` 行，退出码 0；`npm run build` 退出码 0；已知 flaky 单独重跑 5 passed。
- 协核复跑：OPS-01 定向 **8 passed**、OPS-02 定向 **2 passed**、`test_governance_write_route_auth.py` **120 passed**（退出码均 0）。
- 测试节点汇总交 B5：**integration +5 / unit +0 / frontend +6**；`baseline.csv` **未改**；新增 3 个源文件（非测试）。

## 3. 两栏结论（**分列，互不替代**）

### 3.1 原 C01–C09（本包回归判定，详见 `tasks.md` §2.1）

| C01 | C02 | C03 | C04 | C05 | C06 | C07 | C08 | C09 |
|---|---|---|---|---|---|---|---|---|
| 通过（隔离） | 通过（隔离+组件）/ 浏览器待验 | 通过（隔离）/ 真部署待验 | 通过（隔离）/ 真撤权走查待验 | 通过（隔离）/ A5 待验 | 通过（隔离真栈） | 通过（隔离） | 通过（隔离）/ 独立窗口待验 | 通过（隔离）/ 真部署待验 |

### 3.2 L3 六步（独立判定，详见 `tasks.md` §2.2）

| L3.01 | L3.02 | L3.03 | L3.04 | L3.05 | L3.06 |
|---|---|---|---|---|---|
| 待验（隔离部分通过） | 待验（隔离部分通过） | 待验（隔离部分通过） | 待验（隔离部分通过） | 待验（隔离部分通过） | 待验（隔离部分通过） |

> 共同待验根因：**真实部署 / 真实身份安全走查 / 真实业务样本 / A5 回放 / D3 反馈页消费 / D1/D2 裁定 / 外部告警凭据与独立恢复窗口**；均已在 `L3-exceptions.md` 写明责任人与复跑条件，**不代签 G1–G5**。

## 4. 遗留阻塞与下游接收人

| # | 阻塞 / 待验 | 责任人 | 复跑条件 |
|---|---|---|---|
| 1 | 真实部署 + 浏览器走查（菜单 / 刷新 / 窄屏 / 键盘；/ops-dashboard → /usage → trace → 质量页双向导航） | 前端 / 发布负责人 / 业务治理 | 有真实部署与浏览器环境后按 T05 执行并留证 |
| 2 | D3 反馈页消费 `trace.navigation.backLink.path`（本包未改反馈页 UI） | D3 | D3 改 `OpsFeedbackPanel.tsx` 后复跑 L3.02 / L3.05 |
| 3 | A5 原题 / 复测运行差异与业务真值（L3.04 关闭需双条件） | A5 / 业务 | A5 返回原题、相同口径、可比快照新会话重放结果后回填 |
| 4 | J07 无主内容 / J08 依赖未知回放与治理角色裁定（当前保守隔离） | D1 / D2 / A5 / 治理负责人 | 裁定后按当前权限复验，不自动认领 / 不扩权 |
| 5 | 外部告警凭据与真实外发回执 | 运维 / 安全 | 签约与凭据后配置通道并回执（另记待验，不混入通过数） |
| 6 | 独立恢复窗口（C08）/ 故障演练 | 发布负责人 / 运维 | 授权窗口按 `rollback.md` 执行并记录前后版本 / 权限 / 业务 / 审计 |
| 7 | 生产真实规模与扫描耗时（当前 unknown） | 运维 / 治理负责人 | 授权窗口只读测量；不以外推数字签署 |
| 8 | G1–G5 签署 | 总控 / 业务 | **本包不代签** |

## 5. 交付物清单（本归档）

| 文件 | 用途 |
|---|---|
| `baseline.md` | T01 差异表、环境 / 角色 / 开关 / 迁移头、#327 实际合入核验 |
| `design.md` | `gov01-quality-link/v1` 契约、关系判定、后端 / 前端最小改动、授权口径 |
| `tasks.md` | T01→Δ→T02–T08 回填、C01–C09 与 L3 六步**两栏**、L3 专项分工四条登记、测试节点汇总 |
| `verification.md` | 命令 / 退出码 / 用例数 / 覆盖率、真实请求样例、场景预期 vs 实际、待验清单 |
| `rollback.md` | 代码层回退、隔离回退验证、立即停止条件、移交清单 |
| `summary.md` | 本文件 |
| `deliverables/quality-links.csv` | 质量整改回链清单（链路、标识、预期 / 实际、证据、责任人、复跑条件） |
| `deliverables/scan-replay.md` | 扫描 / 复检 / 复发 / 超时 / 未知回放记录与实际结果 |
| `deliverables/quality-link-trace-sample.json` | trace 真实响应样例（脱敏，`ops01-feedback-trace/v1` + `gov01-quality-link/v1`） |
| `deliverables/L3-trace.csv` | L3.01–L3.06 链路追踪（含待验 / 拒绝样例） |
| `deliverables/L3-exceptions.md` | L3 例外与未决项（含外部回执 / 恢复窗口 / J07/J08 单列） |

## 6. 未触碰（纪律自证）

- 未新增 / 未修改 alembic 迁移；未新增功能开关；未改 `baseline.csv`；
- 未改七类规则 / 去重 / 扫描开关 / OPS-01 导出 / OPS-02 探针逻辑；未改 D3 反馈页 UI；
- 未触碰生产、未 push / 未开 PR / 未合并、未访问业务源；
- 未代签 G1–G5、未降级验收标准、未伪造外部证据。
