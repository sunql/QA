# 知识体系批次发现项 — 验证裁决报告

- 状态：**骨架（验证未开始）** — 随 Phase 1–5 推进逐项填充
- 方案：[docs/superpowers/plans/2026-12-17-wiki-findings-verification-plan.md](../../docs/superpowers/plans/2026-12-17-wiki-findings-verification-plan.md)
- 输入批次：Harness/wiki 知识体系补全（commit `88435c05`）中 10 个撰写 agent 报告的 38 项发现
- 裁决值：`CONFIRMED` / `REFUTED` / `PARTIAL` / `PENDING`（未验）
- 证据格式：`file:line` 摘录 + 测试名（T3）/ 命令输出（T4）/ 变异对照（T5）

## 裁决总表

| ID | 级 | 声明（缩写） | 裁决 | 证据锚点 | 建议处置 |
|---|---|---|---|---|---|
| V1 | P0 | auth router 双挂载，第二次不可达 | PENDING | — | — |
| V2 | P0 | ENABLE_WORKFLOW 关 ⇒ RFQ 路由连带摘除 | PENDING | — | — |
| V3 | P0 | feature_rule_registry 写操作清空全量规则至重启 | PENDING | — | — |
| V4a | P0 | RFQ FAILED 不在 DB CHECK ⇒ 500 | PENDING | — | — |
| V4b | P0 | validateDraft 写死 VALIDATING ⇒ 终态可复活 | PENDING | — | — |
| V4c | P0 | RFQ 详情/写动作无归属校验 ⇒ 跨用户 | PENDING | — | — |
| V4d | P0 | idempotency_key 全局唯一 ⇒ 跨用户串号 | PENDING | — | — |
| V4e | P0 | expectedVersion 未传服务层 ⇒ 乐观锁失效 | PENDING | — | — |
| V5 | P0 | 禁用工具后路径 A 仍可调（缓存不失效） | PENDING | — | — |
| V6 | P0 | 催货 FAILED 不在 0172 CHECK ⇒ 500 | PENDING | — | — |
| V7 | P1 | Token 计量 5 链路+Embedding+REST Agent 漏计 | PENDING | — | — |
| V8 | P1 | 前端模型默认值 vs 后端 ⇒ 熔断阈值 20 倍 | PENDING | — | — |
| V9 | P1 | Agent 目录 runnable 不查 agent.status | PENDING | — | — |
| V10 | P1 | 会话亲和按 token 行计轮 ⇒ 一轮失效 | PENDING | — | — |
| V11 | P1 | Workflow holder 读路径宽于写路径 | PENDING | — | — |
| V12 | P1 | 催货默认期限 UTC 日界 ⇒ 函上多一天 | PENDING | — | — |
| V13 | P1 | 催货回查不含 open_qty 过滤（脏数据可催） | PENDING | — | — |
| V14 | P1 | createClass 不跑继承环检测 | PENDING | — | — |
| V15 | P1 | /business-objects 写端点缺 requireAdmin | PENDING | — | — |
| V16 | P1 | feature entity_type 一行坏数据 ⇒ 整表 500 | PENDING | — | — |
| V17 | P1 | feature_rule 弱引用 ⇒ 静默失效 | PENDING | — | — |
| V18 | P1 | 文档删除序红线（指针/前缀斜杠/独立序列） | PENDING | — | — |
| V19 | P1 | Wiki 导入 page_id 32bit/重试拉低覆盖率 | PENDING | — | — |
| V20 | P1 | 关联复核无四眼/无审计/REJECTED 重排队 | PENDING | — | — |
| V21 | P1 | 知识编排异常回落旧路径（fail-open 面） | PENDING | — | — |
| V22 | P1 | 绑定 /effective 条数泄漏（onlyEffective） | PENDING | — | — |
| V23 | P1 | Milvus has_connection 假活/ef≥limit/命名 SSOT 分裂 | PENDING | — | — |
| V24 | P1 | Research reaper 回收条件与误杀防线 | PENDING | — | — |
| V25 | P1 | 启动期鉴权校验只告警不阻塞 | PENDING | — | — |
| V26 | P1 | Copilot 槽位注入/冲突丢弃/seed 回滚管理员值 | PENDING | — | — |
| V27 | P2 | seed_menu_config docstring 9+60=69 漂移 | PENDING | — | — |
| V28 | P2 | agent-loop.md max_iterations 5→10 等 | PENDING | — | — |
| V29 | P2 | agent-runtime.md 行号+顺序漂移 | PENDING | — | — |
| V30 | P2 | model-router.md 两处描述过时 | PENDING | — | — |
| V31 | P2 | data-model.md Neo4j/Milvus 节过时 | PENDING | — | — |
| V32 | P2 | chat-service-assessment.md L4 触发描述冲突 | PENDING | — | — |
| V33 | P2 | agent-tool-maintenance.md 白名单 7→19 | PENDING | — | — |
| V34 | P2 | /preview 302 注释+验收测试钉错桩 | PENDING | — | — |
| V35 | P2 | introspection MD5→sha256 + L3 残留 | PENDING | — | — |
| V36 | P3 | 脏数据可催：设计 vs 缺口（待裁决） | PENDING | — | — |
| V37 | P3 | B 线无四眼/审计：从简 vs 待补（待裁决） | PENDING | — | — |
| V38 | P3 | 亲和计轮口径：改实现 vs 放大窗口（待裁决） | PENDING | — | — |

## 分级统计（自动汇总，随验证更新）

- PENDING：38 ｜ CONFIRMED：0 ｜ REFUTED：0 ｜ PARTIAL：0

## 执行记录

> 每完成一个 Phase，在此追加：日期 / Phase / 覆盖 ID / 关键观察 / 偏离方案之处。

- （暂无）

## P3 裁决材料

> V36/V37/V38 双方证据呈现后由用户裁决；裁决结果回填总表。

- （暂无）
