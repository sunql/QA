# 变更：zjth-lock-incident-fix —— 堵死「测试/脚本直连生产 Oracle」路径

- **日期**：2026-12-08
- **作者**：Claude
- **Phase**：Phase 6.x 数据源接入（datasource 管理 / 诊断脚本）
- **状态**：in-review（PR #188 已建，评审 APPROVE，待合并）
- **关联变更**：[2026-12-08 撞库事故溯源](https://github.com/sunql/QA)（同批次，无代码变更）
- **迁移版本**：无（本批零 DDL、零迁移、零生产写）
- **MEMORY**：[qa-system-zjth-account-lock-external](../../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-zjth-account-lock-external.md)

---

## 1. 需求

**背景**：2026-12-08 08:22:49–08:29:30（北京时间；Oracle `unified_audit_trail` 为 UTC），生产 Oracle（`192.168.205.70:1521/X3V71ORA`，账号 `ZJTH`）被连续 **28 次**错误口令登录 ⇒ 触发 Oracle 默认策略（10 次失败锁定）⇒ **生产账号锁死** ⇒ 业务系统全线 `ORA-28000`。

**验收标准**（用户视角、可测量）：

1. 测试**不可能**发起任何真实 Oracle 连接 ⇒ 即使有人把生产主机写回测试 payload，也连不出去；
2. 任何试图写死生产主机/账号的源码改动**在 CI 阶段就红**；
3. 诊断脚本与 seed 脚本的连接参数**只有一个事实源**（`data_source` 行）⇒ 账号轮换后脚本自动跟上，不存在陈旧口令；
4. 生产侧口令更新后，**不重启进程**就不会继续用旧口令失败登录（至少要能被明确告知）。

## 2. 设计评审（根因 + 修复方案）

事故是**三重巧合**叠加：

| # | 条件 | 代码事实 |
|---|---|---|
| ① | **测试连生产库** | `test_datasource_api.py` 的 `CREATE_PAYLOAD` 写的是生产主机 + 生产账号 + 假口令 |
| ② | **探测静默失败** | `_probeServerVersion` 失败只记 warning、**不阻断** ⇒ 测试**全部照常通过**，无任何信号 |
| ③ | **host 白名单为空** | `_validateHost` 读 `DATASOURCE_HOST_ALLOWLIST`，测试环境未设 ⇒ 空 allowlist = 全放行 |

触发命令：某会话 08:20:26 跑 `pytest app/tests/integration/test_datasource_{visible_roles,audit}.py app/tests/integration/test_menu_config_service.py app/tests/integration/test_datasource_api.py` —— 前三个文件各需 30–60 秒建 schema + TRUNCATE ⇒ **08:22:49 正好进入** `test_datasource_api.py` ⇒ 每个 create/update 用例一次失败登录，间隔 1–2 秒 ⇒ 28 次。

候选方案对比：

| 方案 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| **A** | 只把测试 payload 的主机换成不可达地址 | 改动最小 | ❌ **否决**：仍会真发连接并等超时（实测集成测试 20s → 10+min），且**仍是一次真实登录尝试** |
| **B** | 逐文件 monkeypatch `datasource_service.build_adapter` | 局部可控 | ❌ **否决**：`from ... import build_adapter` 产生**独立绑定**，`business_db_pool.get_adapter` 走的是另一个模块的全局 ⇒ 只挡一条路（复审实测确认） |
| **C** | **conftest session 级 fixture 禁 `oracledb.connect*`** + AST 守卫 + 参数单一事实源 | 覆盖全部连接路径 + 源码层拦截 | ✅ **采纳** |

**最终决定**：C 方案，三层防线（见 §5）。

## 3. 数据模型变更

**无**。本批零 DDL、零迁移、零 ORM 改动、零生产写。

## 4. 接口契约变更

**无对外 API 变更**。既有端点的**参数校验收紧**（原先静默接受非法值）：

| 端点 | 变化 |
|---|---|
| `GET /api/v1/admin/wiki-links/linkables` | `type` 由 `str` 收紧为 `Literal["class","property","metric"]`（非法值 422，此前静默 200 `[]`）；`limit` 加 `ge=1, le=200`；`q` 加 `max_length=100` |

`PATCH /api/v1/admin/wiki-links/{id}` 的契约**未变**（此前已存在且已实现，本批只补 UI 入口相关的脚本侧行为）。

## 5. 实现要点

### 5.1 三层防线

| 层 | 文件 | 机制 |
|---|---|---|
| **① 物理阻断** | `backend/app/tests/conftest.py` | session 级 autouse fixture monkeypatch `oracledb.connect` / `connect_async` ⇒ **任何**测试都连不出去。`business_db_pool` 是模块级 `import oracledb`，属性查找在调用时 ⇒ 全局生效，覆盖 `get_adapter` / `schema_introspection` / `chat_service` / 各 evaluator 全部连接路径 |
| **② 源码拦截** | `backend/app/tests/unit/test_no_production_host_in_tests.py`（新增） | AST 守卫：测试目录禁引用生产主机 IP；脚本禁硬编码生产账号 |
| **③ 参数单一事实源** | `backend/scripts/oracle_conn.py`（新增） | 连接参数一律从 `data_source` 行取（Fernet 解密口令）⇒ 账号轮换后自动跟上 |

### 5.2 AST 守卫的判定口径（关键：必须覆盖多种书写形态）

首版守卫**对事故同源形态全漏网**（复审实测）：`DSN = "192.168.205.70:1521/X"`（三个诊断脚本的原始写法）、`USER = "ZJTH"`、kwargs、tuple 值、大小写变体全都没抓到；且自检用例是**复制**匹配逻辑 ⇒ 重构后守卫失效而自检仍绿。

修正后：

- **IP 判定**：抽 IP token + 网段前缀 + **常量折叠**（`"a" + "b"`）+ **f-string 片段** + **bytes 字面量**；
- **账号判定**：`dict`/`kwargs` 的账号类 key（`username`/`user`/…）+ **变量赋值**（`ast.Assign` / `ast.AnnAssign` / `self.attr` / `cfg["k"]` / 位置参数），且**变量名含 schema/owner 时豁免**（`schemaName="THBI"` 是 schema 名不是账号）；
- **自检调用守卫自己的实现**（不是复制），并对**生产 IP 常量做独立 oracle 断言**（否则常量被改坏时守卫静默失效 —— 复审 12 项变异测试里唯一逃逸的就是常量本身）；
- **主机/账号两份显式白名单**，条目必须写明理由（比"扫不到所以看不见"更可控）。

### 5.3 其它改动

- `backend/app/tests/integration/test_datasource_api.py` / `test_datasource_schema_api.py`：生产主机 → RFC 5737 保留网段 `192.0.2.70`；生产账号 → `PROBE_OWNER`（⚠️ 必须是**合法 Oracle owner 格式**：`schema_introspection_service._oracleOwner` 会把 username 大写并做字符白名单校验，`probe-user` 会被 422 拒）。
- `backend/scripts/oracle_{schema_dump,keytable_schema,receipt_schema}.py`：去硬编码 `USER = "ZJTH"` 与 `ORACLE_PASSWORD`（⚠️ 与 `.env` 的 `ORACLE_ZJTH_PASSWORD` **不同名** ⇒ 要么跑不起来，要么手工 export 旧口令 → 错密码登录）⇒ 改用 `oracle_conn.openOracleConnByName()`，默认**按名字**查数据源（写死 `id=1` 是错的）。
- `backend/scripts/seed_oracle_datasource.py`：去硬编码账号；更新路径**只传 password + 回填 oracleVersion**（不传版本且库里版本为空 ⇒ 会触发一次生产真探测；且库里无版本时**直接中止**）。
- `backend/scripts/smoke_phase5_join.py`：文档里去掉生产 IP。

## 6. 测试

| 文件 | 用例数 | 关键场景 |
|---|---|---|
| `backend/app/tests/unit/test_no_production_host_in_tests.py`（新增） | 9 | IP 六种形态全 HIT；账号九种形态全 HIT；`schemaName` 不误报；**独立 oracle 断言常量未被改坏**；扫描集合非空；白名单条目存在且写明理由 |
| `backend/app/tests/unit/test_oracle_conn_params.py`（新增） | 6 | 参数逐字来自该行；口令解密正确；类型/停用/空口令 fail-fast；行不存在抛 `LookupError`；`repr` 不含明文口令 |
| `backend/app/tests/integration/test_datasource_api.py` | 16 | 既有 CRUD 契约（主机/账号改假值后仍全绿） |
| `backend/app/tests/integration/test_datasource_schema_api.py` | 8 | 既有 schema 内省契约 |

**守卫实战首功（CI 归因中发现）**：merge-gate 判「净新增 8 条」⇒ 追因发现
`test_schema_introspect_job_{api,endpoints}.py` 的 payload POST 会触发 service 层
``_probeServerVersion`` 真调一次 ``oracledb.connect``（host 是假的 ⇒ 基线上静默失败
没人看见；全局禁令拦下、事后计数器让它在 teardown 显形）⇒ **正是「测试试图连库却
无信号」被防线抓住的实证**。处置：两个文件补 autouse fixture patch
``datasource_service.build_adapter``（与 test_datasource_api.py 同款）⇒ 8/8 干净通过。

**实测**：

```
定向集合（6 文件）                              47 passed, exit 0
全部 Oracle 相关单测（7 文件）                 176 passed
```

**既有红基线核对**：`app/tests/unit/test_datasource_pool.py` → **2 failed / 117 passed**，失败点 `SET TRANSACTION READ ONLY` vs `ALTER SESSION SET READ ONLY` ⇒ `origin/main` 上即红（本 PR **未触碰** `business_db_pool.py` 与该测试文件）⇒ **净新增失败 0**。

**变异测试**（复审在 /tmp 副本实测）：12 项变异 **11 杀 1 漏**（漏的是常量自指 ⇒ 已用独立 oracle 断言补上）。

**覆盖率**：新增两文件 100%（守卫与 helper 的每条分支都被自检/失败路径用例覆盖）。

## 7. 安全审查

**已触发 `security-reviewer`**（首轮）：CRITICAL 0 / HIGH 0 / MEDIUM 0 / LOW 4。处置：

| LOW | 处置 |
|---|---|
| 通配符未转义（既有） | ✅ 本批修：`ilike` 传 `escape=` + 转义 `%`/`_`/`\` |
| 页面检索端点非 admin-only（既有） | ⚠️ **用户决定不改**（`/wiki/pages/search` 保持任意已登录用户可搜） |
| PATCH 写路径无审计（既有） | 记录挂账，本批不改 |
| 非 admin 403 回归缺失 | ✅ 本批补：`linkables` / `PATCH` 各一条 403 用例 |

**`code-reviewer` 两轮**：首轮 4 个 HIGH + 8 个 MEDIUM；本轮（复审）**0 CRITICAL / 0 HIGH / APPROVE**，7 个 MEDIUM 中 5 条已在合入前处理（独立 oracle、账号规则补 5 类形态、payload 账号改假值、三脚本公共段下沉、summary 按本规范重写）。

**口令管理结论**：正式口令**只放 `backend/.env`**（已 gitignore + dockerignore 排除）⇒ **绝不进任何被 git 跟踪的文件**，尤其**测试文件**（测试用真口令连生产库比失败登录更危险：会登录成功、可能改数据、留下"成功"审计）。`.env` 里的 `ORACLE_ZJTH_PASSWORD` 长度只有 6，**多半是过期值** ⇒ 必须先跟 DBA 确认当前正式密码。

## 8. 部署验证

**本 PR 不部署**（用户决定：只合代码）。

**生产侧运维处置（须按序执行）**：

```bash
# ① 先更新 data_source 行的密码（**必须走应用层**，SQL 明文塞 password_encrypted
#    会写入非法密文）；确认哪一行是 ZJTH：
docker exec qa-postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT id, name, username, host, port, database_name, is_active, updated_time
   FROM data_source WHERE type='oracle';"

# ② 更新完密码后**立刻重启后端**（get_adapter 按 datasourceId 缓存 adapter 含解密口令，
#    不重启就一直用旧口令 ⇒ 每次查询都是一次失败登录）：
docker restart qa-backend
docker restart qa-document-worker 2>/dev/null

# ③ 重启后确认没有继续失败登录（空 = 干净）：
docker logs qa-backend --since 10m | grep -iE "ORA-01017|ORA-28000|版本探测失败|连接测试失败" | tail -20
```

⚠️ **顺序不能反**：先重启、后改密码 ⇒ 重启后第一次查询仍用旧口令 ⇒ 又是一次失败登录；连续 10 次就又锁了。
⚠️ **重启前不要**在生产点管理页的「测试连接」——那也是一次真登录。
⚠️ 2026-12-08 08:22 之前，本 PR 尚未合入 ⇒ 生产跑的仍是老代码（seed 脚本会把账号覆盖回 ZJTH）。**合入后**该风险消除。

## 9. 关联

- **设计稿**：本变更无独立设计稿（Bug fix，根因分析见 §2）
- **Wiki**：[Harness/wiki/operations-runbook.md](../../wiki/operations-runbook.md) —— 新增「测试/脚本不得直连生产 Oracle」运行约束段
- **Rules**：[Harness/rules/变更记录强制规范.md](../../rules/变更记录强制规范.md)（本文件按其 9 段模板编写）
- **Memory**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-zjth-account-lock-external.md`
- **关联变更（predecessor / successor）**：无 predecessor；本批是 2026-12-08 撞库事故的唯一代码侧修复
- **PR**：https://github.com/sunql/QA/pull/188
