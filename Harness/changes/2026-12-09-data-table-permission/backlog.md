# 数据表权限 — 后续批次清单（backlog）

> 来源：Task 1–9 各轮审查的挂账 + opus 全分支终审 triage（2026-12-10）。
> 裁决基调：**安全等价性已由执行层守卫兜底**——以下各项是体验、加固与规范类工作，
> 不阻塞任何已上线行为。每项标注来源与建议批次的分组；动手前先对照
> `docs/superpowers/specs/2026-12-09-data-table-permission-design.md` 的对应章节。

## 批次一：用户可见影响（建议优先）

| # | 项 | 内容 | 来源 | 验收提示 |
|---|---|---|---|---|
| 1 | **`sample_rows` 工具治理** | 本体类 `source_table` 指向业务表 ⇒ 被元数据库白名单排除 ⇒ 该工具几乎永远失败，但仍登记在 L4 工具表 ⇒ LLM 每次会浪费一个探索轮次（复审 I1 派生）。修法二选一：重定向到业务 adapter（走执行层守卫）或从 `TOOL_SCHEMAS`/prompt 移除 | Task 4 复审 M2 | 修后跑 A5 不退步 + `test_agent_tool_acl` |
| 2 | **data_quality 全量路径可见性** | `GET /data-quality/rules`（无 datasourceId）与 `POST /scores/compute`（全量计算默认）入口层不判 L0 ⇒ 元数据级可见（执行层兜底）。修法：全量路径按用户可见的数据源集合过滤 / 拒绝 | Task 9a 复审 M1 | 真实 PG 两端点 deny/pass |
| 3 | **多步/研究路径召回披露** | `chat_multistep` / `research_agent_execution` 丢弃了 `tableAclFiltered/tableAclSkipped` 披露 dict（与既有 `dsDisclosure` 先例一致，仅服务端 warning 留痕）。修法：这两条路径建 `ClassRecallInfo` 或最小披露载体 | Task 7 复审 M1 | 前端诊断面可见三态披露 |
| 4 | 只读端点守卫后置 | `data_quality_rule_params` / `procurement_bindings` 两个只读端点接 `assertDatasourceVisible`（Task 1 表 #12/#13 裁定的"后置"） | Task 1 清单 | 与 #2 同一守卫清单测试 |

## 批次二：加固类（安全等价，防未来回归）

| # | 项 | 内容 | 来源 |
|---|---|---|---|
| 5 | **L0 `user=None` 显式哨兵** | 入口守卫对 `user=None` 隐式跳过（fail-open 默认）——当前全调用点都传 user，防的是**未来新调用点漏传**。修法：改显式哨兵参数（如 `actor: CurrentUser \| SystemScope`），编译期逼调用点表态 | Task 1 复审 Medium① |
| 6 | **`scope.datasource_id` 交叉校验启用** | 守卫的"作用域数据源 vs 执行数据源"一致性校验当前惰性（HTTP 依赖不填 `datasource_id`；Task 9 复审 M1）。前置条件：先审采购工具"回退默认活跃源"路径，否则启用即误拒 | Task 3 复审 Medium⑤ / Task 4 M1 |
| 7 | 管理面收窄 | 非 admin 的数据源管理员是否可管表授权（当前仅 admin）。需产品决策：独立管理端点 or 菜单豁免 | Task 1 复审 Medium② |
| 8 | 前端写路径显式 catch | `TableAclPanel` / `useFeatureAccess` 的 `try/finally` 无 `catch`（全局拦截器已 toast；"每层显式处理"规则要求补） | Task 6 复审 M3 |

## 批次三：小项（可随手带）

| # | 项 | 内容 | 来源 |
|---|---|---|---|
| 9 | `extractReferencedTables` docstring 补拒收形态（`exp.Table(name="")` 函数式表源 / 解析失败） | Task 3 LOW |
| 10 | 死 i18n 键 `procurement.featureAccess.labels:{}` 清理（双语同步删） | Task 6 复审 M7 |
| 11 | `deleteGrant`（按行 id 撤销）API 已备无 UI 消费——做"单行精确撤销"入口 or 明确移除 | Task 6 前端报告 |
| 12 | `test_l0_entry_guards` #9 admin pass 用例对称化（当前 stub 未隔离 admin bypass） | Task 9 复审 M2 |
| 13 | copilot 卡墙补 `loading` 门（授权回包前卡片闪现） | Task 9 复审 M3 |
| 14 | `THBI_DATASOURCE_ID=1` 前端镜像常量去硬编码（后端暴露配置端点或下发） | Task 9b concern 4 |
| 15 | 性能：守卫每查询开元数据库会话热点（`data_access_guard` session=None 分支） | Task 3 复审 Medium③ |
| 16 | `replaceSubjectTableGrants` ~50 行边界——审计快照块抽小函数 | Task 6 复审 M8 |

## 已裁决接受、不再做（记录防重提）

- 表名校验 422（非 brief 字面的 400）——仓内 `statusForError` 单一映射惯例
- Oracle 隐式递归 CTE 假拒绝——fail-closed 方向，模块 docstring 已写
- schema/owner 归一合并授权粒度——spec §6 口径
- `resumeRun` 无重授权——终审验证安全（执行时重导身份，不可还原⇒再暂停）
- 多进程撤销 ≤60s——设计接受（Redis pub/sub 提级为独立需求）
- e2e 项 5 用例内阴性对照——整体覆盖由项 1 + P4 单测补
- "brief 允许"措辞、`DataSource.id==1` 测试硬编码——测试卫生措辞级
