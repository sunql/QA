# 凭据轮换决策（V1.2 批次 1 遗留项）

> 2026-12-15 · 状态：**待负责人拍板**（本文件只备材料与判据，不代决、不代跑）

## 0. 一句话结论（建议）

**除「provider 侧的旧 LLM/embedding key」外，其余凭据本轮都不轮换。**
`SECRET_KEY` **绝对不轮换**（Fernet 主密钥，存量密文永久不可解风险）；
PG / Neo4j / MinIO 口令在**不换机、不迁移**的前提下无外部暴露面，轮换收益 ≈ 0、风险 > 0。

---

## 1. 事实基础（已实测，来源见 §5）

| 凭据 | 存在哪 | 被什么加密/依赖 | 泄露面 | 本轮建议 |
|---|---|---|---|---|
| `SECRET_KEY` | `docker/.env` | **Fernet 主密钥**：`data_source.password_encrypted`（5 个数据源口令，含 THBI Oracle 19c）、`llm_config.api_key_encrypted`（6 把）、`embedding_provider.api_key_encrypted`（1 把） | 历史 6 个 backend 镜像烤进了 `.env`（**已于 2026-10-22 全部删除**，镜像从未 push/save/拷出本机） | **绝不轮换** |
| 旧 6 把 LLM key + 1 把 embedding key | provider 侧（OpenAI / Azure / DeepSeek / Qwen / 本地 embedding） | 存于 DB 密文列，用 `SECRET_KEY` 解 | **仍然有效**（用户在 provider 侧的凭据） | **待用户在 provider 后台吊销/轮换**（真正的收口动作） |
| `POSTGRES_PASSWORD` | `docker/.env` | PG 实例内认证；`DATABASE_URL` 里含同一口令 | 仅本机/内网 | 可换，但**无必要**；换则必须同步改 `DATABASE_URL` |
| `NEO4J_PASSWORD` | `docker/.env` | Neo4j 认证，**口令写在数据卷** `neo4j_data` | 本机/内网 | 不换（改口令还要改卷内配置，改错连不上自己的图） |
| `MINIO_ROOT_USER/PASSWORD` | `docker/.env` | MinIO 认证写在数据卷 `objects_data/.minio.sys/config.json` | 本机/内网 | 不换（同上） |
| `JWT_SECRET` | `docker/.env` | JWT 签发 | 无 | 可换（代价：全员 JWT 失效需重新登录） |
| 数据源业务口令（Oracle 等） | DB 密文列 | Fernet | 随 `SECRET_KEY` 一起 | **不换**（换了要重写密文，且换 `SECRET_KEY` 会毁掉可解性） |

## 2. 攻击链复述（为什么 `SECRET_KEY` 轮换是「更严重的事故」）

```
泄露镜像（含 .env）
  └─ SECRET_KEY + DATABASE_URL(含库口令)
       └─ 连上元数据库
            ├─ decrypt(llm_config.api_key_encrypted) ⇒ 6 把明文 LLM key
            ├─ decrypt(embedding_provider.api_key_encrypted) ⇒ embedding key
            └─ decrypt(data_source.password_encrypted) ⇒ 5 个数据源口令（业务库）
```

⇒ **轮换 `SECRET_KEY` 只切断链条的第二环（把锁换了），却让第三环（存量密文）永久不可解** ——
这是**用一次事故换一次事故**，且新事故不可逆（Fernet 无密钥轮换机制，只能回滚数据重来）。
**收口这个链条的正确动作是：在 provider 侧吊销旧 key**，而不是换主密钥。

## 3. 待决策项（按优先级）

### D1｜provider 侧吊销/轮换旧的 6 把 LLM key + 1 把 embedding key　【建议：做】

- **谁做**：用户在 provider 后台操作（我无凭据、也不应代持）。
- **前提核对（必须先确认，否则会造成生产故障）**：现役环境用的是**哪一批** key？
  - 若现役生产用的是**新** key（旧 key 只在已下线的旧环境用）⇒ 直接吊销旧 key，**零风险**。
  - 若现役生产仍用旧 key ⇒ 吊销前必须先把新 key 写入 DB（用同一把 `SECRET_KEY` 重新加密）并验证调用成功。
- **验收**：provider 侧旧 key 调用返回 401；生产 chat 仍 200（打一次真实问答）。
- **不做会怎样**：旧 key 至今仍有效 ⇒ 泄露面**没有真正关闭**，只是「缓解来自新环境重建」。

### D2｜`SECRET_KEY` 轮换　【建议：不做，且**禁止**在当前环境做】

- 判据（一句话）：**有没有需要解密的存量密文？** 有 ⇒ 必须复用。当前环境有 12 个存量密文 ⇒ 复用。
- 若将来真的要轮换：必须走「双密钥过渡」（旧 key 解密 → 新 key 重加密 → 切换），
  且备份必须同时含 key 与密文（见 `Harness/rules/数据备份策略.md`）。
- ⚠️ **注意**：新环境首次部署的文档 `docs/deployment/00-overview.md:49` 教人 `Fernet.generate_key()`
  —— 对**空库**正确，对**带数据迁移**是破坏性的。任何搬机场景必须**逐字复制**源环境 `SECRET_KEY`。

### D3｜PG 口令 / `JWT_SECRET`　【建议：暂不换】

- 触发轮换的条件（满足任一再议）：① 这台机要交出给第三方；② 怀疑宿主机被入侵；
  ③ 生产要跨网段重建；④ 出现新的凭据外泄事件。
- 换 `POSTGRES_PASSWORD` 时：同时改 `DATABASE_URL`；**先改 `.env` 再 recreate**（改完 `restart` 无效）；
  改前备份 `.env.bak_<时间戳>`。
- 换 `JWT_SECRET` 时：全员 JWT 立即失效（需重新登录）；同样**先改 `.env` 再 force-recreate**。

### D4｜Neo4j / MinIO 口令　【建议：不换】

- 认证信息存在数据卷里，改 `.env` 不会自动改卷内配置 ⇒ 改了反而连不上自己的数据，
  要改必须同时进容器改卷内文件（`neo4j_data` / `objects_data/.minio.sys/config.json`）⇒ 收益不抵风险。

## 4. 无论怎么决定都要守的纪律

1. **绝不硬编码**；绝不把密钥写进脚本、文档、提交、镜像层。
2. 取证只出**长度 / sha256 前 12 位指纹**，不回显明文。
3. 任何凭据变更：**先备份 `.env`** → **先改 `.env`** → **再 `force-recreate`（不是 `restart`）** → 验证。
4. 「变量在文件里存在」≠「变量有值」；判有无值用 `grep "^K=.\+"` 或比长度，别只看变量名就断言。
5. 判「某凭据是否泄露」要问「攻击者拿到泄露物后**能不能还原出明文**」，不是「它有没有出现在那个文件里」。

## 5. 依据

- `Harness/wiki/config-reference.md:11`、`Harness/wiki/operations-runbook.md:120-122,192-193`（复用 `SECRET_KEY` 的既有规则）
- `Harness/rules/数据备份策略.md:15`（Fernet key 随业务数据一起备份）
- `backend/app/config.py:82`、`backend/app/infrastructure/security/crypto.py:24-33`（`SECRET_KEY` 即 Fernet 主密钥）
- 2026-10-22 本机镜像全量扫描与生产库密文计数实测记录（见历史变更记录 `Harness/changes/2026-10-22-*`）
