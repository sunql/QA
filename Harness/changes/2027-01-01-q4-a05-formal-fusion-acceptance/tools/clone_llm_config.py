"""Q4-A05 · 把 llm_config（以及受控数据模型名单）从共享 5433 **只读**克隆到隔离 5434。

纪律：
- 对 5433 **只执行 SELECT**（零写入）；
- 写入只发生在隔离库 ``qa_metadata_test_q4a05``；
- 仅对本地 oMLX 端点做**宿主机可达性改写**：
  ``http://host.docker.internal:8888/v1`` → ``http://127.0.0.1:8888/v1``
  （宿主机不解析 host.docker.internal；库内其他端点逐字保留）；
- **不打印任何密钥/密文**：输出只含 id / model_name / endpoint / 密文长度。

用法（从 ``backend/``）::

    .venv/bin/python <this-file> [--source <5433 url>] [--target <5434 url>]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

import asyncpg

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))


def _envDatabaseUrl() -> tuple[str, str]:
    """从 ``backend/.env`` 读 ``DATABASE_URL``（含口令，**不打印**）⇒ (user, password)。"""
    envPath = os.path.join(_REPO_ROOT, "backend", ".env")
    url = ""
    if os.path.isfile(envPath):
        with open(envPath, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("DATABASE_URL="):
                    url = line.split("=", 1)[1].strip()
                    break
    if not url:
        raise SystemExit("读不到 backend/.env 的 DATABASE_URL（口令不入库，请设置 A05_SOURCE_DB_URL / A05_TARGET_DB_URL）")
    # postgresql+asyncpg://user:pass@host:port/db
    body = url.split("://", 1)[1]
    credentials, _ = body.split("@", 1)
    user, _, password = credentials.partition(":")
    return user, password


def _defaultUrls() -> tuple[str, str]:
    user, password = _envDatabaseUrl()
    return (
        f"postgresql://{user}:{password}@localhost:5433/qa_metadata",
        f"postgresql://{user}:{password}@localhost:5434/qa_metadata_test_q4a05",
    )


DEFAULT_SOURCE = ""
DEFAULT_TARGET = ""

HOST_ALIAS_MAP = {
    "http://host.docker.internal:8888/v1": "http://127.0.0.1:8888/v1",
}

_LLM_COLUMNS = (
    "id",
    "model_name",
    "provider",
    "api_endpoint",
    "api_key_encrypted",
    "cost_per_1k_input",
    "cost_per_1k_output",
    "max_input_tokens",
    "weight",
    "cost_threshold",
    "is_active",
    "created_time",
    "updated_time",
    "temperature",
    "disable_thinking",
    "capability_type",
)

_SYSTEM_CONFIG_KEY = "LLM_CONTROLLED_DATA_ALLOWED_MODELS"


def _rewriteEndpoint(endpoint: str | None) -> str | None:
    if endpoint and endpoint in HOST_ALIAS_MAP:
        return HOST_ALIAS_MAP[endpoint]
    return endpoint


async def _clone(sourceUrl: str, targetUrl: str) -> dict:
    source = await asyncpg.connect(sourceUrl)
    target = await asyncpg.connect(targetUrl)
    report: dict = {"llm_config": [], "system_config": []}
    try:
        # 1) llm_config：全 7 行逐列克隆（id 保留），宿主机别名改写仅限本地 oMLX
        rows = await source.fetch(f"SELECT {', '.join(_LLM_COLUMNS)} FROM llm_config ORDER BY id")
        for row in rows:
            record = dict(row)
            before = record["api_endpoint"]
            record["api_endpoint"] = _rewriteEndpoint(before)
            cols = list(_LLM_COLUMNS)
            values = [record[c] for c in cols]
            placeholders = ", ".join(f"${i + 1}" for i in range(len(cols)))
            await target.execute(
                f"INSERT INTO llm_config ({', '.join(cols)}) VALUES ({placeholders}) "
                "ON CONFLICT (id) DO UPDATE SET "
                + ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "id"),
                *values,
            )
            report["llm_config"].append(
                {
                    "id": record["id"],
                    "model_name": record["model_name"],
                    "provider": record["provider"],
                    "api_endpoint": record["api_endpoint"],
                    "endpoint_rewritten": before != record["api_endpoint"],
                    "is_active": record["is_active"],
                    "capability_type": record["capability_type"],
                    "api_key_cipher_len": len(record["api_key_encrypted"] or ""),
                }
            )
            await target.execute(
                "SELECT setval('llm_config_id_seq', "
                "(SELECT COALESCE(MAX(id), 1) FROM llm_config), true)"
            )

        # 2) system_config：受控数据模型名单（缺则补，值逐字取 5433）
        value = await source.fetchval(
            "SELECT value FROM system_config WHERE key = $1", _SYSTEM_CONFIG_KEY
        )
        if value is not None:
            exists = await target.fetchval(
                "SELECT count(*) FROM system_config WHERE key = $1", _SYSTEM_CONFIG_KEY
            )
            if exists:
                await target.execute(
                    "UPDATE system_config SET value = $1 WHERE key = $2",
                    value,
                    _SYSTEM_CONFIG_KEY,
                )
                action = "updated"
            else:
                await target.execute(
                    "INSERT INTO system_config (key, value) VALUES ($1, $2)",
                    _SYSTEM_CONFIG_KEY,
                    value,
                )
                action = "inserted"
            report["system_config"].append(
                {"key": _SYSTEM_CONFIG_KEY, "action": action, "value": value}
            )
    finally:
        await source.close()
        await target.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="只读克隆 llm_config 到隔离库")
    defaultSource, defaultTarget = _defaultUrls()
    parser.add_argument("--source", default=os.environ.get("A05_SOURCE_DB_URL", defaultSource))
    parser.add_argument("--target", default=os.environ.get("A05_TARGET_DB_URL", defaultTarget))
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)
    report = asyncio.run(_clone(args.source, args.target))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
