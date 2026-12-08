# ZJTH 账号锁死事故（2026-12-08 08:22–08:29）—— 根因修复

- **日期**：2026-12-08
- **分支**：`fix/no-production-host-in-tests`
- **边界**：零 DDL、零迁移、零生产写；不修改召回/注入语义

## 事故

生产 Oracle（`192.168.205.70:1521/X3V71ORA`，账号 `ZJTH`）在 2026-12-08 08:22:49–08:29:30（北京时间，Oracle `unified_audit_trail` 为 UTC）被连续 **28 次**错误口令登录 ⇒ 触发 Oracle 默认策略（10 次失败锁定）⇒ 账号锁死 ⇒ 业务系统全线 `ORA-28000`。

## 根因

`backend/app/tests/integration/test_datasource_api.py` 的 `CREATE_PAYLOAD` 写的是**生产连接参数 + 假口令**：

```python
CREATE_PAYLOAD = {
    "name": "ZJTH-Oracle", "type": "oracle",
    "host": "192.168.205.70",     # ← 生产主机
    "port": 1521, "databaseName": "X3V71ORA",
    "username": "ZJTH",          # ← 生产账号
    "password": "secret",        # ← 假口令
}
```

`POST/PUT /api/v1/datasources` 内部会调 `_probeServerVersion`（`datasource_service.py` create/update 路径），它 **真连一次** `oracledb.connect_async(user=ZJTH, password="secret")` ⇒ 每次 = 1 次失败登录。

三重巧合叠加成事故：

1. **测试连生产库** —— payload 写真实主机；
2. **探测静默失败** —— `_probeServerVersion` 失败只记 warning、不阻断 ⇒ **测试全部照常通过**，没有任何信号提示它在打生产库；
3. **host 白名单为空** —— `_validateHost` 读 `DATASOURCE_HOST_ALLOWLIST`，测试环境未设 ⇒ 空 allowlist = 全放行。

触发时机：某会话在 08:20:26 跑了

```
pytest app/tests/integration/test_datasource_visible_roles.py
       app/tests/integration/test_datasource_audit.py
       app/tests/integration/test_menu_config_service.py
       app/tests/integration/test_datasource_api.py -q
```

前三个文件跑完（每个要建 schema + TRUNCATE，30–60 秒）⇒ 08:22:49 进入 `test_datasource_api.py` ⇒ 每个 create/update 用例一次失败登录，间隔 1–2 秒 ⇒ 28 次。

## 同源风险（本次一并消除）

| 位置 | 问题 | 修法 |
|---|---|---|
| `backend/scripts/seed_oracle_datasource.py` | 硬编码 `"username": "ZJTH"` + 幂等 PUT 带全量 payload ⇒ **把库里已改过的账号覆盖回 ZJTH** | 更新路径**只传 password**；连接参数改为 env 注入且仅首次创建需要 |
| `backend/scripts/oracle_schema_dump.py` / `oracle_keytable_schema.py` / `oracle_receipt_schema.py` | 硬编码 `USER = "ZJTH"` + 读 `ORACLE_PASSWORD`（**与 `.env` 的 `ORACLE_ZJTH_PASSWORD` 不同名**）⇒ 要么跑不起来，要么手工 export 旧口令 → 错密码连生产库 | 改为从 `data_source` 行取（`scripts/oracle_conn.py`），口令是 Fernet 密文解密 ⇒ 账号轮换后自动跟上 |
| `backend/app/tests/integration/test_datasource_schema_api.py` | 同样写真实主机 | 同下 |

## 改动清单

| 文件 | 改动 |
|---|---|
| `backend/app/tests/unit/test_no_production_host_in_tests.py`（新增） | **AST 守卫**：① `backend/app/tests/` 下不得出现生产主机 IP 字面量；② `backend/scripts/` 下不得硬编码生产连接账号（`{"username": "ZJTH"}` 形态）。含自检用例（防空集假绿）与路径存在性断言 |
| `backend/scripts/oracle_conn.py`（新增） | `loadOracleConnParams(session, datasourceId)` —— 从 `data_source` 行取 host/port/service/username + 解密口令；`OracleConnParams.dsn` 供 oracledb 用 |
| `backend/app/tests/unit/test_oracle_conn_params.py`（新增） | helper 单测：参数逐字来自该行、口令解密正确、行不存在时报 `LookupError` |
| `backend/app/tests/integration/test_datasource_api.py` / `test_datasource_schema_api.py` | 生产主机 → `192.0.2.70`（RFC 5737 保留测试网段） |
| `backend/scripts/seed_oracle_datasource.py` | 去硬编码账号；更新路径只传 password；首次创建需 env 提供连接参数 |
| `backend/scripts/oracle_{schema_dump,keytable_schema,receipt_schema}.py` | 连接参数改从 `data_source` 取；支持 `--datasource-id` |
| `.env.example` | 补 Oracle 键说明（值留空模板）+ 事故告警注释 |

## 为什么用 AST 而非正则

仓库既有约定「源码级守卫用 AST 别用正则」：正则会被**自己写的注释/文档字符串**命中（假红），而字面量不出现时又可能空集假绿。守卫文件自身用字符串拼接构造被禁字面量，避免自我命中。

## 三层防线

1. **测试侧**：AST 守卫禁止测试引用生产主机；
2. **脚本侧**：AST 守卫禁止硬编码生产账号 + 连接参数统一从 `data_source` 取（单一事实源）；
3. **探测侧**：`_probeServerVersion` 失败只记 warning、不阻断 —— **这是有意设计**（探测不该阻断数据源保存），因此前两层是唯一暴露手段，故守卫必须进 CI。

## 运维处置（不在本批）

1. DBA 解锁：`ALTER USER ZJTH ACCOUNT UNLOCK;`
2. 轮换口令后**更新 `data_source` 行**并**重启应用进程** —— `get_adapter`（`business_db_pool.py`）按 datasourceId 缓存 adapter（含解密后的口令），不重启就一直用旧口令。
3. 在此之前**禁止**跑 `test_datasource_api.py` / `test_datasource_schema_api.py`，也别在管理页点「测试连接」（那也是一次真登录）。

## 遗留挂账

- `get_adapter` 的口令缓存无失效机制：口令轮换后不重启进程会持续用旧口令（建议后续加 TTL 或按 `updated_time` 失效）。
- `_probeServerVersion` 对**任何**可达主机都会真连（包括误配的地址）；可考虑增加「探测失败次数」熔断，避免任何原因导致的连续失败登录把账号锁死。
- `DATASOURCE_HOST_ALLOWLIST` 在测试环境未设（空 = 全放行）；CI 侧可显式设置为拒绝清单作为第二道防线。
