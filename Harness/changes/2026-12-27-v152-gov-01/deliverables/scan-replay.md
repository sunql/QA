# B4 · GOV-01（V1.5.2）· scan-replay（脱敏回放记录）

- **代码 SHA**：`7aaf5be5`（基线 `e3729816`）
- **环境**：隔离 PG `qa_metadata_test_v152_b4`（5434）· Neo4j 7688 · 迁移头 `0233`
- **开关**：`ENABLE_GOV_QUALITY_SCAN=true`（夹具）· `ENABLE_OPS_METRICS=true`（联验夹具）
- **角色别名**：`admin`（X-User-Roles: admin）· `reader-a`（user, dept-a）· `reader-b`（user, dept-b）· `real-bearer`（DB 用户 + user 角色 + 组织 dept-b4-*）
- **说明**：以下为隔离真栈（真实 PostgreSQL + 完整 HTTP API）回放；**真实部署规模与耗时仍 unknown**（不以外推）。

## 1. 扫描 / 复检 / 复发回放（C01 / C05 / C06 / C09）

| # | 操作 | 预期 | 实际（断言与响应） | 结果 | 用例 |
|---|---|---|---|---|---|
| 1 | 同一对象同规则同版本连续扫描两次 | 只有一个未解决问题、不重复派发 | 同 id 单行，`occurrence_count` 递增；`created=0 refreshed=1` | 通过 | `test_c01_同一对象同规则同版本扫描两次只出现一个未解决问题` |
| 2 | 七类各放正常 + 异常样本扫描 | ≥14 条预期/实际对照，无重复派发 | 10 正 + 7 负逐条对照；每类 `OK/FINDINGS/NOT_RUN` 与预期一致 | 通过 | `test_c06_七类各放正常与异常样本至少十四条预期实际对照` |
| 3 | 连续扫描两次 + 修订后再扫 + 再犯 | 不重复创建；关单有证明；复发重开且保留前序历史 | 同一条 id；修订后 `CLOSED`；`RECHECK_CLOSED` 后 `REOPENED`，`DETECTED` 等旧事件仍在 | 通过 | `test_c06_复发重开且不新建问题`、`test_c05_修复后复检关闭且再次出现保留前序历史` |
| 4 | 批次扫描整改后复检关单 | 关闭证据带 `batchNo` | `closeEvidence.batchNo` 非空；`status=CLOSED` | 通过 | `test_c05_批次扫描关单保留旧证据` |
| 5 | 单条复检：`RESOLVED` 后仍命中 | **仍错保持开放**（不得停在待复检） | `status=IN_PROGRESS`；`lastRecheck.outcome=STILL_HIT`；事件 `IN_PROGRESS` | 通过 | `test_回链_问题详情显示获准原运行版本责任人原因与复检结果` |
| 6 | 单条复检：修复后 | 关闭 + 关闭证据 + 复检结果 `NOT_HIT` | `status=CLOSED`；`closeEvidence.recheck=NOT_HIT`；`lastRecheck.outcome=NOT_HIT` 且 `checkedAt` 非空 | 通过 | 同上 |
| 7 | 单条复检：依赖超时（模拟 `TimeoutError`） | 复检结果 `ERROR`（异常），不改状态、不当作已修复 | `status` 保持 `CLOSED`；`lastRecheck.outcome=ERROR`，事件 `REVIEWED` | 通过 | 同上 |

## 2. 未知 / 异常 / 超时（C03 / L3.03）

| # | 操作 | 预期 | 实际 | 结果 | 用例 |
|---|---|---|---|---|---|
| 8 | 无 active embedding provider 扫描 | 向量类 `NOT_RUN`（≠ 零问题），批次 `PARTIAL` | `categoryStates.VECTOR_VERSION.state=NOT_RUN`；`status=PARTIAL`；`summary.categoryStates` 同值 | 通过 | `test_c03_检查未运行与零问题分开显示且超时不记零` |
| 9 | 扫描类抛 `TimeoutError` | 该类 `ERROR`，既有问题不关单、不记零 | `ASSET_OWNER=ERROR`、`status=PARTIAL`；原 OPEN 问题仍 OPEN、无关闭证据；无 `RECHECK_CLOSED` 事件 | 通过 | `test_c03_扫描类出错时该类不记零也不关单`、`test_扫描与复检超时未知不记零且不自动关单` |
| 10 | 监控快照过期（引用 OPS-02） | `unknown/isStale`，不显示正常；新鲜 `not_configured` 仍区分 | 过期探针 `isStale=true`；`status=unknown`；`not_configured` 保持 | 通过（引用） | `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct` |
| 11 | 外部告警凭据 / 独立恢复窗口 | 不足时另记待验 | 外发恒 0、阈值未签、未演练 | **待验** | `L3-exceptions.md` E-04/E-05 |

## 3. 暂停 / 恢复 / 不改业务数据（C08）

| # | 操作 | 预期 | 实际 | 结果 | 用例 |
|---|---|---|---|---|---|
| 12 | 扫描后核对业务表 | 业务表零改写 | 本体类 `responsible_department/responsible_user` 未被扫描修改 | 通过 | `test_c08_不批量改业务数据且保留历史与原报告` |
| 13 | `ENABLE_GOV_QUALITY_SCAN=false` 后 `POST /scan` | 404 停新增；读端点照常、历史保留 | `POST /scan` 404；`GET /issues` 条数 / `firstBatchNo` 不变；`/summary totalVisible` 不变 | 通过 | `test_c08_扫描开关关闭时暂停新增扫描且历史保留` |
| 14 | 再开启开关恢复扫描 | 可恢复扫描、历史不丢 | 由夹具重新开启后其余用例继续正常扫描（隔离） | 通过（隔离） | 同套件 19 passed |

## 4. 权限 / 越权 / 可见性（C04 / C07 / L3.06）

| # | 操作 | 预期 | 实际 | 结果 | 用例 |
|---|---|---|---|---|---|
| 15 | 跨部门（reader-b）读列表 / 汇总 | 无隐藏对象计数、标题、版本、链接 | 列表仅 `owner=dept-b`；`totalVisible==len(readerBRows)`；逐类 / 逐状态对账一致；无 `hiddenCount/totalAll` | 通过 | `test_c04_失权用户不能通过计数反推隐藏对象` |
| 16 | 跨部门单条详情 | 404 不泄露存在性 | 404；body 无 `SECRET_CLASS` | 通过 | `test_c04_单条问题不可见时返回404不泄露存在性` |
| 17 | 回链参数过滤（objectKey/versionKey） | 先可见性；同对象异版本各归各 | reader-a 精确命中 v1/v2；reader-b 空集、summary 0、detail 404 无对象键/标题/版本/backLink | 通过 | `test_回链_回链参数按可见范围过滤且同对象不同版本不误挂` |
| 18 | 真实 Bearer 会话撤权 | 统计 / 详情拒绝，不交付旧数据 | 撤权前 200 可见、撤权后 401/403 且 body 无对象键/标题/`totalVisible` | 通过 | `test_回链_真实会话撤权后统计与详情拒绝且不泄露` |
| 19 | 非 admin 写端点 | 403 不扩权 | scan / acknowledge / resolve / recheck 全 403 | 通过 | `test_c07_写接口要求admin且读接口要求登录` |
| 20 | 路由鉴权守卫全量 | 读写分级不变 | 120 passed | 通过 | `test_governance_write_route_auth.py` |

## 5. 反馈 ↔ 问题回链回放（L3.01 / L3.02 / L3.05）

| # | 操作 | 预期 | 实际 | 结果 | 用例 |
|---|---|---|---|---|---|
| 21 | 普通用户对同执行提交负反馈 2 次 → admin 导入 | 一次有效反馈、1 案 | `cases.total==1`；`dedupe.casesForExecution=1` | 通过（隔离） | `test_回链_反馈trace映射与同对象异版本仅列为相关` |
| 22 | admin 查 trace | `caseId→feedbackId→executionId→runId→linkedIssues` | 见 `quality-link-trace-sample.json` | 通过（隔离） | 同上 |
| 23 | 放入同对象另一版本问题 | 仅列为相关，不误挂为已确认 | `POSSIBLE` + `versionMatch=false`；显式证据问题 `CONFIRMED` + `versionMatch=true`；同对象同版本无显式证据也仅 `POSSIBLE` | 通过（隔离） | 同上 |
| 24 | 非 admin trace / 不存在案件 | 403 / 404 | 403 / 404 | 通过（隔离） | 同上 |
| 25 | 回链参数定位质量页 | 参数可定位原对象 / 版本 / 规则 | `backLink.path=/data-quality?tab=governanceQuality&objectKey=…&versionKey=…&executionId=…&caseId=…`；前端按参数过滤 / 直开 / admin 横幅 | 通过（隔离+组件） | 后端 `test_回链_…`；前端 `GovernanceQualityPanel.test.tsx`（11 passed） |
| 26 | 重复反馈 / 多次模型调用 / 重放 / 旧未知 / 导出（D3/D4 协核） | 问答量与模型量分列；旧未知不误报；导出同权 + 撤权拒绝 | OPS-01 定向 8 passed（含 `显式降级口径…`、`导出同权限…`、`重复提交同一反馈…`、`R11…` 等） | 通过（引用隔离） | `/tmp/b4-pytest-ops01.log` |
| 27 | 真实运营人员从 /ops-dashboard / /usage 按反馈查 trace 再跳质量页；反馈页一键跳转 | 真实浏览器 + D3 反馈页消费 `backLink.path` | 未执行（无真实部署 / 浏览器；本包未改 D3 前端） | **待验** | `L3-exceptions.md` E-06/E-07 |

## 6. 耗时（仅隔离库，不代表生产）

- `test_v15_gov_01_quality_linkage.py` 全文件 19 passed：约 23–24s（含夹具清理与数据库迁移准备）。
- 前端全量 `vitest run --coverage`：363 files / 3640 tests passed，约 90s；`All files` Stmts 88.98% / Branch 82.69% / Funcs 82.43%。
- **生产真实数据规模与扫描负载：unknown**（需授权窗口只读测量）。
