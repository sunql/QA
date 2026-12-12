# P0-08 设计：历史会话隔离

## 1. 归属事实源（统一）

`app/services/session_ownership_service.py`

```
session_ownership（登记表）  ∪  session_message.user_id（服务端写入口打标）
```

- 取**并集**而非覆盖：登记表说属 A、历史行出现 B ⇒ 归属冲突 ⇒ 拒绝。
- `session_ownership` 是新表（迁移 0205）：
  - `session_id` PK、`user_id`、`source ∈ {claim,backfill,public}`；
  - `is_public`（公共示例副本）；
  - `change_version`（回填/回退的条件更新锚点）。
- 读侧判定（`api/v1/session_guard.py::assertSessionOwnership`）：
  1. `admin` → 放行；会话有明确归属且管理员不在归属者中时写 `SESSION_ACCESS`
     审计（best-effort；公共副本除外）。
  2. 公共示例副本（`is_public=true`）→ 放行。
  3. **完全没有记录 + 无登记行**：读路径放行（不存在即空结果）；写路径
     `claim=True` 先 `INSERT .. ON CONFLICT DO NOTHING` 原子认领，再放行。
  4. 有记录：
     - 归属者集合为空（历史无主）→ 拒绝；
     - 多个不同归属者（混合/冲突）→ 拒绝；
     - 唯一归属者 ≠ 当前用户 → 拒绝；
     - 唯一归属者 == 当前用户 → 放行。
- 拒绝在加载正文 / 继承上下文 / 调用模型 / 生成文件 / 删除台账之前发生；
  detail 统一中性文案，不回显 owner / 标题 / 费用 / 附件地址。

## 2. 接口与调用者

| 调用点 | 参数 |
|---|---|
| `session.py` messages / delete / export / usage / usage/list | 读路径，`claim=False` |
| `chat.py` hypotheses | 读路径 |
| `chat.py` chat / stream / multi-step resume | `claim=True`（写入口） |
| `documents.py` docQa | `claim=True, statusCode=422`（保留既有 422 契约） |
| `wiki.py` wikiChat | `claim=True, statusCode=422`（保留既有 422 契约） |
| `evidences.py` 三端点 | 读路径，沿用 `MSG_EVIDENCE_SESSION_NOT_OWNED` 文案 |

## 3. 列表 / 搜索面

| 面 | 变更 |
|---|---|
| `GET /sessions/chat-history` | 非 admin 在 `GROUP BY / LIMIT / OFFSET` **之前**按 `user_id` 过滤 |
| `GET /sessions`（用量看板） | 非 admin 以 `session_message.user_id` 子查询先收敛会话集合 |
| 首页 `recentQuestions` | 去掉 `user_id IS NULL`「公共区」分支 |
| `POST /chat/suggest` | 命中项服务端携带 `session_id`（`exclude=True` 不序列化），回查 `session_message.user_id` 过滤；NULL 归属排除 |
| 全局 usage 聚合（global/daily/by-model） | 仅聚合，无会话标题/正文，保持原样 |
| 研究会话（`/research/sessions*`） | 独立模型 `research_session.created_by`，原有严格隔离，不改 |

## 4. 数据变更（迁移 0205）

1. `session_ownership`：会话归属登记（PK session_id）。
2. `session_ownership_backfill_batch`：回填/回退批次台账（mode、counts、operator）。
3. `session_ownership_backfill_item`：逐会话明细（分类、前后归属、审计引用、
   `change_version_before/after`、status）。
4. `audit_log.action` CHECK **放宽**，新增 `SESSION_ACCESS`（不改既有取值）。

降级：删三表 + 恢复旧 CHECK。无数据回填在迁移内执行（回填是独立 CLI）。

## 5. 回填 / 回退（CLI：`scripts/session_ownership_backfill.py`）

- `dry-run`：只读，不写任何表；按会话去重分类：
  - `personal`：唯一归属者（消息行服务端打标 / 登记表）；
  - `organization`：多归属者但全部同属一个组织（**需成员授权，默认不落库**）；
  - `public`：登记表 `is_public`；
  - `unknown`：有记录但无任何归属；
  - `conflict`：多个归属者且不属同一组织。
- `apply`：仅 `personal` 自动落库；`unknown/conflict` 保持隔离；
  - 插入用 `ON CONFLICT DO NOTHING`，更新用 `change_version` 条件更新；
  - 期间人工修订（版本变化）⇒ item `status=conflict`，不覆盖。
- `rollback --batch-id`：仅回退该 apply 批次 `status=applied` 的行；
  - 插入型（`previous_user_id IS NULL`）删除登记行；
  - 更新型恢复原归属并版本 +1；
  - 当前版本 ≠ `change_version_after` ⇒ `conflict` 留复核。
- 写操作护栏：默认只允许 `qa_metadata_test*` 库；非测试库需
  `--i-understand` + `--allow-non-test`（生产回填不在本包执行范围）。

## 6. 公共示例（`public_example_service.py`）

- 新 sessionId `public-<uuid>`，与源会话 ID 无映射暴露。
- 只复制 role/content/channel；正文 URL 与源 sessionId 替换为占位。
- citations / chart / table / steps / agent_trace / sql / query_state **不复制**。
- 登记 `session_ownership.is_public=true`，任意登录用户可读；副本不含原件引用 ⇒ 不能反查原件。

## 7. 兼容与上线顺序

1. 先应用迁移（纯新增表 + CHECK 放宽，可逆）。
2. 再发布代码（守卫收紧立即生效）。
3. 存量无主会话进入隔离状态；需要恢复访问的会话先跑 `dry-run`，
   人工确认后 `apply`，或按组织授权人工登记。
4. 回退：`rollback --batch-id` 撤销本包写入；代码回退后恢复旧 fail-open
   （不建议；生产应保持严格守卫）。

## 8. 影响边界

- 不改 `data_permission_service.py` / `data_access_guard.py` 的权限判定语义
  （P0-01 / P0-07 地盘）。C05 仅调用既有权威读取做验证。
- 不改 chat 消息写入点（`_storeSessionMessages`）的 user_id 生成逻辑；
  新会话归属由入口守卫原子认领。
- 历史回放 / 续问 / 导出 / 证据的**二次授权**复用 P0-07 的
  `sensitive_access_gate.revalidateSessionDataAccess`（见
  `services/session_access_revalidation.py`）：失权 ⇒ 403、权威不可用 ⇒ 503；
  无法确定影响范围时按消息隔离相关回答（不整段放行）。C05 已闭环；
  残余边界（保留授权内历史正文不逐字重扫）见 `verification.md §6`。
