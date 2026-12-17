---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/session_guard.py
  - backend/app/services/session_ownership_service.py
  - backend/app/services/session_fork_service.py
  - backend/app/services/history_visibility.py
  - backend/app/services/session_ownership_backfill_service.py
  - Harness/changes/2026-12-16-v13-d06-p0-08/summary.md
  - Harness/changes/2026-12-15-p0-08-batch1/summary.md
  - Harness/changes/2026-12-12-p008-phase-a/summary.md
tags:
  - session
  - ownership
  - acl
  - governance
  - audit
---

# 会话归属与治理读取（Session Ownership & Governance Read）

一句话：**会话归属** = 「这个 sessionId 归谁」，由登记表 ∪ 消息行归属标记合并求值；
**治理读取** = 管理员跨用户读无主 / 他人会话的唯一授权例外，必须留审计，且**只读**。

- 变更记录：[2026-12-16-v13-d06-p0-08](../changes/2026-12-16-v13-d06-p0-08/summary.md)（V1.3 D06）
- 前序：[2026-12-15-p0-08-batch1](../changes/2026-12-15-p0-08-batch1/summary.md)（V1.2 P0-08）·[2026-12-12-p008-phase-a](../changes/2026-12-12-p008-phase-a/summary.md)（P0-08 首版）
- 相关：[数据权限](data-permission.md)（表级 ACL）·[审计日志系统](audit-log-system.md)

## 归属事实源

`session_ownership_service.loadSessionOwnershipFacts` 取**并集**：

| 来源 | 内容 |
|---|---|
| `session_ownership` 登记表 | 新会话原子认领（`claim`）/ 批次回填（`backfill`）/ 公共示例（`public`）/ 个人副本（`fork`） |
| `session_message.user_id` | 服务端写入口逐条打标（0047 起） |
| 「有记录」判定 | 消息 / 费用台账 / 追问锚点 / 分析假设 / Wiki 轨迹**任一**表有行 ⇒ 算有记录 |

并集出现 **>1 个归属者** ⇒ 冲突态（读 / 写一律拒绝）；**有记录但 0 个归属者** ⇒
历史无主（隔离，不自动认领）；**完全无记录** ⇒ 全新会话（读路径空结果语义，
写路径原子认领）。

## 四类主体 × 六个操作

守卫在 `api/v1/session_guard.py::assertSessionOwnership`，被 6 个端点共用
（messages / usage / usage-list / export.pdf / fork / delete）+ chat / doc_qa /
wiki_qa / evidences 写读入口。

| 主体 | 读（详情 / 导出 / 用量 / 证据） | 写（续问 / 复制 / 删除） | 审计 |
|---|---|---|---|
| 普通用户 · 本人 | 放行（再叠当前数据权限复核 + 逐条可见性） | 放行 | — |
| 普通用户 · 他人 / 混合 / 无主 | **拒绝**（403 / 422，detail 中性不回显归属者） | **拒绝**，且**不自动认领** | — |
| 普通管理员（`admin`） | 放行（治理排障） | **拒绝**（只读治理通道） | 每次跨用户访问写一条 `SESSION_ACCESS`（独立短会话提交） |
| 治理授权（独立角色） | **未批准**（T05 待决 ⇒ 不新增角色、不新增判定分支） | 同上 | — |

公共示例副本（`session_ownership.is_public`）：**读**（含导出 / 复制）对任意登录用户
放行；**写 / 删除 / 续问**一律拒绝（想接着问先 `POST /sessions/{id}/fork` 成本人副本）。

### 管理员为什么只读（D06 / V1.3）

治理排障只需**读**。管理员一旦往他人 / 无主会话写内容：

- 该会话归属变成**混合所有者**（`owners = {原属主, 管理员}`）⇒ 冲突态下**原属主
  自己**也读不到自己的会话（详情 / 复制 / 续问 / 导出全 403）⇒ 归属者被一次
  治理排障锁死；
- 无主会话则永久失去回填 / 认领路径（既成混合态，回填分类恒为 `conflict`）。

⇒ 管理员保留**只读**治理通道（读取照旧写审计），写入 / 复制 / 删除一律拒绝。
同源先例：`session_claim.py`（研究会话「归属守卫不绕过 admin，避免 admin 误写
他人会话」）。

## 审计 fail-closed 的口径

| 场景 | 审计写失败时 |
|---|---|
| 管理员读**无主**会话 | **503**（`MSG_SESSION_AUDIT_UNAVAILABLE`）—— 这条审计就是管理员可读的唯一依据 ⇒ 写不进去就不放行 |
| 管理员读**有主**会话 | 放行（授权依据是 admin 角色，审计只是留痕）；写失败记日志不阻断排障 |

普通用户被拒不写审计（避免审计噪音掩盖真实越权尝试）。

## 可见集合的已知差异（列表层 vs 详情层）

1. **混合归属会话**出现在本人列表里（列表按**本人行**过滤），但对**所有**归属者
   详情 / 复制 / 续问 / 导出都是 403 ⇒ 列表可见 ⊅ 详情可见。预览**只用本人那半截**
   （PR #204 `t03` 口径），不跨归属者。
2. **公共示例副本**对任意登录用户可读，但**不出现在任何普通用户列表**里
   （`createPublicExample` 目前只有服务层入口，没有生产 HTTP 入口与列表端点）。

## 相关条目

- [[数据权限]]（表级 ACL；会话读的二次授权依赖它）
- [[审计日志系统]]（`SESSION_ACCESS` 动作）
- [[数据模型]]（`session_ownership` / `session_ownership_backfill_batch` / `session_ownership_backfill_item`）
