# P0-09 B1（= P0-06 T05）测试 SECRET_KEY 无条件覆盖 — 汇总

## 问题

`backend/app/tests/conftest.py` 用 `os.environ.setdefault("SECRET_KEY", <临时 Fernet>)`：

- **CI** 预设了无效占位符 ⇒ `setdefault` 不生效 ⇒ 加密路径 `crypto.getFernet()`
  抛 `ConfigError` ⇒ `test_datasource_service_probe.py` 6 条用例只能在
  `.github/ci-known-flaky-tests.json` 白名单里跑红（基线轮 `49043979687` 唯一失败源）；
- **本地** `backend/.env` 由 `dotenv.load_dotenv(..., override=True)` 载入 ⇒ 开发密钥
  留在进程里（测试并未使用隔离密钥）；
- `getSettings` 是 `lru_cache`、`crypto` 有 Fernet 单例 ⇒ 只在 `settings` fixture
  里清缓存 ⇒ 不依赖该 fixture 的单元用例仍可能拿到旧值。

## 变更

| 文件 | 内容 |
|---|---|
| `backend/app/tests/conftest.py` | `SECRET_KEY` 改**无条件覆盖**（进程内临时 Fernet）；导入 `app.config` / `crypto` 之后立即 `getSettings.cache_clear()` + `crypto.resetFernet()` |
| `.github/ci-known-flaky-tests.json` | **6 → 0** 条（条目原因为同一根因，整批移除） |

## 证据

```
SECRET_KEY="ci-invalid-placeholder-not-a-fernet-key" \
  pytest app/tests/unit/test_datasource_service_probe.py -q   → 12 passed
pytest app/tests/unit/test_datasource_service_probe.py -q      → 12 passed
```

CI/加密相邻 13 套件全绿：`test_ci_flakes`(39)、`test_ci_gh`(46)、
`test_ci_merge_gate_workflow`(18)、`test_ci_surface`(41)、`test_ci_codeowners`(9)、
`test_embedding_provider_factory`(18)、`test_datasource_pool`(119)、
`test_recall_table_acl`(16)、`test_data_permission_service`(9)、
`test_oracle_conn_params`(6)、`test_llm_factory_cache`(4)、
`test_jwt_secret_startup_guard`(5)。

## 边界与后续

- **不输出、不修改任何真实密钥**；测试进程只使用本次运行生成的临时 Fernet。
- 无效配置的负例仍由 `test_jwt_secret_startup_guard.py` / `test_verify_env_keys.py`
  等既有用例覆盖（它们显式构造无效 env，不依赖进程级默认值）。
- 该改动影响**所有**单元测试的进程环境 —— **CI 已实证**：run `49098431083`
  （PR #190，head `1edd73c6`）**unit shard 0–3 全部 success**，其中 shard 3 正是
  此前唯一带 6 条白名单红的 job（现白名单为空）。
