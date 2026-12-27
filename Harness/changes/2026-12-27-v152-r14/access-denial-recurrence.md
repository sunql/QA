# R14 · 访问拒绝与复发前后证据

> 环境：隔离 PG `localhost:5434/qa_metadata_test_v152_r14` + Neo4j `bolt://localhost:7688`；真实 API 链路（FastAPI test app）+ 组件级 Vitest。
> 禁止内容：无令牌、连接串、个人信息、受限正文；样本为隔离 uuid 与占位标题。

## 1. 访问拒绝（前 → 后）

| # | 场景 | 前（基线） | 后（R14） | 证据 |
|---|---|---|---|---|
| A1 | 非 admin 读取反馈 trace | 403（既有） | 403 保持；前端 403 时清空旧 trace 与链接，显示中文「无权查看…」+ 重试按钮 | `test_回链_反馈trace映射与同对象异版本仅列为相关`（rejectionSamples 403）；`v15_ops_01.test.tsx`「追溯 403 撤权后清空旧链接…」 |
| A2 | 非 admin 调用人工确认整改关联 | 无该接口（404） | **403**（`requireAdmin`），不写证据 / 事件 | `test_回链_人工确认整改关联仅可核才写且不误配`；`test_governance_write_route_auth.py` admin 门禁守卫 |
| A3 | 不可见问题详情（跨部门 dept-b / 不存在） | 404，无标题 / 版本 / 链接 | 404 保持；详情 403/404 清空旧详情，仅通用中文提示 + 重试；不泄露存在性 | `test_回链_回链参数按可见范围过滤且同对象不同版本不误挂`；`test_回链_两条反馈重放交叉验证与同键异组织不串单`；`GovernanceQualityPanel.test.tsx`「详情 403…」/「详情 404…」 |
| A4 | 同对象键异组织列表回链过滤 | 空集（先可见性） | 空集保持；`summary.totalVisible` 仅可见范围（dept-b=0） | `test_回链_两条反馈…`（deniedList / visibleList）；`test_c04_失权用户不能通过计数反推隐藏对象` |
| A5 | 真实 Bearer 会话撤权后访问质量统计 / 详情 | 401/403，无旧数据 | 保持 401/403；前端 403 清空汇总 / 列表 / 趋势 / 批次 / 流水 / 详情 | `test_回链_真实会话撤权后统计与详情拒绝且不泄露`；`GovernanceQualityPanel.test.tsx`「撤权（403）后清空…」 |
| A6 | 反馈闭环列表 / 分母撤权（403） | 仅显示错误，保留旧行 / 旧分母 | 清空案件列表 / 分母 / 追溯，显示中文错误 + 重试 | `v15_ops_01.test.tsx`「案件列表 403 撤权后清空旧案件与分母…」 |
| A7 | 运营指标加载 / 导出取件时撤权（403） | 显示错误，保留旧指标 / 明细 / 导出按钮 | 清空旧指标 / 明细，**收起导出入口**，中文可操作提示 | `v15_ops_01.test.tsx`「撤权 403：清空旧指标与明细并收起导出入口」「导出取件时 403 撤权…」 |
| A8 | 非法 / 外域 / 协议相对 / 编码绕过 / 伪造对象 / 未知查询串回链 | 质量页直接读取任意 query（无白名单）；反馈页无安全校验 | `buildSafeQualityLink` 逐项拒绝；质量页参数清洗整组作废并给「清除回链定位」；缺回链给静态安全退路 `/data-quality?tab=governanceQuality`（不推测 URL / 不转发查询串） | `GovernanceQualityPanel.test.tsx`「拒绝非法回链参数…」「伪造 issueId / caseId…」+ 安全校验 6 组；`v15_ops_01.test.tsx`「缺授权回链 / 外域与编码绕过…」 |
| A9 | 非 admin 写质量动作（scan / acknowledge / resolve / recheck） | 403（既有） | 403 保持（本包未改权限模型）；前端非 admin 不渲染相关按钮 | `test_c07_写接口要求admin且读接口要求登录`；`GovernanceQualityPanel.test.tsx`「非 admin 看不到写动作」 |
| A10 | 直接访问深链 / 旧链接 | 仅后端鉴权 | 后端详情 / trace 重新鉴权（403/404）；前端深链 `?caseId` 非法不请求、无授权回链不导航；撤权后无旧链接 / 旧案件 / 旧导出 | 上述用例 + `v15_ops_01.test.tsx`「深链 caseId…」；`RetrievalEval.test.tsx` |

## 2. 复发与复检留痕（前 → 后）

| # | 场景 | 前（旧行为 / 基线约束） | 后（R14 核验） | 证据 |
|---|---|---|---|---|
| R1 | 同一对象同规则同版本重复扫描 | 只保留一条问题，刷新最近命中 / 累计次数 | 保持不变：不新建、不重复派单（`occurrenceCount` 累计、同一 `id`） | `test_c01_同一对象同规则同版本扫描两次只出现一个未解决问题`、`test_c06_复发重开且不新建问题`、`test_扫描与复检超时…`（恢复后再扫仍一条） |
| R2 | 修复 → 复检关闭 → 再犯 | 关单有证据；复发重开同一条并保留前序事件 | `CLOSED`（`closeEvidence.recheck=NOT_HIT`）→ 复发 `OPEN`；事件流水同时保留 `DETECTED` / `RECHECK_CLOSED` / `REOPENED`，问题行不新建 | `test_c05_修复后复检关闭且再次出现保留前序历史`、`test_c06_复发重开且不新建问题` |
| R3 | 批次扫描复检关闭 | 关单写批次证据 | 不变：`closeEvidence.batchNo` 保留 | `test_c05_批次扫描关单保留旧证据` |
| R4 | 整改 `RESOLVED` 后复检仍命中 | 可能停在 `RESOLVED`（旧缺陷已由 B4 修复） | 退回 `IN_PROGRESS`（仍错保持开放）；最近复检 `STILL_HIT` / `IN_PROGRESS`；事件追加 | `test_回链_问题详情显示获准原运行版本责任人原因与复检结果` |
| R5 | 依赖超时 / 出错（`ERROR` / `NOT_RUN`） | 不记零、不自动关单 | 不变：状态保持原状、写 `REVIEWED`（`detail.recheck=ERROR`），`lastRecheck.outcome=ERROR`；**恢复服务后再次复检仍命中 ⇒ 保持开放**（恢复 ≠ 已修复） | `test_扫描与复检超时未知不记零且不自动关单`（含恢复后断言）、`test_回链_问题详情…`（超时 ERROR） |
| R6 | 重放修复：旧运行保留、复测另编号 | 重放生成新案件、同 `sampleKey` 不重复入题 | 原案 `executionId` / 状态保留、`replayOfCaseId` 指回原案；新案 `caseId` / 新执行号；trace / 回链按各自执行号不串单；旧 issue `sourceRun` 仍原 `runId` | `test_回链_两条反馈重放交叉验证与同键异组织不串单`；OPS-01 `test_R11_…`（既有回归） |
| R7 | 同对象异版本问题 | `versionMatch` 区分；未过版本不视为本次整改关联 | 同对象另一版本：`relation=POSSIBLE`、`versionMatch=false`、`matchedBy=["objectKey"]`；确认写面拒绝版本不一致（422），不误配 | `test_回链_反馈trace映射与同对象异版本仅列为相关`、`test_回链_人工确认整改关联仅可核才写且不误配` |
| R8 | 人工确认整改关联 | 无写面（仅证据显式写入时自动 `CONFIRMED`） | 新增 admin 写面：仅可核（案件存在 + 执行号 / 对象 / 版本一致）才写入证据（新 dict 副本）+ `REVIEWED` 审计事件；重复确认幂等；**不改问题状态**；`lastRecheck` 不被污染；同对象异版本仍可能相关 | `test_回链_人工确认整改关联仅可核才写且不误配`；`artifacts/confirm-link-sample.json` |
| R9 | 撤权后复发历史 / 旧证据 | 撤权用户 401/403 无数据 | 不变：撤权后统计 / 详情拒绝；前端同时清详情 / 列表 / 追溯 / 导出入口；历史事件只追加、不删除 | `test_回链_真实会话撤权后统计与详情拒绝且不泄露`；前端 403 清理用例 |

## 3. 结论

- 访问拒绝：**通过（隔离 + 组件）**；真实部署旧链接 / 复制 / 导出撤权全链路走查 **待验**（发布负责人 / 安全）。
- 复发留痕：**通过（隔离）**；A5 真实原题 / 复测运行与业务真值裁决 **待验**（A5 / 业务），按「复检 + 业务真值」双条件签署。
- J07 / J08 未决：沿用保守隔离，见 `J07-J08.md`。
