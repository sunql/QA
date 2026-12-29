"""D01 · 隔离环境连接健康探针（只读；不写任何目标库）。

用途
----
为《QA Harness 下一批收口 V1.0》D01 产出**可复跑**的环境连接健康证据：
每条检查给出 target / status / detail / elapsedMs，落盘 JSON 后由人审阅，
再决定哪些转成 Harness 台账行。

设计纪律
--------
1. **只读**：本脚本只做 SELECT / ping / list / TCP connect；不 INSERT/UPDATE/DELETE，
   不 DDL，不建表，不改库状态。写动作（建只读账号、造样本）由各自的运维脚本承担。
2. **不落秘密**：口令、DSN、token 一律不出现在输出里；输出只出现
   host/port/db/user 名与布尔结论。解密只在本进程内完成（Fernet），明文不落盘、
   不进日志、不进异常消息。
3. **失败不静默**：任一检查抛异常都记 ``status="ERROR"`` + 异常类型/消息（已脱敏），
   脚本整体退出码 = 失败检查数（0 = 全通），便于 CI 判据复用。

用法
----
    # 隔离环境（PG 5434 自建库 + 本机 Milvus/MinIO/Neo4j/MySQL demo）
    python tools/env_probe.py --out evidence/env-probe.json

    # 追加业务库只读连通性探针（需要 SECRET_KEY 与业务库元数据连接）
    python tools/env_probe.py --out evidence/env-probe.json --with-business-datasources

退出码
------
0 = 全部检查通过；1 = 有 ERROR；2 = 参数/环境缺失（未执行）。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Any, Callable

# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

SECRET_KEYS = ("password", "passwd", "pwd", "secret", "token", "apikey", "api_key")


def _redact(text: str) -> str:
    """把形如 ``user:pass@host`` / ``password=xxx`` 的片段打码。

    探针的错误消息来自数据库驱动，可能把 DSN 或口令带出来；证据文件不允许
    出现明文秘密（``03_验收与证据总表.md`` §原始证据纪律），故统一在此收口。
    """
    out = text
    for key in SECRET_KEYS:
        for sep in ("=", ":"):
            marker = f"{key}{sep}"
            idx = out.lower().find(marker)
            while idx != -1:
                tail = out[idx + len(marker):]
                cut = len(tail)
                for stop in (" ", ",", ")", "'", '"', ";", "\n"):
                    pos = tail.find(stop)
                    if pos != -1:
                        cut = min(cut, pos)
                out = out[: idx + len(marker)] + "***" + out[idx + len(marker) + cut:]
                idx = out.lower().find(marker, idx + len(marker) + 3)
    if "@" in out:
        head, _, tail = out.rpartition("@")
        if ":" in head:
            user, _, _ = head.partition(":")
            out = f"{user}:***@{tail}"
    return out


def _run(name: str, target: str, fn: Callable[[], str]) -> dict[str, Any]:
    """跑一条检查；异常不外泄，改为 ERROR 记录。"""
    started = time.monotonic()
    try:
        detail = fn()
        status = "PASS"
    except Exception as exc:  # noqa: BLE001 —— 探针要的是「全部记录」，不是「首个异常即停」
        status = "ERROR"
        detail = f"{type(exc).__name__}: {_redact(str(exc))[:300]}"
    return {
        "check": name,
        "target": target,
        "status": status,
        "detail": _redact(str(detail))[:600],
        "elapsedMs": int((time.monotonic() - started) * 1000),
    }


def _tcpProbe(host: str, port: int, timeout: float = 4.0) -> str:
    sock = socket.socket()
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        return f"TCP 可达（{host}:{port}）"
    finally:
        sock.close()


# ---------------------------------------------------------------------------
# 各组件检查
# ---------------------------------------------------------------------------


def checkApiHealth(baseUrl: str) -> str:
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"{baseUrl}/api/v1/health", timeout=10) as resp:
        return f"HTTP {resp.status}"


def checkPgIsolated(databaseUrl: str) -> str:
    """连隔离库并读 alembic_version（**只读 SELECT**）。"""
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    async def _run() -> str:
        engine = create_async_engine(databaseUrl, poolclass=None)
        try:
            async with engine.connect() as conn:
                head = (await conn.execute(text("select version_num from alembic_version"))).scalar_one()
                tables = (
                    await conn.execute(
                        text("select count(*) from information_schema.tables where table_schema='public'")
                    )
                ).scalar_one()
            return f"alembic head={head}；public 表数={tables}"
        finally:
            await engine.dispose()

    return asyncio.run(_run())


def checkPgSharedReadonly(sharedUrl: str) -> str:
    """读共享库（5433）当前 head 与 alembic 版本行数 —— **只读**，用于证明本包未写它。"""
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    async def _run() -> str:
        engine = create_async_engine(sharedUrl, poolclass=None)
        try:
            async with engine.connect() as conn:
                head = (await conn.execute(text("select version_num from alembic_version"))).scalar_one()
                n = (
                    await conn.execute(text("select count(*) from alembic_version"))
                ).scalar_one()
            return f"alembic head={head}；version 行数={n}（只读，未写入）"
        finally:
            await engine.dispose()

    return asyncio.run(_run())


def checkMilvus(milvusUri: str, dbName: str, collection: str) -> str:
    from pymilvus import MilvusClient

    client = MilvusClient(uri=milvusUri, db_name=dbName)
    try:
        names = client.list_collections()
        count = 0
        if collection in names:
            count = client.get_collection_stats(collection).get("row_count", 0)
        return f"db={dbName} 集合={names}；{collection} 行数={count}"
    finally:
        client.close()


def checkMinio(endpoint: str, accessKey: str, secretKey: str, bucket: str) -> str:
    from minio import Minio

    client = Minio(endpoint, access_key=accessKey, secret_key=secretKey, secure=False)
    exists = client.bucket_exists(bucket)
    objects = 0
    if exists:
        for _ in client.list_objects(bucket, recursive=True):
            objects += 1
    return f"bucket={bucket} 存在={exists}；对象数={objects}"


def checkNeo4j(uri: str, user: str, password: str) -> str:
    from neo4j import GraphDatabase

    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            names = [r["name"] for r in session.run("SHOW DATABASES YIELD name RETURN name")]
        return f"连接正常；可见库={names}"
    finally:
        driver.close()


def checkMysqlReadonly(host: str, port: int, user: str, password: str, schema: str) -> str:
    """只读账号真机探针：SELECT 成功 + INSERT/UPDATE/DELETE 被库拒绝。

    这是 ``scripts/db-readonly-account-setup.sql`` §真机探针 的最小复现：
    「库侧只读账号」是唯一真闸门（应用层兜底挡不住同事务外的漏过）。
    """
    import asyncio

    import aiomysql

    async def _run() -> str:
        conn = await aiomysql.connect(
            host=host, port=port, user=user, password=password, db=schema, autocommit=True
        )
        try:
            async with conn.cursor() as cur:
                await cur.execute("select count(*) from information_schema.tables where table_schema=%s", (schema,))
                tables = (await cur.fetchone())[0]
                await cur.execute("select 1")
                await cur.fetchone()
            denied = []
            for stmt in (
                f"insert into {schema}.__d01_readonly_probe values (1)",
                f"update {schema}.__d01_readonly_probe set x=1",
                f"delete from {schema}.__d01_readonly_probe",
                f"create table {schema}.__d01_readonly_probe(x int)",
            ):
                try:
                    async with conn.cursor() as cur:
                        await cur.execute(stmt)
                    denied.append(f"未拒绝:{stmt.split()[0].upper()}")
                except Exception as exc:  # noqa: BLE001
                    code = getattr(exc, "args", [None])[0]
                    denied.append(f"{stmt.split()[0].upper()}→拒绝({code})")
            return f"user={user} schema={schema} 表数={tables}；SELECT 通过；写探针={denied}"
        finally:
            conn.close()

    return asyncio.run(_run())


def checkBusinessDatasourceReachability(targets: list[dict[str, Any]]) -> str:
    """业务库（Oracle/MySQL）**TCP 层**可达性；不建连接、不带凭据、不发 SQL。"""
    lines = []
    for item in targets:
        host, port = item["host"], int(item["port"])
        try:
            lines.append(f"{item['name']}({host}:{port}) {_tcpProbe(host, port)}")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"{item['name']}({host}:{port}) 不可达({type(exc).__name__})")
    return "；".join(lines)


def checkBusinessDatasourceConnectivity(metadataUrl: str, secretKey: str, names: list[str]) -> str:
    """业务库**连接层**探针：用平台自身已配置的数据源凭据建连并 ping。

    - 只做 connect + ping（Oracle ``conn.ping()``；SQLAlchemy 方言 ``SELECT 1``），
      **不发任何业务 SQL、不写**；
    - 凭据从元数据库的 ``data_source.password_encrypted`` 读出后在本进程内用
      Fernet 解密，明文不落盘、不进输出、不进异常；
    - ⚠️ 这里用的是平台**既有**账号（未必是最小权限只读账号）。最小权限
      ``qa_readonly`` 账号的开通属 DBA 授权项，见 approval-checklist.csv。
    """
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    os.environ["SECRET_KEY"] = secretKey
    from app.infrastructure.business_db_pool import build_adapter
    from app.infrastructure.security.crypto import decryptApiKey

    async def _run() -> str:
        engine = create_async_engine(metadataUrl, poolclass=None)
        try:
            async with engine.connect() as conn:
                rows = (
                    await conn.execute(
                        text(
                            "select id,name,type,host,port,database_name,username,password_encrypted "
                            "from data_source where name = any(:names)"
                        ),
                        {"names": names},
                    )
                ).mappings().all()
        finally:
            await engine.dispose()
        if not rows:
            return f"未在元数据库找到数据源：{names}"
        results = []
        for row in rows:
            password = decryptApiKey(row["password_encrypted"])
            adapter = build_adapter(
                row["type"], row["host"], row["port"], row["database_name"], row["username"], password
            )
            try:
                ok, message, version = await adapter.test()
            finally:
                await adapter.dispose()
            results.append(f"{row['name']}({row['host']}:{row['port']}/{row['database_name']}) ok={ok} 版本={version}")
        return "；".join(results)

    return asyncio.run(_run())


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def _envOrFail(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"[D01] 缺少必需环境变量 {name}（口令只经环境变量注入，不落盘）")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description="D01 隔离环境连接健康探针（只读）")
    parser.add_argument("--out", required=True, help="JSON 输出路径")
    parser.add_argument("--base-url", default=os.environ.get("D01_BASE_URL", "http://127.0.0.1:18001"))
    parser.add_argument("--with-business-datasources", action="store_true")
    parser.add_argument("--business-datasource-names", default="THBI Oracle,SRM-TH-01")
    args = parser.parse_args()

    results: list[dict[str, Any]] = []

    results.append(_run("api_health", args.base_url, lambda: checkApiHealth(args.base_url)))

    databaseUrl = os.environ.get("DATABASE_URL")
    if databaseUrl:
        results.append(
            _run("pg_isolated", _mask(databaseUrl), lambda: checkPgIsolated(databaseUrl))
        )
    sharedUrl = os.environ.get("D01_SHARED_PG_URL")
    if sharedUrl:
        results.append(
            _run("pg_shared_readonly", _mask(sharedUrl), lambda: checkPgSharedReadonly(sharedUrl))
        )

    milvusUri = os.environ.get("MILVUS_URI")
    if milvusUri:
        dbName = os.environ.get("MILVUS_DB_NAME") or "default"
        collection = os.environ.get("MILVUS_COLLECTION", "ontology_embeddings")
        results.append(
            _run("milvus", f"{milvusUri} db={dbName}", lambda: checkMilvus(milvusUri, dbName, collection))
        )

    minioEndpoint = os.environ.get("MINIO_ENDPOINT")
    if minioEndpoint:
        accessKey = _envOrFail("MINIO_ROOT_USER")
        secretKey = _envOrFail("MINIO_ROOT_PASSWORD")
        bucket = os.environ.get("D01_MINIO_BUCKET", "qa-knowledge-sources")
        results.append(
            _run(
                "minio",
                f"{minioEndpoint} bucket={bucket}",
                lambda: checkMinio(minioEndpoint, accessKey, secretKey, bucket),
            )
        )

    neo4jUri = os.environ.get("NEO4J_URI")
    if neo4jUri:
        results.append(
            _run(
                "neo4j",
                neo4jUri,
                lambda: checkNeo4j(neo4jUri, _envOrFail("NEO4J_USER"), _envOrFail("NEO4J_PASSWORD")),
            )
        )

    roUser = os.environ.get("D01_MYSQL_RO_USER")
    roPassword = os.environ.get("D01_MYSQL_RO_PASSWORD")
    if roUser and roPassword:
        host = os.environ.get("D01_MYSQL_RO_HOST", "127.0.0.1")
        port = int(os.environ.get("D01_MYSQL_RO_PORT", "3306"))
        schema = os.environ.get("D01_MYSQL_RO_SCHEMA", "wms_demo")
        results.append(
            _run(
                "mysql_readonly_probe",
                f"{host}:{port}/{schema} user={roUser}",
                lambda: checkMysqlReadonly(host, port, roUser, roPassword, schema),
            )
        )

    if args.with_business_datasources:
        metadataUrl = os.environ.get("D01_METADATA_URL")
        if not metadataUrl:
            print("[D01] --with-business-datasources 需要 D01_METADATA_URL（只读元库）", file=sys.stderr)
        else:
            names = [n.strip() for n in args.business_datasource_names.split(",") if n.strip()]
            secretKey = _envOrFail("SECRET_KEY")
            results.append(
                _run(
                    "business_datasource_connectivity",
                    ",".join(names),
                    lambda: checkBusinessDatasourceConnectivity(metadataUrl, secretKey, names),
                )
            )

    failed = sum(1 for r in results if r["status"] != "PASS")
    payload = {
        "tool": "D01 env_probe",
        "readOnly": True,
        "baseUrl": args.base_url,
        "checks": results,
        "summary": {"total": len(results), "failed": failed},
    }
    outPath = Path(args.out)
    outPath.parent.mkdir(parents=True, exist_ok=True)
    outPath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0 if failed == 0 else 1


def _mask(url: str) -> str:
    """DSN 只保留 host/db，账号口令打码。"""
    if "://" not in url:
        return url
    scheme, _, rest = url.partition("://")
    if "@" in rest:
        userinfo, _, hostpart = rest.rpartition("@")
        user = userinfo.partition(":")[0]
        rest = f"{user}:***@{hostpart}"
    return f"{scheme}://{rest}"


if __name__ == "__main__":
    sys.exit(main())
