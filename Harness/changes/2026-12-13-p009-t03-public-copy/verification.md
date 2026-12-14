# P0-09 T03 验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p009`
（专用 scratch 库，Alembic `upgrade head`；每条命令独立进程、串行执行）。
`TEST_NEO4J_URI=bolt://localhost:7688`（隔离 Neo4j 实例）。

## 1. RED（修复前，证明缺陷真实存在）

```
.venv/bin/python -m pytest app/tests/integration/test_p0_09_t03_public_example.py -q
5 failed, 2 passed
```

| 用例 | 修复前实测 | 含义 |
|---|---|---|
| `test_public_copy_rejects_write_for_normal_user` | `404 数据源 1 不存在`（守卫放行，请求抵达业务层） | 任意用户可向公共副本续问 |
| `test_public_copy_rejects_delete_for_normal_user` | **`204`**，消息行被删 | **公共副本可被任意用户销毁** |
| `test_fork_creates_personal_copy_and_allows_continue` | 404（端点不存在） | 无「续问生成个人副本」能力 |
| `test_fork_requires_ownership_of_source` | 404 | 同上 |
| `test_admin_access_to_unowned_session_is_audited` | `SESSION_ACCESS` 行数 0 | 无主正文被管理员读取不留痕 |

通过的两条是既有行为（公共副本可读、无主会话对普通用户 403）—— 作为防回归基线。

## 2. GREEN（修复后）

```
.venv/bin/python -m pytest app/tests/integration/test_p0_09_t03_public_example.py -q
19 passed in 15.95s
```

19 条覆盖：
1. 公共副本任意登录用户可读（防回归）
2. 普通用户向公共副本续问 → 403（detail 含「只读」），消息数不变
3. 普通用户删除公共副本 → 403，消息数不变
4. **管理员**删除 / 续问公共副本同样 403（公共资产对所有人只读），零副作用
5. fork 生成 `fork-` 前缀新会话，条数一致，**原件不变**，副本归本人（他人读 403），
   且归属登记 `source == 'fork'`（否则 0208 的约束放宽与来源区分都无人验证）
6. fork 他人私有会话 → 403
7. fork 本人会话 → 200，副本独立
8. 管理员 fork 他人会话 → 403（先证明管理员能读 200，避免 403 来自「非管理员」）
9. 管理员 fork 无主会话 → 403（同上先证明可读）
10. 管理员 fork 公共副本 → 200
11. 管理员读**混合归属**会话（owners={alice, admin}）→ 写一条审计，且 fork → 403
12. fork 无正文会话 → 404（不留空壳）
13. 管理员读无主会话 → 200 且写**恰好一条** `SESSION_ACCESS`，`before_json={"ownerUserId": None}`
14. 管理员读他人会话 → 写恰好一条审计，`ownerUserId` 为真实归属者（防回归）
15. 管理员读公共副本 → **不**产生审计（公共副本不是跨用户私有内容）
16. 无主会话：审计写不进去 ⇒ **503**（fail-closed）
17. 有主会话：审计写不进去 ⇒ 仍 200（best-effort，保持 P0-08 语义）
18. 只有分析假设行的会话 ⇒ 普通用户读假设 403（`hasAnySessionRecord` 并入
    `analysis_hypothesis` / `nl2sql_wiki_trace` 后不再是 fail-open 口径）
19. 普通用户读无主会话 → 403（管理员审计不等于放宽普通用户）

## 3. 迁移 0208

```
alembic heads                 → 0208 (head)     # 单头
alembic downgrade 0207        → exit 0
  pg_constraint: source IN ('claim','backfill','public')
alembic upgrade head          → exit 0
  pg_constraint: source IN ('claim','backfill','public','fork')
```

**带数据的回退**（验证 downgrade 的 `UPDATE` 分支）：

```
INSERT session_ownership(session_id='rt-fork-1', user_id='u1', source='fork', ...)
alembic downgrade 0207        → exit 0
SELECT source ...             → 'claim'   # 来源标签降级，行与归属保留
alembic upgrade head          → exit 0
```

## 4. 回归（每条命令单独进程，同一测试库串行）

| 套件 | 结果 |
|---|---|
| `test_session_guard_api.py` | 25 passed（首轮曾有 1 条 ERROR，单跑与复跑均通过 —— 共享库锁抖动，非回归） |
| `test_p0_08_acceptance.py` | 17 passed |
| `test_p0_08_c05.py` | 7 passed |
| `test_chat_hypothesis.py` | 10 passed（`hasAnySessionRecord` 扩容后复跑） |
| `test_p0_07_acceptance.py` | 11 passed |
| `test_session_api.py` | 5 passed |
| `test_session_export_charts.py` | 19 passed |
| `test_session_message_columns.py` | 4 passed |
| `test_chat_session_state_scope.py` | 3 passed |
| `test_doc_qa_api.py` | 6 passed |
| `test_wiki_api.py` | 38 passed |
| `test_evidence_api.py` | 8 passed |
| `test_research_session_claim.py` | 10 passed |
| `test_route_auth_guard.py` | 4 passed（新路由在 auth 守卫名单内） |

## 5. 静态检查

```
ruff check（新增/新建文件）    → All checks passed
ruff check（既有大文件）       → 仅存量 B008/E702/F401 等风格项，无新增位置
```

## 6. 独立审查（code-reviewer + security-reviewer，Opus/Sonnet）

结论：**无 CRITICAL / HIGH**。采纳并修复的审查发现：

| 级别 | 发现 | 处置 |
|---|---|---|
| MEDIUM | 管理员审计用 `user not in owners`，**混合归属**（管理员曾写入他人会话 ⇒ owners={他人, 管理员}）被当成「自己的」，审计与复制限制都失效 | 改判 `owners != {本人}`（`isSoleOwner`）；新增混合归属用例（审计 1 条 + fork 403） |
| MEDIUM | fork 的复制口径写在路由层，与守卫读口径分家、且事实被加载两次 | 守卫新增 `copy=True` 模式，口径回到单点；路由不再二次 `loadSessionOwnershipFacts` |
| LOW | `write` 文档说反了（`write=True` 不触发认领） | 文档改为「`claim=True` 蕴含 write；write 本身不认领」 |
| LOW | `source='fork'` 无测试断言 | fork 用例断言 `SessionOwnership.source == 'fork'` |
| LOW | 管理员 fork 拒绝用例可能因「管理员角色没被识别」而假绿 | 先断言同一会话管理员 GET 200，再断言 fork 403 |
| LOW | `hasAnySessionRecord` 只数消息/费用/锚点，假设/轨迹行的会话是 fail-open | 并入 `analysis_hypothesis` / `nl2sql_wiki_trace`；新增用例 18 |
| LOW | 无主会话审计是 best-effort ⇒「审计」这一唯一控制可被绕过 | 无主（`ownerRef is None`）审计失败 ⇒ 503；有主保持 best-effort |

明确未采纳 / 记录为后续：

- **fork 未做消息级隔离**：属 T02 范围（`buildExportPayload` 同样不隔离，为存量缺口）。
- **`public-example` 哨兵用户名未预留**：影响仅归属事实展示，写入仍被 `is_public` 拦。
- **审计指纹去重**：管理员触发，非特权风险；量级问题留给运维。

## 7. 未执行 / 需后续

- **前端**：无公共示例 UI（`createPublicExample` 无生产调用点），本期不涉及。
- **T02 交叉**：fork/回放只对 `session_query_state` 的**当前**权限复核；历史消息里
  已固化的失权内容仍属 T02「历史内容一致性」范围（分入口统一可见集合）。
- **审计写放大**：管理员每次访问非本人会话写一条；如需去重窗口属运维决策（见 summary）。

> 🔒 凭据脱敏（2026-12-14 评审要求）：本文档曾含明文测试库连接串；已替换为占位符。
> 实际口令见本地 `backend/.env`（不入库）。轮换决策见下一批交付清单。
