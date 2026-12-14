# P0-09 T03 公共示例与管理员 — 汇总

任务书原文（V1.1 §3 T03）：

> 检查 session_guard.py 的 is_public 和管理员分支。按读、复制、更新、删除、续问
> 区分授权。续问生成个人副本；无主正文需要显式权限与审计。
>
> 完成判据：普通用户可读、不可改删原副本；他人和管理员边界、审计及零副作用断言。

## 结论先行

- **公共示例之前是「所有操作都放行」**：任意登录用户可向公共副本续问（写入），
  甚至 `DELETE` 掉它 —— RED 用例实测删除返回 **204**、副本消息被真的删掉。
- **管理员访问无主会话不留痕**：原审计条件要求「有明确归属者」，`owners` 为空时
  整个审计分支被跳过 —— RED 用例实测 `SESSION_ACCESS` 行数为 **0**。
- 修复后：公共副本**读/导出放行、写/删/续问一律 403**（管理员同样不能写 ——
  公共资产对所有人只读）；想接着问先 `POST /api/v1/sessions/{sessionId}/fork`
  生成个人副本；管理员访问任何**非本人独占**会话（含历史无主、混合归属）都写一条
  `SESSION_ACCESS`，`before_json.ownerUserId` 无主时为 `null`。
- 复制口径比读更严：仅**公共副本或本人独占**可复制。管理员能读他人 / 无主会话排障，
  但复制会生成一份自己名下的会话（看起来像本人原生内容，丢失来源可信度）⇒ 403。
- 无主正文的访问控制就是那条审计 ⇒ 审计写不进去时 **fail-closed（503）**；有主会话
  保持 best-effort（审计失败只记日志，不阻断排障）。

## 变更清单

### 新增

| 文件 | 内容 |
|---|---|
| `backend/app/services/session_fork_service.py` | 复制可读会话为当前用户的个人副本（`fork-<uuid>`）；不复制台账 / 追问锚点 / 执行遥测 |
| `backend/alembic/versions/0208_session_ownership_fork_source.py` | `session_ownership.source` 检查约束加入 `fork`；downgrade 把 fork 行降标为 claim（不删行） |
| `backend/app/tests/integration/test_p0_09_t03_public_example.py` | 19 条验收：读/写/删/复制/管理员审计/混合归属/审计不可用/边界与零副作用 |

### 修改

| 文件 | 内容 |
|---|---|
| `backend/app/api/v1/session_guard.py` | 新增 `write` / `copy` 参数（`claim=True` 蕴含 write）；**公共副本写/删直接 403**；管理员审计改判 `has_records and owners != {本人}`（覆盖无主与混合归属），`ownerRef` 可空，无主会话审计失败 ⇒ 503 |
| `backend/app/api/v1/session.py` | `deleteSessionHistory` 传 `write=True`；新增 `POST /{sessionId}/fork`（`copy=True` 守卫 → C05 数据源复核 → 复制；无正文 404） |
| `backend/app/services/session_ownership_service.py` | `SOURCE_FORK = "fork"`；`hasAnySessionRecord` 并入 `analysis_hypothesis` / `nl2sql_wiki_trace`（避免「只有假设/轨迹行」的会话成为 fail-open 读口径） |
| `backend/app/domain/schemas.py` | `SessionForkResponse` |
| `backend/app/domain/models.py` | `SessionOwnership.__table_args__` 检查约束同步 `fork`；`source` 注释补 fork |
| `backend/app/services/messages_zh.py` | `MSG_PUBLIC_EXAMPLE_READ_ONLY` / `MSG_SESSION_FORK_SOURCE_EMPTY` / `MSG_SESSION_AUDIT_UNAVAILABLE` |

## 授权矩阵（T03 的「按操作区分」落点）

| 操作 | 公共副本 | 他人私有会话 | 历史无主 | 本人会话 |
|---|---|---|---|---|
| 读（消息 / 用量 / 假设 / 证据） | 放行 | 403 | 403 | 放行 |
| 导出 PDF | 放行 | 403 | 403 | 放行 |
| 复制（fork） | 放行（得个人副本） | 403 | 403 | 放行 |
| 续问（chat / stream / doc_qa / wiki_qa） | **403（先 fork）** | 403 | 403 | 放行 |
| 删除历史（三表） | **403** | 403 | 403 | 放行 |
| 管理员读任意会话 | 放行，**不审计** | 放行 + `SESSION_ACCESS` | 放行 + `SESSION_ACCESS`（owner=null；审计失败⇒503） | 放行，不审计 |
| 管理员复制（fork） | 放行 | **403**（复制会丢失来源可信度） | **403** | 放行 |
| 管理员写/删公共副本 | **403**（公共资产对所有人只读） | 放行 | 放行 | 放行 |

> 「本人会话」一列对管理员 = **本人独占**（`owners == {本人}`）。管理员曾往他人会话里
> 写过内容时 `owners` 变成两人 ⇒ 不算本人独占：读要审计、复制仍拒绝。



## 工作包信息

```
工作包  P0-09 T03 公共示例与管理员
基线     main 009a6c1d；分支 feat/p009-b3-t03
范围    后端（公共示例当前只有服务层 + 测试，无生产创建入口与前端流程 ⇒ 不涉及 UI）
已验证  T03 全部完成判据（见 verification.md）
迁移    0208 可逆（有 fork 行时 downgrade 把来源标签降为 claim，不删数据）
```

## 有意没做的事（YAGNI / 后续批次）

- **不给前端加「复制为个人会话」按钮**：`createPublicExample` 目前**没有任何
  生产调用点**（只有测试），前端也没有公共示例展示流程 —— 先落地授权边界与接口，
  等公共示例真正上线时再配 UI，避免建一条无人使用的链路。
- **fork 不复制 `session_query_state`**：追问锚点绑定源会话的权限上下文，复制等于
  把旧授权结论带进新会话（与 T02「历史内容一致性」同源问题）。
- **fork 不复制 `session_token_usage`**：费用台账不是用户数据，复制会让同一份回答
  的成本在两处各算一遍。
- **未改 `export.pdf` 的读语义**：导出只是生成文件、不改会话内容；公共副本内容已
  脱敏，允许导出不扩大暴露面。
- **管理员审计的写放大**：每次管理员访问非本人会话都写一条（与 P0-08 原设计一致，
  未加去重窗口）。若前端频繁轮询导致审计噪音，属运维决策，不在本批扩展。
- **fork 不做消息级隔离**（`isolateUnverifiableHistory`）：复制只做数据源级复核；
  逐条消息的「无法归因 ⇒ 隔离」由读端点在读副本时执行。`buildExportPayload` 本身
  也不做消息级隔离（存量缺口）⇒ 同一类问题统一归 **T02**。
- **未预留 `public-example` 用户名**：真实用户若恰好叫这个，会被解析为公共副本的
  归属者；写入仍被 `is_public` 拦住，影响仅限归属事实的展示。属用户创建面的加固，
  单独跟进（避免本批扩散到账号模块）。
- **迁移必须先于代码**：若先上新代码、后跑 0208，`claimSessionOwnership(source='fork')`
  会撞 23514 —— 此时副本消息已 commit，表现为 500 + 一个可访问但无登记行的副本。
  生产走 backend 启动时 `alembic upgrade head`，顺序天然正确；手工发布须先迁移。
