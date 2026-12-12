# P0-06 测试与发布基线 —— 验收 summary

- **日期**：2026-12-11 ~ 2026-12-12
- **范围**：backend unit / integration 测试基线 + merge-gate 核心集合门禁 + 发版判据
- **方案 SSOT**：[design.md](./design.md) · [plan.md](./plan.md)
- **失败面台账（SSOT）**：[failures.md](./failures.md)
- **核心集合与门禁**：[core-set.md](./core-set.md)

## 1. 交付了什么

### 1.1 核心集合定义 + 门禁（判据可执行）

| 产出 | 位置 |
|---|---|
| 核心集合定义（9 jobs + 34 core integration 套件 + 判定策略） | `.github/ci-core-test-set.json` |
| 核心集合检查器（核心 job 不得缺失/未跑完；核心套件文件不得删改） | `.github/scripts/check_core_test_set.py` |
| 环境红白名单（28 条：6 SECRET_KEY + 22 MinIO） | `.github/ci-known-flaky-tests.json` |
| merge-gate 扩展到 main 直推（`push` + `head_branch == main`） | `.github/workflows/merge-gate.yml` |
| CI 相关面清单（改判据必须人工仲裁） | `backend/app/utils/ci_surface.py` + `.github/CODEOWNERS` |

**核心集合 = backend unit 全部分片 + ACL/导出/守卫 integration 套件 + frontend 全量**
（用户裁决 2026-12-11）。

### 1.2 判定模式两档

| 模式 | 语义 | 状态 |
|---|---|---|
| `no-net-new-red-against-baseline` | 净新增失败 = 0 + 核心集合不得被静默缩小 | **当前默认（已启用）** |
| `absolute` | 核心集合内**任何**失败 ⇒ 红（白名单环境红除外） | 机制已实现 + 已补覆盖；**待切**（前置见 §4） |

### 1.3 既有红清理（本次的主体）

CI run `48801447974` 的 80 条 integration 失败 + 20 条 unit shard3 失败**逐条对账完**：

| 类别 | 条数 | 处置 |
|---|---:|---|
| MinIO 环境红（CI 无 `MINIO_ENDPOINT`） | 22 | 白名单登记（本地带 MinIO 时全绿） |
| 已被前几批提交修掉 | 60 | 本地复跑全绿 |
| **第二轮「陈旧夹具」根因 S6–S12** | 13 | `e3b4448e` + `effaac08` |
| **第三轮 CI run 剩余 5 条** | 5 | `effaac08` |
| **第四轮 unit shard3 14 条**（1 DTO 健壮性 + 2 守卫误报 + 6 陈旧期望 + 5 修正） | 14 | `5a44517f` |
| **absolute 模式判据零覆盖** | — | `ad3c69c0` |

## 2. 唯一的生产代码改动：DTO 健壮性（1 个）

**`DataSourceRead.table_acl_enabled` 收到 `None` ⇒ pydantic `bool_type` ⇒ 500。**

⚠️ **可达性更正（2026-12-12 代码评审）**：这条**不是生产路径上的 500** ——
`None` 只可能来自**尚未 flush 的内存 `DataSource` 实例**（SQLAlchemy 的列默认值
在 flush 时才落到实例上）。生产的唯一构造路径
（`datasource_service.create`）在 `session.flush()` 之后才返回，且该列
`NOT NULL` ⇒ **生产永远读不到 `None`**。
⇒ 准确的说法是：**测试夹具层的 DTO 校验错**（修好了 2 条 unit 红）+ 一处
防御性加固，不是「生产 500」。

- **根因**：SQLAlchemy 的列默认值在 **flush 时**才落到实例上 ⇒ 未 flush 的内存
  `DataSource` 实例该属性是 `None`；而 pydantic 的 `Field(default=False)` 只在属性
  **缺失**时生效（存在且为 None 直接报错）。
- **修法**：加 `before` validator 按 DB 的 `NOT NULL DEFAULT false`（0201 迁移）
  读作 False。**不是**猜成 True —— 那会让 ACL 意外收紧。
- **安全复核**：全部 ACL 判定点（`data_access_guard` / `data_permission` /
  `agent_tools_nl2sql` / `recall_datasource_filter`）都**直接读 ORM 属性**、
  不经 DTO ⇒ DTO 改动不触碰 fail-closed 判定。**无安全回归。**

## 3. 修掉的守卫误报（2 个 —— 假红比假绿更贵）

| 守卫 | 原判据 | 误报什么 | 新判据 |
|---|---|---|---|
| `test_no_sqlite_fallback` | `grep -r "sqlite" app/tests/` **判词** | 散文里声明禁令（"禁止 sqlite 内存库"）、反向用例（`dialect="sqlite"`、断言 sqlite DSN 被拒） | **AST 判定真实语法节点**：sqlite 模块导入 / `sqlite3.connect` / 建库入口收 sqlite DSN（含 `sqlite+aiosqlite://` 与限定名调用） |
| `test_orm_check_constraints` | 拿 DB 全部约束 vs ORM 全部约束 | 迁移自带、**无 ORM 模型**的本地表（0158 的 journal） | 只比对 **ORM 建模了的表**；表级那一半由**同文件新增的配套守卫**接手 |

⇒ 两条都配了**变异反证**（真造违规 ⇒ 守卫必须转红），实测均转红 ⇒ 断言不是
空集恒真。

## 4. `absolute` 已落地（2026-12-12 验证通过）

`core-set.md` §2.3/§2.4 的四步闸门，**全部达成**：

| 步 | 状态 | 证据 |
|---|---|---|
| ① 判据本身有覆盖（absolute 路径被测） | ✅ | `ad3c69c0`（5 条 + 变异反证） |
| ② 闸门脚本改动受仲裁保护 | ✅ | `.github/scripts/` 进 CI 相关面 + 反向守卫 |
| ③ 有一轮**所有分片都跑完**的 CI run 作基线 | ✅ | `48907934494`（9/9 completed，0 cancelled） |
| ④ 核心集合零红 | ✅ | run `48914631671` + merge-gate `48920043893`：`tool_exit_code=0`、`core_check_exit_code=0`、核心集合检查「**判定模式：absolute** ⇒ **结果：OK**」 |

⚠️ **三者缺一不可**（此前从未同时成立）：
① **一次推完**（连推 ⇒ `cancel-in-progress` ⇒ 每轮都有 cancelled 分片 ⇒
   闸门恒判 UNUSABLE_JOBS）；
② **给足 job 上限**（unit 40 分钟 → 90 分钟；cancelled 的分片失败集合为空 ⇒
   既掩盖真实红、又让对差不成立）；
③ **判据换成 absolute**（相对基线不新增 —— 基线自身会漂移）。

## 5. 方法论沉淀（可复用）

| 教训 | 出处 |
|---|---|
| **断言打到哪儿**比**断言值对不对**更先决定用例有没有价值（mock 点失效 ⇒ 恒 0；降级改写 ⇒ 400 变 200） | failures.md §7（S6/S9） |
| **失败分类要落到「这条断言有没有真的跑到它想验的代码」**，不能只看「产品行为对不对」 | failures.md §7.8 |
| **判别顺序固定**：① 查实现的意图注释/提交说明 → ② 生产行为对 ⇒ 改断言；③ 生产行为错 ⇒ 改代码 + 补回归测试 | failures.md §9.3 |
| **守卫的判据必须落到「它要防的那件事」**（词面/存在性 ⇒ 持续假红 ⇒ 人开始忽略守卫） | failures.md §9.4、§11 |
| **cancelled 的分片不是「无失败」，是「无基线」** | failures.md §10 |
| 本地全量 integration 与本地栈共用 Milvus ⇒ flush 配额争用 ⇒ 卡死；**本地全量不是可靠信号** | failures.md §11.5 |

## 6. 验证证据

| 项 | 结果 |
|---|---|
| unit shard3 全量 | **2864 passed / 0 failed**（26 分钟，独立库 `qa_metadata_test_unit14`） |
| 改动的 9 个 unit 文件 | 全绿 |
| 改动的 5+ 个 integration 文件 | 全绿 |
| datasource 集成测试（覆盖 DTO 改动） | 42 passed |
| 变异反证 × 4 | sqlite 守卫 / absolute 判定 / CHECK 表级守卫 / ORM 表达式守卫 —— **均转红** |
| CI run（最终） | `48914631671`：**9/9 job completed，0 个 cancelled**；unit 0/1/2 全绿；失败面 = 6 条 SECRET_KEY + 29 条 MinIO（**零真红**） |
| merge-gate（最终） | `48920043893`：**success** —— `tool_exit_code=0`、`core_check_exit_code=0`、核心集合检查「**判定模式：absolute ⇒ 结果：OK**」 |

## 7. 与发版的关系（T6）

本批**不涉及发版**（只改测试与 CI 判据，无生产代码行为变更 —— 唯一的生产改动是
`DataSourceRead` 的 None 容错 —— **唯一的生产代码改动**；属 DTO 健壮性加固
（可达性见 §2 的更正：生产路径读不到 `None`）。最近三次发版 runbook（不重做演练）：

| 发版 | runbook | 与本批的关系 |
|---|---|---|
| `1208-docpipe01` | [runbook.md](../2026-12-08-release-1208-docpipe01/runbook.md) · [summary.md](../2026-12-08-release-1208-docpipe01/summary.md) | 文档管线全量；其 integration 分片失败面是本批台账的起点 |
| `1209-onto01` | [runbook.md](../2026-12-09-release-1209-onto01/runbook.md) · [summary.md](../2026-12-09-release-1209-onto01/summary.md) | 本体知识增强；开关默认关 |
| `1210-perm01` | [runbook.md](../2026-12-10-release-1210-perm01/runbook.md) · [summary.md](../2026-12-10-release-1210-perm01/summary.md) | 数据表权限（0201/0202）；本批修的 `table_acl_enabled` DTO 缺陷属该特性 |

⇒ **下一批发版的前置**：本批的 CI 判据先落地（`absolute` 切完 + 一轮零红），
再谈下一次发版；否则发版后的回归与否没有可信判据。
