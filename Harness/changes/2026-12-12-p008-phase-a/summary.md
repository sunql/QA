# P0-08 历史会话隔离 — 汇总

## 变更清单

### 新增

| 文件 | 内容 |
|---|---|
| `backend/alembic/versions/0205_session_ownership.py` | `session_ownership` + 回填批次/明细两表；放宽 `audit_log` CHECK（`SESSION_ACCESS`） |
| `backend/app/services/session_ownership_service.py` | 归属事实（登记表 ∪ 消息行）、原子认领、记录存在性判定 |
| `backend/app/services/session_ownership_backfill_service.py` | 分类（personal/organization/public/unknown/conflict）、只读预演、apply、rollback |
| `backend/app/services/public_example_service.py` | 独立 sessionId + 脱敏副本 + `is_public` 登记 |
| `backend/scripts/session_ownership_backfill.py` | 回填/回退 CLI（dry-run / apply / rollback；写操作护栏） |
| `backend/app/tests/integration/test_p0_08_acceptance.py` | C01–C06 + T04/T05/T06/T08 + 搜索/列表（17 条） |
| `backend/app/services/session_access_revalidation.py` | C05：历史读面二次授权薄封装 + 无法确定范围时的消息级隔离 |
| `backend/app/tests/integration/test_p0_08_c05.py` | C05 完整体（撤权/恢复/503/隔离/无泄漏，7 条） |

### 修改

| 文件 | 内容 |
|---|---|
| `backend/app/api/v1/session_guard.py` | 重写守卫：无主/冲突拒绝；写入口 atomic claim；admin 跨用户访问审计；保留 403/422 契约 |
| `backend/app/api/v1/chat.py` | chat/stream/resume `claim=True`；`/suggest` 按归属过滤命中 |
| `backend/app/api/v1/documents.py` / `wiki.py` | 内联守卫统一到共享守卫（保留 422）；写入口 claim |
| `backend/app/api/v1/session.py` | `GET /sessions`、`/chat-history` 按 owner 过滤 |
| `backend/app/api/v1/evidences.py` | 统一到共享守卫（保留 evidences 文案）；C05 证据读面接二次授权 |
| `backend/app/api/v1/session.py` | 历史回放 / 费用读面接 C05 二次授权 + 消息级隔离 |
| `backend/app/api/v1/chat.py` | 续问（chat/stream/resume）与假设读面接 C05 二次授权 |
| `backend/app/api/v1/documents.py` / `wiki.py` | doc_qa / wiki_qa 续问接 C05 二次授权 |
| `backend/app/services/session_history_service.py` | 列表在分页/计数前过滤；无身份返回空集 |
| `backend/app/services/token_usage_service.py` | 用量列表按 owner 子查询收敛 |
| `backend/app/services/home_dashboard_sql.py` / `home_dashboard_service.py` | 首页近期提问去掉「NULL 公共区」 |
| `backend/app/services/embedding_service.py` / `domain/schemas.py` | 相似问法命中携带内部 sessionId（`exclude=True`） |
| `backend/app/domain/models.py` | 三个新模型 + `__all__` + AuditLog CHECK 同步 |
| `backend/app/services/audit_service.py` | `_VALID_ACTIONS` 增加 `SESSION_ACCESS` |
| 旧测试 4 文件 | `untagged_legacy_*` 改为拒绝；首页 NULL 公共区改为不可见；保留其余用例 |

## 工作包信息

```
工作包  P0-08 历史会话隔离
基线 SHA / 实测 SHA / 工作区差异
  评估基线 05042c6d；开发起点 b946d8a0；分支 feat/p008-phase-a（提交见 git log）
  工作区既有 docs/1211/ 设计文档未触碰
已复用 / 已修改 / 已验证 / 受阻的 T 编号
  复用：既有会话守卫测试框架、聊天/流测试替身、表 ACL 撤权替身
  修改：守卫 / 会话端点 / 列表 / 首页 / 搜索 / 新增登记表与回填工具
  已验证：T01 T02 T03 T04 T05 T06 T07 T08（T07/C05 在 P0-07 交付后闭环）
  受阻/待办：无（残余边界见 verification.md §6）
实测命令与 C 编号结果
  见 verification.md：C01–C06 全部 PASS；C05 完整体 7 passed / exit 0
数据迁移和回退演练结论
  迁移 0205 可逆（downgrade/upgrade exit 0）；回填演练 dry-run/apply#1/apply#2/rollback 全部 exit 0
  apply#2 新增修改 0；rollback 只撤销本批写入，人工修订进 conflict
证据相对路径
  Harness/changes/2026-12-12-p008-phase-a/{baseline,design,tasks,routes.csv,verification,rollback}.md
  Harness/changes/2026-12-12-p008-phase-a/evidence/{p008_dryrun,p008_apply,p008_apply_again,p008_rollback,p008_post_rollback}.json
跨包影响及待复核人
  P0-07：C05 二次授权已复用其 `revalidateSessionDataAccess`（未改版本传播/缓存语义）；
  P0-01：权限判定语义未改，仅调用既有权威读取
  安全复核：管理员 SESSION_ACCESS 审计、公共示例脱敏、无主隔离口径
  迁移复核：0205 三表 + CHECK 放宽
结论  待复核（开发自测完成，未 push；生产回填/发版不在本包范围）
```

## 未决事项

1. **C05 残余边界**：会话级闸判「该数据源仍有任一授权」+ 消息级按 SQL 所需表 / 引用文档隔离失权回答；同一数据源仍保留授权时，历史正文里的聚合数值不逐字重算（新查询已由执行层拒绝）。
2. **组织归属自动分配**：分类与台账已实现，`apply` 默认跳过 organization；需组织 ACL 决策「成员授权 → 指定归属者」。
3. **相似问法长期方案**：服务端按命中 sessionId 回查归属已收紧；Milvus 集合写入 `user_id` 需另包 schema 变更。
4. **管理员审计范围**：仅对登记表归属他人的会话写 `SESSION_ACCESS`，避免对存量无主会话产生海量审计。

## 是否建议放行

- **代码自测**：建议进入测试负责人复核；安全复核重点为归属口径与公共示例脱敏。
- **生产回填**：不建议在本包内执行；需运维/安全按 `rollback.md` 的预演 → apply → 对账流程单独批准。
- **合并/推送**：由主会话控制；本分支未 push。
