# 配置参考

所有配置通过环境变量注入（`docker/.env`），由 `app/config.py::Settings` 加载。

## 基础设施
| 变量 | 默认 | 说明 |
|------|------|------|
| DATABASE_URL | postgresql+asyncpg://... | 元数据库 |
| NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD | bolt://... | 本体图 |
| MILVUS_URI / MILVUS_COLLECTION | http://...:19530 | 向量库 |
| SECRET_KEY | - | Fernet 密钥，加密 API Key/数据源密码。**必填且须为合法 Fernet key**；代码默认值 `development-insecure-key-change-me` 非法（33 字符）。本地/测试用 `docker/.env` 的同一密钥（`export SECRET_KEY="$(grep '^SECRET_KEY=' ../docker/.env \| cut -d= -f2)"`），换密钥会让已加密的 `data_source.password_encrypted` 解不开 |
| SESSION_BUDGET | 0.1 | 会话累计成本上限（美元） |
| DATASOURCE_HOST_ALLOWLIST | (空) | 数据源主机白名单，逗号分隔 |
| QUERY_ROW_LIMIT | 5000 | 查询行数上限 |
| QUERY_TIMEOUT_SECONDS | 30 | 查询超时 |
| NL2SQL_NO_SCOPE_ROW_LIMIT | 100 | 无范围明细查询兜底行数（0=关闭兜底注入；详见 changes/feat-scope-aware-row-limit） |
| SCHEMA_MAX_TABLES | 3000 | 单数据源允许内省的表数量上限（超限 ⇒ 缓存 schema 返回 400）。**全局生效**，调高会同时放宽所有数据源；实测口径与处置见 [operations-runbook](operations-runbook.md) 的「数据源接入：schema 缓存『表数量超过上限』」 |

## LLM
| 变量 | 说明 |
|------|------|
| OPENAI_API_KEY / OPENAI_BASE_URL | OpenAI |
| AZURE_OPENAI_API_KEY / AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_VERSION | Azure |
| DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL | DeepSeek |
| QWEN_API_KEY / QWEN_BASE_URL | 通义千问 |
| OLLAMA_BASE_URL | 本地 Ollama |

## Embedding（语义检索）
| 变量 | 默认 | 说明 |
|------|------|------|
| EMBEDDING_MODEL | text-embedding-3-small | embedding 模型名 |
| EMBEDDING_API_BASE | (空) | embedding 端点；空则回退 OPENAI_BASE_URL |
| EMBEDDING_API_KEY | (空) | embedding key；空则回退 OPENAI_API_KEY |

## 路由
| 变量 | 默认 | 说明 |
|------|------|------|
| SESSION_AFFINITY_TURNS | 3 | 会话亲和轮数 |
| NL2SQL_MAX_RETRIES | 2 | NL2SQL 重试次数 |

## 生成 Fernet 密钥

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## 运行环境
| 变量 | 说明 |
|------|------|
| APP_ENV | development / test / production |
| LOG_LEVEL | DEBUG / INFO / WARNING / ERROR |

## 启动校验（V1.4 D09 覆盖矩阵）

启动期有两类**互不等价**的处置，别混记：

| 处置 | 载体 | 行为 | 后果 |
|---|---|---|---|
| **启动拒绝**（硬闸） | `app/config.py::validateProduction()` | `raise ProductionConfigError` | **进程起不来** |
| **模块告警**（软闸） | 6 条 `*AuthMisconfiguration` | 返回原因字符串，`main.py` 只 `logger.error` | 进程照常起 |

### 硬闸（仅 `APP_ENV=production` 生效）

| 校验项 | 不合规形态 |
|---|---|
| `AUTH_MODE` | ≠ `real`（**漏设即默认 `stub`** ⇒ 最常见形态） |
| `AUTH_STUB_ENABLED` | = `true`（策略闸，刻意比暴露面严） |
| `JWT_SECRET` | 为空 / `dev-secret-change-me` / `change-me-in-production` |
| `FERNET_KEY` | 未设置 |

非生产环境（`APP_ENV != production`）**完全不校验**（本地/测试依赖 stub 鉴权）。

### 软闸（只告警，不阻塞启动）

`productionAuthMisconfiguration`（全局）+ 5 条**按开关生效**的治理/工作流面自检：
`semanticReleaseAuthMisconfiguration`、`semanticRegistryNl2sqlAuthMisconfiguration`、
`semanticRegistryRagAuthMisconfiguration`、`knowledgeFacadeAuthMisconfiguration`、
`workflowAuthMisconfiguration`。

### ⚠️ 口径差异（只登记不改）

`validateProduction()` 用 `os.getenv` 直读**进程环境变量**，而应用其余部分走
`Settings`（Pydantic 会合并 `.env` 文件）⇒ 若 `APP_ENV=production` **只写在
`.env` 里**（未导出到进程环境），硬闸看到 `development` ⇒ **不拒绝启动**，
与 `settings.appEnv=production` 口径不一致。生产部署按环境变量注入则不受影响。

⇒ **生产部署务必确认 `APP_ENV` 由环境变量注入**（不是只写在 `.env`）。
完整矩阵与证据：`Harness/changes/2026-12-17-v14-d09/deliverables/startup-matrix.csv`。
