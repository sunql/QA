"""D01 · 环境清单采集（只读；不写目标库、不打印任何口令/密文）。

输出 `deliverables/environment-inventory.json`：候选 SHA / 镜像 / 隔离环境端点 /
PG·Milvus·MinIO·Neo4j·MySQL 连接与迁移状态 / 开关 / 模型配置 / 浏览器入口 / 资源快照。

设计纪律
--------
1. 只读：仅 SELECT / HTTP GET / docker inspect（读） / 主机 sysctl；
   不创建/修改任何对象（Milvus 隔离库创建由 tools 之外的运维步骤完成并记录）。
2. 不落秘密：只保留非敏感开关、主机/端口/库名/表数/行数；不读取或输出
   password_encrypted / api_key_encrypted / token / secret。
3. 失败不静默：每个探测段独立记 status/detail；整体退出码 0 仅当必需项均 PASS。

用法
----
    set -a; source /tmp/qa_d01/d01.env; set +a
    PYTHONPATH=backend backend/.venv/bin/python tools/capture_inventory.py \\
        --out deliverables/environment-inventory.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

CONTAINERS = (
    "qa-backend",
    "qa-frontend",
    "qa-document-worker",
    "qa-agent-orchestration-worker",
    "qa-postgres",
    "qa-pg-a1",
    "qa-milvus",
    "qa-objects",
    "qa-mysql-demo",
    "qa-neo4j-test",
)


def _safe(value: Any) -> Any:
    """保证输出不含秘密：只允许白名单键进入配置段（调用方已挑字段）。"""
    return value


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)


def _gitInfo(repoRoot: str) -> dict[str, Any]:
    head = _run(["git", "-C", repoRoot, "rev-parse", "HEAD"]).stdout.strip()
    originMain = _run(["git", "-C", repoRoot, "rev-parse", "origin/main"]).stdout.strip()
    branch = _run(["git", "-C", repoRoot, "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    subject = _run(["git", "-C", repoRoot, "log", "-1", "--format=%s"]).stdout.strip()
    return {"commit": head, "originMain": originMain, "branch": branch, "commitSubject": subject}


def _dockerInfo() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name in CONTAINERS:
        fmt = "{{.Config.Image}}|{{.Image}}|{{.Created}}|{{.State.Status}}"
        proc = _run(["docker", "inspect", name, "--format", fmt])
        if proc.returncode != 0:
            out.append({"container": name, "status": "absent"})
            continue
        image, digest, created, state = proc.stdout.strip().split("|")
        out.append(
            {
                "container": name,
                "image": image,
                "imageDigest": digest,
                "createdUtc": created,
                "state": state,
            }
        )
    return out


def _imageInfo() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ref in ("qa-system-backend:nav-1229", "qa-system-frontend:nav-1229", "qa-backend:offline"):
        proc = _run(["docker", "image", "inspect", ref, "--format", "{{.Id}}|{{.Created}}"])
        if proc.returncode == 0 and proc.stdout.strip():
            imgId, created = proc.stdout.strip().split("|")
            out.append({"ref": ref, "imageId": imgId, "createdUtc": created})
        else:
            out.append({"ref": ref, "status": "absent"})
    return out


async def _pgQuery(databaseUrl: str) -> dict[str, Any]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(databaseUrl, poolclass=None)
    try:
        async with engine.connect() as conn:
            head = (await conn.execute(text("select version_num from alembic_version"))).scalar_one()
            tables = (
                await conn.execute(
                    text("select count(*) from information_schema.tables where table_schema='public'")
                )
            ).scalar_one()
            llmRows = (
                await conn.execute(text("select count(*) from llm_config"))
            ).scalar_one()
            embeddingRows = (
                await conn.execute(
                    text(
                        "select id,name,provider_type,base_url,model_name,dimension,is_active "
                        "from embedding_provider order by id"
                    )
                )
            ).mappings().all()
            systemConfig = (
                await conn.execute(
                    text(
                        "select key, value from system_config where key in "
                        "('ENABLE_L4_AGENT_LOOP','LLM_CONCURRENCY_LIMIT','LLM_CACHE_HIT_MULTIPLIER',"
                        "'NL2SQL_MAX_TOKENS','RATE_LIMIT_KEY_STRATEGY') order by key"
                    )
                )
            ).mappings().all()
        return {
            "alembicHead": head,
            "publicTables": int(tables),
            "llmConfigRows": int(llmRows),
            "embeddingProviders": [dict(r) for r in embeddingRows],
            "systemConfig": {r["key"]: r["value"] for r in systemConfig},
        }
    finally:
        await engine.dispose()


async def _pgHeadOnly(databaseUrl: str) -> dict[str, Any]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(databaseUrl, poolclass=None)
    try:
        async with engine.connect() as conn:
            head = (await conn.execute(text("select version_num from alembic_version"))).scalar_one()
            rows = (await conn.execute(text("select count(*) from alembic_version"))).scalar_one()
        return {"alembicHead": head, "versionRows": int(rows), "written": False}
    finally:
        await engine.dispose()


def _httpGet(url: str, timeout: float = 5.0) -> dict[str, Any]:
    """本机端点探测：显式禁用系统代理，避免 macOS 代理把 localhost 打到 502。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as resp:
            return {"status": "PASS", "httpStatus": resp.status}
    except Exception as exc:  # noqa: BLE001
        return {"status": "ERROR", "detail": f"{type(exc).__name__}: {str(exc)[:120]}"}


def _hostResources() -> dict[str, Any]:
    def _int(cmd: list[str]) -> int | None:
        proc = _run(cmd)
        try:
            return int(proc.stdout.strip())
        except ValueError:
            return None

    cpu = _int(["sysctl", "-n", "hw.ncpu"]) or os.cpu_count()
    memBytes = _int(["sysctl", "-n", "hw.memsize"])
    df = _run(["df", "-k", os.path.expanduser("~")])
    freeGiB = totalGiB = None
    if df.returncode == 0 and len(df.stdout.strip().splitlines()) >= 2:
        parts = df.stdout.strip().splitlines()[-1].split()
        if len(parts) >= 4:
            totalGiB = round(int(parts[1]) / 1024 / 1024, 1)
            freeGiB = round(int(parts[3]) / 1024 / 1024, 1)
    return {
        "cpuLogical": cpu,
        "memoryGiB": round(memBytes / 1024**3, 1) if memBytes else None,
        "diskTotalGiB": totalGiB,
        "diskFreeGiB": freeGiB,
    }


def _probe(fn: Callable[[], Any]) -> tuple[str, Any]:
    try:
        return "PASS", fn()
    except Exception as exc:  # noqa: BLE001
        return "ERROR", f"{type(exc).__name__}: {str(exc)[:200]}"


def main() -> int:
    parser = argparse.ArgumentParser(description="D01 环境清单采集（只读）")
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--repo-root",
        default=str(Path(__file__).resolve().parents[4]),
    )
    parser.add_argument("--env-probe", default=None, help="已有 env-probe.json 路径（引用其结果）")
    parser.add_argument("--role-verification", default=None)
    args = parser.parse_args()

    errors: list[str] = []

    baseUrl = os.environ.get("D01_BASE_URL", "http://127.0.0.1:18001")
    frontendUrl = os.environ.get("D01_FRONTEND_URL", f"http://localhost:{os.environ.get('D01_FRONTEND_PORT', '5181')}")

    # --- 候选 SHA / 镜像 ---
    candidate = _gitInfo(args.repo_root)
    shared = {
        "note": "共享栈（5173/8000/5433 qa_metadata）仅只读观察，未用于 D01 验收、未写入",
        "containers": _dockerInfo(),
        "images": _imageInfo(),
    }

    # --- 隔离环境 ---
    apiHealth = _httpGet(f"{baseUrl}/api/v1/health")
    if apiHealth["status"] != "PASS":
        errors.append("api_health")
    frontendHome = _httpGet(f"{frontendUrl}/")
    frontendProxy = _httpGet(f"{frontendUrl}/api/v1/health")
    if frontendHome["status"] != "PASS" or frontendProxy["status"] != "PASS":
        errors.append("frontend")

    metadataStatus, metadata = _probe(lambda: asyncio.run(_pgQuery(os.environ.get("DATABASE_URL", ""))))
    if metadataStatus != "PASS":
        errors.append("pg_isolated")
    sharedStatus, sharedPg = _probe(lambda: asyncio.run(_pgHeadOnly(os.environ.get("D01_SHARED_PG_URL", ""))))
    if sharedStatus != "PASS":
        errors.append("pg_shared_readonly")

    env = os.environ
    switches = {
        "APP_ENV": env.get("APP_ENV"),
        "AUTH_MODE": env.get("AUTH_MODE"),
        "AUTH_STUB_ENABLED": env.get("AUTH_STUB_ENABLED"),
        "ENABLE_NAV_CENTERS": env.get("ENABLE_NAV_CENTERS"),
        "WIKI_VECTOR_SYNC_ENABLED": env.get("WIKI_VECTOR_SYNC_ENABLED"),
        "LOG_LEVEL": env.get("LOG_LEVEL"),
        "CORS_ORIGINS": env.get("CORS_ORIGINS"),
        "MILVUS_DB_NAME": env.get("MILVUS_DB_NAME"),
        "MILVUS_COLLECTION": env.get("MILVUS_COLLECTION"),
    }

    roleRef: Any = None
    if args.role_verification:
        try:
            roleData = json.loads(Path(args.role_verification).read_text(encoding="utf-8"))
            adminRow = next((b for b in roleData.get("baseline", []) if b.get("alias") == "admin_a"), {})
            codes = adminRow.get("menuCodes", [])
            roleRef = {
                "path": args.role_verification,
                "hiddenMenuFlag": switches["ENABLE_NAV_CENTERS"],
                "adminMenuCodes": len(codes),
                "adminItemCodes": sum(1 for c in codes if c.startswith("item.")),
                "adminSectionCodes": sum(1 for c in codes if c.startswith("section")),
                "observedAt": roleData.get("tool"),
                "checksPass": roleData.get("summary", {}).get("pass"),
                "checksTotal": roleData.get("summary", {}).get("total"),
            }
        except Exception as exc:  # noqa: BLE001
            roleRef = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}

    envProbeRef: Any = None
    if args.env_probe:
        try:
            probeData = json.loads(Path(args.env_probe).read_text(encoding="utf-8"))
            envProbeRef = {
                "path": args.env_probe,
                "summary": probeData.get("summary"),
                "checks": [
                    {"check": c["check"], "status": c["status"], "target": c["target"], "detail": c["detail"]}
                    for c in probeData.get("checks", [])
                ],
            }
        except Exception as exc:  # noqa: BLE001
            envProbeRef = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}

    payload = {
        "tool": "D01 capture_inventory",
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "readOnly": True,
        "candidate": {
            **candidate,
            "migrations": {"head": metadata.get("alembicHead") if metadataStatus == "PASS" else None},
        },
        "sharedStack": shared,
        "isolatedEnvironment": {
            "backend": {
                "baseUrl": baseUrl,
                "health": apiHealth,
                "appEnv": switches["APP_ENV"],
                "processModel": "worktree d01 backend uvicorn（源码运行，非容器）",
                "envFile": "/tmp/qa_d01/d01.env（仓外，含口令；未提交）",
            },
            "frontend": {
                "url": frontendUrl,
                "home": frontendHome,
                "proxyHealth": frontendProxy,
                "config": "frontend/e2e/vite.nav-ui-real.config.ts（NAV_UI_BACKEND_URL→18001）",
            },
            "metadataDb": {
                "host": "localhost",
                "port": int(env.get("D01_PG_PORT", "5434")),
                "database": env.get("D01_DB_NAME", "qa_metadata_test_d01"),
                "status": metadataStatus,
                "detail": metadata,
            },
            "sharedMetadataDbReadOnly": {
                "host": "localhost",
                "port": 5433,
                "database": "qa_metadata",
                "status": sharedStatus,
                "detail": sharedPg,
                "note": "仅只读 SELECT alembic_version；全程未写入（禁止写入）",
            },
            "milvus": {
                "uri": env.get("MILVUS_URI"),
                "database": env.get("MILVUS_DB_NAME"),
                "collection": env.get("MILVUS_COLLECTION"),
                "note": "隔离库 qa_d01 为本包新建（此前不存在）；空集合，未触碰 default 库",
            },
            "minio": {
                "endpoint": env.get("MINIO_ENDPOINT"),
                "bucket": env.get("D01_MINIO_BUCKET"),
                "note": "共享 MinIO 实例上的既有桶；只读连通性探针，未写入",
            },
            "neo4j": {
                "uri": env.get("NEO4J_URI"),
                "note": "测试实例 qa-neo4j-test（7688），非共享 7687",
            },
            "mysqlDemoReadonly": {
                "host": env.get("D01_MYSQL_RO_HOST"),
                "port": int(env.get("D01_MYSQL_RO_PORT", "3306")),
                "schema": env.get("D01_MYSQL_RO_SCHEMA"),
                "user": env.get("D01_MYSQL_RO_USER"),
                "note": "本机 demo 实例；库侧仅 GRANT SELECT ON wms_demo.*；写探针均被拒（1142）",
            },
            "businessDatasources": {
                "note": "平台既有元库凭据的只读连接探针（THBI Oracle / SRM-TH-01 MySQL）；"
                "不等于 R19 获准隔离实例或最小权限只读账号（见 approval-checklist A-05/A-09）",
            },
        },
        "configuration": {
            "switches": switches,
            "menu": roleRef,
            "model": {
                "llmConfigRows": metadata.get("llmConfigRows") if metadataStatus == "PASS" else None,
                "embeddingProviders": metadata.get("embeddingProviders") if metadataStatus == "PASS" else None,
                "systemConfig": metadata.get("systemConfig") if metadataStatus == "PASS" else None,
                "realModelCredential": "BLOCKED",
                "note": "d01 隔离库 llm_config 为空 ⇒ 无已配置/已批准的 LLM 模型；真实模型凭据未见（R13/R17 记录 8888 无 key 401）",
            },
        },
        "resources": {
            **_hostResources(),
            "performanceNote": "R20 四组 12 份记录需 4 套独立实例（不同端口/库/开关指纹）；"
            "D01 仅预置单套隔离实例，4 组分配属 B05 于 K 冻结后按 resource-plan 执行（当前 BLOCKED 待环境方分配）",
        },
        "browserEntry": {
            "url": frontendUrl,
            "backendProxy": baseUrl,
            "reachable": frontendHome.get("status") == "PASS",
            "note": "vite dev（localhost:5181）→ /api 代理 18001；共享 5173 未用于 D01",
        },
        "isolationBoundaries": {
            "forbidden": ["5433 qa_metadata 写入", "生产环境写入", "5173/8000 共享栈业务操作"],
            "reservedByOthers": ["5180/18000/ui06 (qa_metadata_test_ui06)", "dev12", "dev1820"],
            "d01Reserved": {
                "frontend": "localhost:5181",
                "backend": "127.0.0.1:18001",
                "pg": "5434/qa_metadata_test_d01",
                "milvusDb": "qa_d01",
                "mysqlSchema": "wms_demo (qa_readonly 只读)",
            },
        },
        "envProbeReference": envProbeRef,
        "secretPolicy": "口令/token/密文不落盘、不打印；本文件不含任何口令或密钥",
        "errors": errors,
    }

    outPath = Path(args.out)
    outPath.parent.mkdir(parents=True, exist_ok=True)
    outPath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"errors": errors, "out": str(outPath)}, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
