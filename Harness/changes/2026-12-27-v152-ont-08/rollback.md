# V1.5.2 C4 · ONT-08 回退与停用

## 1. 回退层次（由轻到重）

| 层 | 动作 | 数据影响 |
|---|---|---|
| 开关（推荐） | `ENABLE_ONTOLOGY_MODELING=false`（**默认即关**）⇒ 整组 `/api/v1/ontology-modeling/*` 不注册（404） | **无**：`modeling_*` 候选 / 事件 / 已生成的草稿全部保留 |
| 停生成任务 | 关开关即可停止发起提取（无后台 worker 写候选） | 人工决定保留（ACCEPTED / REJECTED / MERGED / MODIFIED / VOID 不丢） |
| 未发布候选 | `POST /api/v1/ontology-modeling/candidates/void`（admin，`candidateIds` 1..200；已决跳过） | 仅 `PROPOSED` / `INVALID` → `VOID` + `VOID` 事件；**不删行** |
| 未发布草稿 | C1 `POST /api/v1/knowledge-drafts/{draftKey}/revoke` | 整批置 `REVOKED`（保留行与审计；已发布 409 不可撤） |
| 代码回退 | `git revert <code commit>`（本包无迁移） | 无 schema 变化；已落库数据可读（C1 契约字段在库中） |
| 迁移 | **本包未改迁移**（head 仍 `0233`）⇒ 无需 downgrade | — |

> ⚠️ 若未来需整体移除 ONT-08 表（迁移 0230），按旧归档
> `Harness/changes/2026-12-24-v15-ont08/rollback.md`：先导出
> `modeling_candidate` / `modeling_candidate_event` 并人工确认清空，
> `downgrade 0229` 才会成功（有数据时迁移**响亮失败**，不静默删数据）。

## 2. 停用 / 回退操作步骤

1. 配置 `.env`：`ENABLE_ONTOLOGY_MODELING=false`，重启 backend（与 orchestrator worker 若共用代码一并 recreate）。
2. 需要作废未发布候选时，用管理员调用：
   ```bash
   curl -X POST "$BASE/api/v1/ontology-modeling/candidates/void" \
     -H "Authorization: Bearer <admin>" -H "Content-Type: application/json" \
     -d '{"candidateIds":[1,2,3],"note":"停用前作废未发布候选"}'
   ```
   （已决候选会进入 `skippedIds`，人工决定与流水保留。）
3. 已接受但未发布的草稿用 C1 批次撤销（逐 draftKey）：
   `POST /api/v1/knowledge-drafts/ont08-<候选id>/revoke`。
4. 如需代码回退：`git revert` 本包代码提交；**不要**顺手改 `baseline.csv` 或降级 C1 迁移。
5. 恢复：重新置 `ENABLE_ONTOLOGY_MODELING=true` 并重启；历史候选、人工决定、草稿与审计仍在；重跑关键正反例（见 `verification.md`）。

## 3. 异常处置

| 现象 | 处置 |
|---|---|
| 关开关后仍能访问建模端点 | 查进程是否重启 / 配置是否改到正确 `.env`；`ENABLE_ONTOLOGY_MODELING` 默认 false；检查 settings 缓存（生产重启即清） |
| `alembic heads` 出现双 head | ⛔ 停手：本包未加迁移；检查并行包是否抢占编号（当前 head 应为 `0233`） |
| 关系候选接受 422 `UNKNOWN_CLASS` / `INVALID_RELATION_TYPE` | 端点类须已生效；改用 `POST /candidates/{id}/modify` 补合法 `relationType`（白名单见提示 v3）；或先发布类再处置关系 |
| `RULE` 候选 409 `ONT08_EDIT_NOT_DRAFTABLE` | 预期行为：B2 审阅契约未合入；暂用合并 / 驳回记录处置 |
| 接受候选后看不到草稿内容 | 调 `GET /api/v1/knowledge-drafts/{draftRef}`（需 `ENABLE_KNOWLEDGE_DRAFT=true`）；前端展开行「查看草稿」同源 |
| 撤权后候选仍可见 | 确认是表撤权还是文档撤权：建模端点 admin-only（表授权旁路）；文档侧过期 / 归档 / 关 AI 立即隐藏；表侧由服务层 `filterVisibleCandidates` 按 `actor` 判定（真实 PG 用例覆盖） |
| 真实模型基线数字异常 | 真值版本随响应返回（`proc-truth-v1`）；单次运行不作正式准确率；按 `verification.md` 复跑 `tools/baseline_run.py`；改真值必须升版本 |
| 提示 v3 回退到 v2 | 回退 `modeling_prompt.py` 并同步降 `PROMPT_VERSION` 与单测；历史 `modeling_run.prompt_version` 保留可追溯，不可跨版比较 |

## 4. 无业务副作用承诺

- 本包所有写路径仅限 `modeling_run` / `modeling_candidate` / `modeling_candidate_event` 与 C1 草稿表（`knowledge_draft_change`）；
- **不发布、不激活版本、不写本体生效表、不写业务源**；
- 回退不恢复任何授权（撤权事实由 D1/C1 负责；本包只读当前授权）。
